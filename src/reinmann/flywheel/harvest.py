"""
src/reinmann/flywheel/harvest.py — Özellik 3: Öz-Gelişim Döngüsü (MİMARİ YER TUTUCU)

Bu sınıf şu an yalnızca arayüz sözleşmesini tanımlar; eğitim/hasat mantığı
bilinçli olarak UYGULANMAMIŞTIR. Çağrılar NotImplementedError fırlatır ki
sessizce "çalışıyormuş gibi" görünmesin (Gerçeklik > Nezaket).
"""
from __future__ import annotations

from typing import Any


class HarvestLayer:
    """FAZ 2 — Bellek ve Yeni Matematik kararlı çalıştıktan sonra uygulanacak."""

    IMPLEMENTED = False
    SOURCE_LAYERS = ("MEM-POS", "MEM-NEG")

    def __init__(self, memory_store: Any = None) -> None:
        self.memory_store = memory_store

    def extract_positive_pairs(self) -> Any:
        raise NotImplementedError("Faz 2'de aktifleşecek")

    def extract_dpo_pairs(self) -> Any:
        raise NotImplementedError("Faz 2'de aktifleşecek")

    def harvest(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError("Faz 2'de aktifleşecek")

