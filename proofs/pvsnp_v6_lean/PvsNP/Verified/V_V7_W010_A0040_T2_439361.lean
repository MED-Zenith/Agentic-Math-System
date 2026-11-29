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
namespace PvsNP.Verified.Attempt_V7_W010_A0040

/-- All Boolean strings of a specified length. -/
def bitStrings : ℕ → List (List Bool)
  | 0 => [[]]
  | n + 1 =>
      (bitStrings n).map (fun w => false :: w) ++
      (bitStrings n).map (fun w => true :: w)

/-- All Boolean strings whose length is at most the given bound. -/
def witnessesUpTo : ℕ → List (List Bool)
  | 0 => [[]]
  | n + 1 => witnessesUpTo n ++ bitStrings (n + 1)

/-- Explicit bounded exhaustive search using the existing SAT verifier. -/
def satDecision (x : List Bool) : Bool :=
  (witnessesUpTo x.length).any (fun w =>
    _root_.PvsNP.Verified.Attempt_V7_W004_A0013.satVerifier (x, w))

abbrev Sub_1 : Prop :=
  Nonempty (@Turing.TM2ComputableInPolyTime
    (List Bool) Bool Bool Bool id _root_.Statement.encodeBoolOut satDecision)

abbrev Sub_2 : Prop :=
  ∀ x : List Bool, satDecision x = _root_.PvsNP.Problems.satLang x

theorem sat_inP_reduction (h₁ : Sub_1) (h₂ : Sub_2) :
    _root_.Statement.InP _root_.PvsNP.Problems.satLang := by
  have h : satDecision = _root_.PvsNP.Problems.satLang := funext h₂
  change Nonempty (@Turing.TM2ComputableInPolyTime
    (List Bool) Bool Bool Bool id _root_.Statement.encodeBoolOut
    _root_.PvsNP.Problems.satLang)
  rw [← h]
  exact h₁

end PvsNP.Verified.Attempt_V7_W010_A0040
