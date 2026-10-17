"""
src/reinmann/verify/novel_math.py — Özellik 2: Yeni Matematik Desteği (Lean/Mathlib Ötesi)

Kapsam:
  - 2.2 Yenilik Katmanları: NOVEL-1, NOVEL-2, NOVEL-3
  - 2.3 R:PROOF_ENGINEER namespace Reinmann.Novel izolasyon yardımcıları
  - 2.4 SorryPolicy (SpeculationGraph'ta izinli, ResearchGraph'ta YASAK)
  - 2.5 INV-05: AxiomWhitelistCheck (#print axioms denetimi ve AXIOM_WHITELIST)
  - 2.6 S:KERNEL_CHECKED_CONDITIONAL ve ConditionalEdge entegrasyonu
  - 2.7 DefinitionalFidelityAudit (R:VERIFIER + R:RESEARCHER + R:EXPERIMENTALIST çapraz denetimi)
  - 2.8 NoveltyBudgetGuard (MAX_NOVEL_DEFINITIONS_PER_LEMMA=3, MAX_PROOF_DEPTH_WITHOUT_MATHLIB_REUSE=15)
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Literal, Optional

from reinmann.graph.model import ConditionalEdge, GraphNode, NodeKind, NodeStatus

logger = logging.getLogger("reinmann.verify.novel_math")

NoveltyTier = Literal["NOVEL-1", "NOVEL-2", "NOVEL-3"]

NOVEL_NAMESPACE = "Reinmann.Novel"


# ===========================================================================
# 2.2 & 2.3 Yenilik Katmanı Sınıflandırma ve Namespace İzolasyonu
# ===========================================================================

def strip_lean_comments(code: str) -> str:
    """Lean 4 kodundaki /- ... -/ blok yorumlarını ve -- satır yorumlarını temizler."""
    if not code:
        return ""
    # Blok yorumları temizle
    without_block = re.sub(r"/-.*?-/", "", code, flags=re.DOTALL)
    # Satır yorumlarını temizle
    lines = [ re.sub(r"--.*$", "", line) for line in without_block.splitlines() ]
    return "\n".join(lines)


def classify_novelty_tier(lean_code: str) -> NoveltyTier:
    """Lean kodunun yenilik katmanını (NOVEL-1, NOVEL-2, NOVEL-3) belirler."""
    clean = strip_lean_comments(lean_code)
    for danger in ("sorry", "admit", "axiom ", "unsafe ", "implemented_by"):
        if danger in clean:
            return "NOVEL-3"

    # Yeni tanım içeriyor mu? (def, noncomputable def, structure, inductive, abbrev)
    if re.search(r"\b(?:noncomputable\s+)?(?:def|structure|inductive|abbrev)\s+[A-Za-z0-9_']+", clean):
        return "NOVEL-2"

    return "NOVEL-1"


def wrap_in_novel_namespace(lean_code: str) -> str:
    """NOVEL-2 tanımlarını `namespace Reinmann.Novel ... end Reinmann.Novel` altında izole eder."""
    stripped = (lean_code or "").strip()
    if not stripped:
        return f"namespace {NOVEL_NAMESPACE}\n\nend {NOVEL_NAMESPACE}\n"
    if f"namespace {NOVEL_NAMESPACE}" in stripped:
        return stripped + ("\n" if not stripped.endswith("\n") else "")

    lines = stripped.splitlines()
    import_lines: list[str] = []
    body_lines: list[str] = []
    for line in lines:
        if line.strip().startswith("import "):
            import_lines.append(line)
        else:
            body_lines.append(line)

    parts: list[str] = []
    if import_lines:
        parts.extend(import_lines)
        parts.append("")
    parts.append(f"namespace {NOVEL_NAMESPACE}")
    parts.append("")
    parts.extend(body_lines)
    parts.append("")
    parts.append(f"end {NOVEL_NAMESPACE}")
    return "\n".join(parts) + "\n"


# ===========================================================================
# 2.4 Sorry Politikası (Çift-Graf Uyumu)
# ===========================================================================

@dataclass
class LeanFile:
    content: str
    path: Optional[Path] = None


@dataclass
class PromotionResult:
    allowed: bool
    reason: Optional[str] = None
    hint: Optional[str] = None


class SorryPolicy:
    """SpeculationGraph'ta iskele, ResearchGraph'ta bina."""

    ALLOWED_IN_SPECULATION = True
    ALLOWED_IN_RESEARCH = False

    VIOLATION_PATTERNS: tuple[str, ...] = (
        "sorry",
        "admit",
        "axiom ",
        "unsafe ",
        "implemented_by",
    )

    @staticmethod
    def _extract_content(lean_file: Any) -> str:
        if hasattr(lean_file, "content"):
            raw = str(lean_file.content)
        elif isinstance(lean_file, Path):
            raw = lean_file.read_text(encoding="utf-8")
        elif isinstance(lean_file, dict):
            raw = str(lean_file.get("content") or lean_file.get("code") or lean_file.get("lean_code") or "")
        else:
            raw = str(lean_file or "")
        return strip_lean_comments(raw)

    def scan_for_violations(self, lean_file: Any) -> list[str]:
        content = self._extract_content(lean_file)
        return [p for p in self.VIOLATION_PATTERNS if p in content]

    def check_speculation(self, lean_file: Any) -> PromotionResult:
        """SpeculationGraph'ta sorry/iskele kullanımına izin verilir."""
        return PromotionResult(allowed=self.ALLOWED_IN_SPECULATION)

    def check_promotion(self, lean_file: Any) -> PromotionResult:
        """ResearchGraph'a terfi öncesi sorry/admit/axiom/unsafe/implemented_by taraması yapar."""
        violations = self.scan_for_violations(lean_file)
        if violations:
            return PromotionResult(
                allowed=False,
                reason="Terfi engellendi: " + str(violations),
                hint="sorry'ları gerçek ispatla değiştir veya koşullu düğüm olarak tut",
            )
        return PromotionResult(allowed=True)


# ===========================================================================
# 2.5 INV-05: Aksiyom Beyaz Listesi Denetimi (AxiomWhitelistCheck)
# ===========================================================================

AXIOM_WHITELIST: frozenset[str] = frozenset([
    "Classical.choice",
    "propext",
    "Quot.sound",
    "quot.sound",
    "Classical.decEq",
    "Classical.dec",
])


@dataclass
class AxiomCheckResult:
    passed: bool
    axioms_used: set[str] = field(default_factory=set)
    unauthorized_axioms: set[str] = field(default_factory=set)
    action: str = "ALLOW_PROMOTION"
    hint: Optional[str] = None


class AxiomWhitelistCheck:
    """R:PROOF_CHECKER genişletmesi: #print axioms çıktısını denetler (INV-05)."""

    def __init__(
        self,
        whitelist: Optional[frozenset[str] | set[str]] = None,
        lean_runner: Optional[Callable[[str, Any], str]] = None,
    ) -> None:
        self.whitelist: frozenset[str] = frozenset(whitelist) if whitelist is not None else AXIOM_WHITELIST
        self._lean_runner = lean_runner

    @staticmethod
    def _find_lean_bin() -> Optional[str]:
        candidates = [
            os.environ.get("LEAN_BIN"),
            shutil.which("lean"),
            "F:/elan/bin/lean.exe" if os.name == "nt" else None,
            str(Path.home() / ".elan" / "bin" / ("lean.exe" if os.name == "nt" else "lean")),
        ]
        for c in candidates:
            if c and Path(c).exists():
                return str(c)
        return None

    def run_lean(self, command: str, cwd: Any = None) -> str:
        """Lean `#print axioms <theorem_name>` komutunu gerçek Lean 4 çekirdeğinde çalıştırır ve statik denetimle birleştirir."""
        if self._lean_runner is not None:
            return self._lean_runner(command, cwd)

        thm_match = re.search(r"#print\s+axioms\s+([A-Za-z0-9_'.]+)", command)
        theorem_name = thm_match.group(1) if thm_match else "theorem"

        # cwd bir dosya yolu veya Lean kaynak metni ya da dizin olabilir
        lean_sources: list[str] = []
        target_dir: Optional[Path] = None

        if isinstance(cwd, (str, Path)):
            p = Path(str(cwd))
            if p.exists() and p.is_file():
                lean_sources.append(p.read_text(encoding="utf-8"))
                target_dir = p.parent
            elif p.exists() and p.is_dir():
                target_dir = p
                for lf in sorted(p.rglob("*.lean")):
                    try:
                        lean_sources.append(lf.read_text(encoding="utf-8"))
                    except Exception:
                        pass
            elif "axiom " in str(cwd) or "theorem " in str(cwd) or "lemma " in str(cwd):
                lean_sources.append(str(cwd))

        # 1. Kaynak dosyalardan statik aksiyom ve sorryAx tespiti (savunma derinliği)
        detected_axioms: list[str] = []
        for src in lean_sources:
            clean_src = strip_lean_comments(src)
            for m in re.finditer(r"(?:^|[;\n])\s*axiom\s+([A-Za-z0-9_'.]+)", clean_src):
                ax_name = m.group(1).strip()
                if ax_name not in detected_axioms:
                    detected_axioms.append(ax_name)
            if re.search(r"\b(?:sorry|admit|sorryAx)\b", clean_src):
                if "sorryAx" not in detected_axioms:
                    detected_axioms.append("sorryAx")
            for std_ax in AXIOM_WHITELIST:
                if std_ax in clean_src and std_ax not in detected_axioms:
                    detected_axioms.append(std_ax)

        # 2. Gerçek Lean 4 çekirdeğini (#print axioms) çalıştır
        lean_bin = self._find_lean_bin()
        if lean_bin and lean_sources:
            has_lakefile = bool(
                target_dir
                and ((target_dir / "lakefile.lean").exists() or (target_dir / "lakefile.toml").exists())
            )
            prepared_sources: list[str] = []
            for src in lean_sources:
                if not has_lakefile:
                    # Lake projesi olmayan tekil dosyalarda `import Mathlib` satırını çıkararak çekirdeği çalıştır
                    filtered = "\n".join(
                        line for line in src.splitlines()
                        if not line.strip().startswith("import Mathlib")
                    )
                    prepared_sources.append(filtered)
                else:
                    prepared_sources.append(src)

            combined_input = "\n\n".join(prepared_sources) + f"\n\n{command}\n"
            try:
                proc = subprocess.run(
                    [lean_bin, "--stdin"],
                    input=combined_input.encode("utf-8"),
                    cwd=str(target_dir) if target_dir else None,
                    capture_output=True,
                    timeout=15,
                )
                out = (
                    proc.stdout.decode("utf-8", errors="ignore")
                    + "\n"
                    + proc.stderr.decode("utf-8", errors="ignore")
                ).strip()
                if "depends on axioms:" in out or "does not depend on any axioms" in out:
                    kernel_axioms = self.parse_axioms(out)
                    merged = sorted(kernel_axioms | set(detected_axioms))
                    if merged:
                        return f"'{theorem_name}' depends on axioms: [{', '.join(merged)}]"
                    return f"'{theorem_name}' does not depend on any axioms"
            except Exception:
                pass

        if detected_axioms:
            return f"'{theorem_name}' depends on axioms: [{', '.join(detected_axioms)}]"
        return f"'{theorem_name}' does not depend on any axioms"

    @staticmethod
    def parse_axioms(output: str) -> set[str]:
        """`#print axioms` çıktısından kullanılan aksiyom kümesini ayrıştırır."""
        if not output or not output.strip():
            return set()
        text = output.strip()
        if "does not depend on any axioms" in text:
            return set()

        axioms: set[str] = set()
        # Format 1: 'thm' depends on axioms: [a, b, c]
        bracket_matches = re.findall(r"depends on axioms:\s*\[([^\]]*)\]", text, flags=re.DOTALL)
        for bm in bracket_matches:
            for item in re.split(r"[,\s]+", bm.strip()):
                tok = item.strip().strip("'\"")
                if tok:
                    axioms.add(tok)

        # Format 2: depends on axioms:\n  ax1\n  ax2
        if not bracket_matches and "depends on axioms:" in text:
            after = text.split("depends on axioms:", 1)[1]
            for item in re.split(r"[,\s\n]+", after.strip()):
                tok = item.strip().strip("[]'\"")
                if tok:
                    axioms.add(tok)

        # Format 3: Düz liste "[ax1, ax2]" veya satır satır aksiyom adları
        if not axioms and "depends on axioms" not in text:
            cleaned = text.strip("[] \t\n")
            for item in re.split(r"[,\s]+", cleaned):
                tok = item.strip().strip("'\"")
                if tok and re.match(r"^[A-Za-z0-9_'.]+$", tok):
                    axioms.add(tok)

        return axioms

    def check(self, theorem_name: str, lean_project_path: Any = None) -> AxiomCheckResult:
        output = self.run_lean(
            f"#print axioms {theorem_name}",
            cwd=lean_project_path,
        )
        used_axioms = self.parse_axioms(output)
        unauthorized = used_axioms - self.whitelist

        if unauthorized:
            return AxiomCheckResult(
                passed=False,
                axioms_used=used_axioms,
                unauthorized_axioms=unauthorized,
                action="REJECT_PROMOTION",
                hint=(
                    f"Yetkisiz aksiyomlar: {unauthorized}. "
                    f"Bunlar kanıtlanmalı veya S:KERNEL_CHECKED_CONDITIONAL olarak işaretlenmeli."
                ),
            )
        return AxiomCheckResult(passed=True, axioms_used=used_axioms)


# ===========================================================================
# 2.6 Koşullu Düğüm ve ConditionalEdge Yardımcıları
# ===========================================================================

def mark_node_conditional(
    node_id: str,
    statement: str,
    unauthorized_axioms: set[str] | list[str],
    axiom_status: str = "UNPROVEN",
) -> tuple[GraphNode, list[ConditionalEdge]]:
    """Yetkisiz/kanıtlanmamış aksiyomlara dayanan teoremi S:KERNEL_CHECKED_CONDITIONAL olarak işaretler."""
    edges = [
        ConditionalEdge(
            source_node=node_id,
            depends_on_axiom=ax,
            axiom_status=axiom_status,
        )
        for ax in sorted(unauthorized_axioms)
    ]
    node = GraphNode(
        id=node_id,
        kind=NodeKind.THEOREM,
        statement=statement,
        status=NodeStatus.KERNEL_CHECKED_CONDITIONAL,
        created_by="PROOF_CHECKER",
        properties={
            "conditional_edges": [e.to_dict() for e in edges],
            "depends_on_axioms": sorted(unauthorized_axioms),
        },
    )
    return node, edges


# ===========================================================================
# 2.7 Tanımsal Sadakat Denetimi (DefinitionalFidelityAudit)
# ===========================================================================

@dataclass
class NovelDefinition:
    """NOVEL-2 kapsamında tanımlanan yeni matematiksel nesne temsili."""

    name: str
    lean_code: str = ""
    degree_bound: Optional[int] = None
    parameters: list[str] = field(default_factory=list)
    structure_signature: dict[str, Any] = field(default_factory=dict)
    eval_fn: Optional[Callable[[Any], Any]] = None
    reference_fn: Optional[Callable[[Any], Any]] = None
    numerical_valid: bool = True


@dataclass
class FidelityResult:
    passed: bool
    reason: Optional[str] = None
    action: str = "ALLOW_PROMOTION"


class DefinitionalFidelityAudit:
    """R:VERIFIER genişletmesi: NOVEL-2 tanım denetimi."""

    def __init__(
        self,
        researcher: Any = None,
        experimentalist: Any = None,
    ) -> None:
        if researcher is None:
            from reinmann.agents.researcher.agent import Researcher
            researcher = Researcher()
        if experimentalist is None:
            from reinmann.agents.experimentalist.agent import Experimentalist
            experimentalist = Experimentalist()
        self.researcher = researcher
        self.experimentalist = experimentalist

    @staticmethod
    def compare_structure(novel_def: Any, lit_def: dict[str, Any]) -> Optional[str]:
        """Yeni tanımın yapısal özelliklerini literatürdeki standart tanımla karşılaştırır."""
        novel_sig: dict[str, Any] = {}
        if hasattr(novel_def, "structure_signature") and novel_def.structure_signature:
            novel_sig = dict(novel_def.structure_signature)
        elif isinstance(novel_def, dict):
            novel_sig = dict(novel_def.get("structure_signature") or novel_def)

        # 1. Derece / aralık sınırı kontrolü (örn. Finset.range (d + 1) vs Finset.range d)
        lean_code = (
            getattr(novel_def, "lean_code", "")
            if not isinstance(novel_def, dict)
            else str(novel_def.get("lean_code", ""))
        )
        required_tokens = lit_def.get("required_tokens", [])
        for req_tok in required_tokens:
            if lean_code and req_tok not in lean_code:
                return f"Beklenen yapısal bileşen eksik: '{req_tok}'"

        forbidden_tokens = lit_def.get("forbidden_tokens", [])
        for bad_tok in forbidden_tokens:
            if lean_code and bad_tok in lean_code:
                return f"Hatalı yapısal bileşen tespit edildi: '{bad_tok}'"

        # 2. Açık yapısal anahtar karşılaştırması
        expected_sig = lit_def.get("structure_signature", {})
        for k, expected_val in expected_sig.items():
            if k in novel_sig and novel_sig[k] != expected_val:
                return f"'{k}' alanı standart tanımla uyuşmuyor: beklenen={expected_val!r}, bulunan={novel_sig[k]!r}"

        # 3. Parametre sayısı / derece kontrolü
        expected_deg = lit_def.get("degree_bound")
        actual_deg = getattr(novel_def, "degree_bound", None) if not isinstance(novel_def, dict) else novel_def.get("degree_bound")
        if expected_deg is not None and actual_deg is not None and actual_deg != expected_deg:
            return f"Derece sınırı uyuşmazlığı: beklenen={expected_deg}, bulunan={actual_deg}"

        return None

    def audit(self, novel_def: Any) -> FidelityResult:
        """
        1. R:RESEARCHER literatürdeki standart tanımı bulur
        2. Yalnızca literatürde karşılığı varsa yapısal karşılaştırma yap
        3. Küçük örneklerde sayısal çapraz-kontrol (R:EXPERIMENTALIST)
        """
        def_name = (
            getattr(novel_def, "name", "")
            if not isinstance(novel_def, dict)
            else str(novel_def.get("name", ""))
        )

        # 1. R:RESEARCHER literatürdeki standart tanımı bulur
        lit_def = self.researcher.find_standard_definition(def_name)

        # 2. Yalnızca literatürde karşılığı varsa yapısal karşılaştırma yap
        if lit_def:
            mismatch = self.compare_structure(novel_def, lit_def)
            if mismatch:
                return FidelityResult(
                    passed=False,
                    reason=f"Tanım sapması: {mismatch}",
                    action="FIX_DEFINITION_BEFORE_PROMOTION",
                )

        # 3. Küçük örneklerde sayısal çapraz-kontrol (R:EXPERIMENTALIST)
        numerical_ok = self.experimentalist.cross_check(
            novel_def,
            test_inputs=[1, 2, 3, 5],
        )
        if not numerical_ok:
            return FidelityResult(
                passed=False,
                reason="Sayısal çapraz-kontrol başarısız",
                action="FIX_DEFINITION_BEFORE_PROMOTION",
            )

        return FidelityResult(passed=True)


# ===========================================================================
# 2.8 Yenilik Bütçesi ve Karmaşıklık Tavanı (NoveltyBudgetGuard)
# ===========================================================================

@dataclass
class BudgetResult:
    allowed: bool
    hint: Optional[str] = None


@dataclass
class ProofAttemptBudget:
    novel_definitions: list[Any] = field(default_factory=list)
    depth_without_mathlib: int = 0


class NoveltyBudgetGuard:
    """Özellik 2.8: Yenilik Bütçesi ve Karmaşıklık Tavanı."""

    MAX_NOVEL_DEFINITIONS_PER_LEMMA = 3
    MAX_PROOF_DEPTH_WITHOUT_MATHLIB_REUSE = 15

    def check(self, proof_attempt: Any) -> BudgetResult:
        if isinstance(proof_attempt, dict):
            novel_defs = proof_attempt.get("novel_definitions", [])
            depth = int(proof_attempt.get("depth_without_mathlib", 0))
        else:
            novel_defs = getattr(proof_attempt, "novel_definitions", [])
            depth = int(getattr(proof_attempt, "depth_without_mathlib", 0))

        if len(novel_defs) > self.MAX_NOVEL_DEFINITIONS_PER_LEMMA:
            return BudgetResult(
                allowed=False,
                hint="Çok fazla yeni tanım. Önce ara kavramları ayrı lemma olarak doğrula.",
            )
        if depth > self.MAX_PROOF_DEPTH_WITHOUT_MATHLIB_REUSE:
            return BudgetResult(
                allowed=False,
                hint="Mathlib'den çok uzaklaştın. Mevcut lemmalara köprü kur.",
            )
        return BudgetResult(allowed=True)
