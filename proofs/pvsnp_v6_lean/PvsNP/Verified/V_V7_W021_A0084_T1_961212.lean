import Statement
import PvsNP.Core
import PvsNP.Problems
import PvsNP.Bridge
import PvsNP.TM2Lib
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
import PvsNP.Verified.V_V7_W010_A0039_T4_896330
import PvsNP.Verified.V_V7_W011_A0041_T4_494678
import PvsNP.Verified.V_V7_W011_A0042_T4_34997
import PvsNP.Verified.V_V7_W012_A0045_T3_222226
import PvsNP.Verified.V_V7_W013_A0051_T4_384235
import PvsNP.Verified.V_V7_W014_A0055_T1_249415
import PvsNP.Verified.V_V7_W015_A0058_T1_228572
import PvsNP.Verified.V_V7_W020_A0078_T1_965268
namespace PvsNP.Verified.Attempt_V7_W021_A0084

theorem tm2_polytime_output_encoding_length :
    ∀ {α β Γ Λ : Type} (ea : α → List Γ) (eb : β → List Λ) (f : α → β),
      Nonempty (@Turing.TM2ComputableInPolyTime α β Γ Λ ea eb f) →
      ∃ p : Polynomial ℕ, ∀ a : α, (eb (f a)).length ≤ p.eval (ea a).length := by
  intro α β Γ Λ ea eb f hf
  rcases hf with ⟨hf⟩
  exact TM2Lib.tm2_polytime_output_length_bound hf
