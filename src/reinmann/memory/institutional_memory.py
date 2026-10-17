"""
src/reinmann/memory/institutional_memory.py — Kurumsal Bellek Katmanı (Institutional Memory v2.0)

Özellik 1:
  - 1.2 Bellek Katmanları: MEM-POS, MEM-NEG, MEM-OPEN, MEM-NUM, MEM-COST
  - 1.3 Veri Şeması: memory_entries, open_threads, idx_canonical
  - 1.4 Öneri-Öncesi Zorunlu Sorgu Kapısı: PreProposalGate, GateResult
  - 1.5 Dedup / Normalizasyon: ClaimNormalizer (LaTeX indirgeme, kanonik değişkenler, SymPy sadeleştirme, SHA-256, similarity_check)
  - 1.6 Bellek Yazım Güvenliği: MemoryWriteRequested (Event), MemoryWriteFirewall (INV-01, INV-04, INV-13, INV-29)
  - 1.7 Konsolidasyon / Çöp Toplama: MemoryConsolidation (R:LIBRARY_CURATOR görevi)
  - 1.8 Claim-Lock Yaşam Döngüsü: ThreadClaimManager (atomik kilit, 2 saat zaman aşımı)
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Generator, Literal, Optional

import sympy as sp

from reinmann.bus.events import Event as BusEvent
from reinmann.verify.certificate import (
    PROMOTABLE_SCOPES,
    VerificationCertificate,
    verify_certificate_integrity,
)

logger = logging.getLogger("reinmann.memory.institutional")

DEFAULT_DB_PATH = Path(
    os.environ.get(
        "REINMANN_STATE_DB",
        str(Path(__file__).resolve().parents[3] / "data" / "knowledge_catalog.db"),
    )
)
MIGRATION_PATH = Path(__file__).resolve().parents[3] / "migrations" / "006_institutional_memory.sql"

MemoryLayer = Literal["MEM-POS", "MEM-NEG", "MEM-OPEN", "MEM-NUM", "MEM-COST"]
VALID_LAYERS: frozenset[str] = frozenset({"MEM-POS", "MEM-NEG", "MEM-OPEN", "MEM-NUM", "MEM-COST"})

EpistemicStatus = Literal["ORACLE_CERTIFIED", "LLM_JUDGMENT", "DETERMINISTIC", "ALTIN", "BRONZ", "DURUM", "ORKESTRASYON"]
EntryStatus = Literal["ACTIVE", "SUPERSEDED", "INVALIDATED"]
ThreadMaturity = Literal["PROPOSED", "UNDER_TEST", "PARTIALLY_VERIFIED", "REFUTED", "PROMOTED"]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_iso_timestamp(val: Any) -> Optional[datetime]:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val if val.tzinfo is not None else val.replace(tzinfo=timezone.utc)
    if isinstance(val, (int, float)):
        return datetime.fromtimestamp(float(val), tz=timezone.utc)
    s = str(val).strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        try:
            dt = datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return None


def _strip_reasoning_content(data: Any) -> Any:
    """INV-29: Bellek sorguları ve yazımları reasoning_content / <think> bloklarını ham olarak taşımaz."""
    if isinstance(data, str):
        cleaned = re.sub(r"<think>.*?</think>", "", data, flags=re.DOTALL | re.IGNORECASE)
        return cleaned.strip()
    if isinstance(data, dict):
        return {
            k: _strip_reasoning_content(v)
            for k, v in data.items()
            if k not in ("reasoning_content", "reasoning", "raw_thinking", "thinking")
        }
    if isinstance(data, list):
        return [_strip_reasoning_content(item) for item in data]
    return data


# ===========================================================================
# 1.5 Dedup / Normalizasyon
# ===========================================================================

class ClaimNormalizer:
    """Aynı iddianın farklı söz dizimlerini tanımalı.

    Adımlar:
      1. LaTeX'i sembolik forma indirge
      2. Değişken adlarını kanonikleştir (x,t,s -> v1,v2,v3)
      3. Trivial cebirsel sadeleştirme (SymPy)
      4. SHA-256 hash
    """

    # Standart matematiksel fonksiyon ve sabit isimleri (değişken olarak yeniden adlandırılmaz)
    RESERVED_TOKENS: frozenset[str] = frozenset({
        "sin", "cos", "tan", "exp", "log", "ln", "sqrt", "zeta", "gamma", "Gamma",
        "pi", "Pi", "oo", "inf", "infty", "Re", "Im", "sum", "prod", "int", "lim",
        "max", "min", "sup", "inf", "det", "tr", "deg", "forall", "exists", "in",
        "and", "or", "not", "implies", "iff", "true", "false", "Real", "Nat", "Int",
        "Complex", "Polynomial", "Finset", "range", "choose", "deriv", "diff",
        "the", "for", "all", "every", "such", "that", "where", "with", "is", "are",
        "of", "on", "to", "by", "from", "as", "if", "then", "else", "let", "be",
        "have", "has", "zero", "zeros", "root", "roots", "line", "critical",
        "function", "equation", "satisfies", "holds", "positive", "negative",
        "non", "trivial", "riemann", "hypothesis", "robin", "hardy", "jensen",
        "turan", "newman", "bruijn", "de", "conrey", "levinson", "montgomery",
        "sigma", "divisor",
    })

    def __init__(
        self,
        known_claims: Optional[list[str]] = None,
        embedding_fn: Optional[ Any ] = None,
    ) -> None:
        self._known_claims: list[str] = list(known_claims or [])
        self._embedding_fn = embedding_fn

    def register_claim_text(self, claim: str) -> None:
        if claim and claim not in self._known_claims:
            self._known_claims.append(claim)

    @staticmethod
    def _reduce_latex(text: str) -> str:
        """1. LaTeX'i sembolik forma indirge."""
        s = text.strip()
        # Çevreleyen $ veya $$ veya \[ \] işaretlerini temizle
        s = re.sub(r"^\$\$+|\$\$+$", "", s)
        s = re.sub(r"^\$+|\$+$", "", s)
        s = s.replace(r"\[", " ").replace(r"\]", " ").replace(r"\(", " ").replace(r"\)", " ")
        s = s.replace(r"\left", "").replace(r"\right", "")

        # Üs ve alt indis küme parantezleri: x^{2} -> x**(2), a_{n} -> a_n
        for _ in range(3):
            s = re.sub(r"\^\s*\{([^{}]+)\}", r"**(\1)", s)
            s = re.sub(r"_\s*\{([^{}]+)\}", r"_\1", s)
        s = re.sub(r"\^\s*([a-zA-Z0-9]+)", r"**\1", s)

        # \sqrt{a} -> sqrt(a)
        for _ in range(3):
            s = re.sub(r"\\sqrt\s*\{([^{}]+)\}", r"sqrt(\1)", s)

        # \frac{a}{b} -> ((a)/(b))
        for _ in range(5):
            new_s = re.sub(
                r"\\frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}",
                r"((\1)/(\2))",
                s,
            )
            if new_s == s:
                break
            s = new_s

        # LaTeX operatör eşlemeleri
        latex_map = {
            r"\cdot": "*",
            r"\times": "*",
            r"\le": "<=",
            r"\leq": "<=",
            r"\ge": ">=",
            r"\geq": ">=",
            r"\ne": "!=",
            r"\neq": "!=",
            r"\equiv": "==",
            r"\forall": "forall ",
            r"\exists": "exists ",
            r"\in": " in ",
            r"\to": "->",
            r"\rightarrow": "->",
            r"\Rightarrow": "=>",
            r"\iff": "<=>",
            r"\infty": "oo",
            r"\pi": "pi",
            r"\zeta": "zeta",
            r"\gamma": "gamma",
            r"\Gamma": "Gamma",
            r"\sigma": "sigma",
            r"\lambda": "lambda_var",
            r"\Lambda": "Lambda_var",
            r"\alpha": "alpha",
            r"\beta": "beta",
            r"\theta": "theta",
            r"\rho": "rho",
            r"\partial": "d",
            r"\sum": "sum",
            r"\prod": "prod",
            r"\int": "int",
            r"\log": "log",
            r"\ln": "log",
            r"\sin": "sin",
            r"\cos": "cos",
            r"\exp": "exp",
            r"\Re": "Re",
            r"\Im": "Im",
        }
        for k, v in latex_map.items():
            s = s.replace(k, v)

        # Kalan ters eğik çizgileri ve gereksiz küme parantezlerini temizle
        s = re.sub(r"\\([a-zA-Z]+)", r"\1", s)
        s = s.replace("{", "(").replace("}", ")")
        s = re.sub(r"\s+", " ", s).strip()
        return s

    def _canonicalize_variables(self, s: str) -> str:
        """2. Değişken adlarını kanonikleştir (x,t,s -> v1,v2,v3)."""
        tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_]*|\d+(?:\.\d+)?|\*\*|<=|>=|!=|==|<=>|->|=>|[^\s]", s)
        var_map: dict[str, str] = {}
        next_idx = 1

        # Önce tek harfli veya tipik değişken adaylarını tespit et
        out_tokens: list[str] = []
        for i, tok in enumerate(tokens):
            if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", tok):
                # Fonksiyon çağrısı mı kontrol et (sonraki token '(' ise ve bilinen fonksiyonsa)
                is_func_call = (i + 1 < len(tokens) and tokens[i + 1] == "(" and len(tok) > 1)
                if tok in self.RESERVED_TOKENS or tok.lower() in self.RESERVED_TOKENS or is_func_call:
                    out_tokens.append(tok.lower() if tok.lower() in self.RESERVED_TOKENS else tok)
                else:
                    if tok not in var_map:
                        var_map[tok] = f"v{next_idx}"
                        next_idx += 1
                    out_tokens.append(var_map[tok])
            else:
                out_tokens.append(tok)
        return " ".join(out_tokens)

    @staticmethod
    def _try_sympy_simplify(expr_str: str) -> str:
        """3. Trivial cebirsel sadeleştirme (SymPy)."""
        clean = expr_str.strip()
        # Eşitlik varsa: LHS = RHS -> simplify(LHS - RHS) == 0 veya kanonik LHS - RHS
        if "=" in clean and not any(op in clean for op in ("<=", ">=", "!=", "=>", "<=>", "==")):
            parts = clean.split("=")
            if len(parts) == 2:
                lhs_s, rhs_s = parts[0].strip(), parts[1].strip()
                try:
                    local_vars = {f"v{i}": sp.Symbol(f"v{i}") for i in range(1, 20)}
                    lhs = sp.sympify(lhs_s.replace(" ", ""), locals=local_vars)
                    rhs = sp.sympify(rhs_s.replace(" ", ""), locals=local_vars)
                    diff = sp.expand(sp.simplify(lhs - rhs))
                    # Değişken sırasından bağımsız kanonik temsil için:
                    # eğer ifade tek değişkenli veya simetrikse sıralı terim temsili üret
                    return f"EQ({sp.srepr(diff)},0)"
                except Exception:
                    pass

        if "==" in clean:
            parts = clean.split("==")
            if len(parts) == 2:
                lhs_s, rhs_s = parts[0].strip(), parts[1].strip()
                try:
                    local_vars = {f"v{i}": sp.Symbol(f"v{i}") for i in range(1, 20)}
                    lhs = sp.sympify(lhs_s.replace(" ", ""), locals=local_vars)
                    rhs = sp.sympify(rhs_s.replace(" ", ""), locals=local_vars)
                    diff = sp.expand(sp.simplify(lhs - rhs))
                    return f"EQ({sp.srepr(diff)},0)"
                except Exception:
                    pass

        # Saf cebirsel ifade mi?
        try:
            local_vars = {f"v{i}": sp.Symbol(f"v{i}") for i in range(1, 20)}
            parsed = sp.sympify(clean.replace(" ", ""), locals=local_vars)
            simplified = sp.expand(sp.simplify(parsed))
            return sp.srepr(simplified)
        except Exception:
            return clean

    def canonical_form(self, claim: str | dict[str, Any]) -> str:
        """İddianın kanonik metin formunu döndürür."""
        if isinstance(claim, dict):
            raw = str(claim.get("statement") or claim.get("claim") or claim.get("problem_statement") or json.dumps(claim, sort_keys=True))
        else:
            raw = str(claim)

        step1 = self._reduce_latex(raw)
        step2 = self._canonicalize_variables(step1)
        step3 = self._try_sympy_simplify(step2)
        return step3

    def normalize(self, claim: str | dict[str, Any]) -> str:
        """
        1. LaTeX'i sembolik forma indirge
        2. Değişken adlarını kanonikleştir (x,t,s -> v1,v2,v3)
        3. Trivial cebirsel sadeleştirme (SymPy)
        4. SHA-256 hash
        """
        c_form = self.canonical_form(claim)
        if isinstance(claim, str):
            self.register_claim_text(claim)
        elif isinstance(claim, dict):
            stmt = claim.get("statement") or claim.get("claim")
            if isinstance(stmt, str):
                self.register_claim_text(stmt)
        return hashlib.sha256(c_form.encode("utf-8")).hexdigest()

    @staticmethod
    def _feature_vector(text: str) -> dict[str, float]:
        """Deterministik karakter n-gram + kanonik token TF vektörü (embedding benzerliği için)."""
        norm_text = text.lower().strip()
        features: dict[str, float] = {}
        # Kelime / sembol tokenları
        tokens = re.findall(r"[a-z0-9_]+|[^\s]", norm_text)
        for tok in tokens:
            key = f"tok:{tok}"
            features[key] = features.get(key, 0.0) + 1.0
        # Karakter 3-gramları
        compact = re.sub(r"\s+", " ", norm_text)
        for i in range(max(0, len(compact) - 2)):
            tri = f"3g:{compact[i:i+3]}"
            features[tri] = features.get(tri, 0.0) + 0.5
        return features

    @classmethod
    def cosine_similarity(cls, text_a: str, text_b: str) -> float:
        """İki metin/form arasındaki kosinüs benzerliğini [0.0, 1.0] aralığında hesaplar."""
        if not text_a or not text_b:
            return 0.0
        if text_a == text_b:
            return 1.0
        vec_a = cls._feature_vector(text_a)
        vec_b = cls._feature_vector(text_b)
        if not vec_a or not vec_b:
            return 0.0
        dot = sum(val * vec_b.get(k, 0.0) for k, val in vec_a.items())
        norm_a = math.sqrt(sum(v * v for v in vec_a.values()))
        norm_b = math.sqrt(sum(v * v for v in vec_b.values()))
        if norm_a == 0.0 or norm_b == 0.0:
            return 0.0
        return min(1.0, max(0.0, dot / (norm_a * norm_b)))

    @staticmethod
    def _dense_cosine(vec_a: list[float], vec_b: list[float]) -> float:
        if not vec_a or not vec_b or len(vec_a) != len(vec_b):
            return 0.0
        dot = sum(a * b for a, b in zip(vec_a, vec_b))
        na = math.sqrt(sum(a * a for a in vec_a))
        nb = math.sqrt(sum(b * b for b in vec_b))
        if na == 0.0 or nb == 0.0:
            return 0.0
        return min(1.0, max(0.0, dot / (na * nb)))

    def similarity_check(
        self,
        claim: str,
        candidates: Optional[list[str]] = None,
        threshold: float = 0.92,
    ) -> dict[str, Any]:
        """Hash tam eşleşmezse embedding/kosinüs benzerliği ile kontrol et."""
        pool = candidates if candidates is not None else self._known_claims
        target_canon = self.canonical_form(claim)
        target_reduced = self._canonicalize_variables(self._reduce_latex(claim))
        target_emb = self._embedding_fn(target_reduced) if callable(self._embedding_fn) else None

        best_score = 0.0
        best_match: Optional[str] = None

        for cand in pool:
            cand_canon = self.canonical_form(cand)
            if cand_canon == target_canon:
                return {
                    "matched": True,
                    "score": 1.0,
                    "best_match": cand,
                    "threshold": threshold,
                }
            cand_reduced = self._canonicalize_variables(self._reduce_latex(cand))
            score = max(
                self.cosine_similarity(target_canon, cand_canon),
                self.cosine_similarity(target_reduced, cand_reduced),
            )
            if target_emb is not None and callable(self._embedding_fn):
                cand_emb = self._embedding_fn(cand_reduced)
                score = max(score, self._dense_cosine(target_emb, cand_emb))
            if score > best_score:
                best_score = score
                best_match = cand

        return {
            "matched": best_score >= threshold,
            "score": round(best_score, 4),
            "best_match": best_match if best_score >= threshold else None,
            "threshold": threshold,
        }


# ===========================================================================
# 1.6 Bellek Yazım Güvenliği (Olay Tabanlı + Güvenlik Duvarı)
# ===========================================================================

@dataclass
class MemoryWriteRequested(BusEvent):
    """KRİTİK KURAL: Bellek yazımı da bir OLAY'dır (INV-04). Doğrudan INSERT yapılamaz."""

    layer: str = "MEM-POS"
    content: dict[str, Any] = field(default_factory=dict)
    epistemic_status: str = "LLM_JUDGMENT"
    model_family: str = "unknown"
    source_event_id: str = ""
    certificate: Optional[VerificationCertificate] = None
    canonical_hash: Optional[str] = None
    entry_id: Optional[str] = None
    event_type: str = "E:MemoryWriteRequested"
    emitter: str = "R:ORCHESTRATOR"

    def __post_init__(self) -> None:
        if not self.payload:
            self.payload = {
                "layer": self.layer,
                "content": _strip_reasoning_content(self.content),
                "epistemic_status": self.epistemic_status,
                "model_family": self.model_family,
                "source_event_id": self.source_event_id,
            }
        if not self.provenance:
            self.provenance = {
                "model_family": self.model_family,
                "timestamp": self.timestamp,
                "source_event_id": self.source_event_id,
            }


class MemoryWriteFirewall:
    """INV-01, INV-04 ve INV-13 uyumlu bellek yazım güvenlik duvarı."""

    def verify_oracle_certificate(self, event: MemoryWriteRequested) -> bool:
        """ORACLE_CERTIFIED yazımlar için gerçek kriptografik/oracle sertifikası doğrular."""
        cert = event.certificate
        if cert is not None:
            valid, _ = verify_certificate_integrity(cert)
            if not valid:
                return False
            return cert.verification_scope in PROMOTABLE_SCOPES

        # İçerikte sertifika sözlüğü veya doğrulanmış oracle_artifact_hash + scope kontrolü
        content = event.content or {}
        cert_dict = content.get("certificate")
        if isinstance(cert_dict, dict):
            try:
                rebuilt = VerificationCertificate(**cert_dict)
                valid, _ = verify_certificate_integrity(rebuilt)
                return valid and (rebuilt.verification_scope in PROMOTABLE_SCOPES)
            except Exception:
                return False

        # ProofChecker veya sertifikalı oracle kanıtı referansı
        if (
            content.get("oracle_verified") is True
            and content.get("artifact_hash")
            and content.get("verification_scope") in PROMOTABLE_SCOPES
        ):
            return True

        return False

    def validate(self, event: MemoryWriteRequested) -> bool:
        """Bellek yazım olayını doğrular."""
        if not isinstance(event, MemoryWriteRequested):
            return False

        if event.layer not in VALID_LAYERS:
            return False

        # INV-13: Her bellek girişi model_family + timestamp taşımalıdır
        if not event.model_family or not str(event.model_family).strip():
            return False
        if not event.timestamp or event.timestamp <= 0:
            return False

        # MEM-POS katmanı yalnızca ORACLE_CERTIFIED kabul eder (INV-01)
        if event.layer == "MEM-POS" and event.epistemic_status != "ORACLE_CERTIFIED":
            return False

        if event.epistemic_status == "ORACLE_CERTIFIED":
            return self.verify_oracle_certificate(event)
        if event.epistemic_status == "LLM_JUDGMENT":
            return True  # ama etiketli kalır (MEM-POS dışındaki katmanlarda)
        if event.epistemic_status == "DETERMINISTIC":
            # MEM-NUM veya MEM-COST için deterministik hesap sonucu
            return event.layer in ("MEM-NUM", "MEM-COST", "MEM-OPEN")
        return False


# ===========================================================================
# 1.2 & 1.3 Kurumsal Bellek Deposu (InstitutionalMemoryStore)
# ===========================================================================

@dataclass
class MemoryEntryRecord:
    id: str
    layer: str
    canonical_hash: str
    content_json: str
    epistemic_status: str
    model_family: Optional[str]
    created_at: str
    superseded_by: Optional[str] = None
    status: str = "ACTIVE"

    @property
    def content(self) -> dict[str, Any]:
        try:
            return json.loads(self.content_json)
        except Exception:
            return {"raw": self.content_json}

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class DirectMemoryInsertError(PermissionError):
    """INV-04: Doğrudan bellek yazımı yasaktır; yalnızca doğrulanmış MemoryWriteRequested olayı ile yazılabilir."""
    pass


class InstitutionalMemoryStore:
    """Merkezi, sorgulanabilir 5-katmanlı Kurumsal Bellek deposu."""

    def __init__(
        self,
        db_path: Path | str = DEFAULT_DB_PATH,
        normalizer: Optional[ClaimNormalizer] = None,
        firewall: Optional[MemoryWriteFirewall] = None,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.normalizer = normalizer or ClaimNormalizer()
        self.firewall = firewall or MemoryWriteFirewall()
        self._init_db()

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            if MIGRATION_PATH.exists():
                sql = MIGRATION_PATH.read_text(encoding="utf-8")
                conn.executescript(sql)
            else:
                conn.executescript("""
                    CREATE TABLE IF NOT EXISTS memory_entries (
                        id TEXT PRIMARY KEY,
                        layer TEXT NOT NULL CHECK(layer IN ('MEM-POS','MEM-NEG','MEM-OPEN','MEM-NUM','MEM-COST')),
                        canonical_hash TEXT NOT NULL,
                        content_json TEXT NOT NULL,
                        epistemic_status TEXT NOT NULL,
                        model_family TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        superseded_by TEXT REFERENCES memory_entries(id),
                        status TEXT DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','SUPERSEDED','INVALIDATED'))
                    );
                    CREATE UNIQUE INDEX IF NOT EXISTS idx_canonical
                        ON memory_entries(canonical_hash, layer)
                        WHERE status='ACTIVE';
                    CREATE TABLE IF NOT EXISTS open_threads (
                        id TEXT PRIMARY KEY,
                        problem_statement TEXT NOT NULL,
                        maturity TEXT DEFAULT 'PROPOSED' CHECK(maturity IN
                            ('PROPOSED','UNDER_TEST','PARTIALLY_VERIFIED','REFUTED','PROMOTED')),
                        claimed_by TEXT,
                        claimed_at TIMESTAMP,
                        effort_tokens_spent INTEGER DEFAULT 0,
                        depends_on TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
                """)
            conn.commit()

    def direct_insert(self, *args: Any, **kwargs: Any) -> None:
        """INV-04 koruması: Doğrudan INSERT çağrılarını deterministik olarak reddeder."""
        raise DirectMemoryInsertError(
            "INV-04 İhlali: memory_entries tablosuna doğrudan INSERT yapılamaz. "
            "MemoryWriteRequested olayı ve write_event() kullanılmalıdır."
        )

    def write_event(self, event: MemoryWriteRequested) -> MemoryEntryRecord:
        """MemoryWriteFirewall denetiminden geçirerek bellek olayını kaydeder (INV-01, INV-04, INV-13, INV-29)."""
        if not isinstance(event, MemoryWriteRequested):
            raise DirectMemoryInsertError(
                "INV-04 İhlali: Bellek yazımı yalnızca MemoryWriteRequested olayı üzerinden yapılabilir."
            )

        if not self.firewall.validate(event):
            raise PermissionError(
                f"MemoryWriteFirewall reddetti: layer={event.layer}, "
                f"epistemic_status={event.epistemic_status}, model_family={event.model_family!r}"
            )

        # INV-29: reasoning_content / <think> temizliği
        sanitized_content = _strip_reasoning_content(dict(event.content or {}))
        if event.source_event_id:
            sanitized_content.setdefault("source_event_id", event.source_event_id)

        canonical_hash = event.canonical_hash
        if not canonical_hash:
            stmt_or_payload = (
                sanitized_content.get("statement")
                or sanitized_content.get("claim")
                or sanitized_content.get("pattern")
                or sanitized_content
            )
            canonical_hash = self.normalizer.normalize(stmt_or_payload)

        entry_id = event.entry_id or f"MEM_{event.layer.replace('-', '_')}_{uuid.uuid4().hex[:12].upper()}"
        created_iso = datetime.fromtimestamp(event.timestamp, tz=timezone.utc).isoformat()
        content_str = json.dumps(sanitized_content, ensure_ascii=False, sort_keys=True)

        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO memory_entries (
                    id, layer, canonical_hash, content_json, epistemic_status,
                    model_family, created_at, superseded_by, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 'ACTIVE');
                """,
                (
                    entry_id,
                    event.layer,
                    canonical_hash,
                    content_str,
                    event.epistemic_status,
                    event.model_family,
                    created_iso,
                ),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM memory_entries WHERE id = ?;", (entry_id,)).fetchone()
            return self._row_to_record(row)

    def exists(self, canonical_hash: str, layer: str = "MEM-POS", status: str = "ACTIVE") -> bool:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM memory_entries WHERE canonical_hash = ? AND layer = ? AND status = ? LIMIT 1;",
                (canonical_hash, layer, status),
            ).fetchone()
            return row is not None

    def get(self, canonical_hash: str, layer: str = "MEM-POS", status: str = "ACTIVE") -> Optional[MemoryEntryRecord]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM memory_entries WHERE canonical_hash = ? AND layer = ? AND status = ? LIMIT 1;",
                (canonical_hash, layer, status),
            ).fetchone()
            return self._row_to_record(row) if row else None

    def get_by_id(self, entry_id: str) -> Optional[MemoryEntryRecord]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM memory_entries WHERE id = ?;", (entry_id,)).fetchone()
            return self._row_to_record(row) if row else None

    def query(
        self,
        canonical_hash: Optional[str] = None,
        layer: Optional[str] = None,
        status: str = "ACTIVE",
    ) -> Optional[MemoryEntryRecord]:
        """Belirtilen canonical_hash ve layer için tekil aktif kaydı döner."""
        with self._lock, self._connect() as conn:
            if canonical_hash and layer:
                row = conn.execute(
                    "SELECT * FROM memory_entries WHERE canonical_hash = ? AND layer = ? AND status = ? ORDER BY created_at DESC LIMIT 1;",
                    (canonical_hash, layer, status),
                ).fetchone()
            elif canonical_hash:
                row = conn.execute(
                    "SELECT * FROM memory_entries WHERE canonical_hash = ? AND status = ? ORDER BY created_at DESC LIMIT 1;",
                    (canonical_hash, status),
                ).fetchone()
            elif layer:
                row = conn.execute(
                    "SELECT * FROM memory_entries WHERE layer = ? AND status = ? ORDER BY created_at DESC LIMIT 1;",
                    (layer, status),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM memory_entries WHERE status = ? ORDER BY created_at DESC LIMIT 1;",
                    (status,),
                ).fetchone()
            return self._row_to_record(row) if row else None

    def list_entries(
        self,
        layer: Optional[str] = None,
        status: Optional[str] = "ACTIVE",
        limit: int = 100,
    ) -> list[MemoryEntryRecord]:
        with self._lock, self._connect() as conn:
            if layer and status:
                rows = conn.execute(
                    "SELECT * FROM memory_entries WHERE layer = ? AND status = ? ORDER BY created_at ASC LIMIT ?;",
                    (layer, status, limit),
                ).fetchall()
            elif layer:
                rows = conn.execute(
                    "SELECT * FROM memory_entries WHERE layer = ? ORDER BY created_at ASC LIMIT ?;",
                    (layer, limit),
                ).fetchall()
            elif status:
                rows = conn.execute(
                    "SELECT * FROM memory_entries WHERE status = ? ORDER BY created_at ASC LIMIT ?;",
                    (status, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM memory_entries ORDER BY created_at ASC LIMIT ?;",
                    (limit,),
                ).fetchall()
            return [self._row_to_record(r) for r in rows]

    def mark_superseded(self, entry_ids: list[str], superseded_by_id: str) -> int:
        if not entry_ids:
            return 0
        with self._lock, self._connect() as conn:
            placeholders = ",".join("?" for _ in entry_ids)
            cur = conn.execute(
                f"UPDATE memory_entries SET status = 'SUPERSEDED', superseded_by = ? WHERE id IN ({placeholders}) AND status = 'ACTIVE';",
                [superseded_by_id, *entry_ids],
            )
            conn.commit()
            return cur.rowcount

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> MemoryEntryRecord:
        # INV-29: Okuma sırasında da reasoning_content temizliğini garanti et
        raw_json = row["content_json"]
        try:
            parsed = json.loads(raw_json)
            cleaned = _strip_reasoning_content(parsed)
            clean_json = json.dumps(cleaned, ensure_ascii=False, sort_keys=True)
        except Exception:
            clean_json = raw_json

        return MemoryEntryRecord(
            id=row["id"],
            layer=row["layer"],
            canonical_hash=row["canonical_hash"],
            content_json=clean_json,
            epistemic_status=row["epistemic_status"],
            model_family=row["model_family"],
            created_at=str(row["created_at"]),
            superseded_by=row["superseded_by"],
            status=row["status"],
        )


# ===========================================================================
# 1.8 Claim-Lock Yaşam Döngüsü (ThreadClaimManager)
# ===========================================================================

@dataclass
class OpenThreadRecord:
    id: str
    problem_statement: str
    maturity: str = "PROPOSED"
    claimed_by: Optional[str] = None
    claimed_at: Optional[datetime] = None
    effort_tokens_spent: int = 0
    depends_on: Optional[str] = None
    created_at: Optional[datetime] = None


class ThreadClaimManager:
    """Açık uçların (open_threads) atomik claim-lock yöneticisi."""

    LOCK_TIMEOUT = timedelta(hours=2)

    def __init__(
        self,
        db_path: Path | str = DEFAULT_DB_PATH,
        normalizer: Optional[ClaimNormalizer] = None,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.normalizer = normalizer or ClaimNormalizer()
        self._ensure_tables()

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _ensure_tables(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS open_threads (
                    id TEXT PRIMARY KEY,
                    problem_statement TEXT NOT NULL,
                    maturity TEXT DEFAULT 'PROPOSED' CHECK(maturity IN
                        ('PROPOSED','UNDER_TEST','PARTIALLY_VERIFIED','REFUTED','PROMOTED')),
                    claimed_by TEXT,
                    claimed_at TIMESTAMP,
                    effort_tokens_spent INTEGER DEFAULT 0,
                    depends_on TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)
            conn.commit()

    def register_thread(
        self,
        problem_statement: str,
        thread_id: Optional[str] = None,
        maturity: str = "PROPOSED",
        depends_on: Optional[str] = None,
    ) -> OpenThreadRecord:
        tid = thread_id or self.normalizer.normalize(problem_statement)
        now_iso = _utc_now().isoformat()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO open_threads (
                    id, problem_statement, maturity, claimed_by, claimed_at,
                    effort_tokens_spent, depends_on, created_at
                ) VALUES (?, ?, ?, NULL, NULL, 0, ?, ?);
                """,
                (tid, problem_statement, maturity, depends_on, now_iso),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM open_threads WHERE id = ?;", (tid,)).fetchone()
            return self._row_to_thread(row)

    def claim(self, thread_id: str, agent_id: str, now: Optional[datetime] = None) -> bool:
        """Atomik: aynı anda iki ajan kilitleyemez."""
        if not thread_id or not agent_id:
            return False
        current_time = now or _utc_now()
        cutoff_iso = (current_time - self.LOCK_TIMEOUT).isoformat()
        now_iso = current_time.isoformat()

        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            try:
                row = conn.execute(
                    "SELECT claimed_by, claimed_at FROM open_threads WHERE id = ?;",
                    (thread_id,),
                ).fetchone()
                if row is None:
                    # Thread henüz yoksa otomatik oluşturup kilitle
                    conn.execute(
                        """
                        INSERT INTO open_threads (
                            id, problem_statement, maturity, claimed_by, claimed_at,
                            effort_tokens_spent, depends_on, created_at
                        ) VALUES (?, ?, 'UNDER_TEST', ?, ?, 0, NULL, ?);
                        """,
                        (thread_id, f"Thread {thread_id}", agent_id, now_iso, now_iso),
                    )
                    conn.commit()
                    return True

                cur = conn.execute(
                    """
                    UPDATE open_threads
                    SET claimed_by = ?, claimed_at = ?, maturity = CASE WHEN maturity = 'PROPOSED' THEN 'UNDER_TEST' ELSE maturity END
                    WHERE id = ?
                      AND (
                          claimed_by IS NULL
                          OR claimed_by = ?
                          OR claimed_at IS NULL
                          OR claimed_at <= ?
                      );
                    """,
                    (agent_id, now_iso, thread_id, agent_id, cutoff_iso),
                )
                conn.commit()
                return cur.rowcount == 1
            except Exception:
                conn.rollback()
                raise

    def release(self, thread_id: str, agent_id: str, tokens_spent: int = 0, new_maturity: Optional[str] = None) -> bool:
        """Ajanın tuttuğu kilidi serbest bırakır."""
        with self._lock, self._connect() as conn:
            if new_maturity:
                cur = conn.execute(
                    """
                    UPDATE open_threads
                    SET claimed_by = NULL,
                        claimed_at = NULL,
                        effort_tokens_spent = effort_tokens_spent + ?,
                        maturity = ?
                    WHERE id = ? AND claimed_by = ?;
                    """,
                    (int(tokens_spent), new_maturity, thread_id, agent_id),
                )
            else:
                cur = conn.execute(
                    """
                    UPDATE open_threads
                    SET claimed_by = NULL,
                        claimed_at = NULL,
                        effort_tokens_spent = effort_tokens_spent + ?
                    WHERE id = ? AND claimed_by = ?;
                    """,
                    (int(tokens_spent), thread_id, agent_id),
                )
            conn.commit()
            return cur.rowcount > 0

    def force_release_stale(self, now: Optional[datetime] = None) -> int:
        """LOCK_TIMEOUT aşan kilitleri temizle (R:ORCHESTRATOR periyodik çağırır)."""
        current_time = now or _utc_now()
        cutoff_iso = (current_time - self.LOCK_TIMEOUT).isoformat()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE open_threads
                SET claimed_by = NULL, claimed_at = NULL
                WHERE claimed_by IS NOT NULL
                  AND claimed_at IS NOT NULL
                  AND claimed_at <= ?;
                """,
                (cutoff_iso,),
            )
            conn.commit()
            return cur.rowcount

    def find_active(self, canonical_or_id: str) -> Optional[OpenThreadRecord]:
        """Canonical hash veya problem_statement üzerinden aktif thread bulur."""
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM open_threads WHERE id = ? AND maturity NOT IN ('REFUTED', 'PROMOTED') LIMIT 1;",
                (canonical_or_id,),
            ).fetchone()
            if row:
                return self._row_to_thread(row)

            # Problem statement canonical hash eşleşmesi
            rows = conn.execute(
                "SELECT * FROM open_threads WHERE maturity NOT IN ('REFUTED', 'PROMOTED');"
            ).fetchall()
            for r in rows:
                if self.normalizer.normalize(r["problem_statement"]) == canonical_or_id:
                    return self._row_to_thread(r)
            return None

    def get_thread(self, thread_id: str) -> Optional[OpenThreadRecord]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM open_threads WHERE id = ?;", (thread_id,)).fetchone()
            return self._row_to_thread(row) if row else None

    @staticmethod
    def _row_to_thread(row: sqlite3.Row) -> OpenThreadRecord:
        return OpenThreadRecord(
            id=row["id"],
            problem_statement=row["problem_statement"],
            maturity=row["maturity"],
            claimed_by=row["claimed_by"],
            claimed_at=_parse_iso_timestamp(row["claimed_at"]),
            effort_tokens_spent=int(row["effort_tokens_spent"] or 0),
            depends_on=row["depends_on"],
            created_at=_parse_iso_timestamp(row["created_at"]),
        )


# ===========================================================================
# 1.4 Öneri-Öncesi Zorunlu Sorgu Kapısı (PreProposalGate)
# ===========================================================================

@dataclass
class GateResult:
    action: Literal["SKIP", "BLOCK", "CONFLICT", "PROCEED"]
    reason: Optional[str] = None
    link: Optional[MemoryEntryRecord] = None
    obstruction: Optional[str] = None
    hint: Optional[str] = None
    claimed_by: Optional[str] = None


class PreProposalGateError(PermissionError):
    """Öneri-öncesi bellek kapısı çalıştırılmadan veya kapıdan PROCEED alınmadan üretim yapılamaz."""
    pass


class PreProposalGate:
    """INV-01 genişletmesi: Öneri öncesi bellek sorgusu zorunludur."""

    LOCK_TIMEOUT = ThreadClaimManager.LOCK_TIMEOUT

    def __init__(
        self,
        memory: Optional[InstitutionalMemoryStore] = None,
        threads: Optional[ThreadClaimManager] = None,
        normalizer: Optional[ClaimNormalizer] = None,
        db_path: Path | str = DEFAULT_DB_PATH,
    ) -> None:
        self.normalizer = normalizer or ClaimNormalizer()
        self.memory = memory or InstitutionalMemoryStore(db_path=db_path, normalizer=self.normalizer)
        self.threads = threads or ThreadClaimManager(db_path=db_path, normalizer=self.normalizer)
        self.check_count: int = 0
        self.last_checked_canonical: Optional[str] = None

    def normalize(self, proposed_claim: str | dict[str, Any]) -> str:
        return self.normalizer.normalize(proposed_claim)

    def check(self, proposed_claim: str | dict[str, Any], now: Optional[datetime] = None) -> GateResult:
        self.check_count += 1
        canonical = self.normalize(proposed_claim)
        self.last_checked_canonical = canonical
        current_time = now or _utc_now()

        # (a) Zaten doğrulanmış mı?
        if self.memory.exists(canonical, layer="MEM-POS", status="ACTIVE"):
            return GateResult(
                action="SKIP",
                reason="ALREADY_VERIFIED",
                link=self.memory.get(canonical, layer="MEM-POS", status="ACTIVE"),
            )

        # (b) Zaten çürütülmüş mü, neden?
        neg = self.memory.query(canonical, layer="MEM-NEG", status="ACTIVE")
        if neg:
            return GateResult(
                action="BLOCK",
                reason="PREVIOUSLY_REFUTED",
                obstruction=neg.content_json,
                hint="Engeli aşacak farklı bir yaklaşım dene",
            )

        # (c) Şu an inceleniyor mu? (claim-lock)
        thread = self.threads.find_active(canonical)
        if (
            thread
            and thread.claimed_by
            and thread.claimed_at is not None
            and thread.claimed_at > current_time - self.LOCK_TIMEOUT
        ):
            return GateResult(
                action="CONFLICT",
                reason="IN_PROGRESS",
                claimed_by=thread.claimed_by,
            )

        # (d) Hiçbiri -> yeni üretim izni
        return GateResult(action="PROCEED")


# ===========================================================================
# 1.7 Konsolidasyon / Çöp Toplama (MemoryConsolidation)
# ===========================================================================

class MemoryConsolidation:
    """Ham olayları örüntülere, örüntüleri derslere sıkıştırır (R:LIBRARY_CURATOR görevi)."""

    def __init__(
        self,
        memory: Optional[InstitutionalMemoryStore] = None,
        db_path: Path | str = DEFAULT_DB_PATH,
        low_value_token_threshold: int = 5000,
    ) -> None:
        self.memory = memory or InstitutionalMemoryStore(db_path=db_path)
        self.low_value_token_threshold = low_value_token_threshold

    def consolidate(self, batch_size: int = 100) -> dict[str, Any]:
        """
        1. Ham MEM-NEG girişlerini kümele (benzer hata tipleri)
        2. Her kümeden bir "hata örüntüsü" (failure pattern) çıkar
        3. Ham girişleri SUPERSEDED olarak işaretle
        4. Özet örüntüyü yeni MEM-NEG girişi olarak yaz
        5. MEM-COST'ta düşük-değerli yaklaşımları arşivle
        """
        active_neg = self.memory.list_entries(layer="MEM-NEG", status="ACTIVE", limit=batch_size)
        clusters: dict[str, list[MemoryEntryRecord]] = {}

        for entry in active_neg:
            content = entry.content
            # Zaten konsolide edilmiş bir özet örüntü ise tekrar kümeleme
            if content.get("is_consolidated_pattern"):
                continue
            error_type = str(
                content.get("error_type")
                or content.get("flaw_type")
                or content.get("obstruction_type")
                or content.get("reason")
                or "GENERAL_OBSTRUCTION"
            ).strip()
            clusters.setdefault(error_type, []).append(entry)

        patterns_created: list[str] = []
        superseded_count = 0

        for error_type, entries in clusters.items():
            if len(entries) < 2:
                continue

            instance_ids = [e.id for e in entries]
            reasons = [str(e.content.get("reason") or e.content.get("summary") or error_type) for e in entries]
            pattern_summary = (
                f"Consolidated failure pattern [{error_type}] across {len(entries)} instances: "
                f"{reasons[0][:120]}"
            )
            pattern_payload = {
                "is_consolidated_pattern": True,
                "error_type": error_type,
                "pattern": pattern_summary,
                "instances": instance_ids,
                "count": len(entries),
                "sample_reasons": reasons[:5],
            }

            pattern_hash = hashlib.sha256(
                f"CONSOLIDATED_PATTERN:{error_type}:{','.join(sorted(instance_ids))}".encode("utf-8")
            ).hexdigest()

            write_ev = MemoryWriteRequested(
                layer="MEM-NEG",
                content=pattern_payload,
                epistemic_status="LLM_JUDGMENT",
                model_family=entries[0].model_family or "R:LIBRARY_CURATOR",
                source_event_id=f"CONSOLIDATE_{uuid.uuid4().hex[:8]}",
                canonical_hash=pattern_hash,
                emitter="R:LIBRARY_CURATOR",
            )
            new_record = self.memory.write_event(write_ev)
            patterns_created.append(new_record.id)

            # Ham girişleri SUPERSEDED olarak işaretle
            superseded_count += self.memory.mark_superseded(instance_ids, new_record.id)

        # 5. MEM-COST'ta düşük-değerli yaklaşımları arşivle (SUPERSEDED / INVALIDATED)
        active_cost = self.memory.list_entries(layer="MEM-COST", status="ACTIVE", limit=batch_size)
        archived_cost_ids: list[str] = []
        for cost_entry in active_cost:
            c_data = cost_entry.content
            if c_data.get("is_archived_summary"):
                continue
            tokens_spent = int(c_data.get("tokens_spent", 0))
            outcome = str(c_data.get("outcome", "")).upper()
            if outcome in ("FAILED", "REFUTED", "ABANDONED", "LOW_VALUE") or (
                tokens_spent >= self.low_value_token_threshold and outcome != "VERIFIED"
            ):
                archived_cost_ids.append(cost_entry.id)

        if archived_cost_ids:
            archive_hash = hashlib.sha256(
                f"COST_ARCHIVE:{','.join(sorted(archived_cost_ids))}".encode("utf-8")
            ).hexdigest()
            archive_ev = MemoryWriteRequested(
                layer="MEM-COST",
                content={
                    "is_archived_summary": True,
                    "archived_entries": archived_cost_ids,
                    "count": len(archived_cost_ids),
                },
                epistemic_status="DETERMINISTIC",
                model_family="R:LIBRARY_CURATOR",
                source_event_id=f"COST_ARCHIVE_{uuid.uuid4().hex[:8]}",
                canonical_hash=archive_hash,
                emitter="R:LIBRARY_CURATOR",
            )
            arch_rec = self.memory.write_event(archive_ev)
            self.memory.mark_superseded(archived_cost_ids, arch_rec.id)

        return {
            "patterns_created": patterns_created,
            "superseded_neg_count": superseded_count,
            "archived_cost_count": len(archived_cost_ids),
        }
