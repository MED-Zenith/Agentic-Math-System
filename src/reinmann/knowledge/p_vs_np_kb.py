"""
src/reinmann/knowledge/p_vs_np_kb.py — Genişletilebilir P vs NP Bilgi Tabanı & Canlı İçe Aktarım.

Bu modül, P vs NP ve Hesaplamalı Karmaşıklık alanındaki temel teoremleri, engelleri,
cebirsel/devre/ispat karmaşıklığı sonuçlarını ve kullanıcının sonradan eklediği
bilgileri (`kb-add`, dosya yükleme veya `inbox/pending/` taraması) kalıcı olarak
yönetir ve araştırma ajanlarına (`R:MATHEMATICIAN`, `CASOracle`, `run_p_vs_np_soak.py`)
bağlam olarak sunar.

Anayasal Garanti (`INV-01`):
  - Dışarıdan veya kullanıcıdan eklenen hiçbir not doğrudan `VERIFIED` / `PROVEN`
    sayılmaz (`UNVERIFIED_INTAKE_NOTE`, `requires_oracle_check=True`).
  - Her kaydın engel profilinde `is_sufficient_for_p_neq_np = False` değişmezi zorlanır.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..verify.process_guard import atomic_write_text_safe
from .default_corpus import DEFAULT_P_VS_NP_KNOWLEDGE_CORPUS

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_KB_PATH = ROOT / "data" / "p_vs_np_knowledge_base.json"
DEFAULT_DIGEST_PATH = ROOT / "data" / "literature_2026" / "p_vs_np_frontier_digest.md"

VALID_KB_CATEGORIES: tuple[str, ...] = (
    "CIRCUIT_LOWER_BOUNDS",
    "META_COMPLEXITY_MCSP",
    "ALGEBRAIC_GCT",
    "PROOF_COMPLEXITY_SAT",
    "BARRIERS_AND_MAGNIFICATION",
    "DERANDOMIZATION_PRG",
    "TFNP_AND_NP_STRUCTURE",
    "FINE_GRAINED_ETH_SETH",
)

ALLOWED_EPISTEMIC_STATUSES: tuple[str, ...] = (
    "KNOWN_THEOREM",
    "KNOWN_CONDITIONAL",
    "UNVERIFIED_INTAKE_NOTE",
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _compute_entry_sha256(entry_id: str, formal_statement: str, key_mechanism: str = "") -> str:
    payload = f"{entry_id.strip()}||{formal_statement.strip()}||{key_mechanism.strip()}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _normalize_authors(authors: str | list[str] | tuple[str, ...]) -> str:
    if isinstance(authors, (list, tuple)):
        return ", ".join(str(a).strip() for a in authors if str(a).strip())
    return str(authors or "").strip() or "Unknown"


def _normalize_epistemic_status(raw_status: str | None) -> tuple[str, bool]:
    """INV-01: 'VERIFIED'/'PROVEN' asla kullanıcı/dosya girişinden kabul edilmez."""
    s = (raw_status or "").strip().upper()
    if s in ("KNOWN_THEOREM", "KNOWN_CONDITIONAL"):
        return s, False
    return "UNVERIFIED_INTAKE_NOTE", True


def _normalize_barrier_profile(profile: dict[str, Any] | None) -> dict[str, Any]:
    bp = dict(profile or {})
    return {
        "relativizes": bool(bp.get("relativizes", False)),
        "natural_proof": bool(bp.get("natural_proof", False)),
        "algebrizes": bool(bp.get("algebrizes", False)),
        "restricted_class": str(bp.get("restricted_class") or "Unspecified / Pending Barrier Audit"),
        "is_sufficient_for_p_neq_np": False,
    }


def _slugify_entry_id(name: str, digest: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9]+", "_", name.upper()).strip("_")[:48] or "NOTE"
    return f"KB_PVSNP_USER_{stem}_{digest[:8].upper()}"


@dataclass
class KnowledgeEntry:
    entry_id: str
    category: str
    title: str
    authors: str
    year: int
    venue_or_arxiv: str
    formal_statement: str
    key_mechanism: str = ""
    barrier_profile: dict[str, Any] = field(default_factory=lambda: _normalize_barrier_profile(None))
    verification_formula: str = ""
    epistemic_status: str = "UNVERIFIED_INTAKE_NOTE"
    requires_oracle_check: bool = True
    convention_id: str = "COOK_LEVIN_NP_COMPLETENESS"
    tags: list[str] = field(default_factory=list)
    sha256: str = ""
    source: str = "CANONICAL_FLASH_CORPUS"
    created_at: str = field(default_factory=_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _coerce_entry_dict(
    raw: dict[str, Any],
    *,
    default_source: str = "CANONICAL_FLASH_CORPUS",
    force_unverified_if_external: bool = False,
) -> dict[str, Any]:
    entry_id = str(raw.get("entry_id") or "").strip().upper()
    if not entry_id:
        title_guess = str(raw.get("title") or "USER_NOTE")
        stmt_guess = str(raw.get("formal_statement") or title_guess)
        digest = _compute_entry_sha256(title_guess, stmt_guess)
        entry_id = _slugify_entry_id(title_guess, digest)

    category = str(raw.get("category") or "BARRIERS_AND_MAGNIFICATION").strip().upper()
    if category not in VALID_KB_CATEGORIES:
        raise ValueError(
            f"Gecersiz kategori '{category}'. Izin verilen kategoriler: {', '.join(VALID_KB_CATEGORIES)}"
        )

    title = str(raw.get("title") or entry_id).strip()
    authors = _normalize_authors(raw.get("authors", "Research Corpus"))
    year = int(raw.get("year") or 2026)
    venue = str(raw.get("venue_or_arxiv") or "Complexity Literature").strip()
    formal_statement = str(raw.get("formal_statement") or "").strip()
    if not formal_statement:
        raise ValueError(f"'{entry_id}' icin formal_statement bos olamaz.")
    key_mechanism = str(raw.get("key_mechanism") or "").strip()
    verification_formula = str(raw.get("verification_formula") or "").strip()
    convention_id = str(raw.get("convention_id") or "COOK_LEVIN_NP_COMPLETENESS").strip().upper()

    if force_unverified_if_external:
        epistemic_status, requires_oracle = "UNVERIFIED_INTAKE_NOTE", True
    else:
        epistemic_status, requires_oracle = _normalize_epistemic_status(raw.get("epistemic_status"))

    source = str(raw.get("source") or default_source).strip()
    if source != "CANONICAL_FLASH_CORPUS":
        epistemic_status, requires_oracle = _normalize_epistemic_status(
            "UNVERIFIED_INTAKE_NOTE" if raw.get("epistemic_status") in ("VERIFIED", "PROVEN", None, "") else raw.get("epistemic_status")
        )
        if epistemic_status == "UNVERIFIED_INTAKE_NOTE":
            requires_oracle = True

    bp = _normalize_barrier_profile(raw.get("barrier_profile"))
    tags = [str(t).strip() for t in (raw.get("tags") or []) if str(t).strip()]
    sha256 = str(raw.get("sha256") or _compute_entry_sha256(entry_id, formal_statement, key_mechanism))
    created_at = str(raw.get("created_at") or _now_iso())

    entry = KnowledgeEntry(
        entry_id=entry_id,
        category=category,
        title=title,
        authors=authors,
        year=year,
        venue_or_arxiv=venue,
        formal_statement=formal_statement,
        key_mechanism=key_mechanism,
        barrier_profile=bp,
        verification_formula=verification_formula,
        epistemic_status=epistemic_status,
        requires_oracle_check=requires_oracle,
        convention_id=convention_id,
        tags=tags,
        sha256=sha256,
        source=source,
        created_at=created_at,
    )
    return entry.to_dict()


class PvsNPKnowledgeBase:
    """Genişletilebilir P vs NP ve Hesaplamalı Karmaşıklık bilgi deposu."""

    def __init__(
        self,
        kb_path: Path | None = None,
        digest_path: Path | None = None,
    ) -> None:
        if kb_path is None:
            self.kb_path = DEFAULT_KB_PATH
            self.digest_path = DEFAULT_DIGEST_PATH if digest_path is None else Path(digest_path)
        else:
            self.kb_path = Path(kb_path)
            self.digest_path = (
                self.kb_path.with_suffix(".digest.md")
                if digest_path is None
                else Path(digest_path)
            )
        self._entries: list[dict[str, Any]] = []
        self._lock = threading.RLock()
        self._load_and_seed()

    @staticmethod
    def _atomic_write_text(path: Path, text: str) -> None:
        atomic_write_text_safe(path, text)

    def _load_and_seed(self) -> None:
        with self._lock:
            existing_map: dict[str, dict[str, Any]] = {}
            ordered_ids: list[str] = []

            if self.kb_path.exists():
                raw_json = json.loads(self.kb_path.read_text(encoding="utf-8"))
                items = raw_json.get("entries", []) if isinstance(raw_json, dict) else list(raw_json)
                for item in items:
                    norm = _coerce_entry_dict(item, default_source=str(item.get("source") or "CANONICAL_FLASH_CORPUS"))
                    eid = norm["entry_id"]
                    if eid not in existing_map:
                        ordered_ids.append(eid)
                    existing_map[eid] = norm

            for seed in DEFAULT_P_VS_NP_KNOWLEDGE_CORPUS:
                norm_seed = _coerce_entry_dict(seed, default_source="CANONICAL_FLASH_CORPUS")
                eid = norm_seed["entry_id"]
                if eid not in existing_map:
                    ordered_ids.append(eid)
                    existing_map[eid] = norm_seed

            self._entries = [existing_map[eid] for eid in ordered_ids]
            self._persist()

    def _persist(self) -> None:
        with self._lock:
            payload = {
                "schema_version": 1,
                "domain": "p_vs_np",
                "is_sufficient_for_p_neq_np": False,
                "total_entries": len(self._entries),
                "categories": list(VALID_KB_CATEGORIES),
                "entries": self._entries,
            }
            self._atomic_write_text(self.kb_path, json.dumps(payload, ensure_ascii=False, indent=2))
            self._write_digest_markdown()

    def _write_digest_markdown(self) -> None:
        with self._lock:
            st = self.stats()
            lines = [
                "# REINMANN — P vs NP ve Hesaplamalı Karmaşıklık Bilgi Tabanı Özeti",
                "",
                f"- **Toplam Kayıt:** `{st['total_entries']}`",
                f"- **Kaynak Dağılımı:** `{json.dumps(st['by_source'], ensure_ascii=False)}`",
                f"- **Epistemik Durumlar:** `{json.dumps(st['by_status'], ensure_ascii=False)}`",
                "- **Anayasal İlke (`INV-01`):** Tüm harici/kullanıcı girişleri `UNVERIFIED_INTAKE_NOTE` olarak kaydedilir ve `is_sufficient_for_p_neq_np = False` kilidine tabidir.",
                "",
            ]
            for cat in VALID_KB_CATEGORIES:
                cat_entries = [e for e in self._entries if e["category"] == cat]
                if not cat_entries:
                    continue
                lines.append(f"## {cat} ({len(cat_entries)})")
                lines.append("")
                for e in cat_entries:
                    lines.append(
                        f"- **`{e['entry_id']}`** — *{e['title']}* ({e['authors']}, {e['year']}) "
                        f"[{e['epistemic_status']} | `{e['source']}`]"
                    )
                    lines.append(f"  - **İfade:** {e['formal_statement']}")
                    if e.get("verification_formula"):
                        lines.append(f"  - **Formül / Sınır:** `{e['verification_formula']}`")
                lines.append("")
            self._atomic_write_text(self.digest_path, "\n".join(lines))

    # ------------------------------------------------------------------ sorgu
    def list_entries(
        self,
        category: str | None = None,
        tag: str | None = None,
    ) -> list[dict[str, Any]]:
        cat_norm = category.strip().upper() if category else None
        tag_norm = tag.strip().lower() if tag else None
        with self._lock:
            out = []
            for e in self._entries:
                if cat_norm and e["category"] != cat_norm:
                    continue
                if tag_norm and not any(tag_norm in t.lower() for t in e.get("tags", [])):
                    continue
                out.append(dict(e))
            return out

    def get_entry(self, entry_id: str) -> dict[str, Any] | None:
        key = (entry_id or "").strip().upper()
        with self._lock:
            for e in self._entries:
                if e["entry_id"] == key:
                    return dict(e)
            return None

    def search(
        self,
        query: str = "",
        category: str | None = None,
        tag: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        candidates = self.list_entries(category=category, tag=tag)
        q = (query or "").strip().lower()
        if not q:
            return candidates[:limit]

        tokens = [tok for tok in re.split(r"[\s,;_/:]+", q) if len(tok) >= 2]
        if not tokens:
            tokens = [q]

        scored: list[tuple[float, dict[str, Any]]] = []
        for e in candidates:
            hay_id = e["entry_id"].lower()
            hay_title = e["title"].lower()
            hay_tags = " ".join(e.get("tags", [])).lower()
            hay_body = " ".join([
                e["authors"],
                e["formal_statement"],
                e.get("key_mechanism", ""),
                e.get("verification_formula", ""),
                e.get("convention_id", ""),
            ]).lower()
            score = 0.0
            for tok in tokens:
                if tok in hay_id:
                    score += 5.0
                if tok in hay_title:
                    score += 4.0
                if tok in hay_tags:
                    score += 3.0
                if tok in hay_body:
                    score += 1.5
            if score > 0:
                if e.get("source") != "CANONICAL_FLASH_CORPUS":
                    score += 8.0
                scored.append((score, e))

        scored.sort(key=lambda pair: (-pair[0], -int(pair[1].get("year", 0)), pair[1]["entry_id"]))
        return [dict(item[1]) for item in scored[:limit]]

    def stats(self) -> dict[str, Any]:
        with self._lock:
            by_cat = {c: 0 for c in VALID_KB_CATEGORIES}
            by_src: dict[str, int] = {}
            by_stat: dict[str, int] = {}
            for e in self._entries:
                by_cat[e["category"]] = by_cat.get(e["category"], 0) + 1
                src = e.get("source", "UNKNOWN")
                by_src[src] = by_src.get(src, 0) + 1
                st = e.get("epistemic_status", "UNVERIFIED_INTAKE_NOTE")
                by_stat[st] = by_stat.get(st, 0) + 1
            return {
                "total_entries": len(self._entries),
                "by_category": by_cat,
                "by_source": by_src,
                "by_status": by_stat,
                "kb_path": str(self.kb_path),
                "digest_path": str(self.digest_path),
            }

    # --------------------------------------------------------------- ekleme
    def _sync_entry_to_catalog(self, entry: dict[str, Any], sync_catalog_db: Path | None) -> None:
        if sync_catalog_db is None:
            return
        from reinmann.catalog.lemma_catalog import LemmaCatalog

        cat = LemmaCatalog(db_path=sync_catalog_db)
        conv = entry.get("convention_id") or "STANDARD"
        stmt = entry["formal_statement"].strip()
        cid = entry["entry_id"]
        with cat._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO conventions (convention_id, canonical_pde, description, source_citation_id) "
                "VALUES (?, 'N/A', 'P vs NP Knowledge Base convention', 'CANONICAL');",
                (conv,),
            )
            now_ts = datetime.now(timezone.utc).timestamp()
            thash = hashlib.sha256(stmt.encode("utf-8")).hexdigest()
            conn.execute(
                "INSERT OR IGNORE INTO claims "
                "(claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, 'OPEN', ?, ?);",
                (cid, stmt, thash, conv, now_ts, now_ts),
            )
            conn.commit()

    def add_entry(
        self,
        *,
        entry_id: str,
        title: str,
        category: str,
        formal_statement: str,
        authors: str = "User / Researcher",
        year: int = 2026,
        venue_or_arxiv: str = "Custom Note",
        key_mechanism: str = "",
        verification_formula: str = "",
        convention_id: str = "COOK_LEVIN_NP_COMPLETENESS",
        tags: list[str] | None = None,
        barrier_profile: dict[str, Any] | None = None,
        epistemic_status: str = "UNVERIFIED_INTAKE_NOTE",
        source: str = "USER_CLI",
        sync_catalog_db: Path | None = None,
    ) -> dict[str, Any]:
        """Kullanicidan veya harici kaynaklardan yeni P vs NP bilgisi ekler (INV-01)."""
        raw_status = (epistemic_status or "").strip().upper()
        # Kullanicidan/dosyadan gelen girisler ASLA dogrulanmis/ispatlanmis sayilmaz.
        safe_status = "UNVERIFIED_INTAKE_NOTE" if raw_status in ("VERIFIED", "PROVEN", "") else raw_status
        norm = _coerce_entry_dict(
            {
                "entry_id": entry_id,
                "category": category,
                "title": title,
                "authors": authors,
                "year": year,
                "venue_or_arxiv": venue_or_arxiv,
                "formal_statement": formal_statement,
                "key_mechanism": key_mechanism,
                "verification_formula": verification_formula,
                "convention_id": convention_id,
                "tags": tags or [],
                "barrier_profile": barrier_profile,
                "epistemic_status": safe_status,
                "source": source,
            },
            default_source=source,
            force_unverified_if_external=(safe_status == "UNVERIFIED_INTAKE_NOTE"),
        )
        idx = None
        with self._lock:
            idx = next((i for i, e in enumerate(self._entries) if e["entry_id"] == norm["entry_id"]), None)
            if idx is None:
                self._entries.append(norm)
            else:
                self._entries[idx] = norm
            self._persist()
        self._sync_entry_to_catalog(norm, sync_catalog_db)
        return dict(norm)

    def ingest_file(
        self,
        file_path: Path,
        category: str = "BARRIERS_AND_MAGNIFICATION",
        sync_catalog_db: Path | None = None,
        source: str = "FILE_INGEST",
    ) -> list[dict[str, Any]]:
        """Bir .json, .md, .txt, .tex veya .lean dosyasini bilgi tabanina aktarir."""
        fp = Path(file_path)
        if not fp.is_file():
            raise FileNotFoundError(f"Dosya bulunamadi: {fp}")

        raw_bytes = fp.read_bytes()
        digest = hashlib.sha256(raw_bytes).hexdigest()
        text = raw_bytes.decode("utf-8").lstrip("\ufeff")
        if not text.strip():
            raise ValueError(f"Bos dosya iceri aktarilamaz: {fp}")

        added: list[dict[str, Any]] = []
        if fp.suffix.lower() == ".json":
            parsed = json.loads(text)
            items = parsed.get("entries", []) if isinstance(parsed, dict) and "entries" in parsed else (
                parsed if isinstance(parsed, list) else [parsed]
            )
            for idx, item in enumerate(items):
                if not isinstance(item, dict):
                    continue
                item_copy = dict(item)
                if not item_copy.get("entry_id"):
                    item_copy["entry_id"] = _slugify_entry_id(f"{fp.stem}_{idx}", digest)
                if not item_copy.get("category"):
                    item_copy["category"] = category
                added.append(
                    self.add_entry(
                        entry_id=str(item_copy["entry_id"]),
                        title=str(item_copy.get("title") or fp.stem),
                        category=str(item_copy["category"]),
                        formal_statement=str(item_copy.get("formal_statement") or item_copy.get("statement") or text[:1000]),
                        authors=_normalize_authors(item_copy.get("authors", "Imported Note")),
                        year=int(item_copy.get("year") or 2026),
                        venue_or_arxiv=str(item_copy.get("venue_or_arxiv") or fp.name),
                        key_mechanism=str(item_copy.get("key_mechanism") or ""),
                        verification_formula=str(item_copy.get("verification_formula") or ""),
                        convention_id=str(item_copy.get("convention_id") or "COOK_LEVIN_NP_COMPLETENESS"),
                        tags=list(item_copy.get("tags") or [fp.stem, "ingested"]),
                        barrier_profile=item_copy.get("barrier_profile"),
                        epistemic_status="UNVERIFIED_INTAKE_NOTE",
                        source=source,
                        sync_catalog_db=sync_catalog_db,
                    )
                )
            return added

        # Markdown / TeX / Lean / Text extraction
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        title = fp.stem
        for ln in lines:
            if ln.startswith("#"):
                title = ln.lstrip("# ").strip()
                break
            m_tex = re.search(r"\\title\{(.+?)\}", ln)
            if m_tex:
                title = m_tex.group(1).strip()
                break

        theorem_lines = [
            ln for ln in lines
            if re.match(r"^(?:theorem|lemma|proposition|corollary|claim|conjecture|definition|teorem)\b", ln, re.I)
            or "\\begin{theorem}" in ln
        ]
        statement = " ".join(theorem_lines[:3]) if theorem_lines else " ".join(lines[:8])
        statement = statement[:1500]
        mechanism = text[:2000].strip()

        cat_upper = category.strip().upper()
        if cat_upper not in VALID_KB_CATEGORIES:
            cat_upper = "BARRIERS_AND_MAGNIFICATION"

        entry = self.add_entry(
            entry_id=_slugify_entry_id(fp.stem, digest),
            title=title,
            category=cat_upper,
            formal_statement=statement,
            authors="Ingested Research Note",
            year=2026,
            venue_or_arxiv=fp.name,
            key_mechanism=mechanism,
            verification_formula="",
            convention_id="COOK_LEVIN_NP_COMPLETENESS",
            tags=[fp.stem.lower(), fp.suffix.lstrip(".").lower(), "ingested"],
            barrier_profile={
                "relativizes": False,
                "natural_proof": False,
                "algebrizes": False,
                "restricted_class": f"External file ({fp.name}) — requires oracle & barrier audit",
                "is_sufficient_for_p_neq_np": False,
            },
            epistemic_status="UNVERIFIED_INTAKE_NOTE",
            source=source,
            sync_catalog_db=sync_catalog_db,
        )
        return [entry]

    def ingest_inbox(
        self,
        inbox_dir: Path,
        category: str = "BARRIERS_AND_MAGNIFICATION",
        sync_catalog_db: Path | None = None,
    ) -> dict[str, Any]:
        """inbox/pending altindaki dosyalari intake.service uzerinden tarar ve KB'ye alir."""
        from reinmann.intake.service import PROCESSED, inspect_file, scan_pending_files

        inbox_root = Path(inbox_dir)
        pending_files = scan_pending_files(inbox_root)
        inspections: list[dict[str, Any]] = []
        ingested_entries: list[dict[str, Any]] = []

        for f in pending_files:
            rep = inspect_file(f, inbox_root)
            inspections.append(rep)
            if rep.get("status") == "INSPECTED":
                processed_file = inbox_root / PROCESSED / rep["file"]
                ingested_entries.extend(
                    self.ingest_file(
                        processed_file,
                        category=category,
                        sync_catalog_db=sync_catalog_db,
                        source="INBOX_INGEST",
                    )
                )

        return {
            "scanned_count": len(pending_files),
            "inspections": inspections,
            "ingested_count": len(ingested_entries),
            "ingested_entries": ingested_entries,
            "kb_total": len(self._entries),
        }

    def build_agent_context(self, query_or_topic: str, max_entries: int = 4) -> str:
        """Ajan istemleri icin en ilgili P vs NP bilgi tabani ozetini olusturur.
        Kullanicidan/dosyadan eklenen eslesen kayitlar icin ayri oncelikli yuva ayirir."""
        with self._lock:
            wide_hits = self.search(query_or_topic, limit=max(16, max_entries * 4))
            user_hits = [h for h in wide_hits if h.get("source") != "CANONICAL_FLASH_CORPUS"]
            canon_hits = [h for h in wide_hits if h.get("source") == "CANONICAL_FLASH_CORPUS"]

            reserved_user = max(1, max_entries // 2)
            selected: list[dict[str, Any]] = []
            seen_ids: set[str] = set()

            for h in user_hits[:reserved_user]:
                selected.append(h)
                seen_ids.add(h["entry_id"])
            for h in canon_hits:
                if len(selected) >= max_entries:
                    break
                if h["entry_id"] not in seen_ids:
                    selected.append(h)
                    seen_ids.add(h["entry_id"])
            for h in user_hits[reserved_user:]:
                if len(selected) >= max_entries:
                    break
                if h["entry_id"] not in seen_ids:
                    selected.append(h)
                    seen_ids.add(h["entry_id"])
            if len(selected) < max_entries:
                for e in self._entries:
                    if e["entry_id"] not in seen_ids:
                        selected.append(dict(e))
                        seen_ids.add(e["entry_id"])
                    if len(selected) >= max_entries:
                        break

            lines = [
                f"[P VS NP KNOWLEDGE BASE & BARRIER CONTEXT ({len(self._entries)} total entries, is_sufficient_for_p_neq_np=False)]:"
            ]
            for e in selected[:max_entries]:
                lines.append(
                    f"- [{e['entry_id']}] ({e['category']}, {e['epistemic_status']}): {e['title']} ({e['authors']}, {e['year']}) — "
                    f"{e['formal_statement'][:260]}"
                    + (f" | Formula: {e['verification_formula']}" if e.get("verification_formula") else "")
                )
            return "\n".join(lines)


_KB_SINGLETON: PvsNPKnowledgeBase | None = None


def get_p_vs_np_kb(
    kb_path: Path | None = None,
    digest_path: Path | None = None,
) -> PvsNPKnowledgeBase:
    """Singleton (varsayilan yol icin) veya ozel yol icin PvsNPKnowledgeBase dondurur."""
    global _KB_SINGLETON
    if kb_path is not None or digest_path is not None:
        return PvsNPKnowledgeBase(kb_path=kb_path, digest_path=digest_path)
    if _KB_SINGLETON is None:
        _KB_SINGLETON = PvsNPKnowledgeBase()
    return _KB_SINGLETON
