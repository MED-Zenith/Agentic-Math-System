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
namespace PvsNP.Verified.Attempt_V7_W009_A0036

/-- The machine-composition and running-time-bounding content of closure under
polynomial-time many-one reductions. -/
def Sub_1 : Prop :=
  ∀ (M : _root_.Statement.Lang) (f : List Bool → List Bool) (p : Polynomial ℕ),
    (∀ x : List Bool, (f x).length ≤ p.eval x.length) →
    Nonempty (@Turing.TM2ComputableInPolyTime
      (List Bool) (List Bool) Bool Bool id id f) →
    _root_.Statement.InP M →
    _root_.Statement.InP (fun x => M (f x))

/-- Conditional closure of polynomial-time decidability under polynomially
bounded polynomial-time many-one reductions. -/
theorem root_p_eq_np_step2_reduction (h₁ : Sub_1) :
    ∀ (L M : _root_.Statement.Lang) (f : List Bool → List Bool)
      (p : Polynomial ℕ),
      (∀ x : List Bool, L x = M (f x)) →
      (∀ x : List Bool, (f x).length ≤ p.eval x.length) →
      Nonempty (@Turing.TM2ComputableInPolyTime
        (List Bool) (List Bool) Bool Bool id id f) →
      _root_.Statement.InP M →
      _root_.Statement.InP L := by
  intro L M f p hLM hlen hf hM
  have hComp : _root_.Statement.InP (fun x => M (f x)) :=
    h₁ M f p hlen hf hM
  have hEq : L = (fun x => M (f x)) := by
    funext x
    exact hLM x
  rw [hEq]
  exact hComp

end PvsNP.Verified.Attempt_V7_W009_A0036
