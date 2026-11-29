"""
providers/fallback.py — birincil + yedek model saricisi.

NEDEN: Kaggle TPU v5e-8 oturumu yenilenirken Cloudflare Quick Tunnel da
duser; rol durmasin diye API yedegine (glm-5.3 / nemotron-550b) gecilir.

TETIKLER (yalnizca baglanti katmani hatalari — icerik hatasi YEDEKLEMEZ):
  - ConnectionError / TimeoutError / urllib.error.URLError
  - HTTP 502 Bad Gateway
  - Saglayicinin yuttugu REFUSED hatalari (orn. OllamaModel "sunucu: ...")

INV-13 (PROVENANCE)
  Yedek devreye girdiginde `.family` ve `.model_id` FIILEN cevap veren
  modelin degerlerine guncellenir; basarili yanitlarin `notes` alanina
  "FALLBACK primary=... active=..." eklenir. Zarf kurucu katman bu
  sayede birincil TPU adini degil, gercek ureticiyi yazar.
"""
from __future__ import annotations

import threading
import urllib.error

from ...core.response import ParseStatus

__all__ = ["FallbackModel"]

# Baglanti hatasi sayilan REFUSED metinleri (saglayici istisnayi yutmussa)
_UNREACHABLE_HINTS = ("sunucu", "502", "bad gateway", "timed out",
                      "connection", "unreachable", "http error 5",
                      "api hatasi", "error code: 400", "error code: 403", "error code: 404", "error code: 413", "error code: 429",
                      "error code: 503", "error code: 504", "retired",
                      "no endpoints", "overloaded")


class FallbackModel:
    """Birincil model ulasilmazsa yedek modele gecen sarici.

    llm/base.py sozlesmesini uygular: health() ve generate(Request).
    """

    def __init__(self, primary, secondary,
                 primary_slot: str = "", secondary_slot: str = ""):
        self.primary = primary
        self.secondary = secondary
        self.primary_slot = primary_slot
        self.secondary_slot = secondary_slot
        self.fallback_count = 0
        self.last_switch_reason: str | None = None
        self._lock = threading.RLock()

    # ---------------------------------------------------------- ozellikler
    @property
    def family(self) -> str:
        """INV-13: FIILEN aktif olan modelin ailesi."""
        with self._lock:
            sw = self.last_switch_reason
        return getattr(self.secondary if sw else self.primary, "family", "unknown")

    @property
    def model_id(self) -> str:
        with self._lock:
            sw = self.last_switch_reason
        return getattr(self.secondary if sw else self.primary, "model_id", "unknown")

    def health(self) -> dict:
        h = dict(self.primary.health())
        sec_health = None
        if self.secondary is not None:
            try:
                sec_health = self.secondary.health()
            except Exception as exc:
                sec_health = {"ok": False, "error": str(exc)}
        with self._lock:
            h["fallback_slot"] = self.secondary_slot
            h["fallback_count"] = self.fallback_count
            h["last_switch_reason"] = self.last_switch_reason
        if sec_health is not None:
            h["secondary_health"] = sec_health
        return h

    # --------------------------------------------------------------- uretim
    @staticmethod
    def _looks_unreachable(ex) -> bool:
        if ex.status != ParseStatus.REFUSED:
            return False
        err = (ex.error or "").lower()
        return any(h in err for h in _UNREACHABLE_HINTS)

    def generate(self, req):
        """Once birincil; baglanti hatasinda yedek. Icerik hatalari
        (TRUNCATED, SCHEMA_INVALID) YEDEGE GITMEZ — onlar ajan katmaninin
        retry politikasina aittir."""
        try:
            ex, usage = self.primary.generate(req)
        except (ConnectionError, TimeoutError, urllib.error.URLError) as exc:
            return self._use_secondary(req, f"{type(exc).__name__}: {exc}")
        if self._looks_unreachable(ex):
            return self._use_secondary(req, ex.error or "REFUSED")
        # Birincil saglikli calistiysa yedek isareti temizlenir
        with self._lock:
            if self.last_switch_reason:
                self.last_switch_reason = None
        return ex, usage

    def _use_secondary(self, req, reason: str):
        if self.secondary is None:
            from ...core.response import Extracted
            from ..base import Usage
            return Extracted(ParseStatus.REFUSED,
                             error=f"birincil ulasilmaz + yedek yok: {reason}"), \
                Usage()
        with self._lock:
            self.fallback_count += 1
            self.last_switch_reason = reason
        ex, usage = self.secondary.generate(req)
        ex.notes.append(
            f"FALLBACK primary={self.primary_slot} active={self.secondary_slot} "
            f"reason={reason[:120]}")
        return ex, usage
