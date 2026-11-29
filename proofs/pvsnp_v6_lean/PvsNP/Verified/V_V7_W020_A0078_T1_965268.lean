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
import PvsNP.Verified.V_V7_W015_A0058_T1_228572
namespace PvsNP.Verified.Attempt_V7_W020_A0078

/-- A single polynomial-size circuit layout exposes every in-range output bit. -/
abbrev Sub_1 : Prop :=
  ∀ (f : List Bool → List Bool) (q : Polynomial ℕ),
    Nonempty (@Turing.TM2ComputableInPolyTime
      (List Bool) (List Bool) Bool Bool id id f) →
    (∀ x : List Bool, (f x).length = q.eval x.length) →
    ∃ r : Polynomial ℕ, ∀ n : ℕ,
      ∃ w : ℕ → (Fin n → Bool) → Bool,
        _root_.Statement.baseWire n w ∧
        (∀ g < r.eval n, ∃ (op : Bool → Bool → Bool) (i j : ℕ),
          i < 2 + n + g ∧ j < 2 + n + g ∧
          w (2 + n + g) = fun x => op (w i x) (w j x)) ∧
        ∀ k : ℕ, k < q.eval n →
          ∃ out < 2 + n + r.eval n,
            w out = fun x : Fin n → Bool =>
              _root_.PvsNP.Problems.getBit (f (List.ofFn x)) k

theorem guarded_output_bits_polytime_to_B2_reduction (h₁ : Sub_1) :
    ∀ (f : List Bool → List Bool) (q : Polynomial ℕ),
      Nonempty (@Turing.TM2ComputableInPolyTime
        (List Bool) (List Bool) Bool Bool id id f) →
      (∀ x : List Bool, (f x).length = q.eval x.length) →
      ∃ r : Polynomial ℕ, ∀ n k : ℕ,
        _root_.Statement.ComputesB2 n
          (fun x : Fin n → Bool =>
            if k < q.eval n then
              _root_.PvsNP.Problems.getBit (f (List.ofFn x)) k
            else false)
          (r.eval n) := by
  intro f q hcomp hlen
  obtain ⟨r, hr⟩ := h₁ f q hcomp hlen
  refine ⟨r, ?_⟩
  intro n k
  obtain ⟨w, hbase, hgates, houts⟩ := hr n
  by_cases hk : k < q.eval n
  · obtain ⟨out, hout, hbit⟩ := houts k hk
    refine ⟨w, hbase, hgates, out, hout, ?_⟩
    rw [hbit]
    funext x
    simp [hk]
  · refine ⟨w, hbase, hgates, 0, by omega, ?_⟩
    rw [hbase.1]
    funext x
    simp [hk]

end PvsNP.Verified.Attempt_V7_W020_A0078
