import Statement
import PvsNP.Core
import PvsNP.Problems
import PvsNP.Bridge
import PvsNP.Verified.V_V7_W001_A0004_T2_489357
import PvsNP.Verified.V_V7_W001_A0003_T5_877049
import PvsNP.Verified.V_V7_W002_A0007_T4_702727
import PvsNP.Verified.V_V7_W004_A0015_T4_145813
import PvsNP.Verified.V_V7_W004_A0014_T4_903504
import PvsNP.Verified.V_V7_W004_A0013_T5_436126
import PvsNP.Verified.V_V7_W005_A0020_T3_940176
import PvsNP.Verified.V_V7_W005_A0019_T5_593681
namespace PvsNP.Verified.Attempt_V7_W007_A0026

/-- A polynomial-time Cook–Levin reduction, with a polynomial bound on its
output length but without yet requiring one canonical padded length. -/
def Sub_1 : Prop :=
  ∀ L : _root_.Statement.Lang, _root_.Statement.InNP L →
    ∃ (f : List Bool → List Bool) (p : Polynomial ℕ),
      (∀ x : List Bool, L x = _root_.PvsNP.Problems.satLang (f x)) ∧
      (∀ x : List Bool, (f x).length ≤ p.eval x.length) ∧
      Nonempty
        (@Turing.TM2ComputableInPolyTime
          (List Bool) (List Bool) Bool Bool id id f)

/-- Polynomial-time-computed SAT instances can be put into an exactly padded
form without changing their SAT membership. -/
def Sub_2 : Prop :=
  ∀ (f : List Bool → List Bool) (p : Polynomial ℕ),
    (∀ x : List Bool, (f x).length ≤ p.eval x.length) →
    Nonempty
      (@Turing.TM2ComputableInPolyTime
        (List Bool) (List Bool) Bool Bool id id f) →
    ∃ (g : List Bool → List Bool) (q : Polynomial ℕ),
      (∀ x : List Bool,
        _root_.PvsNP.Problems.satLang (f x) =
          _root_.PvsNP.Problems.satLang (g x)) ∧
      (∀ x : List Bool, (g x).length = q.eval x.length) ∧
      Nonempty
        (@Turing.TM2ComputableInPolyTime
          (List Bool) (List Bool) Bool Bool id id g)

theorem cook_levin_polytime_exact_padding_reduction :
    Sub_1 → Sub_2 →
      ∀ L : _root_.Statement.Lang, _root_.Statement.InNP L →
        ∃ (f : List Bool → List Bool) (q : Polynomial ℕ),
          (∀ x : List Bool,
            L x = _root_.PvsNP.Problems.satLang (f x)) ∧
          (∀ x : List Bool, (f x).length = q.eval x.length) ∧
          Nonempty
            (@Turing.TM2ComputableInPolyTime
              (List Bool) (List Bool) Bool Bool id id f) := by
  intro hCook hPad L hL
  obtain ⟨f, p, hfSat, hfBound, hfTime⟩ := hCook L hL
  obtain ⟨g, q, hgSat, hgLength, hgTime⟩ := hPad f p hfBound hfTime
  refine ⟨g, q, ?_, hgLength, hgTime⟩
  intro x
  exact (hfSat x).trans (hgSat x)

end PvsNP.Verified.Attempt_V7_W007_A0026
