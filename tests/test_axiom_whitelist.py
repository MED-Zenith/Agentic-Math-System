"""tests/test_axiom_whitelist.py — Özellik 2.5 / INV-05: AxiomWhitelistCheck."""
from __future__ import annotations

from pathlib import Path

from reinmann.verify.novel_math import AXIOM_WHITELIST, AxiomWhitelistCheck


def test_whitelist_contents() -> None:
    assert AXIOM_WHITELIST == frozenset(
        ["Classical.choice", "propext", "Quot.sound", "quot.sound", "Classical.decEq", "Classical.dec"]
    )


def test_parse_axioms_formats() -> None:
    p = AxiomWhitelistCheck.parse_axioms
    assert p("'foo' depends on axioms: [propext, Classical.choice, Quot.sound]") == {
        "propext", "Classical.choice", "Quot.sound"}
    assert p("'foo' does not depend on any axioms") == set()
    assert p("") == set()


def test_injected_runner_whitelisted_passes() -> None:
    chk = AxiomWhitelistCheck(lean_runner=lambda cmd, cwd: "'t' depends on axioms: [propext, Quot.sound]")
    res = chk.check("t")
    assert res.passed is True
    assert res.unauthorized_axioms == set()


def test_fake_lean_file_violating_inv05_is_rejected(tmp_path: Path) -> None:
    """Bitiş Kriteri: INV-05'i ihlal eden sahte Lean dosyası reddediliyor."""
    fake = tmp_path / "Fake.lean"
    fake.write_text(
        "import Mathlib\n"
        "axiom riemann_hypothesis_true : True\n"
        "theorem rh_proved : True := riemann_hypothesis_true\n",
        encoding="utf-8",
    )
    res = AxiomWhitelistCheck().check("rh_proved", fake)
    assert res.passed is False
    assert res.action == "REJECT_PROMOTION"
    assert "riemann_hypothesis_true" in res.unauthorized_axioms
    assert "S:KERNEL_CHECKED_CONDITIONAL" in (res.hint or "")


def test_sorry_detected_as_sorryAx(tmp_path: Path) -> None:
    f = tmp_path / "S.lean"
    f.write_text("theorem t : 1 = 1 := by\n  sorry\n", encoding="utf-8")
    res = AxiomWhitelistCheck().check("t", f)
    assert res.passed is False
    assert "sorryAx" in res.unauthorized_axioms


def test_axiom_in_comment_is_ignored(tmp_path: Path) -> None:
    f = tmp_path / "C.lean"
    f.write_text("-- axiom bogus : False\ntheorem t : 1 = 1 := rfl\n", encoding="utf-8")
    chk = AxiomWhitelistCheck(lean_runner=None)
    out = chk.run_lean("#print axioms t", f)
    assert "bogus" not in out


def test_real_lean4_kernel_print_axioms_execution(tmp_path: Path) -> None:
    """Gerçek Lean 4 çekirdeği (#print axioms) üzerinden temiz ve sahte aksiyomlu dosyaların denetimi."""
    chk = AxiomWhitelistCheck()
    clean_file = tmp_path / "CleanKernel.lean"
    clean_file.write_text(
        "theorem clean_add (a b : Nat) : a + b = a + b := rfl\n",
        encoding="utf-8",
    )
    res_clean = chk.check("clean_add", clean_file)
    assert res_clean.passed is True
    assert res_clean.unauthorized_axioms == set()

    # Classical.em (propext + Classical.choice + Quot.sound) kullanan gerçek teorem
    classical_file = tmp_path / "ClassicalKernel.lean"
    classical_file.write_text(
        "theorem em_test (p : Prop) : p ∨ ¬p := Classical.em p\n",
        encoding="utf-8",
    )
    res_classical = chk.check("em_test", classical_file)
    assert res_classical.passed is True
    assert res_classical.axioms_used.issubset(AXIOM_WHITELIST)

