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
import PvsNP.Verified.V_V7_W009_A0035_T3_201699
import PvsNP.Verified.V_V7_W010_A0040_T2_439361
import PvsNP.Verified.V_V7_W010_A0038_T5_492015
namespace PvsNP.Verified.Attempt_V7_W010_A0039

/-- General output-encoding length bound for polynomial-time TM2 computations. -/
def Sub_1 : Prop :=
  ∀ {α β Γ Λ : Type} (ea : α → List Γ) (eb : β → List Λ) (f : α → β),
    Nonempty (@Turing.TM2ComputableInPolyTime α β Γ Λ ea eb f) →
    ∃ p : Polynomial ℕ, ∀ a : α, (eb (f a)).length ≤ p.eval (ea a).length

theorem tm2_polytime_list_output_length_reduction (h₁ : Sub_1) :
    ∀ f : List Bool → List Bool,
      Nonempty (@Turing.TM2ComputableInPolyTime
        (List Bool) (List Bool) Bool Bool id id f) →
      ∃ p : Polynomial ℕ, ∀ x : List Bool, (f x).length ≤ p.eval x.length := by
  unfold Sub_1 at h₁
  intro f hf
  obtain ⟨p, hp⟩ :=
    h₁ (α := List Bool) (β := List Bool) (Γ := Bool) (Λ := Bool) id id f hf
  refine ⟨p, ?_⟩
  intro x
  simpa only [id_eq] using hp x

end PvsNP.Verified.Attempt_V7_W010_A0039
