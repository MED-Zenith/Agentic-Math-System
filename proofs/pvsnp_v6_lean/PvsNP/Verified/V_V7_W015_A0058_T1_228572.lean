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
import PvsNP.Verified.V_V7_W014_A0055_T1_249415
namespace PvsNP.Verified.Attempt_V7_W015_A0058

/-- Polynomial-size circuits for all guarded bits of a polynomial-time TM2 list output. -/
def Sub_1 : Prop :=
  ∀ (f : List Bool → List Bool) (q : Polynomial ℕ),
    Nonempty (@Turing.TM2ComputableInPolyTime
      (List Bool) (List Bool) Bool Bool id id f) →
    (∀ x : List Bool, (f x).length = q.eval x.length) →
    ∃ r : Polynomial ℕ, ∀ n k : ℕ,
      _root_.Statement.ComputesB2 n
        (fun x : Fin n → Bool =>
          if k < q.eval n then
            _root_.PvsNP.Problems.getBit (f (List.ofFn x)) k
          else
            false)
        (r.eval n)

theorem tm2_list_output_polytime_to_B2_reduction :
    Sub_1 →
    ∀ (f : List Bool → List Bool) (q : Polynomial ℕ),
      Nonempty (@Turing.TM2ComputableInPolyTime
        (List Bool) (List Bool) Bool Bool id id f) →
      (∀ x : List Bool, (f x).length = q.eval x.length) →
      ∃ r : Polynomial ℕ, ∀ n k : ℕ,
        _root_.Statement.ComputesB2 n
          (fun x : Fin n → Bool =>
            _root_.PvsNP.Problems.getBit (f (List.ofFn x)) k)
          (r.eval n) := by
  have out_of_bounds : ∀ (l : List Bool) (k : ℕ),
      l.length ≤ k → _root_.PvsNP.Problems.getBit l k = false := by
    intro l
    induction l with
    | nil =>
        intro k hk
        rfl
    | cons b l ih =>
        intro k hk
        cases k with
        | zero =>
            simp at hk
        | succ k =>
            change _root_.PvsNP.Problems.getBit l k = false
            apply ih
            simpa using hk
  intro hComp f q hTM hlen
  obtain ⟨r, hr⟩ := hComp f q hTM hlen
  refine ⟨r, ?_⟩
  intro n k
  by_cases hk : k < q.eval n
  · simpa [hk] using hr n k
  · have hfun :
        (fun x : Fin n → Bool =>
          _root_.PvsNP.Problems.getBit (f (List.ofFn x)) k) =
        (fun _ => false) := by
      funext x
      apply out_of_bounds
      calc
        (f (List.ofFn x)).length = q.eval (List.ofFn x).length := hlen _
        _ = q.eval n := by simp
        _ ≤ k := le_of_not_gt hk
    rw [hfun]
    simpa [hk] using hr n k

end PvsNP.Verified.Attempt_V7_W015_A0058
