import Statement
import PvsNP.Core
import PvsNP.Problems
import PvsNP.Bridge
import PvsNP.Verified.V_V7_W001_A0004_T2_489357
import PvsNP.Verified.V_V7_W001_A0003_T5_877049
namespace PvsNP.Verified.Attempt_V7_W002_A0007

/-- SAT has a polynomial-time bounded-witness verifier. -/
def Sub_1 : Prop :=
  _root_.Statement.InNP _root_.PvsNP.Problems.satLang

/-- No polynomial provides a uniform size bound for circuits deciding every SAT slice. -/
def Sub_2 : Prop :=
  ∀ p : Polynomial ℕ, ∃ n : ℕ,
    ¬ _root_.Statement.ComputesB2 n
      (_root_.Statement.sliceLang _root_.PvsNP.Problems.satLang n)
      (p.eval n)

/-- The two SAT-focused subgoals yield an NP language outside `P/poly`. -/
theorem np_not_in_ppoly_reduction :
    Sub_1 → Sub_2 → _root_.Statement.NP_not_in_Ppoly := by
  intro hSatNP hSatLowerBound
  refine _root_.PvsNP.Bridge.np_not_in_ppoly_of_sat hSatNP ?_
  rintro ⟨p, hp⟩
  obtain ⟨n, hn⟩ := hSatLowerBound p
  exact hn (hp n)

end PvsNP.Verified.Attempt_V7_W002_A0007
