import Statement
import Mathlib.Tactic.NormNum

/-!
# PvsNP.Core — Non-Vacuous Sanity & Circuit Building-Block Lemmas over `Statement`

Zero `sorry`, standard axioms only (`propext`, `Classical.choice`, `Quot.sound`).
-/

namespace PvsNP.Core

open Statement
open Turing

/-- Reducible alphabet selector for the 2-stack constant-output machine. -/
abbrev constΓ (αΓ : Type) : Bool → Type
  | false => αΓ
  | true => Bool

/-- 2-stack `FinTM2` that drains its input stack (`false`) and halts with `[b]` on output stack (`true`). -/
def constFinTM2 (αΓ : Type) [Fintype αΓ] (b : Bool) : FinTM2 where
  K := Bool
  k₀ := false
  k₁ := true
  Γ := constΓ αΓ
  Λ := Unit
  main := ()
  σ := Bool
  initialState := false
  m _ :=
    TM2.Stmt.pop false (fun _ o => o.isSome)
      (TM2.Stmt.branch id
        (TM2.Stmt.goto (fun _ => ()))
        (TM2.Stmt.push true (fun _ => b)
          (TM2.Stmt.load (fun _ => false) TM2.Stmt.halt)))

private def constInitCfg (αΓ : Type) [Fintype αΓ] (b : Bool) (v : Bool) (l : List αΓ) :
    (constFinTM2 αΓ b).Cfg :=
  ⟨some (), v, fun k => match k with | false => l | true => []⟩

private theorem constFinTM2_evals (αΓ : Type) [Fintype αΓ] (b : Bool) :
    ∀ (l : List αΓ) (v : Bool),
      (flip bind (constFinTM2 αΓ b).step)^[l.length + 1] (some (constInitCfg αΓ b v l)) =
        some (haltList (constFinTM2 αΓ b) [b])
  | [], v => by
    simp only [List.length_nil, Nat.zero_add, Function.iterate_one, flip]
    change some (TM2.stepAux ((constFinTM2 αΓ b).m ()) v _) = some (haltList (constFinTM2 αΓ b) [b])
    simp only [constFinTM2, TM2.stepAux, id_eq, haltList]
    congr 1
    refine congrArg (TM2.Cfg.mk none false) ?_
    funext k
    cases k <;> rfl
  | a :: rest, v => by
    rw [List.length_cons, Function.iterate_add_apply]
    have hstep :
        (flip bind (constFinTM2 αΓ b).step)^[1] (some (constInitCfg αΓ b v (a :: rest))) =
          some (constInitCfg αΓ b true rest) := by
      simp only [Function.iterate_one, flip]
      change some (TM2.stepAux ((constFinTM2 αΓ b).m ()) v _) = some (constInitCfg αΓ b true rest)
      simp only [constFinTM2, TM2.stepAux, constInitCfg, id_eq]
      congr 1
      refine congrArg (TM2.Cfg.mk (some ()) true) ?_
      funext k
      cases k <;> rfl
    rw [hstep]
    exact constFinTM2_evals αΓ b rest true

/-- Any constant Boolean function is computable in polynomial time `n + 1` on `FinTM2`. -/
noncomputable def constTM2ComputableInPolyTime (αΓ : Type) [Fintype αΓ] {α : Type}
    (ea : α → List αΓ) (b : Bool) :
    @TM2ComputableInPolyTime α Bool αΓ Bool ea Statement.encodeBoolOut (fun _ => b) where
  tm := constFinTM2 αΓ b
  inputAlphabet := Equiv.refl _
  outputAlphabet := Equiv.refl _
  time := Polynomial.X + 1
  outputsFun a :=
    { steps := (List.map (Equiv.refl αΓ).invFun (ea a)).length + 1
      evals_in_steps := by
        let l : List αΓ := List.map (Equiv.refl αΓ).invFun (ea a)
        have hinit : initList (constFinTM2 αΓ b) l =
            constInitCfg αΓ b false l := by
          refine congrArg (TM2.Cfg.mk (some ()) false) ?_
          funext k
          cases k <;> rfl
        have hhalt : Option.map (haltList (constFinTM2 αΓ b))
            (some (List.map (Equiv.refl Bool).invFun (encodeBoolOut b))) =
            some (haltList (constFinTM2 αΓ b) [b]) := rfl
        change (flip bind (constFinTM2 αΓ b).step)^[l.length + 1]
            (some (initList (constFinTM2 αΓ b) l)) =
          Option.map (haltList (constFinTM2 αΓ b))
            (some (List.map (Equiv.refl Bool).invFun (encodeBoolOut b)))
        rw [hinit, hhalt]
        exact constFinTM2_evals αΓ b l false
      steps_le_m := by
        simp [Polynomial.eval_add, Polynomial.eval_X, Polynomial.eval_one] }

/-- Both constant languages (`false` and `true`) lie in `Statement.InP`. -/
theorem const_inP (b : Bool) : Statement.InP (fun _ => b) :=
  ⟨constTM2ComputableInPolyTime Bool id b⟩

/-- Both constant languages (`false` and `true`) lie in `Statement.InNP`. -/
theorem const_inNP (b : Bool) : Statement.InNP (fun _ => b) := by
  refine ⟨0, (fun _ => b), ⟨constTM2ComputableInPolyTime (Option Bool) encodeWitnessPair b⟩, ?_⟩
  intro x
  cases b <;> simp

private def baseInputWire (n k : ℕ) (x : Fin n → Bool) : Bool :=
  if k = 0 then false
  else if k = 1 then true
  else if h : k - 2 < n then x ⟨k - 2, h⟩
  else false

private theorem baseInputWire_base (n : ℕ) : Statement.baseWire n (baseInputWire n) := by
  refine ⟨rfl, rfl, fun r => ?_⟩
  funext x
  have h0 : 2 + r.1 ≠ 0 := by omega
  have h1 : 2 + r.1 ≠ 1 := by omega
  have hlt : (2 + r.1) - 2 < n := by simp [r.isLt]
  have heq : (⟨(2 + r.1) - 2, hlt⟩ : Fin n) = r := by
    ext
    dsimp
    omega
  simp only [baseInputWire, h0, ↓reduceIte, h1, hlt, ↓reduceDIte, heq]

/-- Wire `0` computes the constant `false` function with `0` gates. -/
theorem computesB2_false (n : ℕ) : Statement.ComputesB2 n (fun _ => false) 0 :=
  ⟨baseInputWire n, baseInputWire_base n, fun _ hg => by omega, 0, by omega, rfl⟩

/-- Wire `1` computes the constant `true` function with `0` gates. -/
theorem computesB2_true (n : ℕ) : Statement.ComputesB2 n (fun _ => true) 0 :=
  ⟨baseInputWire n, baseInputWire_base n, fun _ hg => by omega, 1, by omega, rfl⟩

/-- Projection wire `2 + r` computes input bit `x r` with `0` gates. -/
theorem computesB2_input (n : ℕ) (r : Fin n) : Statement.ComputesB2 n (fun x => x r) 0 :=
  ⟨baseInputWire n, baseInputWire_base n, fun _ hg => by omega, 2 + r.1, by omega, (baseInputWire_base n).2.2 r⟩

/-- Adding unused wires preserves `ComputesB2`: if `s₁ ≤ s₂`, `ComputesB2 n f s₁ → ComputesB2 n f s₂`. -/
theorem computesB2_mono {n s₁ s₂ : ℕ} {f : (Fin n → Bool) → Bool}
    (h : s₁ ≤ s₂) (hc : Statement.ComputesB2 n f s₁) : Statement.ComputesB2 n f s₂ := by
  rcases hc with ⟨w, hb, hgates, out, hout, hwf⟩
  let w' : ℕ → (Fin n → Bool) → Bool := fun k => if k < 2 + n + s₁ then w k else (fun _ => false)
  refine ⟨w', ?_, ?_, out, Nat.lt_of_lt_of_le hout (by omega), ?_⟩
  · have h0 : 0 < 2 + n + s₁ := by omega
    have h1 : 1 < 2 + n + s₁ := by omega
    refine ⟨?_, ?_, fun r => ?_⟩
    · simp [w', h0, hb.1]
    · simp [w', h1, hb.2.1]
    · have hr : 2 + r.1 < 2 + n + s₁ := by omega
      simp [w', hr, hb.2.2 r]
  · intro g hg
    by_cases hg1 : g < s₁
    · rcases hgates g hg1 with ⟨op, i, j, hi, hj, hwg⟩
      have hwg' : 2 + n + g < 2 + n + s₁ := by omega
      have hi' : i < 2 + n + s₁ := by omega
      have hj' : j < 2 + n + s₁ := by omega
      refine ⟨op, i, j, hi, hj, ?_⟩
      simp [w', hwg', hi', hj', hwg]
    · refine ⟨(fun _ _ => false), 0, 0, by omega, by omega, ?_⟩
      have hge : ¬ (2 + n + g < 2 + n + s₁) := by omega
      simp [w', hge]
  · simp [w', hout, hwf]

/-- Both constant languages lie in `Statement.InPpoly`. -/
theorem inPpoly_const (b : Bool) : Statement.InPpoly (fun _ => b) := by
  refine ⟨0, fun n => ?_⟩
  simp only [Polynomial.eval_zero]
  cases b
  · exact computesB2_false n
  · exact computesB2_true n

end PvsNP.Core
