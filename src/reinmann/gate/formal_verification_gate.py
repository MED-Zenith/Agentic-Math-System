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

    # 1. sorry / sorryAx denetimi
    if "sorry" in formal_code or "sorryAx" in formal_code:
        return False, "İspatta tamamlanmamış adımlar ('sorry' / 'sorryAx') tespit edildi."

    # 2. Aksiyom denetimi — GLM audit: satır sonuyla biten 'axiom' bildirimlerini
    # yakalayan geliştirilmiş desen ('; axiom evil' artık kaçamaz)
    import re
    allowed = allowed_axioms or ALLOWED_LEAN_AXIOMS
    custom_axiom_matches = re.findall(
        r"(?:^|[;\n])\s*axiom\s+([A-Za-z0-9_.]+)", formal_code)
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
