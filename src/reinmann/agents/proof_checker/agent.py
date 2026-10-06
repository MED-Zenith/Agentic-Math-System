"""proof_checker.py — Lean cekirdegini GERCEKTEN calistiran servis.

NEDEN AYRI MODUL
  INV-01: S:KERNEL_CHECKED yalnizca ve yalnizca PROOF_CHECKER
  tarafindan E:KernelCheckPassed ile yazilir. Bu modul o TEK
  yoldur. Matematikci de, orkestrator de, panel de bu yola
  GIREMEZ — roller semasi (Event.validate) zaten reddeder.

BU NE YAPAR
  1) Bir .lean dosyasi alir (veya N:PROOF paketindeki koddan uretir)
  2) Lean cekirdegini calistirir  (lake env lean <dosya>)
  3) Cikti KANITLANIRSA  -> E:KernelCheckPassed
     Cikti RETDEDILIRSE   -> E:KernelCheckFailed
  4) Kanitin OZETI cekirdekten ALINIR; ajan UYDURMAZ.

NEDEN CIKTI KISA TUTULUR
  Lean'in hata ciktisi binlerce satir olabilir. Olay zarfina
  tamamini koymak logu patlatir ve onemli satiri gizler. Bu
  yuzden: ilk N satir + satir SAYISI + ilk gercek hata satiri.
  Ozet uretilirken kirpilma oldugunu ACIKÇA yazilir (INV-13:
  eksik provenance ile olay olusmaz — burada kirpma bir gizleme
  degil, acikca isaretlenmis bir ozetlemedir).

CANLI ORNEK KENDISI
  check_file() bir .lean dosyasi dogrudan dogrular. proofs/
  altindaki *.lean dosyalari elle yazilmis GERCEK iddialardir;
  model ciktisi DEGILDIR. Boylece "sistem kendi iddiasini
  kanitliyor" ile "sistem KANITLAYAN BIR KODU kanitliyor"
  birbirine karismaz.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from reinmann.core.event import Event, EventError  # noqa: E402

# --- Lean altyapisi (tools/lean_check.py ile AYNI ortam) ----------------
# Bu degerler OLCULDU (elan 4.2.4 / Lean 4.34.1 / mathlib onbellegi).
ELAN_HOME = Path(os.environ.get("ELAN_HOME", r"F:\elan"))
MATHLIB = Path(os.environ.get("MATHLIB_DIR", r"F:\mathlib4"))
LAKE = ELAN_HOME / "bin" / "lake.exe"
LEAN = ELAN_HOME / "bin" / "lean.exe"
WORK = MATHLIB / "Test" / "Reinmann"

# Ozetleme sinirlari. Bunlar BIR KISIT DEGIL, kayit politikasidir.
MAX_LINES = 40              # panele gonderilen azami satir
TIMEOUT_S = int(os.environ.get("REINMANN_LEAN_TIMEOUT", "900"))


# NEDEN AYRIMI (KRITIK)
#   Lean'in ciktisi iki cesit REDDETMEYI icerir:
#     (a) "iddia yanlis"        -> GUVENLIK: cekirdek itiraz etti
#     (b) "arac yuklenemedi"    -> GUVEN YOK: iddia hakkinda HICBIR
#                                  sey bilinmiyor
#   Ikisi de exit=1 verir. Ayirmadan bir sistem, HATAYI
#   DOGRULUK sayar ve guven orani suni olarak yukselir.
#   OLCULEN HATA (2026-09-30): 'Mathlib.Tactic.Omega' mathlib'de
#   olmadigi icin CAN-W03 "reddedildi" gorunuyordu — oysa iddia
#   yanlislik yuzunden degil, IMPORT hatasi yuzunden reddedilmis
#   ti. Yani sistem bilmedigi bir seyi bilmis gibi gosteriyordu.
#
#   Bu yuzden her reddetme bir GEREKCE SINIFINA girer ve
#   yalnizca REFUTED sayilan bir ret "kanitlanmadi" der.
REFUTED = "REFUTED"              # cekirdek iddiaya itiraz etti
TOOLCHAIN = "TOOLCHAIN"          # import/olean/surum hatasi
TIMEOUT = "TIMEOUT"              # zaman asimdi
SYNTAX = "SYNTAX"                # kod ayristirilemedi (iddia yok)
UNAVAILABLE = "UNAVAILABLE"      # Lean hic kurulu degil / calismadi
UNKNOWN = "UNKNOWN"              # siniflanamadi — ASLA refuted sayilmaz

# Lean'in "bu iddia hakkinda karar veremem" dedigi desenler.
# Bunlar MATEMATIKSEL itiraz DEGILDIR.
_TOOLCHAIN_PAT = (
    "object file",            # 'object file ... not found'
    "unknown module",
    "cannot find package",
    "invalidolean",
    "no such file or directory",
    "not a valid",
    "invalid field",
    "package",
    "unknown identifier `_root__",
    "environment",
    "leanc",
    "version",
)


def classify(out: str, exit_code: int) -> str:
    """Lean ciktisini GEREKCE SINIFINA ayir.

    Kural: matematiksel itiraz desenleri ONCE bakilir. "unknown
    tactic" bir kod hatasidir (SYNTAX) — iddia yanlis demek
    degildir, ama tanimlanmamis da degildir; ayrica tutulur.
    """
    low = out.lower()
    if any(p in low for p in ("unknown tactic", "unknown parser",
                              "unexpected token", "syntax")):
        return SYNTAX
    if any(p in low for p in _TOOLCHAIN_PAT):
        return TOOLCHAIN
    if exit_code == -2:
        return TIMEOUT
    if "error" in low or "unsolved goals" in low or "could not prove" in low:
        return REFUTED
    if exit_code != 0:
        return UNKNOWN
    return UNKNOWN


@dataclass
class CheckResult:
    """Cekirdegin verdigi SONUC. Uydurulamaz: Lean'den gelir."""

    accepted: bool
    exit_code: int
    seconds: float
    stdout: str
    stderr: str
    lean_version: str = ""
    source_hash: str = ""
    file: str = ""
    # Panelde gosterilecek ozet (kirpilmis olabilir, isaretli)
    summary: str = ""
    n_lines: int = 0
    first_error: str = ""
    truncated: bool = False
    # Kanitlanmadigi durumda: sistem NEDEN durdu
    unavailable_reason: str = ""
    # NEDEN SINIFI — yukaridakaki ayrim. Bos = kabul edildi.
    reason: str = ""

    @property
    def refuted(self) -> bool:
        """Yalnizca cekirdegin ITIRAZ ETTIGI durum. Araç hatasi DEGIL."""
        return self.reason == REFUTED

    @property
    def verdict_is_trustworthy(self) -> bool:
        """Bu kosumdan guven cikarilabilir mi?

        Kullanilamayan bir cekirdekten 'reddedildi' cikarilamaz.
        Bu ozellik yanlislikle de dogru olabilir — yalniz
        reddetmeyi kanitlar, dogrulamayi DEGIL.
        """
        return self.accepted or self.refuted

    def as_payload(self) -> dict:
        """Olay zarfina girecek govde. KIRPMA ACIKCA ISARETLENIR."""
        return {
            "accepted": self.accepted,
            "exit_code": self.exit_code,
            "seconds": round(self.seconds, 2),
            "lean_version": self.lean_version,
            "source_hash": self.source_hash,
            "file": self.file,
            "summary": self.summary,
            "summary_truncated": self.truncated,
            "summary_lines_total": self.n_lines,
            "first_error": self.first_error,
            "reason": self.reason,
            "refuted": self.refuted,
            "verdict_trustworthy": self.verdict_is_trustworthy,
            "evidence_ref": f"lean:{self.file}#{self.source_hash[:12]}",
            "unavailable_reason": self.unavailable_reason,
        }


# ======================================================================
#  Lean yurutucusu
# ======================================================================
def lean_env() -> dict:
    e = os.environ.copy()
    e["ELAN_HOME"] = str(ELAN_HOME)
    e["PATH"] = str(ELAN_HOME / "bin") + os.pathsep + e.get("PATH", "")
    return e


def installed() -> tuple[bool, str]:
    """Lean altyapisi gercekten var mi? SURUM YAZDIRMAK KANIT DEGIL.

    Var olmak icin: lake calisiyor + mathlib onbellegi yuklu.
    (once surum yazdirmak yeterli sayiliyordu; olean yoksa
    import Nat bile basarisiz oluyordu — lean_check.py'de olculdu.)
    """
    if not LAKE.exists():
        return False, f"lake yok: {LAKE}"
    if not MATHLIB.is_dir():
        return False, f"mathlib yok: {MATHLIB}"
    n = sum(1 for _ in MATHLIB.rglob("*.olean"))
    if n < 1000:
        return False, (f"mathlib onbellegi eksik ({n} .olean). "
                       f"'lake exe cache get' calistir.")
    return True, f"{n} .olean"


@lru_cache(maxsize=1)
def lean_version() -> str:
    """Lean surumu. SURECEK ONCE olculur (os.environ degisebilir).

    OLCULEN GEREKSIZLIK: surum her kontrolde 2 kez soruluyordu
    (CheckResult + toolchain) ve her biri ayri bir surec baslatiyordu
    — 1.17 sn x 2. Tek cagriya indirildi. Surum bir kez degisir,
    bu yuzden onbellek guvenlidir; degisme ihtimali varsa
    lean_version.cache_clear() cagrilir.
    """
    try:
        r = subprocess.run([str(LEAN), "--version"], capture_output=True,
                           text=True, env=lean_env(), timeout=60)
        return (r.stdout or r.stderr or "").strip().splitlines()[-1][:120]
    except Exception as exc:  # noqa: BLE001
        return f"bilinmiyor ({type(exc).__name__})"


def check_source(src: str, name: str = "Anonim") -> CheckResult:
    """Lean kaynagini cekirdekten gecirir.

    Kabul KURALI: Lean'in cikti uretmemesi VE cikis kodunun 0 olmasi.
    "Hata yok" = kanitlandi. Ciktida varsa = reddedildi. Arada
    bir yorum yok: LLM'in yorumu bu sonuca KARIŞAMAZ.
    """
    ok, why = installed()
    t0 = time.perf_counter()
    if not ok:
        return CheckResult(
            accepted=False, exit_code=-1, seconds=0.0, stdout="",
            stderr="", unavailable_reason=why, reason=UNAVAILABLE,
            summary=f"CEKIRDEK KULLANILAMIYOR: {why}")

    WORK.mkdir(parents=True, exist_ok=True)
    fn = f"{name}.lean"
    path = WORK / fn
    path.write_text(src, encoding="utf-8")
    h = hashlib.sha256(src.encode("utf-8")).hexdigest()

    try:
        r = subprocess.run(
            [str(LAKE), "env", "lean", f"Test/Reinmann/{fn}"],
            capture_output=True, text=True, env=lean_env(),
            cwd=str(MATHLIB), timeout=TIMEOUT_S)
        code, out = r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()
    except subprocess.TimeoutExpired:
        return CheckResult(
            accepted=False, exit_code=-2, seconds=time.perf_counter() - t0,
            stdout="", stderr="", source_hash=h, file=fn,
            unavailable_reason=f"zaman asimi ({TIMEOUT_S} sn)",
            reason=TIMEOUT, summary=f"ZAMAN ASIMI: {TIMEOUT_S} sn")

    el = time.perf_counter() - t0
    lines = [ln for ln in out.splitlines() if ln.strip()]
    accepted = (code == 0 and not lines)
    reason = "" if accepted else classify(out, code)
    first_err = ""
    for ln in lines:
        if "error" in ln.lower():
            first_err = ln.strip()[:300]
            break
    if not first_err and lines:
        first_err = lines[0].strip()[:300]

    return CheckResult(
        accepted=accepted,
        exit_code=code,
        seconds=el,
        stdout=r.stdout or "",
        stderr=r.stderr or "",
        lean_version=lean_version(),
        source_hash=h,
        file=fn,
        summary="\n".join(lines[:MAX_LINES]),
        n_lines=len(lines),
        first_error=first_err,
        truncated=len(lines) > MAX_LINES,
        reason=reason,
        # Kabul edilmediyse NEDEN yazilir. "Basarisiz" demek
        # tanim degildir; cekirdegin itirazi kopyalanir.
        unavailable_reason="" if accepted else (
            first_err or f"exit={code} ({reason})"),
    )


# ======================================================================
#  PROOF_CHECKER — S:KERNEL_CHECKED'in TEK yazma yolu
# ======================================================================
class ProofChecker:
    """E:KernelCheckPassed / E:KernelCheckFailed ureten TEK varlik.

    Kurallar (ihlal edilirse olay OLUSMAZ, EventError yukselir):
      - kanitlanmadan Passed YAZILMAZ
      - cekirdek calismiyorsa Passed YAZILMAZ (yokluk=basari degildir)
      - kanit reddedildiyse Passed YAZILMAZ
    """

    ROLE = "PROOF_CHECKER"

    def __init__(self, agent_id: str = "PC-0001") -> None:
        self.agent_id = agent_id
        self.run_count = 0
        self.passed = 0
        self.failed = 0          # cekirdek ITIRAZ ETTI
        self.unavailable = 0     # cekirdek KARAR VEREMEDI
        self.by_reason: dict = {}

    # ------------------------------------------------------------------
    def check(self, src: str, aggregate_id: str, *,
              aggregate_version: int, correlation_id: str,
              causation_id: str | None = None,
              model_family: str = "deterministik",
              toolchain: str | None = None) -> tuple[Event, CheckResult]:
        """Lean'i calistirir ve SONUCUNU temsil eden tek olay dondurur.

        aggregate_version KATLANMASI GEREKIR: fold.py surum
        atlamayi olum mektubuna cevirir. Bunu burada yapmak,
        cagrinin nereden gelmedigi bilinmese bile dogru
        surumu uretir.
        """
        self.run_count += 1
        tc = toolchain or f"lean:{lean_version()[:40]}"
        res = check_source(src, name=aggregate_id.replace(":", "_")
                           .replace("#", "_"))
        etype = "E:KernelCheckPassed" if res.accepted else "E:KernelCheckFailed"
        if res.reason:
            self.by_reason[res.reason] = self.by_reason.get(res.reason, 0) + 1
        if res.accepted:
            self.passed += 1
        elif res.refuted:
            # Yalnizca cekirdegin ITIRAZI "basarisiz iddia" sayilir.
            # Import/surum/zaman hatalari iddia hakkinda bilgi
            # VERMEZ; onlar ayri sayilir.
            self.failed += 1
        else:
            self.unavailable += 1

        ev = Event(
            event_type=etype,
            aggregate_id=aggregate_id,
            aggregate_version=aggregate_version,
            actor_role=self.ROLE,
            actor_agent_id=self.agent_id,
            model_family=model_family,
            sampling_seed=0,
            sampling_temperature=0.0,
            prompt_hash=res.source_hash[:16] or "0" * 16,
            toolchain=tc,
            correlation_id=correlation_id,
            causation_id=causation_id,
            payload=res.as_payload(),
        )
        return ev, res

    # ------------------------------------------------------------------
    def stats(self) -> dict:
        """Olculebilir durum. K:kernel_check_rate icin gereklidir.

        denominator SADECE cekirdegin karar verdigi kosulardir
        (passed + refuted). Arac hatalari (import/surum/zaman)
        sayiciya GIRMEZ. Yoksa aleti kapaliyken oran suni
        olarak duser ya da tersi; hangisi olursa olsun sistem
        calismiyorken bir oran yayinlamis olur.

        by_reason acikca raporlanir: "bilmedigimiz kac kosu
        vardi" sorusu saklanmaz.
        """
        checked = self.passed + self.failed
        return {
            "runs": self.run_count,
            "passed": self.passed,
            "refuted": self.failed,
            "undecided": self.unavailable,
            "by_reason": dict(sorted(self.by_reason.items())),
            "kernel_check_rate": (self.passed / checked) if checked else None,
            "_not": "undecided = cekirdek karar veremedi (arac hatasi). "
                    "Bunlar ne kanit ne ret sayilir.",
        }


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ok, why = installed()
    print("Lean:", why)
    pc = ProofChecker()
    if not ok:
        print("\nCekirdek kullanilamiyor -> PROOF_CHECKER devre disi.")
        raise SystemExit(1)
    src = ("import Mathlib.Tactic.Ring\n"
           "theorem t : 2 + 2 = 4 := by norm_num\n")
    ev, res = pc.check(src, "N-SMOKE#S1", aggregate_version=1,
                       correlation_id="C-SMOKE")
    print(f"\nakp: {res.accepted}  exit={res.exit_code}  "
          f"{res.seconds:.1f} sn  {ev.event_type}")
    print("stats:", json.dumps(pc.stats(), ensure_ascii=False))
