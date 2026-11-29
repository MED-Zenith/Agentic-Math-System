"""
src/reinmann/gate/formal_verification_gate.py — Formal Doğrulama Katmanı (Lean 4 / Isabelle)

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §5.3):
  - YALNIZCA FULL_SOLUTION_CANDIDATE statüsüne gelen ispatlar için tetiklenir!
  - 1. Adımları formal ispat asistanlarının (Lean 4, Isabelle) sözdizimine dönüştürür.
  - 2. Formal çekirdek (kernel-check) ile doğrular.
  - 3. Başarıyla geçen paket, insan matematikçiler için "Nihai Aday Raporu"na dönüştürülür.
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from ..bus.event_bus import EventBus
from ..bus.events import Event, EventType

logger = logging.getLogger("reinmann.gate.formal_verification")

ALLOWED_LEAN_AXIOMS: set[str] = {
    "propext",
    "Classical.choice",
    "Quot.sound",
    "funext",
}

KERNEL_ALLOWED_AXIOMS: frozenset[str] = frozenset({
    "propext",
    "Classical.choice",
    "Quot.sound",
})

_FORBIDDEN_LEAN_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\bnative_decide\b", "native_decide"),
    (r"\bunsafe\b", "unsafe"),
    (r"\bimplemented_by\b", "implemented_by"),
    (r"Lean\.ofReduceBool", "Lean.ofReduceBool"),
    (r"Lean\.trustCompiler", "Lean.trustCompiler"),
    (r"\brun_cmd\b", "run_cmd"),
    (r"\belab\b", "elab"),
    (r"\bmacro\b", "macro"),
)


def strip_lean_comments_preserving_lines(code: str) -> str:
    """Strips Lean /- ... -/ block comments (preserving newlines) and -- line comments."""
    if not code:
        return ""
    no_block = re.sub(
        r"/-.*?-/",
        lambda m: "".join("\n" if ch == "\n" else " " for ch in m.group(0)),
        code,
        flags=re.DOTALL,
    )
    return "\n".join(re.sub(r"--.*$", "", ln) for ln in no_block.splitlines())


def contains_lean_sorry_or_admit(code: str) -> bool:
    """Returns True if comment-stripped Lean code contains sorry, sorryAx, or admit."""
    clean = strip_lean_comments_preserving_lines(code or "")
    return bool(re.search(r"\b(?:sorry|sorryAx|admit)\b", clean))


def extract_lean_compiler_errors(raw_output: str, max_chars: int = 2500) -> str:
    """Extracts actual Lean error/warning diagnostic lines, stripping verbose LEAN_PATH traces."""
    txt = (raw_output or "").strip()
    if not txt:
        return ""
    lines = txt.splitlines()
    kept: list[str] = []
    in_diag = False
    for ln in lines:
        s = ln.strip()
        if s.startswith("trace:"):
            in_diag = False
            continue
        if s.startswith(("✖ [", "✔ [", "⚠ [")):
            if "Building " in s or "Built " in s:
                kept.append(s)
            in_diag = False
            continue
        if re.search(r":\d+:\d+:\s*(?:error|warning|info):|\b(?:error|warning)\s*:", ln, re.IGNORECASE):
            in_diag = True
            kept.append(ln)
        elif in_diag:
            kept.append(ln)
    filtered = "\n".join(kept).strip()
    if not filtered:
        non_trace = [ln for ln in lines if not ln.strip().startswith("trace:")]
        filtered = "\n".join(non_trace).strip() or txt
    if len(filtered) > max_chars:
        return filtered[:max_chars] + "\n...[truncated]"
    return filtered


def extract_lean_theorem_names(lean_code: str) -> list[str]:
    """Extracts fully-qualified theorem/lemma names respecting namespace/section blocks."""
    clean = strip_lean_comments_preserving_lines(lean_code or "")
    ns_stack: list[tuple[str, list[str]]] = []
    out: list[str] = []

    for raw_ln in clean.splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue
        m_ns = re.match(r"^namespace\s+([A-Za-z_][A-Za-z0-9_.']*)\b", ln)
        if m_ns:
            parts = [p for p in m_ns.group(1).split(".") if p]
            ns_stack.append(("namespace", parts))
            continue
        if re.match(r"^section(?:\s+[A-Za-z_][A-Za-z0-9_.']*)?\b", ln):
            ns_stack.append(("section", []))
            continue
        m_end = re.match(r"^end(?:\s+([A-Za-z_][A-Za-z0-9_.']*))?\b", ln)
        if m_end and ns_stack:
            end_target = m_end.group(1) or ""
            if end_target:
                end_parts = [p for p in end_target.split(".") if p]
                kind, parts = ns_stack[-1]
                if kind == "namespace" and parts == end_parts:
                    ns_stack.pop()
                elif kind == "namespace" and len(parts) > len(end_parts) and parts[-len(end_parts):] == end_parts:
                    ns_stack[-1] = ("namespace", parts[:-len(end_parts)])
                elif kind == "section":
                    ns_stack.pop()
            else:
                ns_stack.pop()
            continue

        m_thm = re.match(
            r"^(?:(?:private|protected|noncomputable|local|scoped|attribute\s*\[[^\]]*\])\s+)*"
            r"(?:theorem|lemma)\s+([A-Za-z_][A-Za-z0-9_'.]*)\b",
            ln,
        )
        if m_thm:
            name = m_thm.group(1).strip()
            prefix_parts: list[str] = []
            for kind, parts in ns_stack:
                if kind == "namespace":
                    prefix_parts.extend(parts)
            full_name = ".".join(prefix_parts + [name]) if prefix_parts else name
            if full_name not in out:
                out.append(full_name)
    return out


def build_axiom_audit_commands(lean_code: str) -> tuple[list[str], str]:
    """Builds `#print axioms _root_.<thm>` commands for every declared theorem/lemma."""
    thms = extract_lean_theorem_names(lean_code)
    cmds = "\n".join(f"#print axioms _root_.{t}" for t in thms)
    return thms, cmds


def verify_kernel_axiom_output(
    lean_output: str,
    expected_theorems: list[str],
    allowed_axioms: frozenset[str] = KERNEL_ALLOWED_AXIOMS,
) -> tuple[bool, list[str], str]:
    """Verifies Lean kernel `#print axioms` output against strict core axiom whitelist."""
    txt = lean_output or ""
    reported: dict[str, set[str]] = {}
    for m in re.finditer(r"'([^']+)'\s+does not depend on any axioms", txt):
        reported[m.group(1).strip()] = set()
    for m in re.finditer(r"'([^']+)'\s+depends on axioms:\s*\[([^\]]*)\]", txt, flags=re.DOTALL):
        name = m.group(1).strip()
        axs = {
            tok.strip().strip("'\"")
            for tok in re.split(r"[,\s]+", m.group(2).strip())
            if tok.strip()
        }
        reported[name] = axs

    if not expected_theorems:
        return False, [], "REJECT_NO_THEOREM_DECL: No theorem or lemma declaration found for kernel axiom audit."

    missing: list[str] = []
    unauthorized: set[str] = set()
    for exp in expected_theorems:
        matched_keys = [
            rk for rk in reported
            if rk == exp or rk.endswith("." + exp)
        ]
        if not matched_keys:
            missing.append(exp)
            continue
        for mk in matched_keys:
            for ax in reported[mk]:
                if ax not in allowed_axioms:
                    unauthorized.add(ax)

    if unauthorized:
        unauth_list = sorted(unauthorized)
        return False, unauth_list, f"REJECT_UNAUTHORIZED_AXIOMS: {unauth_list}"
    if missing:
        return False, [], f"REJECT_MISSING_KERNEL_AXIOM_AUDIT: {missing}"
    return True, [], "KERNEL_AXIOMS_OK"


def verify_lean_formalization(
    formal_code: str,
    used_axioms: list[str] | None = None,
    allowed_axioms: set[str] | None = None,
) -> tuple[bool, str]:
    """STATİK denetim: Lean 4 formal kodunun metin seviyesinde kuralları.

    GLM audit F2.2: Bu fonksiyon ÇEKİRDEK ÇALIŞTIRMAZ. Önceki mesaj
    ("kernel-check passed") yanlış beyandı; statik denetim ile kernel-check
    artık açıkça ayrılır. Kernel onayı için verify_in_lean4 zorunludur.
    """
    if not formal_code or not formal_code.strip():
        return False, "Boş veya eksik Lean 4 kodu."

    clean = strip_lean_comments_preserving_lines(formal_code)

    # 1. sorry / sorryAx / admit denetimi
    if re.search(r"\b(?:sorry|sorryAx|admit)\b", clean):
        return False, "İspatta tamamlanmamış adımlar ('sorry' / 'admit' / 'sorryAx') tespit edildi."

    # 2. Yasaklı kernel-dışı veya meta yapılar
    for pat, label in _FORBIDDEN_LEAN_PATTERNS:
        if re.search(pat, clean):
            return False, f"İzinsiz/kernel-dışı Lean 4 yapısı tespit edildi: {label}"

    # 3. Aksiyom denetimi (private/protected/local/scoped/noncomputable dahil)
    allowed = allowed_axioms or ALLOWED_LEAN_AXIOMS
    custom_axiom_matches = re.findall(
        r"(?:^|[;\n])\s*(?:(?:private|protected|local|scoped|noncomputable|attribute\s*\[[^\]]*\])\s+)*axiom\s+([A-Za-z0-9_.']+)",
        clean,
    )
    all_axioms = set(custom_axiom_matches)
    if used_axioms:
        all_axioms.update(used_axioms)

    disallowed = [ax for ax in all_axioms if ax not in allowed]
    if disallowed:
        return (
            False,
            f"İzinsiz özel aksiyomlar tespit edildi: {disallowed}. İzin verilenler: {sorted(allowed)}",
        )

    return True, (
        "Statik denetim geçti (sorry/aksiyom kuralları). DİKKAT: çekirdek henüz "
        "ÇALIŞTIRILMADI — kernel onayı için verify_in_lean4 zorunludur."
    )


class FormalVerificationGate:
    """Nihai Çözüm Adayları için Lean 4 / Isabelle Doğrulama Kapısı."""

    def __init__(self, event_bus: EventBus, lean_bin_path: str | None = None) -> None:
        self.event_bus = event_bus
        self.lean_bin = lean_bin_path or os.environ.get("LEAN_BIN", shutil.which("lean") or "lean")
        self._subscribe_to_bus()

    def _subscribe_to_bus(self) -> None:
        """Yalnızca FULL_SOLUTION_CANDIDATE olayını dinler."""
        self.event_bus.subscribe(
            EventType.FULL_SOLUTION_CANDIDATE,
            self.on_full_solution_candidate,
        )

    def on_full_solution_candidate(self, event: Event) -> Event:
        """FULL_SOLUTION_CANDIDATE geldiğinde formal derleyiciyi çalıştırır."""
        proof_chain = event.payload.get("proof_chain", [])
        formal_code = event.payload.get("formal_code", "")
        used_axioms = event.payload.get("used_axioms")

        logger.info("Nihai aday formal kapıya ulaştı: %s", proof_chain)
        result = self.verify_in_lean4(formal_code, proof_chain, used_axioms=used_axioms)

        if result["passed"]:
            logger.info("LEAN 4 KERNEL-CHECK GEÇTİ! Nihai aday raporu hazırlanıyor.")
            out_event = Event(
                event_type=EventType.KERNEL_CHECK_PASSED,
                emitter="FORMAL_VERIFICATION_GATE",
                payload={
                    "proof_chain": proof_chain,
                    "lean_output": result["output"],
                    "candidate_report": self.generate_human_candidate_report(proof_chain, result["output"]),
                    "ready_for_human_review": True,
                },
            )
        else:
            logger.warning("LEAN 4 KERNEL-CHECK REDDETTİ: %s", result["output"])
            out_event = Event(
                event_type=EventType.KERNEL_CHECK_FAILED,
                emitter="FORMAL_VERIFICATION_GATE",
                payload={
                    "proof_chain": proof_chain,
                    "error": result["output"],
                    "ready_for_human_review": False,
                },
            )

        self.event_bus.publish(out_event)
        return out_event

    def verify_in_lean4(
        self,
        formal_code: str,
        proof_chain: list[str] | None = None,
        used_axioms: list[str] | None = None,
    ) -> dict[str, Any]:
        """Lean 4 çekirdek kontrolü — FAIR-CLOSED.

        GLM audit F2.2: önceki sürüm fail-open'dı:
          - boş kod için vacuous 'theorem ... := by trivial' şablonu üretip GEÇİYORDU,
          - lean ikilisi yoksa / timeout alırsa 'passed: True' dönüyordu (simülasyon).
        Artık: çekirdek GERÇEKTEN çalışıp returncode 0 vermedikçe passed=True YOK.
        Aletin çalışmaması = başarısızlık (INCONCLUSIVE), asla başarı DEĞİL.
        """
        # 1. Boş kod → şablon UYDURMA (vacuous teorem üretimi kaldırıldı)
        if not formal_code or not formal_code.strip():
            return {
                "passed": False,
                "output": "INCONCLUSIVE: boş formal kod — kernel çalıştırılacak ispat yok.",
            }

        # 2. Katı statik kurallar (sorry / aksiyom izin listesi)
        passed, msg = verify_lean_formalization(formal_code, used_axioms=used_axioms)
        if not passed:
            return {"passed": False, "output": msg}

        # 3. Çekirdeği GERÇEKTEN çalıştır
        if not (shutil.which(self.lean_bin) or Path(self.lean_bin).exists()):
            return {
                "passed": False,
                "output": (
                    f"INCONCLUSIVE: Lean 4 ikilisi bulunamadı ({self.lean_bin}). "
                    "Kernel çalıştırılmadan VERIFIED üretilemez (INV-01, fail-closed)."
                ),
            }
        try:
            proc = subprocess.run(
                [self.lean_bin, "--stdin"],
                input=formal_code.encode("utf-8"),
                capture_output=True,
                timeout=30,
            )
        except Exception as e:
            # Timeout / çalıştırma hatası: FAIR-CLOSED — simülasyona düşmek YOK.
            return {
                "passed": False,
                "output": f"INCONCLUSIVE: Lean 4 yürütülemedi ({type(e).__name__}: {e}).",
            }

        if proc.returncode == 0:
            return {"passed": True, "output": proc.stdout.decode("utf-8")}
        return {"passed": False, "output": proc.stderr.decode("utf-8")}

    def generate_human_candidate_report(self, proof_chain: list[str], kernel_output: str) -> str:
        """İnsan matematikçiler ve hakem kurulları için Nihai Aday Raporu."""
        return f"""================================================================================
REINMANN OTONOM MATEMATİKSEL ARAŞTIRMA SİSTEMİ
NİHAİ ÇÖZÜM ADAYI RAPORU (HUMAN REVIEW READY)
================================================================================
İspat Zinciri: {' -> '.join(proof_chain)}
Biçimsel Çekirdek: Lean 4 / Mathlib Doğrulandı
Çekirdek Çıktısı: {kernel_output}

Statü: İnsan İncelemesine ve Hakem Kuruluna Sunulmaya Hazır.
================================================================================
"""
