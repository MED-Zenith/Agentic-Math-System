import Statement
import PvsNP.Core
import PvsNP.Problems
import PvsNP.Bridge
import PvsNP.Verified.V_V7_W001_A0004_T2_489357
import PvsNP.Verified.V_V7_W001_A0003_T5_877049
import PvsNP.Verified.V_V7_W002_A0007_T4_702727
import PvsNP.Verified.V_V7_W004_A0015_T4_145813
import PvsNP.Verified.V_V7_W004_A0014_T4_903504
namespace PvsNP.Verified.Attempt_V7_W004_A0013

/-- The natural SAT verifier: decode the input as a CNF formula and evaluate
that formula on the supplied Boolean assignment. -/
def satVerifier (xw : List Bool × List Bool) : Bool :=
  match _root_.PvsNP.Problems.decodePairs xw.1 ([], [], 0) with
  | some F => _root_.PvsNP.Problems.evalCNF xw.2 F
  | none => false

/-- Polynomial-time implementation of the concrete SAT verifier. -/
def Sub_1 : Prop :=
  Nonempty (@Turing.TM2ComputableInPolyTime
    (List Bool × List Bool) Bool (Option Bool) Bool
    _root_.Statement.encodeWitnessPair _root_.Statement.encodeBoolOut
    satVerifier)

/-- Soundness, completeness, and the linear witness bound for `satVerifier`. -/
def Sub_2 : Prop :=
  ∀ x : List Bool, _root_.PvsNP.Problems.satLang x = true ↔
    ∃ w : List Bool, w.length ≤ x.length ∧ satVerifier (x, w) = true

/-- Assemble the verifier implementation and its correctness specification into
the required NP membership statement. -/
theorem satLang_inNP_reduction : Sub_1 → Sub_2 →
    _root_.Statement.InNP _root_.PvsNP.Problems.satLang := by
  intro hMachine hSemantics
  refine ⟨(Polynomial.X : Polynomial ℕ), satVerifier, hMachine, ?_⟩
  intro x
  simpa using hSemantics x

end PvsNP.Verified.Attempt_V7_W004_A0013
