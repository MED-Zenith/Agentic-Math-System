import Statement
import PvsNP.Core
import PvsNP.Problems
import PvsNP.Bridge
import PvsNP.Verified.V_V7_W001_A0004_T2_489357
namespace PvsNP.Verified.Attempt_V7_W001_A0003

/-- A concrete NP language witnessing non-uniform NP circuit hardness. -/
def Sub_1 : Prop :=
  _root_.Statement.NP_not_in_Ppoly

/-- Non-uniform NP-hardness transfer for the concrete SAT language. -/
def Sub_2 : Prop :=
  _root_.Statement.InPpoly _root_.PvsNP.Problems.satLang →
    ∀ L : _root_.Statement.Lang,
      _root_.Statement.InNP L → _root_.Statement.InPpoly L

/-- Conditional reduction to the locked SAT circuit-lower-bound target. -/
theorem sat_not_in_ppoly_reduction :
    Sub_1 → Sub_2 →
      ¬ _root_.Statement.InPpoly _root_.PvsNP.Problems.satLang := by
  intro hNP hComplete hSatPoly
  rcases hNP with ⟨L, hLNP, hLnotPoly⟩
  exact hLnotPoly (hComplete hSatPoly L hLNP)

end PvsNP.Verified.Attempt_V7_W001_A0003
