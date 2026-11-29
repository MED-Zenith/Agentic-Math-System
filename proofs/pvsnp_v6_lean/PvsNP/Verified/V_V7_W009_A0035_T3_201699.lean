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
import PvsNP.Verified.V_V7_W007_A0026_T3_41406
import PvsNP.Verified.V_V7_W008_A0032_T1_165337
import PvsNP.Verified.V_V7_W008_A0030_T1_504709
import PvsNP.Verified.V_V7_W009_A0036_T2_442360
namespace PvsNP.Verified.Attempt_V7_W009_A0035

/-- Effective Cook–Levin reductions, before extracting their polynomial
output-length bound from the running-time bound. -/
def Sub_1 : Prop :=
  ∀ L : _root_.Statement.Lang, _root_.Statement.InNP L →
    ∃ f : List Bool → List Bool,
      (∀ x : List Bool, L x = _root_.PvsNP.Problems.satLang (f x)) ∧
      Nonempty (@Turing.TM2ComputableInPolyTime
        (List Bool) (List Bool) Bool Bool id id f)

/-- A polynomial-time TM2 computation producing a bitstring has a
polynomial bound on the length of its output. -/
def Sub_2 : Prop :=
  ∀ f : List Bool → List Bool,
    Nonempty (@Turing.TM2ComputableInPolyTime
      (List Bool) (List Bool) Bool Bool id id f) →
    ∃ p : Polynomial ℕ, ∀ x : List Bool,
      (f x).length ≤ p.eval x.length

theorem cook_levin_polytime_output_bound_reduction :
    Sub_1 → Sub_2 →
      ∀ L : _root_.Statement.Lang, _root_.Statement.InNP L →
        ∃ (f : List Bool → List Bool) (p : Polynomial ℕ),
          (∀ x : List Bool,
            L x = _root_.PvsNP.Problems.satLang (f x)) ∧
          (∀ x : List Bool, (f x).length ≤ p.eval x.length) ∧
          Nonempty (@Turing.TM2ComputableInPolyTime
            (List Bool) (List Bool) Bool Bool id id f) := by
  intro hCookLevin hOutputBound L hL
  rcases hCookLevin L hL with ⟨f, hfSat, hfPoly⟩
  rcases hOutputBound f hfPoly with ⟨p, hp⟩
  exact ⟨f, p, hfSat, hp, hfPoly⟩

end PvsNP.Verified.Attempt_V7_W009_A0035
