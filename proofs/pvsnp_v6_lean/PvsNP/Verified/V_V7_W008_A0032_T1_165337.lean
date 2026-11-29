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
namespace PvsNP.Verified.Attempt_V7_W008_A0032

/-- Polynomial-time, polynomially bounded many-one reductions from NP languages
to the concrete SAT language. -/
def Sub_1 : Prop :=
  ∀ L : _root_.Statement.Lang, _root_.Statement.InNP L →
    ∃ (f : List Bool → List Bool) (p : Polynomial ℕ),
      (∀ x : List Bool, L x = _root_.PvsNP.Problems.satLang (f x)) ∧
      (∀ x : List Bool, (f x).length ≤ p.eval x.length) ∧
      Nonempty (@Turing.TM2ComputableInPolyTime
        (List Bool) (List Bool) Bool Bool id id f)

/-- Polynomial-time decidability is preserved backwards along the reductions
appearing in `Sub_1`. -/
def Sub_2 : Prop :=
  ∀ (L M : _root_.Statement.Lang) (f : List Bool → List Bool)
    (p : Polynomial ℕ),
    (∀ x : List Bool, L x = M (f x)) →
    (∀ x : List Bool, (f x).length ≤ p.eval x.length) →
    Nonempty (@Turing.TM2ComputableInPolyTime
      (List Bool) (List Bool) Bool Bool id id f) →
    _root_.Statement.InP M →
    _root_.Statement.InP L

/-- The concrete SAT language has a polynomial-time decision procedure. -/
def Sub_3 : Prop :=
  _root_.Statement.InP _root_.PvsNP.Problems.satLang

/-- SAT-based conditional closure of the polynomial-time decision frontier. -/
theorem p_eq_np_via_sat_reduction :
    Sub_1 → Sub_2 → Sub_3 → _root_.Statement.P_eq_NP := by
  intro hCookLevin hClosure hSat L hL
  obtain ⟨f, p, hReduction, hLength, hf⟩ := hCookLevin L hL
  exact hClosure L _root_.PvsNP.Problems.satLang f p
    hReduction hLength hf hSat

end PvsNP.Verified.Attempt_V7_W008_A0032
