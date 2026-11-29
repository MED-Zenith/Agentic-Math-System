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
import PvsNP.Verified.V_V7_W010_A0039_T4_896330
import PvsNP.Verified.V_V7_W011_A0041_T4_494678
import PvsNP.Verified.V_V7_W011_A0042_T4_34997
import PvsNP.Verified.V_V7_W012_A0045_T3_222226
import PvsNP.Verified.V_V7_W013_A0051_T4_384235
namespace PvsNP.Verified.Attempt_V7_W014_A0055

/-- Soundness and completeness of the explicit bounded-verifier search. -/
def Sub_1 : Prop :=
  ∀ x : List Bool,
    _root_.PvsNP.Verified.Attempt_V7_W010_A0040.satDecision x = true ↔
      ∃ w : List Bool, w.length ≤ x.length ∧
        _root_.PvsNP.Verified.Attempt_V7_W004_A0013.satVerifier (x, w) = true

theorem satDecision_agrees_with_satLang_reduction (h₁ : Sub_1) :
    ∀ x : List Bool,
      _root_.PvsNP.Verified.Attempt_V7_W010_A0040.satDecision x =
        _root_.PvsNP.Problems.satLang x := by
  intro x
  have h :
      _root_.PvsNP.Verified.Attempt_V7_W010_A0040.satDecision x = true ↔
        _root_.PvsNP.Problems.satLang x = true :=
    (h₁ x).trans
      (_root_.PvsNP.Verified.Attempt_V7_W005_A0019.satLang_iff_linear_evaluation_witness x).symm
  have bool_eq_of_true_iff :
      ∀ {a b : Bool}, (a = true ↔ b = true) → a = b := by
    intro a b hab
    cases a <;> cases b <;> simp_all
  exact bool_eq_of_true_iff h

end PvsNP.Verified.Attempt_V7_W014_A0055
