import Statement
import PvsNP.Core
import PvsNP.Problems
import PvsNP.Bridge
import PvsNP.Verified.V_V7_W001_A0004_T2_489357
import PvsNP.Verified.V_V7_W001_A0003_T5_877049
import PvsNP.Verified.V_V7_W002_A0007_T4_702727
import PvsNP.Verified.V_V7_W004_A0015_T4_145813
namespace PvsNP.Verified.Attempt_V7_W004_A0014

/-- Infinitely often, no circuit size up to the prescribed power suffices for SAT. -/
abbrev Sub_1 : Prop :=
  ∀ d N : ℕ, ∃ n : ℕ, N ≤ n ∧
    ∀ s : ℕ, s ≤ n ^ d →
      ¬ _root_.Statement.ComputesB2 n
        (_root_.Statement.sliceLang _root_.PvsNP.Problems.satLang n) s

theorem sat_no_polynomial_size_B2_reduction :
    Sub_1 →
      ∀ p : Polynomial ℕ, ∃ n : ℕ,
        ¬ _root_.Statement.ComputesB2 n
          (_root_.Statement.sliceLang _root_.PvsNP.Problems.satLang n) (p.eval n) := by
  have polyBound : ∀ q : Polynomial ℕ, ∃ C d : ℕ,
      ∀ n : ℕ, 1 ≤ n → q.eval n ≤ C * n ^ d := by
    intro q
    induction q using Polynomial.induction_on' with
    | add q r hq hr =>
        rcases hq with ⟨C, d, hCd⟩
        rcases hr with ⟨D, e, hDe⟩
        refine ⟨C + D, max d e, ?_⟩
        intro n hn
        rw [Polynomial.eval_add]
        calc
          q.eval n + r.eval n ≤ C * n ^ d + D * n ^ e :=
            Nat.add_le_add (hCd n hn) (hDe n hn)
          _ ≤ C * n ^ (max d e) + D * n ^ (max d e) :=
            Nat.add_le_add
              (Nat.mul_le_mul_left C
                (Nat.pow_le_pow_right hn (Nat.le_max_left d e)))
              (Nat.mul_le_mul_left D
                (Nat.pow_le_pow_right hn (Nat.le_max_right d e)))
          _ = (C + D) * n ^ (max d e) := by rw [Nat.add_mul]
    | monomial k a =>
        refine ⟨a, k, ?_⟩
        intro n hn
        simpa using (le_refl (a * n ^ k))
  intro hHard p
  obtain ⟨C, d, hCd⟩ := polyBound p
  obtain ⟨n, hn, hnhard⟩ := hHard (d + 1) (max C 1)
  have hnC : C ≤ n := (Nat.le_max_left C 1).trans hn
  have hn1 : 1 ≤ n := (Nat.le_max_right C 1).trans hn
  refine ⟨n, ?_⟩
  apply hnhard (p.eval n)
  calc
    p.eval n ≤ C * n ^ d := hCd n hn1
    _ ≤ n * n ^ d := Nat.mul_le_mul_right (n ^ d) hnC
    _ = n ^ (d + 1) := by
      rw [pow_succ]
      exact Nat.mul_comm _ _

end PvsNP.Verified.Attempt_V7_W004_A0014
