"""
src/reinmann/intake/__init__.py — Inbox dosya inceleme ve bulten yayinlama.

Bu alt paket MIMARI KORUMASI ALTINDA bir yeni yuzeydir:
  src/reinmann/core/, graph/, verify/, catalog/ ve llm/registry.py
  dosyalarina DOKUNMAZ; yalnizca onlari SALT-OKUNUR bagimlilik olarak
  kullanir (ve hicbirini import etmez).

INV-01 KURALI (bu modulun en onemli kısıtı):
  Inceleme bir DOGRULAMA degildir. Burada uretilen hicbir sonuc
  "VERIFIED" veya "PROVEN" olarak isaretlenemez. Her rapor zorunlu olarak
      epistemic_status    = "UNVERIFIED_INTAKE_NOTE"
      requires_oracle_check = True
  tasir. Gercek dogrulama yolu tek olarak Lean4 cekirdegi / sertifikal CAS
  oracle'idir (verify/certificate.py -> PROMOTABLE_SCOPES).

GIRIS NOKTASI: scripts/run_inbox_bulletin.py
"""
from __future__ import annotations

from .service import (
    ALLOWED_SUFFIXES,
    DISCLAIMER,
    EPISTEMIC_STATUS,
    inspect_file,
    publish_bulletin,
    scan_pending_files,
)

__all__ = [
    "ALLOWED_SUFFIXES",
    "DISCLAIMER",
    "EPISTEMIC_STATUS",
    "inspect_file",
    "publish_bulletin",
    "scan_pending_files",
]