"""src/reinmann/cli.py — `reinmann` konsol arayüzü (GLM audit F5.2).

pyproject [project.scripts] `reinmann = "reinmann.cli:main"` kaydını karşlar;
`python -m reinmann` için __main__.py de bu modülü kullanır.

Komutlar:
  reinmann --version        surumu yazdirir
  reinmann check            ortam oz-denetimi (bagimliliklar, scope kayit defteri)
  reinmann scopes           tek yetkili VERIFICATION_SCOPES defterini listeler
"""
from __future__ import annotations

import argparse
import importlib.util
import sys

__version__ = "0.1.0"


def _have(module: str) -> tuple[bool, str]:
    spec = importlib.util.find_spec(module)
    if spec is None:
        return False, "YOK"
    try:
        mod = importlib.import_module(module)
        ver = getattr(mod, "__version__", "?")
        return True, str(ver)
    except Exception as exc:  # noqa: BLE001
        return False, f"import hatasi: {exc}"


def _cmd_check() -> int:
    """Ortam oz-denetimi: kritik bagimliliklar + scope kayit defteri tutarliligi."""
    print("reinmann ortam oz-denetimi")
    print("-" * 46)
    ok = True
    for mod, why in (
        ("sympy", "sembolik dogrulama (verify)"),
        ("mpmath", "yuksek hassasiyet (verify)"),
        ("flint", "sertifikali interval aritmetigi (verify)"),
        ("pydantic", "LLM semalari (core)"),
        ("yaml", "roles.yaml (core)"),
        ("pytest", "test paketi (dev)"),
    ):
        found, ver = _have(mod)
        mark = "OK " if found else "EKSİK"
        print(f"  [{mark}] {mod:<10} {ver:<10} — {why}")
        if not found and mod in ("sympy", "mpmath", "pydantic", "yaml"):
            ok = False
    print("-" * 46)

    try:
        from reinmann.verify.certificate import PROMOTABLE_SCOPES, VERIFICATION_SCOPES
        print(f"  Scope kayit defteri: {len(VERIFICATION_SCOPES)} kapsam, "
              f"{len(PROMOTABLE_SCOPES)} terfi edebilir")
        for scope in sorted(VERIFICATION_SCOPES):
            role = "PROMOTABLE" if scope in PROMOTABLE_SCOPES else "bilgi"
            print(f"    - {scope:<20} [{role}]")
    except Exception as exc:  # noqa: BLE001
        print(f"  [HATA] scope kayit defteri okunamiyor: {exc}")
        ok = False

    print("SONUC:", "SAGLAM" if ok else "EKSIKLER VAR (yukaridaki liste)")
    return 0 if ok else 1


def _cmd_scopes() -> int:
    from reinmann.verify.certificate import PROMOTABLE_SCOPES, VERIFICATION_SCOPES
    for scope, desc in sorted(VERIFICATION_SCOPES.items()):
        role = "PROMOTABLE" if scope in PROMOTABLE_SCOPES else "never-promotes"
        print(f"{scope:<20} {role:<14} {desc}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="reinmann",
        description="Reinmann otonom matematiksel arastirma sistemi — konsol arayuzu.",
    )
    parser.add_argument("--version", action="store_true",
                        help="surumu yazdir ve cik")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("check", help="ortam oz-denetimi")
    sub.add_parser("scopes", help="verification scope kayit defterini listele")
    args = parser.parse_args(argv)

    if args.version:
        print(f"reinmann {__version__}")
        return 0
    if args.cmd == "check":
        return _cmd_check()
    if args.cmd == "scopes":
        return _cmd_scopes()
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
