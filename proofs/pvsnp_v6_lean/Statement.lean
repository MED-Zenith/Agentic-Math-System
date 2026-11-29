import Mathlib.Computability.TuringMachine.Computable
import Mathlib.Computability.Encoding
import Mathlib.Algebra.Polynomial.Eval.Defs
import Mathlib.Data.Fintype.Basic
import Mathlib.Data.List.OfFn

/-!
# REINMANN V6 — Immutable P vs NP Challenge Specification (Mathlib-Only)

Canonical formal definitions of `P`, `NP`, `P/poly` (`B2` fan-in-2 Boolean circuits),
and the 5 open complexity separation targets.
NOTHING imports `Challenge.lean`. Only Mathlib is imported here.
-/

namespace Statement

/-- A decision language over finite bitstrings `{0,1}*`. -/
abbrev Lang : Type := List Bool → Bool

/-- Canonical 1-bit output encoding for Bool decision Turing machines. -/
def encodeBoolOut (b : Bool) : List Bool := [b]

/-- Prefix-free encoding of `(x, w) : List Bool × List Bool` using delimiter `none`. -/
def encodeWitnessPair (xw : List Bool × List Bool) : List (Option Bool) :=
  xw.1.map some ++ [none] ++ xw.2.map some

/-- `L ∈ P`: decided by a deterministic TM2 Turing machine running in polynomial time `p(|x|)`. -/
def InP (L : Lang) : Prop :=
  Nonempty (@Turing.TM2ComputableInPolyTime (List Bool) Bool Bool Bool id encodeBoolOut L)

/-- `L ∈ NP`: verified by a polynomial-time TM2 verifier `V(x, w)` with polynomially bounded witness `|w| ≤ p(|x|)`. -/
def InNP (L : Lang) : Prop :=
  ∃ (p : Polynomial ℕ) (V : List Bool × List Bool → Bool),
    Nonempty (@Turing.TM2ComputableInPolyTime (List Bool × List Bool) Bool (Option Bool) Bool encodeWitnessPair encodeBoolOut V) ∧
    ∀ x : List Bool, L x = true ↔ ∃ w : List Bool, w.length ≤ p.eval x.length ∧ V (x, w) = true

/-- Base wire convention for `B2` Boolean circuits: wire 0 = false, wire 1 = true, wires 2..n+1 = inputs `x_0..x_{n-1}`. -/
def baseWire (n : ℕ) (w : ℕ → (Fin n → Bool) → Bool) : Prop :=
  w 0 = (fun _ => false) ∧ w 1 = (fun _ => true) ∧ ∀ r : Fin n, w (2 + r.1) = (fun x => x r)

/-- `f : {0,1}^n → {0,1}` is computed by a `B2` fan-in-2 Boolean circuit of at most `s` arbitrary 2-input gates. -/
def ComputesB2 (n : ℕ) (f : (Fin n → Bool) → Bool) (s : ℕ) : Prop :=
  ∃ w : ℕ → (Fin n → Bool) → Bool,
    baseWire n w ∧
    (∀ g < s, ∃ (op : Bool → Bool → Bool) (i j : ℕ),
      i < 2 + n + g ∧ j < 2 + n + g ∧ w (2 + n + g) = fun x => op (w i x) (w j x)) ∧
    ∃ out < 2 + n + s, w out = f

/-- Fixed-length `n`-bit slice of a language `L`. -/
def sliceLang (L : Lang) (n : ℕ) (x : Fin n → Bool) : Bool := L (List.ofFn x)

/-- Non-uniform `P/poly` (B2 circuit families of polynomial size `p(n)`). -/
def InPpoly (L : Lang) : Prop :=
  ∃ p : Polynomial ℕ, ∀ n : ℕ, ComputesB2 n (sliceLang L n) (p.eval n)

/-- Open Target 1: `P ≠ NP`. -/
def P_ne_NP : Prop := ∃ L : Lang, InNP L ∧ ¬ InP L

/-- Open Target 2: `P = NP`. -/
def P_eq_NP : Prop := ∀ L : Lang, InNP L → InP L

/-- Open Target 3: `NP ⊈ P/poly`. -/
def NP_not_in_Ppoly : Prop := ∃ L : Lang, InNP L ∧ ¬ InPpoly L

/-- Open Target 4: Super-polynomial `NP` circuit lower bound (infinitely often for every degree `d`). -/
def SuperPoly_NP_Circuit_LB : Prop :=
  ∃ L : Lang, InNP L ∧ ∀ d : ℕ, ∃ n ≥ 1, ¬ ComputesB2 n (sliceLang L n) (n ^ d)

/-- Open Target 5: Explicit `4n` linear `B2` circuit lower bound for an `NP` language. -/
def Explicit_4n_B2_LowerBound : Prop :=
  ∃ L : Lang, InNP L ∧ ∃ n₀ : ℕ, ∀ n ≥ n₀, ¬ ComputesB2 n (sliceLang L n) (4 * n)

end Statement
