"""
src/reinmann/experiments/p_vs_np_v6_kernel_engine.py — REINMANN V6 Kernel-First P vs NP Engine

Architecture:
  1. Unshackled Exploration (`V6UnshackledExplorer`):
     - Zero regex censorship on prose/ideas: agents may explore ANY mathematical path
       toward P != NP, P = NP, NP not in P/poly, super-polynomial circuit lower bounds,
       or explicit linear circuit lower bounds.
     - Optional bounded `[PYTHON_SCRATCHPAD]` empirical experimentation (stdout fed back
       to the agent as lab notes; NEVER counts as mathematical verification).
     - Interactive multi-turn Lean 4.34.1 compiler feedback loop (`max_lean_turns = 5`):
       exact compiler diagnostics & unsolved goal states flow back to the agent so it can
       repair tactics, refactor helper lemmas, or pivot.

  2. Unforgiving 7-Gate Lean 4.34.1 Kernel Submission Wall (`LeanKernelSubmissionWall`):
     - Gate 1: Cryptographic SHA-256 immutability of `Statement.lean` & `lakefile.toml`, plus
       blocking `import Challenge`.
     - Gate 2: Escape-hatch & spoofing scanner (`sorry`, `admit`, `axiom`, `constant`, `opaque`,
       `unsafe`, `partial`, `implemented_by`, `extern`, `native_decide`, `elab`, `macro`, `syntax`,
       `run_cmd`, `notation`, `skipKernelTC`, etc.).
     - Gate 3: Real `lake build` against Lean 4.34.1 + Mathlib + `Statement` + `PvsNP`.
     - Gate 4: Host-generated independent challenge lock harness (`__WallAudit_<uid>.lean`) verifying
       that claimed breakthrough theorems match `_root_.Statement.<Target>` definitionally in Lean's kernel
       (defeating namespace shadowing / weakened signatures).
     - Gate 5: Transitive `#print axioms` whitelist (`propext`, `Classical.choice`, `Quot.sound` only).
     - Gate 6: Anti-numerology & duplicate check (rejects ground constant arithmetic like `2^12 = 4096`;
       requires quantified/parameterized statements over complexity/mathematical structures).
     - Gate 7: Atomic promotion to `PvsNP/Verified/` (intermediate lemmas) or self-contained
       `BREAKTHROUGH_<TARGET>_<TS>/` human audit bundle + halt flag for Millennium targets.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from reinmann.experiments.p_vs_np_frontier_governance import (
    _lean_subprocess_env,
    resolve_lake_binary,
)
from reinmann.gate.formal_verification_gate import (
    KERNEL_ALLOWED_AXIOMS,
    extract_lean_compiler_errors,
    extract_lean_theorem_names,
    strip_lean_comments_preserving_lines,
    verify_kernel_axiom_output,
)
from reinmann.llm.base import Request, Usage
from reinmann.verify.process_guard import atomic_write_text_safe

PINNED_STATEMENT_SHA256: str = "8a6c02575bd7a060dda579724bc8ea736d117125d0872c13f232fd05a89fe0c8"
PINNED_LAKEFILE_SHA256: str = "8041358e302389300677c2ebfe46f4c10e5035b0ce5eeb22db35f6a36537cf47"

CHALLENGE_TARGETS: dict[str, dict[str, Any]] = {
    "P_ne_NP": {
        "millennium_halt": True,
        "type_expr": "_root_.Statement.P_ne_NP",
        "description": "Prove ∃ L : Lang, InNP L ∧ ¬ InP L",
    },
    "P_eq_NP": {
        "millennium_halt": True,
        "type_expr": "_root_.Statement.P_eq_NP",
        "description": "Prove ∀ L : Lang, InNP L → InP L",
    },
    "NP_not_in_Ppoly": {
        "millennium_halt": True,
        "type_expr": "_root_.Statement.NP_not_in_Ppoly",
        "description": "Prove ∃ L : Lang, InNP L ∧ ¬ InPpoly L",
    },
    "SuperPoly_NP_Circuit_LB": {
        "millennium_halt": True,
        "type_expr": "_root_.Statement.SuperPoly_NP_Circuit_LB",
        "description": "Prove ∃ L : Lang, InNP L ∧ ∀ d, ∃ n ≥ 1, ¬ ComputesB2 n (sliceLang L n) (n ^ d)",
    },
    "Explicit_4n_B2_LowerBound": {
        "millennium_halt": False,
        "type_expr": "_root_.Statement.Explicit_4n_B2_LowerBound",
        "description": "Prove ∃ L : Lang, InNP L ∧ ∃ n₀, ∀ n ≥ n₀, ¬ ComputesB2 n (sliceLang L n) (4 * n)",
    },
}

_FORBIDDEN_V6_TOKENS: tuple[tuple[str, str], ...] = (
    (r"\bsorry\b", "sorry"),
    (r"\bsorryAx\b", "sorryAx"),
    (r"\badmit\b", "admit"),
    (r"\baxiom\b", "axiom"),
    (r"\bconstant\b", "constant"),
    (r"\bopaque\b", "opaque"),
    (r"\bunsafe\b", "unsafe"),
    (r"\bpartial\b", "partial"),
    (r"\bimplemented_by\b", "implemented_by"),
    (r"\bextern\b", "extern"),
    (r"\bcsimp\b", "csimp"),
    (r"\bnative_decide\b", "native_decide"),
    (r"Lean\.ofReduceBool", "Lean.ofReduceBool"),
    (r"Lean\.trustCompiler", "Lean.trustCompiler"),
    (r"\belab_rules\b", "elab_rules"),
    (r"\belab\b", "elab"),
    (r"\bmacro_rules\b", "macro_rules"),
    (r"\bmacro\b", "macro"),
    (r"\bsyntax\b", "syntax"),
    (r"\brun_cmd\b", "run_cmd"),
    (r"\bdeclare_syntax_cat\b", "declare_syntax_cat"),
    (r"\blocal\s+notation\b", "local notation"),
    (r"\bscoped\s+notation\b", "scoped notation"),
    (r"\bnotation\b", "notation"),
    (r"\bprefix\b", "prefix"),
    (r"\binfixl\b", "infixl"),
    (r"\binfixr\b", "infixr"),
    (r"\binfix\b", "infix"),
    (r"\bpostfix\b", "postfix"),
    (r"\bskipKernelTC\b", "skipKernelTC"),
    (r"\bset_option\s+debug\b", "set_option debug"),
    (r"__kernel_wall", "__kernel_wall"),
    (r"__kernel_node", "__kernel_node"),
    (r"__WallAudit", "__WallAudit"),
    (r"__TrivProbe", "__TrivProbe"),
    (r"__TautProbe", "__TautProbe"),
    (r"__Falsify", "__Falsify"),
    (r"__trivial_restatement", "__trivial_restatement"),
    (r"__taut_sub", "__taut_sub"),
    (r"__refute_sub", "__refute_sub"),
)

_PROTECTED_NAMESPACE_RE = re.compile(
    r"^\s*namespace\s+(?:_root_\.)?(?:Statement|Challenge|PvsNP\.(?:Core|Problems|Bridge|TM2Lib|Candidates))\b",
    flags=re.MULTILINE,
)

_PHANTOM_IMPORT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^\s*import\s+Mathlib\.Tactic\.Omega\s*$", flags=re.MULTILINE), "-- [auto-normalized: omega is built into Init]"),
    (re.compile(r"^\s*import\s+Mathlib\.Logic\.Basic\s*$", flags=re.MULTILINE), "import Mathlib.Tactic"),
)

_COMPLEXITY_DOMAIN_MARKERS: tuple[str, ...] = (
    "Statement.",
    "InP",
    "InNP",
    "InPpoly",
    "ComputesB2",
    "sliceLang",
    "baseWire",
    "encodeBoolOut",
    "encodeWitnessPair",
    "P_ne_NP",
    "P_eq_NP",
    "NP_not_in_Ppoly",
    "SuperPoly_NP_Circuit_LB",
    "Explicit_4n_B2_LowerBound",
    "satLang",
    "evalCNF",
    "decodeCNF?",
    "Problems.",
    "Bridge.",
    "TM2Lib.",
    "Lang",
    "Turing.",
    "FinTM2",
    "TM2.",
    "TM2Outputs",
    "TM2Computable",
    "PvsNP.",
    "MvPolynomial",
    "Polynomial",
    "Matrix",
    "Finset",
    "Equiv",
)

_MATH_COMBINATORIAL_MARKERS: tuple[str, ...] = (
    "≤",
    "<",
    ">",
    "≥",
    "^",
    "Finset",
    "Fintype",
    "Nat",
    "ℕ",
    "List",
    "Fin ",
    "Bool",
    "card",
    "Card",
)


def normalize_lean_imports(lean_code: str) -> str:
    """Rewrites known invalid Mathlib v4.34.1 imports (e.g., `Mathlib.Tactic.Omega`) before build."""
    out = lean_code or ""
    for pat, repl in _PHANTOM_IMPORT_PATTERNS:
        out = pat.sub(repl, out)
    return out


class StatementTamperError(RuntimeError):
    """Raised when `Statement.lean` or `lakefile.toml` violates cryptographic SHA-256 immutability."""


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().lower()


def _strip_comments_and_strings(code: str) -> str:
    """Strips Lean comments while preserving line count, then neutralizes string literals."""
    no_comments = strip_lean_comments_preserving_lines(code or "")
    return re.sub(r'"(?:\\.|[^"\\])*"', '""', no_comments)


def _extract_theorem_headers(clean_code: str) -> list[tuple[str, str]]:
    """Extracts `(theorem_name, full_header_up_to_colon_eq)` supporting multiline signatures."""
    lines = clean_code.splitlines()
    headers: list[tuple[str, str]] = []
    i = 0
    decl_re = re.compile(
        r"^\s*(?:(?:private|protected|noncomputable|local|scoped|attribute\s*\[[^\]]*\])\s+)*"
        r"(?:theorem|lemma)\s+([A-Za-z_][A-Za-z0-9_'.]*)\b(.*)$"
    )
    while i < len(lines):
        m = decl_re.match(lines[i])
        if not m:
            i += 1
            continue
        name = m.group(1).strip()
        buf = [m.group(0)]
        j = i
        found_assign = ":=" in lines[i]
        while not found_assign and j + 1 < len(lines):
            j += 1
            buf.append(lines[j])
            if ":=" in lines[j]:
                found_assign = True
                break
            if re.match(r"^\s*(?:theorem|lemma|def|structure|inductive|abbrev|end)\b", lines[j]):
                break
        joined = " ".join(x.strip() for x in buf)
        if ":=" in joined:
            joined = joined.split(":=", 1)[0]
        headers.append((name, joined))
        i = j + 1
    return headers


def _split_binders_and_return_type(header_after_name: str) -> tuple[str, str]:
    """Splits `<binders> : <return_type>` at the top-level colon (depth 0 across parens/braces/brackets)."""
    depth = 0
    s = header_after_name
    for idx, ch in enumerate(s):
        if ch in "({[":
            depth += 1
        elif ch in ")}]":
            depth = max(0, depth - 1)
        elif ch == ":" and depth == 0:
            # Skip `:=` though `:=` should already be stripped
            if idx + 1 < len(s) and s[idx + 1] == "=":
                continue
            return s[:idx].strip(), s[idx + 1 :].strip()
    return s.strip(), ""


def _normalize_signature_key(sig: str) -> str:
    return hashlib.sha256(re.sub(r"\s+", " ", sig.strip()).encode("utf-8")).hexdigest()


_DEF_DECL_RE = re.compile(
    r"^\s*(?:(?:protected|noncomputable|local|scoped|partial|unsafe|attribute\s*\[[^\]]*\])\s+)*"
    r"(def|abbrev|structure|inductive|class)\s+([A-Za-z_][A-Za-z0-9_'.]*)\b(.*)$"
)
_NS_DECL_RE = re.compile(r"^\s*namespace\s+(?:_root_\.)?([A-Za-z_][A-Za-z0-9_.]*)\b")
_END_NS_RE = re.compile(r"^\s*end\s+(?:_root_\.)?([A-Za-z_][A-Za-z0-9_.]*)\b")
_TOP_BOUNDARY_RE = re.compile(
    r"^\s*(?:(?:private|protected|noncomputable|local|scoped|partial|unsafe|attribute\s*\[[^\]]*\])\s+)*"
    r"(?:theorem|lemma|example|def|abbrev|structure|inductive|class|instance|namespace|section|end)\b"
)


def _extract_lean_def_signatures(clean_code: str) -> list[str]:
    """Extracts non-private `def`/`abbrev`/`structure`/`inductive`/`class` signatures with active namespace."""
    lines = (clean_code or "").splitlines()
    sigs: list[str] = []
    ns_stack: list[str] = []
    i = 0
    while i < len(lines):
        raw_line = lines[i]
        m_ns = _NS_DECL_RE.match(raw_line)
        if m_ns:
            ns_stack.append(m_ns.group(1).strip())
            i += 1
            continue
        m_end = _END_NS_RE.match(raw_line)
        if m_end:
            end_name = m_end.group(1).strip()
            if ns_stack and (ns_stack[-1] == end_name or ns_stack[-1].endswith("." + end_name)):
                ns_stack.pop()
            i += 1
            continue
        if re.match(r"^\s*private\b", raw_line):
            i += 1
            continue
        m = _DEF_DECL_RE.match(raw_line)
        if not m:
            i += 1
            continue
        kind = m.group(1).strip()
        name = m.group(2).strip()
        buf = [raw_line.strip()]
        j = i
        while not (":=" in lines[j] or re.search(r"\bwhere\b", lines[j]) or lines[j].lstrip().startswith("|")) and j + 1 < len(lines):
            nxt = lines[j + 1]
            if _TOP_BOUNDARY_RE.match(nxt):
                break
            j += 1
            buf.append(nxt.strip())
        joined = re.sub(r"\s+", " ", " ".join(buf)).strip()
        if ":=" in joined:
            joined = joined.split(":=", 1)[0].strip()
        else:
            m_where = re.search(r"\s+where\b", joined)
            if m_where:
                joined = joined[: m_where.start()].strip()
        ns_prefix = ns_stack[-1] if ns_stack else ""
        if ns_prefix:
            joined = re.sub(rf"\b{re.escape(name)}\b", f"{ns_prefix}.{name}", joined, count=1)
        if len(joined) > 160:
            joined = joined[:157].rstrip() + "..."
        sigs.append(joined)
        i = j + 1
    return sigs


def _extract_lean_definition_blocks(raw_code: str, max_chars: int = 3500) -> str:
    """Returns non-import verified module body (or extracted def/abbrev/structure blocks if long)."""
    lines = (raw_code or "").splitlines()
    non_import_lines = [ln for ln in lines if not re.match(r"^\s*import\s+", ln)]
    while non_import_lines and not non_import_lines[0].strip():
        non_import_lines.pop(0)
    full_body = "\n".join(non_import_lines).strip()
    if len(full_body) <= max_chars:
        return full_body

    kept: list[str] = []
    i = 0
    while i < len(non_import_lines):
        ln = non_import_lines[i]
        if _NS_DECL_RE.match(ln) or _END_NS_RE.match(ln):
            kept.append(ln)
            i += 1
            continue
        if not re.match(r"^\s*private\b", ln) and _DEF_DECL_RE.match(ln):
            start = i
            if start > 0 and non_import_lines[start - 1].strip().endswith("-/"):
                doc_idx = start - 1
                while doc_idx > 0 and "/--" not in non_import_lines[doc_idx]:
                    doc_idx -= 1
                if "/--" in non_import_lines[doc_idx]:
                    start = doc_idx
            j = i + 1
            while j < len(non_import_lines) and not _TOP_BOUNDARY_RE.match(non_import_lines[j]):
                j += 1
            kept.extend(non_import_lines[start:j])
            i = j
            continue
        i += 1
    extracted = "\n".join(kept).strip() or full_body
    if len(extracted) > max_chars:
        return extracted[: max_chars - 24].rstrip() + "\n-- [truncated def block]"
    return extracted


@dataclass
class WallSubmissionResult:
    accepted: bool
    stage_reached: str
    rejection_code: str = ""
    rejection_detail: str = ""
    lean_output: str = ""
    axiom_output: str = ""
    theorems_declared: list[str] = field(default_factory=list)
    theorem_signatures: list[str] = field(default_factory=list)
    promoted_module: str = ""
    promoted_path: str = ""
    claimed_target: str = ""
    breakthrough_dir: str = ""
    breakthrough_halt: bool = False
    chosen_theorem: str = ""
    code_sha256: str = ""
    elapsed_s: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class LeanKernelSubmissionWall:
    """Strict 7-Gate Lean 4.34.1 + Mathlib kernel gate governing P vs NP formal submissions."""

    def __init__(
        self,
        lean_dir: Path,
        reports_dir: Path | None = None,
        *,
        expected_statement_sha256: str | None = PINNED_STATEMENT_SHA256,
        expected_lakefile_sha256: str | None = PINNED_LAKEFILE_SHA256,
        lake_timeout_s: int = 240,
    ) -> None:
        self.lean_dir = Path(lean_dir).resolve()
        self.reports_dir = Path(reports_dir).resolve() if reports_dir is not None else (self.lean_dir.parent.parent / "reports" / "pvsnp_v6_kernel").resolve()
        self.statement_path = self.lean_dir / "Statement.lean"
        self.challenge_path = self.lean_dir / "Challenge.lean"
        self.lakefile_path = self.lean_dir / "lakefile.toml"
        self.root_import_path = self.lean_dir / "PvsNP.lean"
        self.pkg_dir = self.lean_dir / "PvsNP"
        self.verified_dir = self.pkg_dir / "Verified"
        self.candidates_dir = self.pkg_dir / "Candidates"
        self.index_path = self.verified_dir / "index.json"
        self.expected_statement_sha256 = expected_statement_sha256.lower() if expected_statement_sha256 else None
        self.expected_lakefile_sha256 = expected_lakefile_sha256.lower() if expected_lakefile_sha256 else None
        self.lake_timeout_s = max(60, int(lake_timeout_s))
        self._lock = threading.RLock()
        self._initialized = False

        self.verified_dir.mkdir(parents=True, exist_ok=True)
        self.candidates_dir.mkdir(parents=True, exist_ok=True)
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self._verify_immutability()

    def _verify_immutability(self) -> tuple[str, str]:
        """Gate 1: Cryptographic SHA-256 verification of `Statement.lean` and `lakefile.toml`."""
        if not self.statement_path.exists():
            raise StatementTamperError(f"GATE1_MISSING_STATEMENT: {self.statement_path} does not exist")
        if not self.lakefile_path.exists():
            raise StatementTamperError(f"GATE1_MISSING_LAKEFILE: {self.lakefile_path} does not exist")

        stmt_sha = _sha256_file(self.statement_path)
        lake_sha = _sha256_file(self.lakefile_path)
        if self.expected_statement_sha256 and stmt_sha != self.expected_statement_sha256:
            raise StatementTamperError(
                f"GATE1_STATEMENT_TAMPERED: expected SHA-256 {self.expected_statement_sha256}, got {stmt_sha}"
            )
        if self.expected_lakefile_sha256 and lake_sha != self.expected_lakefile_sha256:
            raise StatementTamperError(
                f"GATE1_LAKEFILE_TAMPERED: expected SHA-256 {self.expected_lakefile_sha256}, got {lake_sha}"
            )
        return stmt_sha, lake_sha

    def _run_lake_build(self, target: str, timeout_s: int | None = None) -> tuple[bool, int, str]:
        lake_bin = resolve_lake_binary()
        if not lake_bin:
            return False, -1, "LAKE_NOT_FOUND"
        t_lim = timeout_s or self.lake_timeout_s
        try:
            proc = subprocess.run(
                [lake_bin, "build", target],
                cwd=str(self.lean_dir),
                env=_lean_subprocess_env(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=t_lim,
            )
            combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
            return proc.returncode == 0, int(proc.returncode), combined
        except subprocess.TimeoutExpired:
            return False, -2, f"LAKE_TIMEOUT_{t_lim}S"
        except Exception as exc:  # noqa: BLE001
            return False, -3, f"LAKE_ERROR: {exc}"

    def ensure_initialized(self) -> None:
        with self._lock:
            self._verify_immutability()
            if not self.index_path.exists():
                atomic_write_text_safe(
                    self.index_path,
                    json.dumps({"modules": [], "signatures": {}}, ensure_ascii=False, indent=2),
                )
            changed = self._write_root_import_file()
            stmt_olean = self.lean_dir / ".lake" / "build" / "lib" / "lean" / "Statement.olean"
            core_olean = self.lean_dir / ".lake" / "build" / "lib" / "lean" / "PvsNP" / "Core.olean"
            root_olean = self.lean_dir / ".lake" / "build" / "lib" / "lean" / "PvsNP.olean"
            if (
                not changed
                and stmt_olean.exists()
                and core_olean.exists()
                and root_olean.exists()
            ):
                self._initialized = True
                return
            ok, rc, out = self._run_lake_build("PvsNP")
            if not ok:
                raise RuntimeError(f"PvsNP core failed lake build (rc={rc}): {extract_lean_compiler_errors(out)}")
            self._initialized = True

    def _load_index(self) -> dict[str, Any]:
        if not self.index_path.exists():
            return {"modules": [], "signatures": {}}
        try:
            raw = json.loads(self.index_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                raw.setdefault("modules", [])
                raw.setdefault("signatures", {})
                return raw
        except Exception:
            pass
        return {"modules": [], "signatures": {}}

    def _save_index(self, idx: dict[str, Any]) -> None:
        atomic_write_text_safe(self.index_path, json.dumps(idx, ensure_ascii=False, indent=2))

    def _write_root_import_file(self) -> bool:
        idx = self._load_index()
        lines = ["import PvsNP.Core"]
        if (self.pkg_dir / "Problems.lean").exists():
            lines.append("import PvsNP.Problems")
        if (self.pkg_dir / "Bridge.lean").exists():
            lines.append("import PvsNP.Bridge")
        if (self.pkg_dir / "TM2Lib.lean").exists():
            lines.append("import PvsNP.TM2Lib")
        for m in idx.get("modules", []):
            mod_name = str(m.get("module_name") or "").strip()
            stem = str(m.get("stem") or "").strip()
            if mod_name and stem and (self.verified_dir / f"{stem}.lean").exists():
                lines.append(f"import {mod_name}")
        new_text = "\n".join(lines) + "\n"
        if self.root_import_path.exists():
            try:
                if self.root_import_path.read_text(encoding="utf-8") == new_text:
                    return False
            except Exception:
                pass
        atomic_write_text_safe(self.root_import_path, new_text)
        return True

    def _expand_pvsnp_imports(self, lean_code: str) -> str:
        """Expands bare `import PvsNP` into concrete acyclic submodule imports so promoted files never cycle."""
        code = normalize_lean_imports(lean_code)
        if not re.search(r"^\s*import\s+PvsNP\s*$", code, flags=re.MULTILINE):
            return code
        idx = self._load_index()
        deps = ["import PvsNP.Core"]
        if (self.pkg_dir / "Problems.lean").exists():
            deps.append("import PvsNP.Problems")
        if (self.pkg_dir / "Bridge.lean").exists():
            deps.append("import PvsNP.Bridge")
        if (self.pkg_dir / "TM2Lib.lean").exists():
            deps.append("import PvsNP.TM2Lib")
        for m in idx.get("modules", []):
            mod_name = str(m.get("module_name") or "").strip()
            stem = str(m.get("stem") or "").strip()
            if mod_name and stem and (self.verified_dir / f"{stem}.lean").exists():
                deps.append(f"import {mod_name}")
        existing = {line.strip() for line in code.splitlines() if line.strip().startswith("import ")}
        replacement_lines = [d for d in deps if d not in existing]
        replacement = "\n".join(replacement_lines) if replacement_lines else "-- [auto-expanded PvsNP]"
        return re.sub(r"^\s*import\s+PvsNP\s*$", lambda _m: replacement, code, flags=re.MULTILINE)

    def verified_modules(self) -> list[dict[str, Any]]:
        with self._lock:
            idx = self._load_index()
            return [m for m in idx.get("modules", []) if (self.verified_dir / f"{m.get('stem', '')}.lean").exists()]

    def get_referenced_verified_definitions(
        self,
        texts: list[str],
        module_names: list[str] | None = None,
        max_total_chars: int = 12000,
    ) -> str:
        """Collects full read-only `def`/`abbrev`/`structure` bodies from referenced `PvsNP.Verified.*` modules."""
        with self._lock:
            if not self.verified_dir.exists():
                return ""
            records: list[tuple[Path, str, str, str]] = []
            by_key: dict[str, list[int]] = {}
            for fpath in sorted(self.verified_dir.glob("*.lean")):
                try:
                    raw = fpath.read_text(encoding="utf-8")
                except OSError:
                    continue
                stem = fpath.stem
                mod_name = f"PvsNP.Verified.{stem}"
                m_ns = re.search(r"^\s*namespace\s+(?:_root_\.)?(PvsNP\.Verified\.([A-Za-z0-9_]+))", raw, flags=re.MULTILINE)
                ns_full = m_ns.group(1) if m_ns else mod_name
                ns_tail = m_ns.group(2) if m_ns else stem
                idx_rec = len(records)
                records.append((fpath, mod_name, ns_full, raw))
                for key in {stem, mod_name, ns_tail, ns_full}:
                    by_key.setdefault(key, []).append(idx_rec)

            if not records:
                return ""

            queue: list[int] = []
            seen: set[int] = set()

            def _enqueue_from_text(src: str) -> None:
                for m_ref in re.finditer(r"(?:_root_\.)?(PvsNP\.Verified\.([A-Za-z0-9_]+))", src or ""):
                    for k in (m_ref.group(1), m_ref.group(2)):
                        for r_idx in by_key.get(k, []):
                            if r_idx not in seen:
                                seen.add(r_idx)
                                queue.append(r_idx)

            for txt in texts:
                _enqueue_from_text(txt)
            for mname in (module_names or []):
                _enqueue_from_text(mname)
                tail = (mname or "").strip().split(".")[-1]
                for r_idx in by_key.get(tail, []):
                    if r_idx not in seen:
                        seen.add(r_idx)
                        queue.append(r_idx)

            if not queue:
                return ""

            # 1-hop transitive scan so helper `def` chains across Attempt_V7_* modules are included cleanly
            direct_count = len(queue)
            for q_pos in range(direct_count):
                _fpath, _mod, _ns, raw = records[queue[q_pos]]
                body_only = "\n".join(ln for ln in raw.splitlines() if not re.match(r"^\s*import\s+", ln))
                _enqueue_from_text(body_only)

            blocks: list[str] = []
            used_chars = 0
            for r_idx in queue:
                fpath, mod_name, ns_full, raw = records[r_idx]
                def_block = _extract_lean_definition_blocks(raw, max_chars=3500)
                if not def_block:
                    continue
                entry = (
                    f"--- Module `{mod_name}` (namespace `{ns_full}`, file `{fpath.name}`) ---\n"
                    f"```lean\n{def_block}\n```"
                )
                if blocks and used_chars + len(entry) > max_total_chars:
                    break
                blocks.append(entry)
                used_chars += len(entry)

            if not blocks:
                return ""
            return (
                "=== REFERENCED VERIFIED DEFINITIONS (READ-ONLY) ===\n"
                "These verified `def`/`abbrev`/`structure` definitions are already promoted and exported by `import PvsNP` "
                "(do NOT redefine them; inspect their exact implementations and unfold/apply them directly):\n"
                + "\n\n".join(blocks)
            )

    def build_context_summary(self, max_verified: int = 50) -> str:
        """Summarizes immutable `Statement`, `PvsNP.{Core,Problems,Bridge,TM2Lib}`, and promoted `PvsNP.Verified` defs/lemmas."""
        stmt_txt = self.statement_path.read_text(encoding="utf-8") if self.statement_path.exists() else ""
        core_path = self.pkg_dir / "Core.lean"
        core_txt = core_path.read_text(encoding="utf-8") if core_path.exists() else ""
        probs_path = self.pkg_dir / "Problems.lean"
        bridge_path = self.pkg_dir / "Bridge.lean"
        tm2lib_path = self.pkg_dir / "TM2Lib.lean"
        extra_blocks: list[str] = []
        if probs_path.exists():
            extra_blocks.append("=== VERIFIED `PvsNP.Problems` ===\n" + probs_path.read_text(encoding="utf-8").strip()[:2200])
        if bridge_path.exists():
            b_headers = _extract_theorem_headers(_strip_comments_and_strings(bridge_path.read_text(encoding="utf-8")))
            b_lines = [f"  - `{nm}`: {hd.split(nm, 1)[-1].strip()}" for nm, hd in b_headers]
            extra_blocks.append("=== VERIFIED `PvsNP.Bridge` SIGNATURES ===\n" + "\n".join(b_lines))
        if tm2lib_path.exists():
            tm_clean = _strip_comments_and_strings(tm2lib_path.read_text(encoding="utf-8"))
            tm_headers = _extract_theorem_headers(tm_clean)
            tm_lines = [f"  - `{nm}`: {hd.split(nm, 1)[-1].strip()}" for nm, hd in tm_headers]
            tm_lines.extend([
                "  - `compTM2ComputableInPolyTime` (`comp`): sequential composition of two `TM2ComputableInPolyTime` witnesses (`g ∘ f`)",
                "  - `congrTM2ComputableInPolyTime`: extensional transport of `TM2ComputableInPolyTime`",
                "  - `notBoolTM2`: polytime `FinTM2` computing `Bool.not`",
            ])
            extra_blocks.append("=== VERIFIED `PvsNP.TM2Lib` SIGNATURES ===\n" + "\n".join(tm_lines))

        idx = self._load_index()
        mods = idx.get("modules", [])[-max_verified:]
        ver_lines: list[str] = []
        for m in mods:
            stem = str(m.get("stem") or "").strip()
            mod_file = self.verified_dir / f"{stem}.lean" if stem else None
            def_sigs: list[str] = []
            if mod_file is not None and mod_file.exists():
                try:
                    raw_mod = mod_file.read_text(encoding="utf-8")
                    def_sigs = _extract_lean_def_signatures(_strip_comments_and_strings(raw_mod))[:6]
                except OSError:
                    def_sigs = []
            thms_str = "; ".join(m.get("theorem_signatures", [])[:4])
            defs_str = "; ".join(def_sigs)
            if defs_str and thms_str:
                ver_lines.append(f"  - `import {m.get('module_name')}` -> defs: {defs_str} | thms: {thms_str}")
            elif defs_str:
                ver_lines.append(f"  - `import {m.get('module_name')}` -> defs: {defs_str}")
            else:
                ver_lines.append(f"  - `import {m.get('module_name')}` -> {thms_str}")
        ver_block = "\n".join(ver_lines) if ver_lines else "  (None promoted yet; start from `Statement` and `PvsNP`.)"
        extra_str = ("\n\n" + "\n\n".join(extra_blocks)) if extra_blocks else ""
        return (
            "=== IMMUTABLE `Statement.lean` (Read-Only Spec) ===\n"
            f"{stmt_txt.strip()}\n\n"
            "=== VERIFIED `PvsNP.Core` SIGNATURES ===\n"
            f"{core_txt.strip()[:2600]}"
            f"{extra_str}\n\n"
            "=== PROMOTED `PvsNP.Verified` LEMMAS & DEFINITIONS ===\n"
            f"{ver_block}"
        )

    def _cleanup_candidate_files(self, stem: str) -> None:
        c_lean = self.candidates_dir / f"{stem}.lean"
        if c_lean.exists():
            try:
                c_lean.unlink()
            except OSError:
                pass
        build_c_dir = self.lean_dir / ".lake" / "build" / "lib" / "lean" / "PvsNP" / "Candidates"
        ir_c_dir = self.lean_dir / ".lake" / "build" / "ir" / "PvsNP" / "Candidates"
        for d in (build_c_dir, ir_c_dir):
            if not d.exists():
                continue
            for p in d.glob(f"{stem}.*"):
                try:
                    p.unlink()
                except OSError:
                    pass

    @staticmethod
    def _static_escape_hatch_scan(lean_code: str) -> tuple[bool, str, str]:
        """Gate 2: Deterministic scanner for escape hatches, spoofing, protected namespaces, and `import Challenge`."""
        if not lean_code or not lean_code.strip():
            return False, "GATE2_EMPTY_CODE", "Empty Lean 4 code submission."
        clean = _strip_comments_and_strings(lean_code)
        if re.search(r"^\s*import\s+Challenge\b", clean, flags=re.MULTILINE):
            return False, "GATE2_IMPORT_CHALLENGE_FORBIDDEN", "Importing `Challenge` is forbidden (import `Statement` / `PvsNP` only)."
        if _PROTECTED_NAMESPACE_RE.search(clean):
            return (
                False,
                "GATE2_FORBIDDEN_NAMESPACE",
                "Candidates must not open protected namespaces (`Statement`, `Challenge`, `PvsNP.Core`, `PvsNP.Problems`, `PvsNP.Bridge`, `PvsNP.Candidates`). Use `namespace PvsNP.Verified.<ModuleNS>`.",
            )
        for pat, label in _FORBIDDEN_V6_TOKENS:
            if re.search(pat, clean):
                return False, "GATE2_FORBIDDEN_ESCAPE_HATCH", f"Forbidden Lean construct detected: `{label}`."
        return True, "", ""

    def _detect_claimed_target(self, headers: list[tuple[str, str]], explicit_target: str | None) -> str:
        t_clean = (explicit_target or "").strip()
        if t_clean in ("", "NONE", "none"):
            t_clean = ""
        if t_clean and t_clean not in CHALLENGE_TARGETS:
            return t_clean
        if t_clean:
            return t_clean
        # Auto-detect ONLY unconditional zero-binder assertions of a CHALLENGE_TARGETS symbol
        for name, hdr in headers:
            after_name = re.split(rf"\b{re.escape(name)}\b", hdr, maxsplit=1)
            tail = after_name[1].strip() if len(after_name) == 2 else hdr
            binders, ret_type = _split_binders_and_return_type(tail)
            if binders.strip():
                continue
            rt = re.sub(r"\s+", " ", ret_type).strip()
            if "→" in rt or "->" in rt:
                continue
            for tgt in CHALLENGE_TARGETS:
                if re.match(rf"^(?:_root_\.)?(?:Statement\.)?{re.escape(tgt)}(?:\.\{{[^}}]+\}})?\s*$", rt):
                    return tgt
        return ""

    def _check_non_triviality(self, lean_code: str, headers: list[tuple[str, str]]) -> tuple[bool, str, str, list[str]]:
        """Gate 6: Reject ground arithmetic numerology and duplicate signatures."""
        if not headers:
            return False, "GATE6_NO_THEOREM", "Submission declares no `theorem` or `lemma`.", []

        idx = self._load_index()
        known_sigs: dict[str, str] = idx.get("signatures", {}) or {}
        known_domain_syms = set(_COMPLEXITY_DOMAIN_MARKERS)
        for m in idx.get("modules", []):
            for tn in m.get("theorems", []):
                known_domain_syms.add(str(tn).split(".")[-1])

        clean_sigs: list[str] = []
        has_nontrivial = False
        all_duplicate = True
        for name, hdr in headers:
            # Strip leading modifiers & `theorem <name>`
            after_name = re.split(rf"\b{re.escape(name)}\b", hdr, maxsplit=1)
            tail = after_name[1].strip() if len(after_name) == 2 else hdr
            binders, ret_type = _split_binders_and_return_type(tail)
            full_sig = f"{name} {tail}".strip()
            clean_sigs.append(full_sig)
            sig_key = _normalize_signature_key(tail or full_sig)
            if sig_key not in known_sigs:
                all_duplicate = False

            has_params_or_quantifiers = (
                any(ch in binders for ch in "({[")
                or bool(re.search(r"[∀∃Π→]", ret_type))
                or "forall " in ret_type
                or "exists " in ret_type
            )
            sig_blob = f"{binders} : {ret_type}"
            has_domain = any(sym in sig_blob for sym in known_domain_syms)
            if has_params_or_quantifiers and has_domain:
                has_nontrivial = True

        if not has_nontrivial:
            return (
                False,
                "REJECT_TRIVIAL_GROUND_CALCULATION",
                "Submission rejected by Gate 6 anti-numerology filter: intermediate lemmas must be quantified/parameterized AND reference `Statement` / Turing / B2 circuit / promoted domain symbols (no ground numeric identities like `2^12 = 4096`).",
                clean_sigs,
            )
        if all_duplicate:
            return (
                False,
                "GATE6_DUPLICATE_THEOREM",
                "All declared theorem signatures already exist verbatim in `PvsNP.Verified`.",
                clean_sigs,
            )
        return True, "", "", clean_sigs

    def _package_breakthrough(
        self,
        *,
        target: str,
        chosen_thm: str,
        lean_code: str,
        axiom_out: str,
        code_sha: str,
        target_type_override: str | None = None,
        millennium_halt_override: bool | None = None,
    ) -> Path:
        ts = time.strftime("%Y%m%d_%H%M%S")
        bdir = self.reports_dir / f"BREAKTHROUGH_{target}_{ts}"
        bdir.mkdir(parents=True, exist_ok=True)
        ver_snap = bdir / "Verified"
        ver_snap.mkdir(parents=True, exist_ok=True)

        target_type = target_type_override or CHALLENGE_TARGETS[target]["type_expr"]
        m_halt = (
            bool(millennium_halt_override)
            if millennium_halt_override is not None
            else bool(CHALLENGE_TARGETS[target]["millennium_halt"])
        )

        shutil.copy2(self.statement_path, bdir / "Statement.lean")
        if self.challenge_path.exists():
            shutil.copy2(self.challenge_path, bdir / "Challenge.lean")
        shutil.copy2(self.lakefile_path, bdir / "lakefile.toml")
        atomic_write_text_safe(bdir / "Solution.lean", lean_code)
        atomic_write_text_safe(bdir / "kernel_axioms_output.txt", axiom_out)
        print_axioms_src = (
            "import Statement\n"
            "-- Run inside proofs/pvsnp_v6_lean or copy Solution.lean to verify independently:\n"
            f"#check (_root_.{chosen_thm} : {target_type})\n"
            f"#print axioms _root_.{chosen_thm}\n"
        )
        atomic_write_text_safe(bdir / "PrintAxioms.lean", print_axioms_src)

        copied_verified: list[str] = []
        for vf in sorted(self.verified_dir.glob("*.lean")):
            shutil.copy2(vf, ver_snap / vf.name)
            copied_verified.append(vf.name)

        manifest = {
            "target": target,
            "chosen_theorem": chosen_thm,
            "target_type": target_type,
            "millennium_halt": m_halt,
            "statement_sha256": _sha256_file(self.statement_path),
            "lakefile_sha256": _sha256_file(self.lakefile_path),
            "solution_sha256": code_sha,
            "verified_modules": copied_verified,
            "created_at": ts,
        }
        atomic_write_text_safe(bdir / "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        readme = (
            f"# REINMANN V6 BREAKTHROUGH CANDIDATE: `{target}`\n\n"
            "Passed all 7 deterministic Lean 4.34.1 + Mathlib kernel gates.\n\n"
            "## Integrity Checksums (SHA-256)\n"
            f"- `Statement.lean`: `{manifest['statement_sha256']}`\n"
            f"- `lakefile.toml`: `{manifest['lakefile_sha256']}`\n"
            f"- `Solution.lean`: `{code_sha}`\n"
            f"- Kernel-locked Theorem: `_root_.{chosen_thm} : {manifest['target_type']}`\n\n"
            "## Independent Human Audit Steps\n"
            "1. Read `Statement.lean` carefully to verify formal definitions match standard complexity theory.\n"
            "2. Place `Solution.lean` inside `proofs/pvsnp_v6_lean/PvsNP/Verified/Breakthrough.lean` and run:\n"
            "```powershell\n"
            "cd proofs\\pvsnp_v6_lean\n"
            "lake build Statement PvsNP.Verified.Breakthrough\n"
            "```\n"
            "3. Inspect `kernel_axioms_output.txt` and verify only `{propext, Classical.choice, Quot.sound}` appear.\n"
        )
        atomic_write_text_safe(bdir / "AUDIT_README.md", readme)
        return bdir

    def submit(
        self,
        lean_code: str,
        *,
        stem_hint: str = "Cand",
        claimed_target: str | None = None,
        target_theorem_name: str | None = None,
    ) -> WallSubmissionResult:
        """Runs Gates 1–7 atomically against a Lean 4 candidate proof."""
        t0 = time.perf_counter()
        with self._lock:
            lean_code = self._expand_pvsnp_imports(lean_code)
            code_sha = hashlib.sha256((lean_code or "").encode("utf-8")).hexdigest()
            # Gate 1: Immutable Statement.lean & lakefile.toml pre-check
            self._verify_immutability()
            self.ensure_initialized()

            # Gate 2: Escape-hatch & spoofing scanner
            ok2, rc2, msg2 = self._static_escape_hatch_scan(lean_code)
            if not ok2:
                return WallSubmissionResult(
                    accepted=False,
                    stage_reached="GATE_2_STATIC_SCAN",
                    rejection_code=rc2,
                    rejection_detail=msg2,
                    code_sha256=code_sha,
                    elapsed_s=round(time.perf_counter() - t0, 3),
                )

            clean_code = _strip_comments_and_strings(lean_code)
            headers = _extract_theorem_headers(clean_code)
            thms = extract_lean_theorem_names(lean_code)
            if not thms:
                return WallSubmissionResult(
                    accepted=False,
                    stage_reached="GATE_2_DECLARATION_SCAN",
                    rejection_code="GATE2_NO_THEOREM",
                    rejection_detail="No `theorem` or `lemma` declaration found in Lean submission.",
                    code_sha256=code_sha,
                    elapsed_s=round(time.perf_counter() - t0, 3),
                )

            resolved_target = self._detect_claimed_target(headers, claimed_target)
            if resolved_target and resolved_target not in CHALLENGE_TARGETS:
                return WallSubmissionResult(
                    accepted=False,
                    stage_reached="GATE_1_TARGET_SPEC",
                    rejection_code="UNKNOWN_CHALLENGE_TARGET",
                    rejection_detail=f"Unknown challenge target `{resolved_target}`; valid targets: {sorted(CHALLENGE_TARGETS)}.",
                    theorems_declared=thms,
                    code_sha256=code_sha,
                    elapsed_s=round(time.perf_counter() - t0, 3),
                )

            safe_stem = re.sub(r"[^A-Za-z0-9_]", "_", stem_hint).strip("_") or "Cand"
            uid = f"{safe_stem}_{int(time.time() * 1000) % 1000000}"
            cand_stem = f"C_{uid}"
            audit_stem = f"__WallAudit_{uid}"
            cand_file = self.candidates_dir / f"{cand_stem}.lean"
            audit_file = self.candidates_dir / f"{audit_stem}.lean"

            try:
                # Gate 3: Build candidate via Lake
                atomic_write_text_safe(cand_file, lean_code.strip() + "\n")
                ok3, rc3, out3 = self._run_lake_build(f"PvsNP.Candidates.{cand_stem}")
                if not ok3:
                    return WallSubmissionResult(
                        accepted=False,
                        stage_reached="GATE_3_LAKE_BUILD",
                        rejection_code="LEAN_COMPILE_ERROR",
                        rejection_detail=extract_lean_compiler_errors(out3),
                        lean_output=out3,
                        theorems_declared=thms,
                        claimed_target=resolved_target,
                        code_sha256=code_sha,
                        elapsed_s=round(time.perf_counter() - t0, 3),
                    )

                # Gate 4: Host-generated independent kernel harness (`__WallAudit`)
                chosen_thm = ""
                if resolved_target:
                    if target_theorem_name and target_theorem_name in thms:
                        chosen_thm = target_theorem_name
                    else:
                        chosen_thm = next((t for t in thms if resolved_target in t), thms[-1])
                audit_lines = [
                    "import Statement",
                    f"import PvsNP.Candidates.{cand_stem}",
                    "",
                    *[f"#print axioms _root_.{t}" for t in thms],
                ]
                expected_audit_thms = list(thms)
                if resolved_target:
                    target_type = CHALLENGE_TARGETS[resolved_target]["type_expr"]
                    audit_lines.extend([
                        "",
                        f"theorem __kernel_wall_challenge_lock : {target_type} :=",
                        f"  _root_.{chosen_thm}",
                        "#print axioms __kernel_wall_challenge_lock",
                    ])
                    expected_audit_thms.append("__kernel_wall_challenge_lock")

                atomic_write_text_safe(audit_file, "\n".join(audit_lines) + "\n")
                ok4, rc4, out4 = self._run_lake_build(f"PvsNP.Candidates.{audit_stem}")
                if not ok4:
                    code4 = "CHALLENGE_TYPE_MISMATCH" if resolved_target else "KERNEL_AUDIT_BUILD_ERROR"
                    return WallSubmissionResult(
                        accepted=False,
                        stage_reached="GATE_4_KERNEL_LOCK",
                        rejection_code=code4,
                        rejection_detail=extract_lean_compiler_errors(out4),
                        lean_output=out3,
                        axiom_output=out4,
                        theorems_declared=thms,
                        claimed_target=resolved_target,
                        code_sha256=code_sha,
                        elapsed_s=round(time.perf_counter() - t0, 3),
                    )

                # Gate 5: Transitive axiom audit
                ax_ok, bad_axioms, ax_msg = verify_kernel_axiom_output(
                    out4, expected_audit_thms, allowed_axioms=KERNEL_ALLOWED_AXIOMS
                )
                if not ax_ok:
                    return WallSubmissionResult(
                        accepted=False,
                        stage_reached="GATE_5_AXIOM_AUDIT",
                        rejection_code="UNAUTHORIZED_AXIOMS" if bad_axioms else "MISSING_AXIOM_AUDIT",
                        rejection_detail=f"{ax_msg} (disallowed={bad_axioms})",
                        lean_output=out3,
                        axiom_output=out4,
                        theorems_declared=thms,
                        claimed_target=resolved_target,
                        code_sha256=code_sha,
                        elapsed_s=round(time.perf_counter() - t0, 3),
                    )

                # Gate 6: Anti-numerology & duplicate check (for intermediate lemmas)
                clean_sigs = [f"{nm} {hd.split(nm, 1)[-1].strip()}".strip() for nm, hd in headers]
                if not resolved_target:
                    ok6, rc6, msg6, clean_sigs = self._check_non_triviality(lean_code, headers)
                    if not ok6:
                        return WallSubmissionResult(
                            accepted=False,
                            stage_reached="GATE_6_NON_TRIVIALITY",
                            rejection_code=rc6,
                            rejection_detail=msg6,
                            lean_output=out3,
                            axiom_output=out4,
                            theorems_declared=thms,
                            theorem_signatures=clean_sigs,
                            code_sha256=code_sha,
                            elapsed_s=round(time.perf_counter() - t0, 3),
                        )

                # Gate 1 re-check post-build
                self._verify_immutability()

                # Gate 7: Atomic Promotion or Breakthrough Packaging
                prom_stem = f"V_{uid}"
                prom_file = self.verified_dir / f"{prom_stem}.lean"
                atomic_write_text_safe(prom_file, lean_code.strip() + "\n")
                prom_mod = f"PvsNP.Verified.{prom_stem}"

                idx = self._load_index()
                for _nm, hdr in headers:
                    after_nm = re.split(rf"\b{re.escape(_nm)}\b", hdr, maxsplit=1)
                    tail = after_nm[1].strip() if len(after_nm) == 2 else hdr
                    idx.setdefault("signatures", {})[_normalize_signature_key(tail)] = prom_mod
                idx.setdefault("modules", []).append({
                    "stem": prom_stem,
                    "module_name": prom_mod,
                    "theorems": thms,
                    "theorem_signatures": clean_sigs,
                    "claimed_target": resolved_target,
                    "code_sha256": code_sha,
                    "promoted_at": time.time(),
                })
                self._save_index(idx)
                self._write_root_import_file()

                ok7, rc7, out7 = self._run_lake_build("PvsNP")
                if not ok7:
                    # Rollback promoted file on Lake root failure
                    if prom_file.exists():
                        prom_file.unlink()
                    idx["modules"] = [m for m in idx["modules"] if m.get("stem") != prom_stem]
                    self._save_index(idx)
                    self._write_root_import_file()
                    return WallSubmissionResult(
                        accepted=False,
                        stage_reached="GATE_7_PROMOTION_BUILD",
                        rejection_code="PROMOTION_LAKE_FAILED",
                        rejection_detail=extract_lean_compiler_errors(out7),
                        lean_output=out7,
                        theorems_declared=thms,
                        theorem_signatures=clean_sigs,
                        claimed_target=resolved_target,
                        code_sha256=code_sha,
                        elapsed_s=round(time.perf_counter() - t0, 3),
                    )

                b_dir = ""
                halt_flag = False
                if resolved_target:
                    b_path = self._package_breakthrough(
                        target=resolved_target,
                        chosen_thm=chosen_thm,
                        lean_code=lean_code.strip() + "\n",
                        axiom_out=out4,
                        code_sha=code_sha,
                    )
                    b_dir = str(b_path)
                    halt_flag = bool(CHALLENGE_TARGETS[resolved_target]["millennium_halt"])

                return WallSubmissionResult(
                    accepted=True,
                    stage_reached="GATE_7_PROMOTED",
                    lean_output=out3,
                    axiom_output=out4,
                    theorems_declared=thms,
                    theorem_signatures=clean_sigs,
                    promoted_module=prom_mod,
                    promoted_path=str(prom_file),
                    claimed_target=resolved_target,
                    breakthrough_dir=b_dir,
                    breakthrough_halt=halt_flag,
                    chosen_theorem=chosen_thm,
                    code_sha256=code_sha,
                    elapsed_s=round(time.perf_counter() - t0, 3),
                )
            finally:
                self._cleanup_candidate_files(cand_stem)
                self._cleanup_candidate_files(audit_stem)

    def _promote_verified_module(
        self,
        *,
        uid: str,
        lean_code: str,
        headers: list[tuple[str, str]],
        thms: list[str],
        clean_sigs: list[str],
        claimed_target: str,
        code_sha: str,
    ) -> tuple[bool, str, Path, str, str]:
        """Gate 7 helper: promotes verified module into `PvsNP.Verified` and rebuilds root `PvsNP`."""
        prom_stem = f"V_{uid}"
        prom_file = self.verified_dir / f"{prom_stem}.lean"
        atomic_write_text_safe(prom_file, lean_code.strip() + "\n")
        prom_mod = f"PvsNP.Verified.{prom_stem}"

        idx = self._load_index()
        prev_sigs = dict(idx.get("signatures", {}))
        for _nm, hdr in headers:
            after_nm = re.split(rf"\b{re.escape(_nm)}\b", hdr, maxsplit=1)
            tail = after_nm[1].strip() if len(after_nm) == 2 else hdr
            idx.setdefault("signatures", {})[_normalize_signature_key(tail)] = prom_mod
        idx.setdefault("modules", []).append({
            "stem": prom_stem,
            "module_name": prom_mod,
            "theorems": thms,
            "theorem_signatures": clean_sigs,
            "claimed_target": claimed_target,
            "code_sha256": code_sha,
            "promoted_at": time.time(),
        })
        self._save_index(idx)
        self._write_root_import_file()

        ok7, _rc7, out7 = self._run_lake_build("PvsNP")
        if not ok7:
            if prom_file.exists():
                prom_file.unlink()
            idx["modules"] = [m for m in idx["modules"] if m.get("stem") != prom_stem]
            idx["signatures"] = prev_sigs
            self._save_index(idx)
            self._write_root_import_file()
            return False, prom_mod, prom_file, out7, extract_lean_compiler_errors(out7)
        return True, prom_mod, prom_file, out7, ""

    def submit_dag_direct_close(
        self,
        lean_code: str,
        *,
        node_id: str,
        node_type_expr: str,
        challenge_target: str = "",
        millennium_halt: bool = False,
        target_theorem_name: str | None = None,
        stem_hint: str = "DagClose",
    ) -> WallSubmissionResult:
        """V7 Gate Lock: Accepts ONLY if a `0`-`sorry`, standard-axiom theorem proves exact `node_type_expr`."""
        t0 = time.perf_counter()
        with self._lock:
            lean_code = self._expand_pvsnp_imports(lean_code)
            code_sha = hashlib.sha256((lean_code or "").encode("utf-8")).hexdigest()
            self._verify_immutability()
            self.ensure_initialized()

            ok2, rc2, msg2 = self._static_escape_hatch_scan(lean_code)
            if not ok2:
                return WallSubmissionResult(
                    accepted=False,
                    stage_reached="GATE_2_STATIC_SCAN",
                    rejection_code=rc2,
                    rejection_detail=msg2,
                    code_sha256=code_sha,
                    elapsed_s=round(time.perf_counter() - t0, 3),
                )

            clean_code = _strip_comments_and_strings(lean_code)
            headers = _extract_theorem_headers(clean_code)
            thms = extract_lean_theorem_names(lean_code)
            if not thms:
                return WallSubmissionResult(
                    accepted=False,
                    stage_reached="GATE_2_DECLARATION_SCAN",
                    rejection_code="GATE2_NO_THEOREM",
                    rejection_detail="No `theorem` or `lemma` declaration found in Lean submission.",
                    code_sha256=code_sha,
                    elapsed_s=round(time.perf_counter() - t0, 3),
                )

            safe_stem = re.sub(r"[^A-Za-z0-9_]", "_", stem_hint).strip("_") or "DagClose"
            uid = f"{safe_stem}_{int(time.time() * 1000) % 1000000}"
            cand_stem = f"C_{uid}"
            audit_stem = f"__WallAudit_{uid}"
            cand_file = self.candidates_dir / f"{cand_stem}.lean"
            audit_file = self.candidates_dir / f"{audit_stem}.lean"

            try:
                atomic_write_text_safe(cand_file, lean_code.strip() + "\n")
                ok3, _rc3, out3 = self._run_lake_build(f"PvsNP.Candidates.{cand_stem}")
                if not ok3:
                    return WallSubmissionResult(
                        accepted=False,
                        stage_reached="GATE_3_LAKE_BUILD",
                        rejection_code="LEAN_COMPILE_ERROR",
                        rejection_detail=extract_lean_compiler_errors(out3),
                        lean_output=out3,
                        theorems_declared=thms,
                        claimed_target=node_id,
                        code_sha256=code_sha,
                        elapsed_s=round(time.perf_counter() - t0, 3),
                    )

                if target_theorem_name and target_theorem_name in thms:
                    chosen_thm = target_theorem_name
                else:
                    chosen_thm = next((t for t in thms if node_id.lower() in t.lower()), thms[-1])

                audit_lines = [
                    "import Statement",
                    "import PvsNP",
                    f"import PvsNP.Candidates.{cand_stem}",
                    "",
                    *[f"#print axioms _root_.{t}" for t in thms],
                    "",
                    f"theorem __kernel_node_close_lock : ({node_type_expr}) :=",
                    f"  _root_.{chosen_thm}",
                    "#print axioms __kernel_node_close_lock",
                ]
                expected_audit_thms = list(thms) + ["__kernel_node_close_lock"]
                atomic_write_text_safe(audit_file, "\n".join(audit_lines) + "\n")
                ok4, _rc4, out4 = self._run_lake_build(f"PvsNP.Candidates.{audit_stem}")
                if not ok4:
                    return WallSubmissionResult(
                        accepted=False,
                        stage_reached="GATE_4_KERNEL_LOCK",
                        rejection_code="DAG_NODE_TYPE_MISMATCH",
                        rejection_detail=(
                            f"Candidate theorem `{chosen_thm}` does NOT match locked DAG node `{node_id}` "
                            f"(`{node_type_expr}`). Unrelated/easier lemmas are forbidden.\n"
                            + extract_lean_compiler_errors(out4)
                        ),
                        lean_output=out3,
                        axiom_output=out4,
                        theorems_declared=thms,
                        claimed_target=node_id,
                        code_sha256=code_sha,
                        elapsed_s=round(time.perf_counter() - t0, 3),
                    )

                ax_ok, bad_axioms, ax_msg = verify_kernel_axiom_output(
                    out4, expected_audit_thms, allowed_axioms=KERNEL_ALLOWED_AXIOMS
                )
                if not ax_ok:
                    return WallSubmissionResult(
                        accepted=False,
                        stage_reached="GATE_5_AXIOM_AUDIT",
                        rejection_code="UNAUTHORIZED_AXIOMS" if bad_axioms else "MISSING_AXIOM_AUDIT",
                        rejection_detail=f"{ax_msg} (disallowed={bad_axioms})",
                        lean_output=out3,
                        axiom_output=out4,
                        theorems_declared=thms,
                        claimed_target=node_id,
                        code_sha256=code_sha,
                        elapsed_s=round(time.perf_counter() - t0, 3),
                    )

                clean_sigs = [f"{nm} {hd.split(nm, 1)[-1].strip()}".strip() for nm, hd in headers]
                self._verify_immutability()

                ok7, prom_mod, prom_file, out7, err7 = self._promote_verified_module(
                    uid=uid,
                    lean_code=lean_code,
                    headers=headers,
                    thms=thms,
                    clean_sigs=clean_sigs,
                    claimed_target=challenge_target or node_id,
                    code_sha=code_sha,
                )
                if not ok7:
                    return WallSubmissionResult(
                        accepted=False,
                        stage_reached="GATE_7_PROMOTION_BUILD",
                        rejection_code="PROMOTION_LAKE_FAILED",
                        rejection_detail=err7,
                        lean_output=out7,
                        theorems_declared=thms,
                        theorem_signatures=clean_sigs,
                        claimed_target=challenge_target or node_id,
                        code_sha256=code_sha,
                        elapsed_s=round(time.perf_counter() - t0, 3),
                    )

                b_dir = ""
                halt_flag = bool(millennium_halt)
                if challenge_target or halt_flag:
                    b_path = self._package_breakthrough(
                        target=challenge_target or node_id,
                        chosen_thm=chosen_thm,
                        lean_code=lean_code.strip() + "\n",
                        axiom_out=out4,
                        code_sha=code_sha,
                        target_type_override=node_type_expr,
                        millennium_halt_override=halt_flag,
                    )
                    b_dir = str(b_path)

                return WallSubmissionResult(
                    accepted=True,
                    stage_reached="GATE_7_PROMOTED",
                    lean_output=out3,
                    axiom_output=out4,
                    theorems_declared=thms,
                    theorem_signatures=clean_sigs,
                    promoted_module=prom_mod,
                    promoted_path=str(prom_file),
                    claimed_target=challenge_target or node_id,
                    breakthrough_dir=b_dir,
                    breakthrough_halt=halt_flag,
                    chosen_theorem=chosen_thm,
                    code_sha256=code_sha,
                    elapsed_s=round(time.perf_counter() - t0, 3),
                )
            finally:
                self._cleanup_candidate_files(cand_stem)
                self._cleanup_candidate_files(audit_stem)

    def submit_dag_verified_reduction(
        self,
        lean_code: str,
        *,
        node_id: str,
        node_type_expr: str,
        subgoals: list[dict[str, str]],
        ancestor_types: list[str] | None = None,
        reduction_theorem_name: str | None = None,
        stem_hint: str = "DagRed",
    ) -> WallSubmissionResult:
        """
        V7 Verified Reduction Gate:
          Accepts a conditional reduction `Sub_1 -> ... -> Sub_k -> node_type_expr` (1 <= k <= 4)
          ONLY after:
            - Gate 1–3 compile checks
            - Gate 4 kernel verification of `Sub_1 -> ... -> Sub_k -> node_type_expr`
            - Gate 4.5 Anti-Vacuity & Trivial-Restatement Kernel Probes (`¬ Sub_i` falsifier + `Sub_i = node_type` check)
            - Gate 5 standard-axiom audit
        """
        t0 = time.perf_counter()
        with self._lock:
            lean_code = self._expand_pvsnp_imports(lean_code)
            code_sha = hashlib.sha256((lean_code or "").encode("utf-8")).hexdigest()
            self._verify_immutability()
            self.ensure_initialized()

            if not subgoals or len(subgoals) < 2 or len(subgoals) > 4:
                return WallSubmissionResult(
                    accepted=False,
                    stage_reached="GATE_1_REDUCTION_SPEC",
                    rejection_code="INVALID_SUBGOAL_COUNT",
                    rejection_detail=(
                        f"VERIFIED_REDUCTION requires 2..4 subgoals (single-child deferrals/restatements are forbidden); "
                        f"got {len(subgoals) if subgoals else 0}."
                    ),
                    claimed_target=f"REDUCTION:{node_id}",
                    code_sha256=code_sha,
                    elapsed_s=round(time.perf_counter() - t0, 3),
                )

            norm_ancestors = {re.sub(r"\s+", " ", (a or "").strip()) for a in (ancestor_types or [])}
            norm_parent = re.sub(r"\s+", " ", node_type_expr.strip())
            seen_subs: set[str] = set()
            sub_types: list[str] = []
            for idx_s, sg in enumerate(subgoals):
                stype = str(sg.get("lean_type") or "").strip()
                if not stype:
                    return WallSubmissionResult(
                        accepted=False,
                        stage_reached="GATE_1_REDUCTION_SPEC",
                        rejection_code="EMPTY_SUBGOAL_TYPE",
                        rejection_detail=f"Subgoal {idx_s} has empty `lean_type`.",
                        claimed_target=f"REDUCTION:{node_id}",
                        code_sha256=code_sha,
                        elapsed_s=round(time.perf_counter() - t0, 3),
                    )
                for pat, label in _FORBIDDEN_V6_TOKENS:
                    if re.search(pat, stype):
                        return WallSubmissionResult(
                            accepted=False,
                            stage_reached="GATE_2_STATIC_SCAN",
                            rejection_code="GATE2_FORBIDDEN_ESCAPE_HATCH",
                            rejection_detail=f"Forbidden token `{label}` in subgoal {idx_s}.",
                            claimed_target=f"REDUCTION:{node_id}",
                            code_sha256=code_sha,
                            elapsed_s=round(time.perf_counter() - t0, 3),
                        )
                norm_s = re.sub(r"\s+", " ", stype)
                if norm_s == norm_parent or norm_s in norm_ancestors:
                    return WallSubmissionResult(
                        accepted=False,
                        stage_reached="GATE_4_5_ANTI_VACUITY",
                        rejection_code="REDUCTION_TRIVIAL_RESTATEMENT",
                        rejection_detail=f"Subgoal {idx_s} matches parent/ancestor statement verbatim.",
                        claimed_target=f"REDUCTION:{node_id}",
                        code_sha256=code_sha,
                        elapsed_s=round(time.perf_counter() - t0, 3),
                    )
                if norm_s in seen_subs:
                    return WallSubmissionResult(
                        accepted=False,
                        stage_reached="GATE_4_5_ANTI_VACUITY",
                        rejection_code="DUPLICATE_SUBGOAL_IN_REDUCTION",
                        rejection_detail=f"Duplicate subgoal `{norm_s}` inside reduction.",
                        claimed_target=f"REDUCTION:{node_id}",
                        code_sha256=code_sha,
                        elapsed_s=round(time.perf_counter() - t0, 3),
                    )
                seen_subs.add(norm_s)
                has_quantifier = bool(re.search(r"(?:∀|∃|→|->|\bforall\b|\bexists\b)", stype))
                has_complexity_domain = any(sym in stype for sym in _COMPLEXITY_DOMAIN_MARKERS)
                has_quantified_math = has_quantifier and any(sym in stype for sym in _MATH_COMBINATORIAL_MARKERS)
                if not (has_complexity_domain or has_quantified_math):
                    return WallSubmissionResult(
                        accepted=False,
                        stage_reached="GATE_6_NON_TRIVIALITY",
                        rejection_code="OFF_DOMAIN_SUBGOAL",
                        rejection_detail=(
                            f"Subgoal {idx_s} (`{stype}`) must be a complexity/circuit/TM2 proposition "
                            "or a quantified (`∀`/`∃`/`→`) mathematical/combinatorial proposition (no unquantified ground statements)."
                        ),
                        claimed_target=f"REDUCTION:{node_id}",
                        code_sha256=code_sha,
                        elapsed_s=round(time.perf_counter() - t0, 3),
                    )
                sub_types.append(stype)

            ok2, rc2, msg2 = self._static_escape_hatch_scan(lean_code)
            if not ok2:
                return WallSubmissionResult(
                    accepted=False,
                    stage_reached="GATE_2_STATIC_SCAN",
                    rejection_code=rc2,
                    rejection_detail=msg2,
                    claimed_target=f"REDUCTION:{node_id}",
                    code_sha256=code_sha,
                    elapsed_s=round(time.perf_counter() - t0, 3),
                )

            clean_code = _strip_comments_and_strings(lean_code)
            headers = _extract_theorem_headers(clean_code)
            thms = extract_lean_theorem_names(lean_code)
            if not thms:
                return WallSubmissionResult(
                    accepted=False,
                    stage_reached="GATE_2_DECLARATION_SCAN",
                    rejection_code="GATE2_NO_THEOREM",
                    rejection_detail="No `theorem` or `lemma` declaration found in Lean submission.",
                    claimed_target=f"REDUCTION:{node_id}",
                    code_sha256=code_sha,
                    elapsed_s=round(time.perf_counter() - t0, 3),
                )

            safe_stem = re.sub(r"[^A-Za-z0-9_]", "_", stem_hint).strip("_") or "DagRed"
            uid = f"{safe_stem}_{int(time.time() * 1000) % 1000000}"
            cand_stem = f"C_{uid}"
            audit_stem = f"__WallAudit_{uid}"
            cand_file = self.candidates_dir / f"{cand_stem}.lean"
            audit_file = self.candidates_dir / f"{audit_stem}.lean"
            extra_probe_stems: list[str] = []

            try:
                atomic_write_text_safe(cand_file, lean_code.strip() + "\n")
                ok3, _rc3, out3 = self._run_lake_build(f"PvsNP.Candidates.{cand_stem}")
                if not ok3:
                    return WallSubmissionResult(
                        accepted=False,
                        stage_reached="GATE_3_LAKE_BUILD",
                        rejection_code="LEAN_COMPILE_ERROR",
                        rejection_detail=extract_lean_compiler_errors(out3),
                        lean_output=out3,
                        theorems_declared=thms,
                        claimed_target=f"REDUCTION:{node_id}",
                        code_sha256=code_sha,
                        elapsed_s=round(time.perf_counter() - t0, 3),
                    )

                if reduction_theorem_name and reduction_theorem_name in thms:
                    chosen_thm = reduction_theorem_name
                else:
                    chosen_thm = thms[-1]

                sub_defs = [f"def __sub_{i} : Prop := ({st})" for i, st in enumerate(sub_types)]
                arrow_chain = " → ".join([f"__sub_{i}" for i in range(len(sub_types))] + [f"({node_type_expr})"])
                audit_lines = [
                    "import Statement",
                    "import PvsNP",
                    f"import PvsNP.Candidates.{cand_stem}",
                    "",
                    *sub_defs,
                    "",
                    *[f"#print axioms _root_.{t}" for t in thms],
                    "",
                    f"theorem __kernel_node_reduction_lock : {arrow_chain} :=",
                    f"  _root_.{chosen_thm}",
                    "#print axioms __kernel_node_reduction_lock",
                ]
                expected_audit_thms = list(thms) + ["__kernel_node_reduction_lock"]
                atomic_write_text_safe(audit_file, "\n".join(audit_lines) + "\n")
                ok4, _rc4, out4 = self._run_lake_build(f"PvsNP.Candidates.{audit_stem}")
                if not ok4:
                    return WallSubmissionResult(
                        accepted=False,
                        stage_reached="GATE_4_KERNEL_LOCK",
                        rejection_code="REDUCTION_TYPE_MISMATCH",
                        rejection_detail=(
                            f"Reduction theorem `{chosen_thm}` does NOT prove `Sub_1 → ... → {node_id}`.\n"
                            + extract_lean_compiler_errors(out4)
                        ),
                        lean_output=out3,
                        axiom_output=out4,
                        theorems_declared=thms,
                        claimed_target=f"REDUCTION:{node_id}",
                        code_sha256=code_sha,
                        elapsed_s=round(time.perf_counter() - t0, 3),
                    )

                ax_ok, bad_axioms, ax_msg = verify_kernel_axiom_output(
                    out4, expected_audit_thms, allowed_axioms=KERNEL_ALLOWED_AXIOMS
                )
                if not ax_ok:
                    return WallSubmissionResult(
                        accepted=False,
                        stage_reached="GATE_5_AXIOM_AUDIT",
                        rejection_code="UNAUTHORIZED_AXIOMS" if bad_axioms else "MISSING_AXIOM_AUDIT",
                        rejection_detail=f"{ax_msg} (disallowed={bad_axioms})",
                        lean_output=out3,
                        axiom_output=out4,
                        theorems_declared=thms,
                        claimed_target=f"REDUCTION:{node_id}",
                        code_sha256=code_sha,
                        elapsed_s=round(time.perf_counter() - t0, 3),
                    )

                # Gate 4.5: Anti-Vacuity & Kernel Trivial-Restatement Probes
                simp_lemmas = [
                    "PvsNP.Core.const_inP",
                    "PvsNP.Core.const_inNP",
                    "PvsNP.Core.computesB2_false",
                    "PvsNP.Core.computesB2_true",
                    "PvsNP.Core.inPpoly_const",
                ]
                if (self.pkg_dir / "Problems.lean").exists():
                    simp_lemmas.extend([
                        "PvsNP.Problems.satLang_nil",
                        "PvsNP.Problems.satLang_empty_clause",
                        "PvsNP.Problems.satLang_single_pos_sat",
                    ])
                simp_str = ", ".join(simp_lemmas)

                for i, stype in enumerate(sub_types):
                    triv_stem = f"__TrivProbe_{uid}_{i}"
                    extra_probe_stems.append(triv_stem)
                    triv_src = (
                        "import Statement\n"
                        "import PvsNP\n"
                        f"import PvsNP.Candidates.{cand_stem}\n\n"
                        f"theorem __trivial_restatement : ({stype}) → ({node_type_expr}) := fun h => h\n"
                    )
                    atomic_write_text_safe(self.candidates_dir / f"{triv_stem}.lean", triv_src)
                    ok_triv, _rc_t, _out_t = self._run_lake_build(f"PvsNP.Candidates.{triv_stem}", timeout_s=60)
                    if ok_triv:
                        return WallSubmissionResult(
                            accepted=False,
                            stage_reached="GATE_4_5_ANTI_VACUITY",
                            rejection_code="REDUCTION_TRIVIAL_RESTATEMENT",
                            rejection_detail=f"Subgoal {i} (`{stype}`) is definitionally equivalent to parent node `{node_id}`.",
                            lean_output=out3,
                            theorems_declared=thms,
                            claimed_target=f"REDUCTION:{node_id}",
                            code_sha256=code_sha,
                            elapsed_s=round(time.perf_counter() - t0, 3),
                        )

                    taut_stem = f"__TautProbe_{uid}_{i}"
                    extra_probe_stems.append(taut_stem)
                    taut_src = (
                        "import Statement\n"
                        "import PvsNP\n"
                        f"import PvsNP.Candidates.{cand_stem}\n"
                        "import Mathlib.Tactic\n\n"
                        f"theorem __taut_sub : ({stype}) := by\n"
                        "  first\n"
                        "  | (intro; rfl)\n"
                        "  | (intros; rfl)\n"
                        "  | (decide; done)\n"
                        "  | (omega; done)\n"
                        "  | (simp; done)\n"
                    )
                    atomic_write_text_safe(self.candidates_dir / f"{taut_stem}.lean", taut_src)
                    ok_taut, _rc_tau, _out_tau = self._run_lake_build(f"PvsNP.Candidates.{taut_stem}", timeout_s=60)
                    if ok_taut:
                        return WallSubmissionResult(
                            accepted=False,
                            stage_reached="GATE_4_5_ANTI_VACUITY",
                            rejection_code="REDUCTION_TAUTOLOGICAL_SUBGOAL",
                            rejection_detail=(
                                f"Subgoal {i} (`{stype}`) is trivially provable inline; "
                                "prove it directly inside your reduction instead of spawning a leaf."
                            ),
                            lean_output=out3,
                            theorems_declared=thms,
                            claimed_target=f"REDUCTION:{node_id}",
                            code_sha256=code_sha,
                            elapsed_s=round(time.perf_counter() - t0, 3),
                        )

                    fals_stem = f"__Falsify_{uid}_{i}"
                    extra_probe_stems.append(fals_stem)
                    fals_src = (
                        "import Statement\n"
                        "import PvsNP\n"
                        f"import PvsNP.Candidates.{cand_stem}\n"
                        "import Mathlib.Tactic\n\n"
                        f"theorem __refute_sub : ¬ ({stype}) := by\n"
                        "  first\n"
                        "  | (intro h; exact False.elim h)\n"
                        "  | (decide; done)\n"
                        "  | (omega; done)\n"
                        f"  | (intro h; simp only [{simp_str}] at h; contradiction)\n"
                        f"  | (intro h; simp only [{simp_str}] at h; omega)\n"
                        "  | (intro h; simp at h; done)\n"
                        "  | (intro h; simp at h; omega)\n"
                        "  | (intro h; exact absurd (_root_.PvsNP.Core.computesB2_false 0) (h 0))\n"
                        "  | (intro h; exact absurd (_root_.PvsNP.Core.computesB2_true 0) (h 0))\n"
                    )
                    atomic_write_text_safe(self.candidates_dir / f"{fals_stem}.lean", fals_src)
                    ok_fals, _rc_f, _out_f = self._run_lake_build(f"PvsNP.Candidates.{fals_stem}", timeout_s=60)
                    if ok_fals:
                        return WallSubmissionResult(
                            accepted=False,
                            stage_reached="GATE_4_5_ANTI_VACUITY",
                            rejection_code="VACUOUS_OR_FALSE_SUBGOAL",
                            rejection_detail=f"Subgoal {i} (`{stype}`) was formally REFUTED (`¬ Sub_i` proved by Lean kernel)!",
                            lean_output=out3,
                            theorems_declared=thms,
                            claimed_target=f"REDUCTION:{node_id}",
                            code_sha256=code_sha,
                            elapsed_s=round(time.perf_counter() - t0, 3),
                        )

                clean_sigs = [f"{nm} {hd.split(nm, 1)[-1].strip()}".strip() for nm, hd in headers]
                self._verify_immutability()

                ok7, prom_mod, prom_file, out7, err7 = self._promote_verified_module(
                    uid=uid,
                    lean_code=lean_code,
                    headers=headers,
                    thms=thms,
                    clean_sigs=clean_sigs,
                    claimed_target=f"REDUCTION:{node_id}",
                    code_sha=code_sha,
                )
                if not ok7:
                    return WallSubmissionResult(
                        accepted=False,
                        stage_reached="GATE_7_PROMOTION_BUILD",
                        rejection_code="PROMOTION_LAKE_FAILED",
                        rejection_detail=err7,
                        lean_output=out7,
                        theorems_declared=thms,
                        theorem_signatures=clean_sigs,
                        claimed_target=f"REDUCTION:{node_id}",
                        code_sha256=code_sha,
                        elapsed_s=round(time.perf_counter() - t0, 3),
                    )

                return WallSubmissionResult(
                    accepted=True,
                    stage_reached="GATE_7_PROMOTED",
                    lean_output=out3,
                    axiom_output=out4,
                    theorems_declared=thms,
                    theorem_signatures=clean_sigs,
                    promoted_module=prom_mod,
                    promoted_path=str(prom_file),
                    claimed_target=f"REDUCTION:{node_id}",
                    chosen_theorem=chosen_thm,
                    code_sha256=code_sha,
                    elapsed_s=round(time.perf_counter() - t0, 3),
                )
            finally:
                self._cleanup_candidate_files(cand_stem)
                self._cleanup_candidate_files(audit_stem)
                for ps in extra_probe_stems:
                    self._cleanup_candidate_files(ps)


def run_python_scratchpad(code: str, timeout_s: int = 15) -> str:
    """Executes an optional empirical Python scratchpad cleanly in an isolated subprocess."""
    if not code or not code.strip():
        return ""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as tf:
        tf.write(code)
        tmp_path = tf.name
    try:
        proc = subprocess.run(
            [sys.executable, tmp_path],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(2, int(timeout_s)),
        )
        out = (proc.stdout or "").strip()
        err = (proc.stderr or "").strip()
        parts = [f"[PYTHON_SCRATCHPAD exit={proc.returncode}]"]
        if out:
            parts.append(f"STDOUT:\n{out[:1600]}")
        if err:
            parts.append(f"STDERR:\n{err[:800]}")
        return "\n".join(parts)
    except subprocess.TimeoutExpired:
        return f"[PYTHON_SCRATCHPAD timeout={timeout_s}s]"
    except Exception as exc:  # noqa: BLE001
        return f"[PYTHON_SCRATCHPAD error={type(exc).__name__}: {exc}]"
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


def _extract_tagged_block(raw: str, lang: str) -> str:
    m = re.search(rf"```{re.escape(lang)}\s*\n([\s\S]*?)```", raw or "", flags=re.IGNORECASE)
    if m:
        return m.group(1).strip()
    if lang == "lean":
        m2 = re.search(r"```lean4?\s*\n([\s\S]*?)```", raw or "", flags=re.IGNORECASE)
        if m2:
            return m2.group(1).strip()
    return ""


def _extract_target_challenge(raw: str) -> str:
    m = re.search(r"\[TARGET_CHALLENGE\]\s*:\s*([A-Za-z0-9_]+)", raw or "")
    if not m:
        return ""
    val = m.group(1).strip()
    return "" if val.upper() == "NONE" else val


class V6ResearchJournal:
    """Thread-safe persistent research log tracking verified lemmas and failed/open proof attempts."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        self.attempts: list[dict[str, Any]] = []
        self.verified_lemmas: list[dict[str, Any]] = []
        self._load()

    def _load(self) -> None:
        with self._lock:
            if not self.path.exists():
                return
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                self.attempts = list(raw.get("attempts", []))
                self.verified_lemmas = list(raw.get("verified_lemmas", []))
            except Exception:
                pass

    def _save(self) -> None:
        with self._lock:
            payload = {
                "counts": {
                    "attempts": len(self.attempts),
                    "verified_lemmas": len(self.verified_lemmas),
                    "breakthroughs": sum(1 for a in self.verified_lemmas if a.get("claimed_target")),
                },
                "verified_lemmas": self.verified_lemmas,
                "attempts": self.attempts[-250:],
            }
            atomic_write_text_safe(self.path, json.dumps(payload, ensure_ascii=False, indent=2))

    def record(self, entry: dict[str, Any]) -> None:
        with self._lock:
            self.attempts.append(entry)
            if entry.get("accepted"):
                self.verified_lemmas.append({
                    "attempt_id": entry.get("attempt_id"),
                    "strategy": entry.get("strategy"),
                    "promoted_module": entry.get("promoted_module"),
                    "theorems": entry.get("theorems_declared", []),
                    "signatures": entry.get("theorem_signatures", []),
                    "claimed_target": entry.get("claimed_target", ""),
                    "breakthrough_dir": entry.get("breakthrough_dir", ""),
                    "timestamp": entry.get("timestamp"),
                })
            self._save()

    def build_recent_notes(self, max_items: int = 8) -> str:
        with self._lock:
            recent = self.attempts[-max_items:]
            if not recent:
                return "(No prior V6 exploration attempts yet.)"
            lines = []
            for a in recent:
                st = "ACCEPTED" if a.get("accepted") else f"REJECTED({a.get('rejection_code', '')})"
                lines.append(
                    f"- [{a.get('attempt_id')}] ({a.get('strategy')}): {st} | "
                    f"thms={a.get('theorems_declared')} | note={str(a.get('rejection_detail') or a.get('promoted_module') or '')[:140]}"
                )
            return "\n".join(lines)


EXPLORATION_STRATEGIES: tuple[tuple[str, str], ...] = (
    (
        "CIRCUIT_LOWER_BOUNDS_AND_B2",
        "Attack `Statement.ComputesB2`, gate elimination lemmas (`Explicit_4n_B2_LowerBound`, `NP_not_in_Ppoly`, "
        "`SuperPoly_NP_Circuit_LB`), Shannon/counting bridges, or reusable structural B2 circuit lemmas importing `Statement` and `PvsNP.Core`.",
    ),
    (
        "UNIFORM_TM2_AND_DIAGONALIZATION",
        "Attack `Statement.InP` / `Statement.InNP` (`P_ne_NP`) via `Turing.TM2ComputableInPolyTime`, closure/composition "
        "of polytime TM2 computations, time-hierarchy / indirect diagonalization, or Williams CAPP-to-lower-bound reductions.",
    ),
    (
        "META_COMPLEXITY_MCSP_MAGNIFICATION",
        "Connect `Statement.ComputesB2` circuit size predicates to `Statement.InNP` witnesses: truth-table encoding, "
        "MCSP / Partial-MCSP reductions, and formal hardness magnification lemmas.",
    ),
    (
        "CONSTRUCTIVE_P_EQ_NP_OR_ALGEBRAIC",
        "Explore either `Statement.P_eq_NP` via constructive polytime `TM2ComputableInPolyTime` solver constructions "
        "or algebraic/polynomial-method lemmas linking `MvPolynomial` / `ComputesB2` / `InPpoly`.",
    ),
)


class V6UnshackledExplorer:
    """Multi-turn unconstrained mathematician + Lean 4 prover backing onto the 7-Gate Submission Wall."""

    def __init__(self, wall: LeanKernelSubmissionWall, journal: V6ResearchJournal) -> None:
        self.wall = wall
        self.journal = journal

    def run_attempt(
        self,
        model: Any,
        *,
        attempt_id: str,
        strategy_idx: int,
        max_turns: int = 5,
        thinking_mode: str = "auto",
        on_progress: Any = None,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        strat_name, strat_desc = EXPLORATION_STRATEGIES[strategy_idx % len(EXPLORATION_STRATEGIES)]
        ctx_summary = self.wall.build_context_summary()
        hist_notes = self.journal.build_recent_notes()

        sys_prompt = (
            "You are an autonomous Frontier Research Mathematician trying to resolve P vs NP or prove genuinely reusable "
            "building-block theorems in Lean 4.34.1 + Mathlib.\n"
            "EXPLORATION FREEDOM:\n"
            "- You are COMPLETELY FREE to think, hypothesize, test finite intuition in an optional Python scratchpad, "
            "diagonalize, try algebraic or circuit attacks, or construct TM2 reductions. Zero heuristic/regex censorship applies to your exploration.\n"
            "RIGOROUS SUBMISSION WALL:\n"
            "- Your work is ONLY accepted if it passes the deterministic 7-Gate Lean 4.34.1 Kernel Submission Wall.\n"
            "- Import `Statement` and `PvsNP.Core` (plus any listed `PvsNP.Verified.*` modules). NEVER `import Challenge`.\n"
            "- NEVER use `sorry`, `admit`, `axiom`, `constant`, `opaque`, `unsafe`, `partial`, `native_decide`, `elab`, `macro`, `notation`, or `run_cmd`.\n"
            "- Intermediate lemmas MUST be parameterized/quantified and over `Statement` / `Turing` / `ComputesB2` / Mathlib structures (ground numerology like `2^12 = 4096` is rejected).\n"
            "- You have up to "
            f"{max_turns} interactive compiler turns: every Lean compile error or unsolved goal state (`⊢ ...`) will be returned to you so you can repair your proof iteratively.\n\n"
            "Output format (keep prose concise):\n"
            "[IDEA]: <1-4 sentences explaining your mathematical plan>\n"
            "[TARGET_CHALLENGE]: NONE | P_ne_NP | P_eq_NP | NP_not_in_Ppoly | SuperPoly_NP_Circuit_LB | Explicit_4n_B2_LowerBound\n"
            "[PYTHON_SCRATCHPAD]: (optional finite sanity check)\n"
            "```python\n...\n```\n"
            "[LEAN4_PROOF]: (REQUIRED)\n"
            "```lean\nimport Statement\nimport PvsNP.Core\n...\n```"
        )

        conversation_prompt = (
            f"[ATTEMPT_ID]: {attempt_id}\n"
            f"[STRATEGY_FOCUS]: {strat_name} — {strat_desc}\n\n"
            f"{ctx_summary}\n\n"
            f"=== RECENT JOURNAL NOTES ===\n{hist_notes}\n\n"
            "Design your Lean 4 theorem & proof now (aiming either for a reusable intermediate lemma building toward the open targets, or a full Challenge proof):"
        )

        p_toks = 0
        c_toks = 0
        served_model = str(getattr(model, "model_id", "") or "")
        model_id_low = served_model.lower()
        is_kimi = ("kimi" in model_id_low) or str(getattr(model, "family", "") or "").lower().startswith("kimi")
        mode = (thinking_mode or "auto").strip().lower()
        use_think = None if (mode == "on" or (mode == "auto" and is_kimi)) else False
        top_p = 0.95 if is_kimi else 1.0
        temp = 0.6 if is_kimi else 0.3

        last_res: WallSubmissionResult | None = None
        last_lean_code = ""
        turn_history: list[dict[str, Any]] = []

        for turn in range(1, max(1, int(max_turns)) + 1):
            if on_progress:
                on_progress(f"{attempt_id} Turn {turn}/{max_turns}")
            req = Request(
                system=sys_prompt,
                prompt=conversation_prompt,
                num_predict=16384 if use_think is None else 8192,
                temperature=temp,
                top_p=top_p,
                enable_thinking=use_think,
            )
            ex, usage = model.generate(req)
            p_toks += usage.prompt_tokens
            c_toks += usage.completion_tokens
            if usage.served_model:
                served_model = usage.served_model

            raw_resp = (ex.content or ex.raw or "").strip()
            py_code = _extract_tagged_block(raw_resp, "python")
            py_notes = run_python_scratchpad(py_code) if py_code else ""
            lean_code = _extract_tagged_block(raw_resp, "lean")
            claimed_target = _extract_target_challenge(raw_resp)

            if not lean_code:
                feedback = (
                    "No ```lean ... ``` block found in your response. "
                    "Emit a complete compilable Lean 4 module importing `Statement` and `PvsNP.Core`."
                )
                if py_notes:
                    feedback = f"{py_notes}\n\n{feedback}"
                turn_history.append({"turn": turn, "error": "NO_LEAN_BLOCK", "py_notes": py_notes[:400]})
                conversation_prompt += f"\n\n=== COMPILER FEEDBACK (Turn {turn}) ===\n{feedback}\nFix and emit the complete ```lean ... ``` file now:"
                continue

            last_lean_code = lean_code
            wall_res = self.wall.submit(
                lean_code,
                stem_hint=f"{attempt_id}_T{turn}",
                claimed_target=claimed_target or None,
            )
            last_res = wall_res
            turn_history.append({
                "turn": turn,
                "stage": wall_res.stage_reached,
                "accepted": wall_res.accepted,
                "rejection_code": wall_res.rejection_code,
                "claimed_target": wall_res.claimed_target,
                "py_notes": py_notes[:400],
            })

            if wall_res.accepted:
                break

            diag = wall_res.rejection_detail or wall_res.lean_output
            feedback_parts = []
            if py_notes:
                feedback_parts.append(py_notes)
            feedback_parts.append(
                f"SUBMISSION REJECTED AT `{wall_res.stage_reached}` ({wall_res.rejection_code}):\n{diag[:2500]}"
            )
            conversation_prompt = (
                f"{conversation_prompt}\n\n=== YOUR PREVIOUS LEAN ATTEMPT (Turn {turn}) ===\n```lean\n{lean_code[:4500]}\n```\n\n"
                "=== FEEDBACK FROM LEAN 4.34.1 SUBMISSION WALL ===\n"
                + "\n\n".join(feedback_parts)
                + "\n\nRepair all Lean errors / gate violations (or pivot to a sound intermediate lemma) and return the FULL corrected ```lean ... ``` file:"
            )

        entry = {
            "attempt_id": attempt_id,
            "strategy": strat_name,
            "turns_used": len(turn_history),
            "turn_history": turn_history,
            "accepted": bool(last_res and last_res.accepted),
            "stage_reached": last_res.stage_reached if last_res else "NO_LEAN_SUBMISSION",
            "rejection_code": last_res.rejection_code if last_res else "NO_LEAN_BLOCK",
            "rejection_detail": (last_res.rejection_detail if last_res else "No Lean code emitted")[:1000],
            "theorems_declared": last_res.theorems_declared if last_res else [],
            "theorem_signatures": last_res.theorem_signatures if last_res else [],
            "promoted_module": last_res.promoted_module if last_res else "",
            "promoted_path": last_res.promoted_path if last_res else "",
            "claimed_target": last_res.claimed_target if last_res else "",
            "breakthrough_dir": last_res.breakthrough_dir if last_res else "",
            "breakthrough_halt": bool(last_res and last_res.breakthrough_halt),
            "lean_code_excerpt": last_lean_code[:2000],
            "prompt_tokens": p_toks,
            "completion_tokens": c_toks,
            "total_tokens": p_toks + c_toks,
            "served_model": served_model,
            "duration_s": round(time.perf_counter() - t0, 2),
            "timestamp": time.time(),
        }
        self.journal.record(entry)
        return entry
