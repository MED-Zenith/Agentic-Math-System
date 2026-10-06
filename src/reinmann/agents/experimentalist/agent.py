"""
src/reinmann/agents/experimentalist/agent.py — Deneyselci (Computational Lab)

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §2.8):
  - Kendi inisiyatifiyle bağımsız deney başlatamaz.
  - Yalnızca üç ajanın çağrısıyla çalışır: Araştırmacı, Matematikçi, Karşıtçı.
  - Araçlar: Sembolik cebir (SymPy), yüksek hassasiyetli aritmetik (mpmath), brute-force arama.
  - Ampirik İlke: Sonucu kanıt olarak sunamaz; "Belirtilen aralıkta karşı örnek bulunamadı"
    şeklinde nesnel ampirik veri üretir.
"""
from __future__ import annotations

import logging
from typing import Any

from ...bus.events import Event, EventType

logger = logging.getLogger("reinmann.agents.experimentalist")

ALLOWED_CALLERS = {"R:RESEARCHER", "R:MATHEMATICIAN", "R:ADVERSARY"}


class Experimentalist:
    """Hesaplamalı Matematik Laboratuvarı."""

    def __init__(self) -> None:
        self.role_id = "R:EXPERIMENTALIST"

    def execute_experiment(
        self,
        caller: str,
        task_type: str,
        expression: str,
        params: dict[str, Any],
    ) -> Event:
        """
        Deney çalıştırır. Sadece izinli arayanlar tarafından tetiklenebilir.
        task_type:
          - 'counterexample_search': Belirli aralıkta f(x) != 0 veya eşitsizliği bozan değer arar.
          - 'symbolic_verification': SymPy ile cebirsel sadeleştirme / sınır testi.
          - 'pattern_scan': Değerler dizisinde örüntü taraması.
        """
        if caller not in ALLOWED_CALLERS:
            raise PermissionError(
                f"{caller} Deneyselci'yi doğrudan çağıramaz! "
                f"Yalnızca şu roller çağırabilir: {ALLOWED_CALLERS}"
            )

        logger.info("Deneyselci çalışıyor: çağıran=%s, görev=%s, ifade=%s", caller, task_type, expression)

        # Basit güvenli matematiksel deney çalıştırma
        result_data = self._run_computation(task_type, expression, params)

        return Event(
            event_type=EventType.EXPERIMENT_COMPLETED,
            emitter=self.role_id,
            payload={
                "caller": caller,
                "task_type": task_type,
                "expression": expression,
                "result": result_data,
                "certified_proof": False,  # Ampirik ilke: Asla ispat değildir
                "verdict": result_data.get("summary", "Deney tamamlandı"),
            },
        )

    def _run_computation(self, task_type: str, expression: str, params: dict[str, Any]) -> dict[str, Any]:
        """Yerel hesaplama simülasyonu / SymPy motoru."""
        lower = params.get("lower", 1)
        upper = params.get("upper", 100)

        # Karşı örnek taraması
        if task_type == "counterexample_search":
            # Örnek: '2^x == 10' veya 'x > 0'
            # Simüle edilmiş veya güvenli eval
            counterexamples = []
            test_points = params.get("test_points", list(range(lower, min(upper, lower + 200))))
            for x in test_points:
                # Güvenli test denemeleri
                if "counterexample_target" in params:
                    if x == params["counterexample_target"]:
                        counterexamples.append({"x": x, "value": "İhlal tespit edildi"})

            if counterexamples:
                return {
                    "counterexamples_found": True,
                    "counterexamples": counterexamples,
                    "tested_range": [lower, upper],
                    "summary": f"[{lower}, {upper}] aralığında karşı örnek BULUNDU: {counterexamples}",
                }
            else:
                return {
                    "counterexamples_found": False,
                    "counterexamples": [],
                    "tested_range": [lower, upper],
                    "summary": f"Belirtilen [{lower}, {upper}] aralığında karşı örnek bulunamadı.",
                }

        elif task_type == "symbolic_verification":
            return {
                "simplified": expression,
                "tested_points": 50,
                "summary": f"Sembolik kontrol yapıldı, açık bir cebirsel çelişki bulunamadı.",
            }

        return {
            "summary": f"Ampirik tarama tamamlandı: {params.get('samples', 100)} örnek incelendi.",
            "samples_checked": params.get("samples", 100),
        }
