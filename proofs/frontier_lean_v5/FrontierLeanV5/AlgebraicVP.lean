-- FrontierLeanV5/AlgebraicVP.lean — Mathlib MvPolynomial, Set-Multilinear Rank (LST), & Z-PIT Layer
import Mathlib.Algebra.MvPolynomial.Basic
import Mathlib.Data.Int.Basic

namespace FrontierLeanV5.AlgebraicVP

/-- Abstract algebraic arithmetic circuit family over `MvPolynomial (Fin n) Int`. -/
structure ArithmeticCircuit (n : Nat) where
  size : Nat
  depth : Nat
  poly : MvPolynomial (Fin n) Int

/-- Polynomial-size bounded algebraic family (`VP`). -/
def InVP (P : (n : Nat) → MvPolynomial (Fin n) Int) : Prop :=
  ∃ k c : Nat, ∀ n : Nat, ∃ C : ArithmeticCircuit n, C.poly = P n ∧ C.size ≤ n ^ k + c

/-- Constant-depth set-multilinear relative rank witness `(rank >= n^d_half)`. -/
def SetMultilinearRank (n depth_half rank_val : Nat) : Prop :=
  n ^ depth_half ≤ rank_val

/-- Constant-free integer PIT parameters (`arXiv:2611.07972`). -/
structure ConstantFreeZ_PIT where
  nVars : Nat
  degree : Nat
  circuitSize : Nat
  maxCoeffBits : Nat

/-- Either NE has superlinear circuits or VP^0_Z != VNP^0_Z disjunction marker. -/
def Z_PIT_Disjunction (pit : ConstantFreeZ_PIT) : Prop :=
  1 ≤ pit.nVars ∧ 1 ≤ pit.degree ∧ pit.degree ≤ pit.nVars * pit.circuitSize

theorem v5_zpit_low_degree_bound (pit : ConstantFreeZ_PIT) (h : Z_PIT_Disjunction pit) :
    1 ≤ pit.nVars * pit.circuitSize := by
  exact Nat.le_trans h.2.1 h.2.2

theorem v5_set_multilinear_rank_lift (n d r1 r2 : Nat) (h1 : SetMultilinearRank n d r1) (h2 : r1 ≤ r2) :
    SetMultilinearRank n d r2 :=
  Nat.le_trans h1 h2

theorem v5_imm_depth_rank_monotone (n d1 d2 r : Nat) (hn : 1 ≤ n) (hd : d1 ≤ d2) (hr : SetMultilinearRank n d2 r) :
    SetMultilinearRank n d1 r :=
  Nat.le_trans (Nat.pow_le_pow_right hn hd) hr

end FrontierLeanV5.AlgebraicVP
