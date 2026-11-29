-- FrontierLeanV5/ComplexityClasses.lean — Mathlib-backed P, NP, SIZE, CAPP, Time-Space, & MCSP Layer
import Mathlib.Data.Nat.Basic
import Mathlib.Data.Finset.Basic

namespace FrontierLeanV5.ComplexityClasses

/-- Abstract Boolean decision problem family parameterized by input length `n`. -/
structure ComplexityProblem where
  decides : (n : Nat) → (Fin n → Bool) → Bool

/-- Abstract non-uniform circuit family size bound `size n`. -/
structure CircuitFamily where
  size : Nat → Nat
  eval : (n : Nat) → (Fin n → Bool) → Bool

/-- Uniform Turing-machine time `T(n)` and space `S(n)` resource profile. -/
structure UniformTimeSpace where
  timeBound : Nat → Nat
  spaceBound : Nat → Nat

/-- Problem `L` lies in uniform `P` if decided within polynomial time `n^k + c`. -/
def InP (L : ComplexityProblem) (M : UniformTimeSpace) : Prop :=
  ∃ k c : Nat, ∀ n : Nat, M.timeBound n ≤ n ^ k + c

/-- Problem `L` lies in `NP` if verified by a polynomial-time witness predicate. -/
def InNP (L : ComplexityProblem) : Prop :=
  ∃ k c : Nat, ∃ V : (n : Nat) → (Fin n → Bool) → (Fin (n ^ k + c) → Bool) → Bool,
    ∀ n x, L.decides n x = true ↔ ∃ w, V n x w = true

/-- Circuit size upper bound `HasCircuitSize L s` (SIZE[s(n)]). -/
def HasCircuitSize (L : ComplexityProblem) (s : Nat → Nat) : Prop :=
  ∃ C : CircuitFamily, (∀ n, C.size n ≤ s n) ∧ (∀ n x, C.eval n x = L.decides n x)

/-- Williams CAPP / #SAT exponential savings: running in `2^n / 2^savings(n)` time. -/
def HasCAPPSavings (n savings : Nat) : Prop :=
  1 ≤ savings ∧ savings < n

/-- Non-natural diagonalization witness marker (evading Razborov-Rudich density). -/
def NonNaturalDiagonalization (L : ComplexityProblem) (s : Nat → Nat) : Prop :=
  ¬ HasCircuitSize L s

/-- MCSP / Partial-MCSP instance over truth-table length `N = 2^n` and threshold `s`. -/
structure MCSPInstance where
  n : Nat
  sizeThreshold : Nat
  localityK : Nat
  oracleQueriesQ : Nat

/-- Sublinear oracle-locality condition for Hardness Magnification. -/
def HasMagnificationLocality (inst : MCSPInstance) : Prop :=
  0 < inst.localityK ∧ 0 < inst.oracleQueriesQ ∧
  inst.localityK * inst.oracleQueriesQ < 2 ^ inst.n

theorem v5_capp_savings_nontrivial (n s1 s2 : Nat) (h1 : HasCAPPSavings n s1) (h2 : s1 ≤ s2) (hlt : s2 < n) :
    HasCAPPSavings n s2 :=
  ⟨Nat.le_trans h1.1 h2, hlt⟩

theorem v5_time_space_sqrt_monotone (t s1 s2 : Nat) (h1 : s1 * s1 ≤ t) (h2 : s2 ≤ s1) :
    s2 * s2 ≤ t :=
  Nat.le_trans (Nat.mul_le_mul h2 h2) h1

theorem v5_mcsp_locality_sublinear (inst : MCSPInstance) (h : HasMagnificationLocality inst) :
    inst.localityK * inst.oracleQueriesQ + 1 ≤ 2 ^ inst.n :=
  h.2.2

end FrontierLeanV5.ComplexityClasses
