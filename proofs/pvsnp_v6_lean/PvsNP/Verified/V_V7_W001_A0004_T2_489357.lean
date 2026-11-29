import Statement
import PvsNP.Core
import PvsNP.Problems
import PvsNP.Bridge
namespace PvsNP.Verified.Attempt_V7_W001_A0004

/-- NP membership of the canonical binary CNF-SAT language. -/
def Sub_1 : Prop :=
  _root_.Statement.InNP _root_.PvsNP.Problems.satLang

/-- Eventually, every B2 circuit computing an `n`-bit SAT slice needs more than `4n` gates. -/
def Sub_2 : Prop :=
  ∃ n₀ : ℕ, ∀ n : ℕ, n ≥ n₀ →
    ¬ _root_.Statement.ComputesB2 n
      (_root_.Statement.sliceLang _root_.PvsNP.Problems.satLang n) (4 * n)

/-- The two SAT-specific obligations yield the required existential NP lower bound. -/
theorem explicit_4n_B2_lowerBound_reduction :
    Sub_1 → Sub_2 → _root_.Statement.Explicit_4n_B2_LowerBound := by
  intro hSatNP hSatLowerBound
  exact ⟨_root_.PvsNP.Problems.satLang, hSatNP, hSatLowerBound⟩

end PvsNP.Verified.Attempt_V7_W001_A0004
