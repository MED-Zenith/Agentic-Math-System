"""
scripts/pvsnp_env_doctor.py — P vs NP Araştırma Ortamı Teşhis Aracı

Kullanım:
  python scripts/pvsnp_env_doctor.py
  python scripts/pvsnp_env_doctor.py --json
  python scripts/pvsnp_env_doctor.py --skip-network
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from reinmann.verify.p_vs_np_env import run_pvsnp_env_doctor


def print_human_report(report: dict) -> None:
    print("REINMANN P vs NP Arastirma Ortami Teshis Raporu")
    print("=" * 68)
    print(f"  Durum        : {report['status']} (ok={report['ok']})")
    print(f"  Python       : {report['python']}")

    print("\n  [1] Temel & Dogrulama Paketleri:")
    for name, info in report["core_packages"].items():
        mark = "OK " if info["ok"] else "ERR"
        print(f"    [{mark}] {name:<10} {info.get('version') or info.get('error')}")

    print("\n  [2] P vs NP Cozucu Yigini & Mikro Kontroller:")
    for name, info in report["solver_packages"].items():
        mark = "OK " if info["ok"] else "ERR"
        print(f"    [{mark}] {name:<10} {info.get('version') or info.get('error')}")
    print(f"    Mikro Testler: {report['solver_micro_checks']}")

    lean = report["lean4"]
    print("\n  [3] Lean 4 & Mathlib4:")
    print(f"    Binary       : {lean.get('lean_binary')} ({lean.get('lean_version', 'N/A')})")
    print(f"    Mathlib4     : exists={lean.get('mathlib_dir_exists')}")
    print(f"    PvsNP.lean   : exists={lean.get('pvsnp_lean_exists')}, kernel_verified={lean.get('kernel_verified')} (exit={lean.get('exit_code')})")

    or_i = report["openrouter"]
    print("\n  [4] OpenRouter Sifir-Maliyet Kilidi:")
    print(f"    Ucretli Blok : {or_i['paid_model_blocked_in_code']} | Tum Aktif Slotlar Ucretsiz: {or_i['all_active_openrouter_slots_free']} ({or_i['active_openrouter_slots']} slot)")
    print(f"    API Anahtari : OPENROUTER={or_i['openrouter_api_key_set']} | NVIDIA={or_i['nvidia_api_key_set']}")
    if or_i["network_checked"]:
        print(f"    Canli Slotlar: {or_i.get('slot_availability')} (katalog={or_i.get('total_catalog_models')}, :free={or_i.get('live_free_models_count')})")

    bg = report["barrier_gate"]
    print("\n  [5] Karmaşıklık Bariyer Kapısı & Negatif Kontroller:")
    print(f"    Sertifika    : valid={bg['barrier_certificate_valid']} | NC-17..22={bg['nc_passed']}/{bg['nc_total']} | P!=NP_yeterli={bg['is_sufficient_for_p_neq_np']}")

    kb = report["knowledge_base"]
    db = report["databases"]
    print("\n  [6] Bilgi Tabani & SQLite Kataloglari:")
    print(f"    KB           : {kb['total_entries']} kayit ({kb['by_source']})")
    print(f"    Katalog DB   : exists={db.get('knowledge_catalog_exists')}, PVSNP_claims={db.get('pvsnp_claims', 0)}, verified_attempts={db.get('pvsnp_verified_attempts', 0)}")
    print(f"    Open Gaps DB : exists={db.get('open_gaps_exists')}, rows={db.get('open_gaps_rows', 0)}")

    if report["advisories"]:
        print("\n  [!] Calisma Alani Notlari / Uyarilar:")
        for adv in report["advisories"]:
            print(f"    - {adv}")

    if report["critical_failures"]:
        print("\n  [X] Kritik Hatalar:")
        for err in report["critical_failures"]:
            print(f"    - {err}")

    print("=" * 68)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="REINMANN P vs NP Ortam Doktoru")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Ham JSON cikti yazdir")
    parser.add_argument("--skip-network", action="store_true", help="Canli OpenRouter ag kontrolunu atla")
    args = parser.parse_args(argv)

    report = run_pvsnp_env_doctor(skip_network=args.skip_network, root=ROOT)
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_human_report(report)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
