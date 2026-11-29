import Statement
import PvsNP.Core
import Mathlib.Tactic

/-!
# PvsNP.TM2Lib — Kernel-Verified Polytime `FinTM2` Composition & Combinator Library

Provides foundational polytime TM2 combinators over Mathlib's `Turing.TM2ComputableInPolyTime`:
- `tm2_polytime_output_length_bound`: polynomial output-length bound for any polytime `FinTM2`
- `compTM2ComputableInPolyTime` / `comp` / `tm2_polytime_comp`: explicit 2-stage TM2 sequential composition
- `congrTM2ComputableInPolyTime`, `inP_comp_polytime`, `inP_congr`, `inNP_congr`, `inP_not`

Zero `sorry`, standard axioms only (`propext`, `Classical.choice`, `Quot.sound`).
-/

namespace PvsNP.TM2Lib

open Statement
open Turing

private theorem flip_bind_some {α : Type*} (f : α → Option α) (a : α) :
    flip bind f (some a) = f a := rfl

private theorem initList_stk_self (tm : FinTM2) (lin : List (tm.Γ tm.k₀)) :
    (initList tm lin).stk tm.k₀ = lin := by
  dsimp [initList]
  split_ifs with hk
  · rfl
  · exact absurd rfl hk

private theorem initList_stk_ne (tm : FinTM2) (lin : List (tm.Γ tm.k₀)) {k : tm.K} (hk : k ≠ tm.k₀) :
    (initList tm lin).stk k = [] := by
  dsimp [initList]
  split_ifs with h
  · exact absurd h hk
  · rfl

private theorem haltList_stk_self (tm : FinTM2) (lout : List (tm.Γ tm.k₁)) :
    (haltList tm lout).stk tm.k₁ = lout := by
  dsimp [haltList]
  split_ifs with hk
  · rfl
  · exact absurd rfl hk

private theorem haltList_stk_ne (tm : FinTM2) (lout : List (tm.Γ tm.k₁)) {k : tm.K} (hk : k ≠ tm.k₁) :
    (haltList tm lout).stk k = [] := by
  dsimp [haltList]
  split_ifs with h
  · exact absurd h hk
  · rfl

private theorem initList_stk_length_le (tm : FinTM2) (lin : List (tm.Γ tm.k₀)) (k : tm.K) :
    ((initList tm lin).stk k).length ≤ lin.length := by
  by_cases hk : k = tm.k₀
  · subst hk
    exact Nat.le_of_eq (congrArg List.length (initList_stk_self tm lin))
  · rw [initList_stk_ne tm lin hk]
    exact Nat.zero_le _

private theorem nat_poly_eval_mono (p : Polynomial ℕ) {a b : ℕ} (h : a ≤ b) :
    p.eval a ≤ p.eval b := by
  induction p using Polynomial.induction_on' with
  | add p q hp hq =>
    simp only [Polynomial.eval_add]
    exact Nat.add_le_add hp hq
  | monomial n c =>
    simp only [Polynomial.eval_monomial]
    exact Nat.mul_le_mul_left c (Nat.pow_le_pow_left h n)

section StackBound

/-- Maximum number of `push` instructions executed along any path of a `TM2.Stmt`. -/
def stmtPushCount {K : Type*} {Γ : K → Type*} {Λ σ : Type*} :
    TM2.Stmt Γ Λ σ → ℕ
  | .push _ _ q => stmtPushCount q + 1
  | .peek _ _ q => stmtPushCount q
  | .pop _ _ q => stmtPushCount q
  | .load _ q => stmtPushCount q
  | .branch _ q₁ q₂ => max (stmtPushCount q₁) (stmtPushCount q₂)
  | .goto _ => 0
  | .halt => 0

theorem stepAux_stk_length_le {K : Type*} [DecidableEq K] {Γ : K → Type*} {Λ σ : Type*}
    (q : TM2.Stmt Γ Λ σ) (v : σ) (S : ∀ k, List (Γ k)) (k : K) :
    ((TM2.stepAux q v S).stk k).length ≤ (S k).length + stmtPushCount q := by
  induction q generalizing v S with
  | push k' f q ih =>
    simp only [TM2.stepAux, stmtPushCount]
    have h1 := ih v (Function.update S k' (f v :: S k'))
    by_cases hk : k = k'
    · subst hk
      simp only [Function.update_self, List.length_cons] at h1
      omega
    · simp only [Function.update_of_ne hk] at h1
      omega
  | peek k' f q ih =>
    simp only [TM2.stepAux, stmtPushCount]
    exact ih (f v (S k').head?) S
  | pop k' f q ih =>
    simp only [TM2.stepAux, stmtPushCount]
    have h1 := ih (f v (S k').head?) (Function.update S k' (S k').tail)
    by_cases hk : k = k'
    · subst hk
      simp only [Function.update_self, List.length_tail] at h1
      omega
    · simp only [Function.update_of_ne hk] at h1
      exact h1
  | load f q ih =>
    simp only [TM2.stepAux, stmtPushCount]
    exact ih (f v) S
  | branch f q₁ q₂ ih₁ ih₂ =>
    simp only [TM2.stepAux, stmtPushCount]
    cases f v
    · simp only [Bool.cond_false]
      have h2 := ih₂ v S
      have hm : stmtPushCount q₂ ≤ max (stmtPushCount q₁) (stmtPushCount q₂) := le_max_right _ _
      omega
    · simp only [Bool.cond_true]
      have h1 := ih₁ v S
      have hm : stmtPushCount q₁ ≤ max (stmtPushCount q₁) (stmtPushCount q₂) := le_max_left _ _
      omega
  | goto _ =>
    simp [TM2.stepAux, stmtPushCount]
  | halt =>
    simp [TM2.stepAux, stmtPushCount]

/-- Uniform per-step stack push bound across all labels of a `FinTM2`. -/
noncomputable def maxPush (tm : FinTM2) : ℕ :=
  letI := tm.ΛFin
  Finset.univ.sup (fun l : tm.Λ => stmtPushCount (tm.m l))

theorem iterate_step_stk_length_le (tm : FinTM2) :
    ∀ (s : ℕ) (cfg cfg' : tm.Cfg) (k : tm.K),
      (flip bind tm.step)^[s] (some cfg) = some cfg' →
        (cfg'.stk k).length ≤ (cfg.stk k).length + s * maxPush tm
  | 0, cfg, cfg', k, h => by
    simp only [Function.iterate_zero, id_eq, Option.some.injEq] at h
    subst h
    omega
  | s + 1, cfg, cfg', k, h => by
    rw [Function.iterate_succ_apply'] at h
    cases hmid : (flip bind tm.step)^[s] (some cfg) with
    | none =>
      rw [hmid] at h
      cases h
    | some mid =>
      rw [hmid] at h
      have hb : flip bind tm.step (some mid) = tm.step mid := rfl
      rw [hb] at h
      rcases mid with ⟨ml, v0, S0⟩
      cases ml with
      | none =>
        change TM2.step tm.m { l := none, var := v0, stk := S0 } = some cfg' at h
        simp [TM2.step] at h
      | some l =>
        change some (@TM2.stepAux tm.K tm.Γ tm.Λ tm.σ tm.kDecidableEq (tm.m l) v0 S0) = some cfg' at h
        cases h
        have ih : (S0 k).length ≤ (cfg.stk k).length + s * maxPush tm :=
          iterate_step_stk_length_le tm s cfg ⟨some l, v0, S0⟩ k hmid
        have hstep := @stepAux_stk_length_le tm.K tm.kDecidableEq tm.Γ tm.Λ tm.σ (tm.m l) v0 S0 k
        have hle : stmtPushCount (tm.m l) ≤ maxPush tm := by
          unfold maxPush
          letI := tm.ΛFin
          exact Finset.le_sup (f := fun l : tm.Λ => stmtPushCount (tm.m l)) (Finset.mem_univ l)
        have hmul : (s + 1) * maxPush tm = s * maxPush tm + maxPush tm := by
          rw [Nat.add_mul, Nat.one_mul]
        omega

/-- Every polytime-computable `TM2` function has polynomially bounded encoded output length. -/
theorem tm2_polytime_output_length_bound {α β αΓ βΓ : Type} {ea : α → List αΓ} {eb : β → List βΓ}
    {f : α → β} (hf : @TM2ComputableInPolyTime α β αΓ βΓ ea eb f) :
    ∃ q : Polynomial ℕ, ∀ a : α, (eb (f a)).length ≤ q.eval (ea a).length := by
  refine ⟨Polynomial.X + hf.time * Polynomial.C (maxPush hf.tm), fun a => ?_⟩
  let ev := hf.outputsFun a
  let lin : List (hf.tm.Γ hf.tm.k₀) := List.map hf.inputAlphabet.invFun (ea a)
  let lout : List (hf.tm.Γ hf.tm.k₁) := List.map hf.outputAlphabet.invFun (eb (f a))
  have hev : (flip bind hf.tm.step)^[ev.steps] (some (initList hf.tm lin)) =
      some (haltList hf.tm lout) := ev.evals_in_steps
  have hlen := iterate_step_stk_length_le hf.tm ev.steps (initList hf.tm lin) (haltList hf.tm lout) hf.tm.k₁ hev
  have hout_stk : ((haltList hf.tm lout).stk hf.tm.k₁).length = lout.length :=
    congrArg List.length (haltList_stk_self hf.tm lout)
  have hin_stk : ((initList hf.tm lin).stk hf.tm.k₁).length ≤ (ea a).length := by
    have h0 := initList_stk_length_le hf.tm lin hf.tm.k₁
    have hlin : lin.length = (ea a).length := List.length_map _
    omega
  have hlout : lout.length = (eb (f a)).length := List.length_map _
  have hsteps : ev.steps ≤ hf.time.eval (ea a).length := by
    simpa [lin, List.length_map] using ev.steps_le_m
  have hmul : ev.steps * maxPush hf.tm ≤ hf.time.eval (ea a).length * maxPush hf.tm :=
    Nat.mul_le_mul_right _ hsteps
  simp only [Polynomial.eval_add, Polynomial.eval_X, Polynomial.eval_mul, Polynomial.eval_C]
  omega

private theorem iterate_none_eq_none {α : Type*} (f : α → Option α) :
    ∀ n : ℕ, (flip bind f)^[n] none = none
  | 0 => rfl
  | n + 1 => by
    rw [Function.iterate_succ_apply]
    change (flip bind f)^[n] none = none
    exact iterate_none_eq_none f n

private theorem iterate_step_none_of_none (tm : FinTM2) :
    ∀ (s : ℕ) (c : tm.Cfg), c.l = none →
      (flip bind tm.step)^[s + 1] (some c) = none
  | s, ⟨none, v, S⟩, _ => by
    rw [Function.iterate_succ_apply]
    have h0 : flip bind tm.step (some ⟨none, v, S⟩) = none := rfl
    rw [h0]
    exact iterate_none_eq_none tm.step s

end StackBound

section Composition

/-- Stack family for sequential composition of `M₁` followed by `M₂` with temporary stack `none`. -/
abbrev compΓ (M₁ M₂ : FinTM2) : Option (Sum M₁.K M₂.K) → Type
  | none => M₂.Γ M₂.k₀
  | some (Sum.inl k) => M₁.Γ k
  | some (Sum.inr k) => M₂.Γ k

private def compKDec (M₁ M₂ : FinTM2) : DecidableEq (Option (Sum M₁.K M₂.K)) :=
  letI := M₁.kDecidableEq
  letI := M₂.kDecidableEq
  inferInstance

/-- Lift a statement of `M₁` into the composite machine, jumping to transfer phase `Sum.inr false` on `halt`. -/
def liftStmt₁ (M₁ M₂ : FinTM2) :
    TM2.Stmt M₁.Γ M₁.Λ M₁.σ →
      TM2.Stmt (compΓ M₁ M₂) (Sum (Sum M₁.Λ M₂.Λ) Bool) (M₁.σ × M₂.σ × Option (M₂.Γ M₂.k₀))
  | .push k f q => .push (some (Sum.inl k)) (fun st => f st.1) (liftStmt₁ M₁ M₂ q)
  | .peek k f q => .peek (some (Sum.inl k)) (fun st o => (f st.1 o, st.2.1, st.2.2)) (liftStmt₁ M₁ M₂ q)
  | .pop k f q => .pop (some (Sum.inl k)) (fun st o => (f st.1 o, st.2.1, st.2.2)) (liftStmt₁ M₁ M₂ q)
  | .load f q => .load (fun st => (f st.1, st.2.1, st.2.2)) (liftStmt₁ M₁ M₂ q)
  | .branch f q₁ q₂ => .branch (fun st => f st.1) (liftStmt₁ M₁ M₂ q₁) (liftStmt₁ M₁ M₂ q₂)
  | .goto l => .goto (fun st => Sum.inl (Sum.inl (l st.1)))
  | .halt => .load (fun _ => (M₁.initialState, M₂.initialState, none)) (.goto (fun _ => Sum.inr false))

/-- Lift a statement of `M₂` into the composite machine. -/
def liftStmt₂ (M₁ M₂ : FinTM2) :
    TM2.Stmt M₂.Γ M₂.Λ M₂.σ →
      TM2.Stmt (compΓ M₁ M₂) (Sum (Sum M₁.Λ M₂.Λ) Bool) (M₁.σ × M₂.σ × Option (M₂.Γ M₂.k₀))
  | .push k f q => .push (some (Sum.inr k)) (fun st => f st.2.1) (liftStmt₂ M₁ M₂ q)
  | .peek k f q => .peek (some (Sum.inr k)) (fun st o => (st.1, f st.2.1 o, st.2.2)) (liftStmt₂ M₁ M₂ q)
  | .pop k f q => .pop (some (Sum.inr k)) (fun st o => (st.1, f st.2.1 o, st.2.2)) (liftStmt₂ M₁ M₂ q)
  | .load f q => .load (fun st => (st.1, f st.2.1, st.2.2)) (liftStmt₂ M₁ M₂ q)
  | .branch f q₁ q₂ => .branch (fun st => f st.2.1) (liftStmt₂ M₁ M₂ q₁) (liftStmt₂ M₁ M₂ q₂)
  | .goto l => .goto (fun st => Sum.inl (Sum.inr (l st.2.1)))
  | .halt => .load (fun _ => (M₁.initialState, M₂.initialState, none)) .halt

/-- Sequential composition of two `FinTM2` machines using an alphabet bridge `M₁.Γ M₁.k₁ ≃ M₂.Γ M₂.k₀`. -/
def compFinTM2 (M₁ M₂ : FinTM2) (bridge : M₁.Γ M₁.k₁ ≃ M₂.Γ M₂.k₀) (d0 : M₂.Γ M₂.k₀) : FinTM2 :=
  letI := M₁.kFin
  letI := M₂.kFin
  letI := M₁.ΛFin
  letI := M₂.ΛFin
  letI := M₁.σFin
  letI := M₂.σFin
  letI := M₁.Γk₀Fin
  letI := M₂.Γk₀Fin
  { K := Option (Sum M₁.K M₂.K)
    kDecidableEq := compKDec M₁ M₂
    kFin := inferInstance
    k₀ := some (Sum.inl M₁.k₀)
    k₁ := some (Sum.inr M₂.k₁)
    Γ := compΓ M₁ M₂
    Λ := Sum (Sum M₁.Λ M₂.Λ) Bool
    main := Sum.inl (Sum.inl M₁.main)
    ΛFin := inferInstance
    σ := M₁.σ × M₂.σ × Option (M₂.Γ M₂.k₀)
    initialState := (M₁.initialState, M₂.initialState, none)
    σFin := inferInstance
    Γk₀Fin := M₁.Γk₀Fin
    m := fun
      | Sum.inl (Sum.inl l) => liftStmt₁ M₁ M₂ (M₁.m l)
      | Sum.inl (Sum.inr l) => liftStmt₂ M₁ M₂ (M₂.m l)
      | Sum.inr false =>
          TM2.Stmt.pop (some (Sum.inl M₁.k₁)) (fun st o => (st.1, st.2.1, o.map bridge))
            (TM2.Stmt.branch (fun st => st.2.2.isSome)
              (TM2.Stmt.push none (fun st => st.2.2.getD d0)
                (TM2.Stmt.load (fun _ => (M₁.initialState, M₂.initialState, none))
                  (TM2.Stmt.goto (fun _ => Sum.inr false))))
              (TM2.Stmt.load (fun _ => (M₁.initialState, M₂.initialState, none))
                (TM2.Stmt.goto (fun _ => Sum.inr true))))
      | Sum.inr true =>
          TM2.Stmt.pop none (fun st o => (st.1, st.2.1, o))
            (TM2.Stmt.branch (fun st => st.2.2.isSome)
              (TM2.Stmt.push (some (Sum.inr M₂.k₀)) (fun st => st.2.2.getD d0)
                (TM2.Stmt.load (fun _ => (M₁.initialState, M₂.initialState, none))
                  (TM2.Stmt.goto (fun _ => Sum.inr true))))
              (TM2.Stmt.load (fun _ => (M₁.initialState, M₂.initialState, none))
                (TM2.Stmt.goto (fun _ => Sum.inl (Sum.inr M₂.main))))) }

private def liftStk₁ (M₁ M₂ : FinTM2) (S : ∀ k, List (M₁.Γ k)) :
    ∀ k : Option (Sum M₁.K M₂.K), List (compΓ M₁ M₂ k)
  | none => []
  | some (Sum.inl k) => S k
  | some (Sum.inr _) => []

private def liftStk₂ (M₁ M₂ : FinTM2) (S : ∀ k, List (M₂.Γ k)) :
    ∀ k : Option (Sum M₁.K M₂.K), List (compΓ M₁ M₂ k)
  | none => []
  | some (Sum.inl _) => []
  | some (Sum.inr k) => S k

private theorem liftStk₁_update (M₁ M₂ : FinTM2) (S : ∀ k, List (M₁.Γ k))
    (k : M₁.K) (val : List (M₁.Γ k)) :
    @Function.update (Option (Sum M₁.K M₂.K)) (fun k' => List (compΓ M₁ M₂ k'))
      (compKDec M₁ M₂)
      (liftStk₁ M₁ M₂ S) (some (Sum.inl k)) val =
      liftStk₁ M₁ M₂ (@Function.update M₁.K (fun k' => List (M₁.Γ k')) M₁.kDecidableEq S k val) := by
  funext k'
  rcases k' with _ | (k1 | k2)
  · rw [Function.update_of_ne (by simp)]; rfl
  · by_cases h : k1 = k
    · subst h
      rw [Function.update_self]
      dsimp [liftStk₁]
      rw [Function.update_self]
    · rw [Function.update_of_ne (fun h' => h (Sum.inl.inj (Option.some.inj h')))]
      dsimp [liftStk₁]
      rw [Function.update_of_ne h]
  · rw [Function.update_of_ne (by simp)]; rfl

private theorem liftStk₂_update (M₁ M₂ : FinTM2) (S : ∀ k, List (M₂.Γ k))
    (k : M₂.K) (val : List (M₂.Γ k)) :
    @Function.update (Option (Sum M₁.K M₂.K)) (fun k' => List (compΓ M₁ M₂ k'))
      (compKDec M₁ M₂)
      (liftStk₂ M₁ M₂ S) (some (Sum.inr k)) val =
      liftStk₂ M₁ M₂ (@Function.update M₂.K (fun k' => List (M₂.Γ k')) M₂.kDecidableEq S k val) := by
  funext k'
  rcases k' with _ | (k1 | k2)
  · rw [Function.update_of_ne (by simp)]; rfl
  · rw [Function.update_of_ne (by simp)]; rfl
  · by_cases h : k2 = k
    · subst h
      rw [Function.update_self]
      dsimp [liftStk₂]
      rw [Function.update_self]
    · rw [Function.update_of_ne (fun h' => h (Sum.inr.inj (Option.some.inj h')))]
      dsimp [liftStk₂]
      rw [Function.update_of_ne h]

private theorem stepAux_liftStmt₁ (M₁ M₂ : FinTM2) (bridge : M₁.Γ M₁.k₁ ≃ M₂.Γ M₂.k₀)
    (d0 : M₂.Γ M₂.k₀) (q : TM2.Stmt M₁.Γ M₁.Λ M₁.σ) (v : M₁.σ) (S : ∀ k, List (M₁.Γ k)) :
    let C := compFinTM2 M₁ M₂ bridge d0
    let c' := @TM2.stepAux M₁.K M₁.Γ M₁.Λ M₁.σ M₁.kDecidableEq q v S
    @TM2.stepAux C.K C.Γ C.Λ C.σ C.kDecidableEq (liftStmt₁ M₁ M₂ q)
        (v, M₂.initialState, none) (liftStk₁ M₁ M₂ S) =
      { l := match c'.l with | none => some (Sum.inr false) | some l => some (Sum.inl (Sum.inl l))
        var := (match c'.l with | none => M₁.initialState | some _ => c'.var, M₂.initialState, none)
        stk := liftStk₁ M₁ M₂ c'.stk } := by
  induction q generalizing v S with
  | push k f q ih =>
    simp only [liftStmt₁, TM2.stepAux]
    change @TM2.stepAux (Option (Sum M₁.K M₂.K)) (compΓ M₁ M₂) (Sum (Sum M₁.Λ M₂.Λ) Bool)
        (M₁.σ × M₂.σ × Option (M₂.Γ M₂.k₀)) (compKDec M₁ M₂) (liftStmt₁ M₁ M₂ q)
        (v, M₂.initialState, none)
        (@Function.update (Option (Sum M₁.K M₂.K)) (fun k' => List (compΓ M₁ M₂ k')) (compKDec M₁ M₂)
          (liftStk₁ M₁ M₂ S) (some (Sum.inl k)) (f v :: S k)) = _
    rw [liftStk₁_update]
    exact ih v (@Function.update M₁.K (fun k' => List (M₁.Γ k')) M₁.kDecidableEq S k (f v :: S k))
  | peek k f q ih =>
    simp only [liftStmt₁, TM2.stepAux]
    exact ih (f v (S k).head?) S
  | pop k f q ih =>
    simp only [liftStmt₁, TM2.stepAux]
    change @TM2.stepAux (Option (Sum M₁.K M₂.K)) (compΓ M₁ M₂) (Sum (Sum M₁.Λ M₂.Λ) Bool)
        (M₁.σ × M₂.σ × Option (M₂.Γ M₂.k₀)) (compKDec M₁ M₂) (liftStmt₁ M₁ M₂ q)
        (f v (S k).head?, M₂.initialState, none)
        (@Function.update (Option (Sum M₁.K M₂.K)) (fun k' => List (compΓ M₁ M₂ k')) (compKDec M₁ M₂)
          (liftStk₁ M₁ M₂ S) (some (Sum.inl k)) (S k).tail) = _
    rw [liftStk₁_update]
    exact ih (f v (S k).head?) (@Function.update M₁.K (fun k' => List (M₁.Γ k')) M₁.kDecidableEq S k (S k).tail)
  | load f q ih =>
    simp only [liftStmt₁, TM2.stepAux]
    exact ih (f v) S
  | branch f q₁ q₂ ih₁ ih₂ =>
    simp only [liftStmt₁, TM2.stepAux]
    cases f v
    · exact ih₂ v S
    · exact ih₁ v S
  | goto f =>
    simp [liftStmt₁, TM2.stepAux]
  | halt =>
    simp [liftStmt₁, TM2.stepAux]

private theorem stepAux_liftStmt₂ (M₁ M₂ : FinTM2) (bridge : M₁.Γ M₁.k₁ ≃ M₂.Γ M₂.k₀)
    (d0 : M₂.Γ M₂.k₀) (q : TM2.Stmt M₂.Γ M₂.Λ M₂.σ) (v : M₂.σ) (S : ∀ k, List (M₂.Γ k)) :
    let C := compFinTM2 M₁ M₂ bridge d0
    let c' := @TM2.stepAux M₂.K M₂.Γ M₂.Λ M₂.σ M₂.kDecidableEq q v S
    @TM2.stepAux C.K C.Γ C.Λ C.σ C.kDecidableEq (liftStmt₂ M₁ M₂ q)
        (M₁.initialState, v, none) (liftStk₂ M₁ M₂ S) =
      { l := match c'.l with | none => none | some l => some (Sum.inl (Sum.inr l))
        var := (M₁.initialState, match c'.l with | none => M₂.initialState | some _ => c'.var, none)
        stk := liftStk₂ M₁ M₂ c'.stk } := by
  induction q generalizing v S with
  | push k f q ih =>
    simp only [liftStmt₂, TM2.stepAux]
    change @TM2.stepAux (Option (Sum M₁.K M₂.K)) (compΓ M₁ M₂) (Sum (Sum M₁.Λ M₂.Λ) Bool)
        (M₁.σ × M₂.σ × Option (M₂.Γ M₂.k₀)) (compKDec M₁ M₂) (liftStmt₂ M₁ M₂ q)
        (M₁.initialState, v, none)
        (@Function.update (Option (Sum M₁.K M₂.K)) (fun k' => List (compΓ M₁ M₂ k')) (compKDec M₁ M₂)
          (liftStk₂ M₁ M₂ S) (some (Sum.inr k)) (f v :: S k)) = _
    rw [liftStk₂_update]
    exact ih v (@Function.update M₂.K (fun k' => List (M₂.Γ k')) M₂.kDecidableEq S k (f v :: S k))
  | peek k f q ih =>
    simp only [liftStmt₂, TM2.stepAux]
    exact ih (f v (S k).head?) S
  | pop k f q ih =>
    simp only [liftStmt₂, TM2.stepAux]
    change @TM2.stepAux (Option (Sum M₁.K M₂.K)) (compΓ M₁ M₂) (Sum (Sum M₁.Λ M₂.Λ) Bool)
        (M₁.σ × M₂.σ × Option (M₂.Γ M₂.k₀)) (compKDec M₁ M₂) (liftStmt₂ M₁ M₂ q)
        (M₁.initialState, f v (S k).head?, none)
        (@Function.update (Option (Sum M₁.K M₂.K)) (fun k' => List (compΓ M₁ M₂ k')) (compKDec M₁ M₂)
          (liftStk₂ M₁ M₂ S) (some (Sum.inr k)) (S k).tail) = _
    rw [liftStk₂_update]
    exact ih (f v (S k).head?) (@Function.update M₂.K (fun k' => List (M₂.Γ k')) M₂.kDecidableEq S k (S k).tail)
  | load f q ih =>
    simp only [liftStmt₂, TM2.stepAux]
    exact ih (f v) S
  | branch f q₁ q₂ ih₁ ih₂ =>
    simp only [liftStmt₂, TM2.stepAux]
    cases f v
    · exact ih₂ v S
    · exact ih₁ v S
  | goto f =>
    simp [liftStmt₂, TM2.stepAux]
  | halt =>
    simp [liftStmt₂, TM2.stepAux]

private noncomputable def phase1Cfg (M₁ M₂ : FinTM2) (bridge : M₁.Γ M₁.k₁ ≃ M₂.Γ M₂.k₀) (d0 : M₂.Γ M₂.k₀)
    (c : M₁.Cfg) : (compFinTM2 M₁ M₂ bridge d0).Cfg :=
  { l := match c.l with | none => some (Sum.inr false) | some l => some (Sum.inl (Sum.inl l))
    var := (match c.l with | none => M₁.initialState | some _ => c.var, M₂.initialState, none)
    stk := liftStk₁ M₁ M₂ c.stk }

private theorem phase1_run (M₁ M₂ : FinTM2) (bridge : M₁.Γ M₁.k₁ ≃ M₂.Γ M₂.k₀) (d0 : M₂.Γ M₂.k₀) :
    ∀ (s : ℕ) (c c' : M₁.Cfg) (l : M₁.Λ),
      c.l = some l →
      (flip bind M₁.step)^[s] (some c) = some c' →
        (flip bind (compFinTM2 M₁ M₂ bridge d0).step)^[s] (some (phase1Cfg M₁ M₂ bridge d0 c)) =
          some (phase1Cfg M₁ M₂ bridge d0 c')
  | 0, c, c', _, _, h => by
    simp only [Function.iterate_zero, id_eq, Option.some.injEq] at h
    subst h
    rfl
  | s + 1, c, c', l, hcl, h => by
    rw [Function.iterate_succ_apply] at h ⊢
    rcases c with ⟨cl, v, S⟩
    simp only at hcl
    subst hcl
    let mid := @TM2.stepAux M₁.K M₁.Γ M₁.Λ M₁.σ M₁.kDecidableEq (M₁.m l) v S
    have hb1 : flip bind M₁.step (some ⟨some l, v, S⟩) = some mid := rfl
    have hbC :
        flip bind (compFinTM2 M₁ M₂ bridge d0).step (some (phase1Cfg M₁ M₂ bridge d0 ⟨some l, v, S⟩)) =
          some (phase1Cfg M₁ M₂ bridge d0 mid) := by
      rw [flip_bind_some]
      simp only [FinTM2.step, TM2.step, phase1Cfg, compFinTM2]
      exact congrArg some (stepAux_liftStmt₁ M₁ M₂ bridge d0 (M₁.m l) v S)
    rw [hb1] at h
    rw [hbC]
    cases hm : mid.l with
    | none =>
      cases s with
      | zero =>
        simp only [Function.iterate_zero] at h
        have hEq : mid = c' := Option.some.inj h
        rw [← hEq]
        rfl
      | succ s' =>
        have hnone := iterate_step_none_of_none M₁ s' mid hm
        have hcontra : (none : Option _) = some c' := hnone.symm.trans h
        cases hcontra
    | some l' =>
      exact phase1_run M₁ M₂ bridge d0 s mid c' l' hm h

private def phase2Cfg (M₁ M₂ : FinTM2) (bridge : M₁.Γ M₁.k₁ ≃ M₂.Γ M₂.k₀) (d0 : M₂.Γ M₂.k₀)
    (c : M₂.Cfg) : (compFinTM2 M₁ M₂ bridge d0).Cfg :=
  { l := match c.l with | none => none | some l => some (Sum.inl (Sum.inr l))
    var := (M₁.initialState, match c.l with | none => M₂.initialState | some _ => c.var, none)
    stk := liftStk₂ M₁ M₂ c.stk }

private theorem phase2_run (M₁ M₂ : FinTM2) (bridge : M₁.Γ M₁.k₁ ≃ M₂.Γ M₂.k₀) (d0 : M₂.Γ M₂.k₀) :
    ∀ (s : ℕ) (c c' : M₂.Cfg) (l : M₂.Λ),
      c.l = some l →
      (flip bind M₂.step)^[s] (some c) = some c' →
        (flip bind (compFinTM2 M₁ M₂ bridge d0).step)^[s] (some (phase2Cfg M₁ M₂ bridge d0 c)) =
          some (phase2Cfg M₁ M₂ bridge d0 c')
  | 0, c, c', _, _, h => by
    simp only [Function.iterate_zero, id_eq, Option.some.injEq] at h
    subst h
    rfl
  | s + 1, c, c', l, hcl, h => by
    rw [Function.iterate_succ_apply] at h ⊢
    rcases c with ⟨cl, v, S⟩
    simp only at hcl
    subst hcl
    let mid := @TM2.stepAux M₂.K M₂.Γ M₂.Λ M₂.σ M₂.kDecidableEq (M₂.m l) v S
    have hb2 : flip bind M₂.step (some ⟨some l, v, S⟩) = some mid := rfl
    have hbC :
        flip bind (compFinTM2 M₁ M₂ bridge d0).step (some (phase2Cfg M₁ M₂ bridge d0 ⟨some l, v, S⟩)) =
          some (phase2Cfg M₁ M₂ bridge d0 mid) := by
      rw [flip_bind_some]
      simp only [FinTM2.step, TM2.step, phase2Cfg, compFinTM2]
      exact congrArg some (stepAux_liftStmt₂ M₁ M₂ bridge d0 (M₂.m l) v S)
    rw [hb2] at h
    rw [hbC]
    cases hm : mid.l with
    | none =>
      cases s with
      | zero =>
        simp only [Function.iterate_zero] at h
        have hEq : mid = c' := Option.some.inj h
        rw [← hEq]
        rfl
      | succ s' =>
        have hnone := iterate_step_none_of_none M₂ s' mid hm
        have hcontra : (none : Option _) = some c' := hnone.symm.trans h
        cases hcontra
    | some l' =>
      exact phase2_run M₁ M₂ bridge d0 s mid c' l' hm h

private def revStk (M₁ M₂ : FinTM2) (xs : List (M₁.Γ M₁.k₁)) (ys : List (M₂.Γ M₂.k₀)) :
    ∀ k : Option (Sum M₁.K M₂.K), List (compΓ M₁ M₂ k)
  | none => ys
  | some (Sum.inl k) =>
      @dite (List (M₁.Γ k)) (k = M₁.k₁) (M₁.kDecidableEq k M₁.k₁) (fun h => by rw [h]; exact xs) (fun _ => [])
  | some (Sum.inr _) => []

private theorem revStk_inl_self (M₁ M₂ : FinTM2) (xs : List (M₁.Γ M₁.k₁)) (ys : List (M₂.Γ M₂.k₀)) :
    revStk M₁ M₂ xs ys (some (Sum.inl M₁.k₁)) = xs := by
  dsimp [revStk]
  split_ifs with hk
  · rfl
  · exact absurd rfl hk

private theorem revStk_inl_ne (M₁ M₂ : FinTM2) (xs : List (M₁.Γ M₁.k₁)) (ys : List (M₂.Γ M₂.k₀))
    {k : M₁.K} (hk : k ≠ M₁.k₁) :
    revStk M₁ M₂ xs ys (some (Sum.inl k)) = [] := by
  dsimp [revStk]
  split_ifs with h
  · exact absurd h hk
  · rfl

private def fwdStk (M₁ M₂ : FinTM2) (ys ws : List (M₂.Γ M₂.k₀)) :
    ∀ k : Option (Sum M₁.K M₂.K), List (compΓ M₁ M₂ k)
  | none => ys
  | some (Sum.inl _) => []
  | some (Sum.inr k) =>
      @dite (List (M₂.Γ k)) (k = M₂.k₀) (M₂.kDecidableEq k M₂.k₀) (fun h => by rw [h]; exact ws) (fun _ => [])

private theorem fwdStk_inr_self (M₁ M₂ : FinTM2) (ys ws : List (M₂.Γ M₂.k₀)) :
    fwdStk M₁ M₂ ys ws (some (Sum.inr M₂.k₀)) = ws := by
  dsimp [fwdStk]
  split_ifs with hk
  · rfl
  · exact absurd rfl hk

private theorem fwdStk_inr_ne (M₁ M₂ : FinTM2) (ys ws : List (M₂.Γ M₂.k₀))
    {k : M₂.K} (hk : k ≠ M₂.k₀) :
    fwdStk M₁ M₂ ys ws (some (Sum.inr k)) = [] := by
  dsimp [fwdStk]
  split_ifs with h
  · exact absurd h hk
  · rfl

private theorem transfer_rev (M₁ M₂ : FinTM2) (bridge : M₁.Γ M₁.k₁ ≃ M₂.Γ M₂.k₀) (d0 : M₂.Γ M₂.k₀) :
    ∀ (xs : List (M₁.Γ M₁.k₁)) (ys : List (M₂.Γ M₂.k₀)),
      (flip bind (compFinTM2 M₁ M₂ bridge d0).step)^[xs.length + 1]
          (some { l := some (Sum.inr false), var := (M₁.initialState, M₂.initialState, none), stk := revStk M₁ M₂ xs ys }) =
        some { l := some (Sum.inr true), var := (M₁.initialState, M₂.initialState, none),
               stk := fwdStk M₁ M₂ (xs.reverse.map bridge ++ ys) [] }
  | [], ys => by
    rw [List.length_nil, Nat.zero_add, Function.iterate_one]
    change (compFinTM2 M₁ M₂ bridge d0).step
      { l := some (Sum.inr false), var := (M₁.initialState, M₂.initialState, none), stk := revStk M₁ M₂ [] ys } = _
    simp only [FinTM2.step, TM2.step, compFinTM2, TM2.stepAux, List.reverse_nil, List.map_nil, List.nil_append]
    have hhead : (revStk M₁ M₂ [] ys (some (Sum.inl M₁.k₁))).head? = none := by
      rw [revStk_inl_self]; rfl
    have htail : (revStk M₁ M₂ [] ys (some (Sum.inl M₁.k₁))).tail = ([] : List (M₁.Γ M₁.k₁)) := by
      rw [revStk_inl_self]; rfl
    rw [hhead]
    simp only [Option.map_none, Option.isSome_none, Bool.cond_false]
    refine congrArg some (congrArg (TM2.Cfg.mk (some (Sum.inr true)) (M₁.initialState, M₂.initialState, none)) ?_)
    funext k
    dsimp only [Function.update]
    rcases k with _ | (k1 | k2)
    · simp [revStk, fwdStk]
    · by_cases hk : k1 = M₁.k₁
      · subst hk; simp [revStk, fwdStk]
      · simp [revStk, fwdStk, hk]
    · by_cases hk : k2 = M₂.k₀
      · subst hk; simp [revStk, fwdStk]
      · simp [revStk, fwdStk, hk]
  | x :: rest, ys => by
    rw [List.length_cons, Function.iterate_add_apply]
    have hstep1 :
        (flip bind (compFinTM2 M₁ M₂ bridge d0).step)^[1]
            (some { l := some (Sum.inr false), var := (M₁.initialState, M₂.initialState, none),
                    stk := revStk M₁ M₂ (x :: rest) ys }) =
          some { l := some (Sum.inr false), var := (M₁.initialState, M₂.initialState, none),
                 stk := revStk M₁ M₂ rest (bridge x :: ys) } := by
      rw [Function.iterate_one]
      change (compFinTM2 M₁ M₂ bridge d0).step
        { l := some (Sum.inr false), var := (M₁.initialState, M₂.initialState, none),
          stk := revStk M₁ M₂ (x :: rest) ys } = _
      simp only [FinTM2.step, TM2.step, compFinTM2, TM2.stepAux]
      have hhead : (revStk M₁ M₂ (x :: rest) ys (some (Sum.inl M₁.k₁))).head? = some x := by
        rw [revStk_inl_self]; rfl
      rw [hhead]
      simp only [Option.map_some, Option.isSome_some, Bool.cond_true, Option.getD_some]
      refine congrArg some (congrArg (TM2.Cfg.mk (some (Sum.inr false)) (M₁.initialState, M₂.initialState, none)) ?_)
      funext k
      dsimp only [Function.update]
      rcases k with _ | (k1 | k2)
      · simp [revStk]
      · by_cases hk : k1 = M₁.k₁
        · subst hk; simp [revStk]
        · simp [revStk, hk]
      · simp [revStk]
    rw [hstep1]
    simpa [List.reverse_cons, List.map_append, List.append_assoc] using transfer_rev M₁ M₂ bridge d0 rest (bridge x :: ys)

private theorem transfer_fwd (M₁ M₂ : FinTM2) (bridge : M₁.Γ M₁.k₁ ≃ M₂.Γ M₂.k₀) (d0 : M₂.Γ M₂.k₀) :
    ∀ (ys ws : List (M₂.Γ M₂.k₀)),
      (flip bind (compFinTM2 M₁ M₂ bridge d0).step)^[ys.length + 1]
          (some { l := some (Sum.inr true), var := (M₁.initialState, M₂.initialState, none), stk := fwdStk M₁ M₂ ys ws }) =
        some (phase2Cfg M₁ M₂ bridge d0 (initList M₂ (ys.reverse ++ ws)))
  | [], ws => by
    rw [List.length_nil, Nat.zero_add, Function.iterate_one]
    change (compFinTM2 M₁ M₂ bridge d0).step
      { l := some (Sum.inr true), var := (M₁.initialState, M₂.initialState, none), stk := fwdStk M₁ M₂ [] ws } = _
    simp only [FinTM2.step, TM2.step, compFinTM2, TM2.stepAux, phase2Cfg, initList, List.reverse_nil, List.nil_append]
    have hhead : (fwdStk M₁ M₂ [] ws none).head? = none := rfl
    rw [hhead]
    simp only [Option.isSome_none, Bool.cond_false]
    refine congrArg some (congrArg (TM2.Cfg.mk (some (Sum.inl (Sum.inr M₂.main))) (M₁.initialState, M₂.initialState, none)) ?_)
    funext k
    dsimp only [Function.update]
    rcases k with _ | (k1 | k2)
    · simp [fwdStk, liftStk₂]
    · simp [fwdStk, liftStk₂]
    · by_cases hk : k2 = M₂.k₀
      · subst hk; simp [fwdStk, liftStk₂]
      · simp [fwdStk, liftStk₂, hk]
  | y :: rest, ws => by
    rw [List.length_cons, Function.iterate_add_apply]
    have hstep1 :
        (flip bind (compFinTM2 M₁ M₂ bridge d0).step)^[1]
            (some { l := some (Sum.inr true), var := (M₁.initialState, M₂.initialState, none),
                    stk := fwdStk M₁ M₂ (y :: rest) ws }) =
          some { l := some (Sum.inr true), var := (M₁.initialState, M₂.initialState, none),
                 stk := fwdStk M₁ M₂ rest (y :: ws) } := by
      rw [Function.iterate_one]
      change (compFinTM2 M₁ M₂ bridge d0).step
        { l := some (Sum.inr true), var := (M₁.initialState, M₂.initialState, none),
          stk := fwdStk M₁ M₂ (y :: rest) ws } = _
      simp only [FinTM2.step, TM2.step, compFinTM2, TM2.stepAux]
      have hhead : (fwdStk M₁ M₂ (y :: rest) ws none).head? = some y := rfl
      rw [hhead]
      simp only [Option.isSome_some, Bool.cond_true, Option.getD_some]
      refine congrArg some (congrArg (TM2.Cfg.mk (some (Sum.inr true)) (M₁.initialState, M₂.initialState, none)) ?_)
      funext k
      dsimp only [Function.update]
      rcases k with _ | (k1 | k2)
      · simp [fwdStk]
      · simp [fwdStk]
      · by_cases hk : k2 = M₂.k₀
        · subst hk; simp [fwdStk]
        · simp [fwdStk, hk]
    rw [hstep1]
    simpa [List.reverse_cons, List.append_assoc] using transfer_fwd M₁ M₂ bridge d0 rest (y :: ws)

private def drainKDec (M₂ : FinTM2) : DecidableEq (Sum Unit M₂.K) :=
  letI := M₂.kDecidableEq
  inferInstance

private abbrev drainΓ (M₁ M₂ : FinTM2) : Sum Unit M₂.K → Type
  | .inl () => M₁.Γ M₁.k₀
  | .inr k2 => M₂.Γ k2

private def liftDrainStmt (M₁ M₂ : FinTM2) :
    TM2.Stmt M₂.Γ M₂.Λ M₂.σ → TM2.Stmt (drainΓ M₁ M₂) (Option M₂.Λ) (M₂.σ × Bool)
  | .push k f q => .push (.inr k) (fun st => f st.1) (liftDrainStmt M₁ M₂ q)
  | .peek k f q => .peek (.inr k) (fun st o => (f st.1 o, st.2)) (liftDrainStmt M₁ M₂ q)
  | .pop k f q => .pop (.inr k) (fun st o => (f st.1 o, st.2)) (liftDrainStmt M₁ M₂ q)
  | .load f q => .load (fun st => (f st.1, st.2)) (liftDrainStmt M₁ M₂ q)
  | .branch f q₁ q₂ => .branch (fun st => f st.1) (liftDrainStmt M₁ M₂ q₁) (liftDrainStmt M₁ M₂ q₂)
  | .goto l => .goto (fun st => some (l st.1))
  | .halt => .load (fun _ => (M₂.initialState, false)) .halt

private def drainFinTM2 (M₁ M₂ : FinTM2) : FinTM2 :=
  letI := M₂.kFin
  letI := M₂.ΛFin
  letI := M₂.σFin
  letI := M₁.Γk₀Fin
  { K := Sum Unit M₂.K
    kDecidableEq := drainKDec M₂
    kFin := inferInstance
    k₀ := Sum.inl ()
    k₁ := Sum.inr M₂.k₁
    Γ := drainΓ M₁ M₂
    Λ := Option M₂.Λ
    main := none
    ΛFin := inferInstance
    σ := M₂.σ × Bool
    initialState := (M₂.initialState, false)
    σFin := inferInstance
    Γk₀Fin := M₁.Γk₀Fin
    m := fun
      | none =>
          TM2.Stmt.pop (Sum.inl ()) (fun st o => (st.1, o.isSome))
            (TM2.Stmt.branch (fun st => st.2)
              (TM2.Stmt.goto (fun _ => none))
              (TM2.Stmt.load (fun _ => (M₂.initialState, false))
                (TM2.Stmt.goto (fun _ => some M₂.main))))
      | some l => liftDrainStmt M₁ M₂ (M₂.m l) }

private def drainStk (M₁ M₂ : FinTM2) (lin : List (M₁.Γ M₁.k₀)) :
    ∀ k : Sum Unit M₂.K, List (drainΓ M₁ M₂ k)
  | .inl () => lin
  | .inr _ => []

private def liftDrainStk (M₁ M₂ : FinTM2) (S : ∀ k, List (M₂.Γ k)) :
    ∀ k : Sum Unit M₂.K, List (drainΓ M₁ M₂ k)
  | .inl () => []
  | .inr k2 => S k2

private theorem liftDrainStk_update (M₁ M₂ : FinTM2) (S : ∀ k, List (M₂.Γ k))
    (k : M₂.K) (val : List (M₂.Γ k)) :
    @Function.update (Sum Unit M₂.K) (fun k' => List (drainΓ M₁ M₂ k')) (drainKDec M₂)
        (liftDrainStk M₁ M₂ S) (Sum.inr k) val =
      liftDrainStk M₁ M₂ (@Function.update M₂.K (fun k' => List (M₂.Γ k')) M₂.kDecidableEq S k val) := by
  funext k'
  rcases k' with u | k2
  · rcases u with ⟨⟩; rw [Function.update_of_ne (by simp)]; rfl
  · by_cases hk : k2 = k
    · subst hk; rw [Function.update_self]; dsimp [liftDrainStk]; rw [Function.update_self]
    · rw [Function.update_of_ne (fun h' => hk (Sum.inr.inj h'))]; dsimp [liftDrainStk]; rw [Function.update_of_ne hk]

private theorem drainLoop (M₁ M₂ : FinTM2) :
    ∀ (l : List (M₁.Γ M₁.k₀)) (b : Bool),
      (flip bind (drainFinTM2 M₁ M₂).step)^[l.length + 1]
          (some ⟨some none, (M₂.initialState, b), drainStk M₁ M₂ l⟩) =
        some ⟨some (some M₂.main), (M₂.initialState, false), liftDrainStk M₁ M₂ (initList M₂ []).stk⟩
  | [], b => by
    rw [List.length_nil, Nat.zero_add, Function.iterate_one]
    change (drainFinTM2 M₁ M₂).step { l := some none, var := (M₂.initialState, b), stk := drainStk M₁ M₂ [] } = _
    simp only [FinTM2.step, TM2.step, drainFinTM2, TM2.stepAux]
    have hhead : (drainStk M₁ M₂ [] (Sum.inl ())).head? = none := rfl
    have htail : (drainStk M₁ M₂ [] (Sum.inl ())).tail = ([] : List (M₁.Γ M₁.k₀)) := rfl
    rw [hhead]
    simp only [Option.isSome_none, Bool.cond_false]
    refine congrArg some (congrArg (TM2.Cfg.mk (some (some M₂.main)) (M₂.initialState, false)) ?_)
    funext k
    dsimp only [Function.update]
    rcases k with u | k2
    · rcases u with ⟨⟩; simp [drainStk, liftDrainStk]
    · by_cases hk : k2 = M₂.k₀
      · subst hk; simp [drainStk, liftDrainStk, initList]
      · simp [drainStk, liftDrainStk, initList, hk]
  | hd :: tl, b => by
    rw [List.length_cons, Function.iterate_add_apply]
    have hs1 : (flip bind (drainFinTM2 M₁ M₂).step)^[1]
        (some ⟨some none, (M₂.initialState, b), drainStk M₁ M₂ (hd :: tl)⟩) =
        some ⟨some none, (M₂.initialState, true), drainStk M₁ M₂ tl⟩ := by
      rw [Function.iterate_one]
      change (drainFinTM2 M₁ M₂).step { l := some none, var := (M₂.initialState, b), stk := drainStk M₁ M₂ (hd :: tl) } = _
      simp only [FinTM2.step, TM2.step, drainFinTM2, TM2.stepAux]
      have hhead : (drainStk M₁ M₂ (hd :: tl) (Sum.inl ())).head? = some hd := rfl
      have htail : (drainStk M₁ M₂ (hd :: tl) (Sum.inl ())).tail = tl := rfl
      rw [hhead]
      simp only [Option.isSome_some, Bool.cond_true]
      refine congrArg some (congrArg (TM2.Cfg.mk (some none) (M₂.initialState, true)) ?_)
      funext k
      dsimp only [Function.update]
      rcases k with u | k2
      · rcases u with ⟨⟩
        split_ifs with h1
        · rw [htail]; rfl
        · exact absurd rfl h1
      · split_ifs with h1
        · cases h1
        · rfl
    rw [hs1]
    exact drainLoop M₁ M₂ tl true

private def dCfg (M₁ M₂ : FinTM2) (c : M₂.Cfg) : (drainFinTM2 M₁ M₂).Cfg :=
  { l := match c.l with | none => none | some l => some (some l)
    var := (match c.l with | none => M₂.initialState | some _ => c.var, false)
    stk := liftDrainStk M₁ M₂ c.stk }

private theorem stepAux_liftDrainStmt (M₁ M₂ : FinTM2) (q : TM2.Stmt M₂.Γ M₂.Λ M₂.σ)
    (v : M₂.σ) (S : ∀ k, List (M₂.Γ k)) :
    let D := drainFinTM2 M₁ M₂
    let c' := @TM2.stepAux M₂.K M₂.Γ M₂.Λ M₂.σ M₂.kDecidableEq q v S
    @TM2.stepAux D.K D.Γ D.Λ D.σ D.kDecidableEq (liftDrainStmt M₁ M₂ q) (v, false) (liftDrainStk M₁ M₂ S) =
      dCfg M₁ M₂ c' := by
  induction q generalizing v S with
  | push k f q ih =>
    simp only [liftDrainStmt, TM2.stepAux]
    change @TM2.stepAux (Sum Unit M₂.K) (drainΓ M₁ M₂) (Option M₂.Λ) (M₂.σ × Bool) (drainKDec M₂)
        (liftDrainStmt M₁ M₂ q) (v, false)
        (@Function.update (Sum Unit M₂.K) (fun k' => List (drainΓ M₁ M₂ k')) (drainKDec M₂)
          (liftDrainStk M₁ M₂ S) (Sum.inr k) (f v :: S k)) = _
    rw [liftDrainStk_update]
    exact ih v (@Function.update M₂.K (fun k' => List (M₂.Γ k')) M₂.kDecidableEq S k (f v :: S k))
  | peek k f q ih =>
    simp only [liftDrainStmt, TM2.stepAux]
    exact ih (f v (S k).head?) S
  | pop k f q ih =>
    simp only [liftDrainStmt, TM2.stepAux]
    change @TM2.stepAux (Sum Unit M₂.K) (drainΓ M₁ M₂) (Option M₂.Λ) (M₂.σ × Bool) (drainKDec M₂)
        (liftDrainStmt M₁ M₂ q) (f v (S k).head?, false)
        (@Function.update (Sum Unit M₂.K) (fun k' => List (drainΓ M₁ M₂ k')) (drainKDec M₂)
          (liftDrainStk M₁ M₂ S) (Sum.inr k) (S k).tail) = _
    rw [liftDrainStk_update]
    exact ih (f v (S k).head?) (@Function.update M₂.K (fun k' => List (M₂.Γ k')) M₂.kDecidableEq S k (S k).tail)
  | load f q ih =>
    simp only [liftDrainStmt, TM2.stepAux]
    exact ih (f v) S
  | branch f q₁ q₂ ih₁ ih₂ =>
    simp only [liftDrainStmt, TM2.stepAux]
    cases f v
    · exact ih₂ v S
    · exact ih₁ v S
  | goto f =>
    simp [liftDrainStmt, TM2.stepAux, dCfg]
  | halt =>
    simp [liftDrainStmt, TM2.stepAux, dCfg]

private theorem drainRun (M₁ M₂ : FinTM2) :
    ∀ (s : ℕ) (c c' : M₂.Cfg) (l : M₂.Λ),
      c.l = some l →
      (flip bind M₂.step)^[s] (some c) = some c' →
        (flip bind (drainFinTM2 M₁ M₂).step)^[s] (some (dCfg M₁ M₂ c)) = some (dCfg M₁ M₂ c')
  | 0, c, c', _, _, h => by
    simp only [Function.iterate_zero, id_eq, Option.some.injEq] at h
    subst h
    rfl
  | s + 1, c, c', l, hcl, h => by
    rw [Function.iterate_succ_apply] at h ⊢
    rcases c with ⟨cl, v, S⟩
    simp only at hcl
    subst hcl
    let mid := @TM2.stepAux M₂.K M₂.Γ M₂.Λ M₂.σ M₂.kDecidableEq (M₂.m l) v S
    have hb2 : flip bind M₂.step (some ⟨some l, v, S⟩) = some mid := rfl
    have hbC :
        flip bind (drainFinTM2 M₁ M₂).step (some (dCfg M₁ M₂ ⟨some l, v, S⟩)) = some (dCfg M₁ M₂ mid) := by
      rw [flip_bind_some]
      simp only [FinTM2.step, TM2.step, dCfg, drainFinTM2]
      exact congrArg some (stepAux_liftDrainStmt M₁ M₂ (M₂.m l) v S)
    rw [hb2] at h
    rw [hbC]
    cases hm : mid.l with
    | none =>
      cases s with
      | zero =>
        simp only [Function.iterate_zero] at h
        have hEq : mid = c' := Option.some.inj h
        rw [← hEq]
        rfl
      | succ s' =>
        have hnone := iterate_step_none_of_none M₂ s' mid hm
        have hcontra : (none : Option _) = some c' := hnone.symm.trans h
        cases hcontra
    | some l' =>
      exact drainRun M₁ M₂ s mid c' l' hm h

/-- Sequential polynomial-time composition of two `Turing.TM2ComputableInPolyTime` witnesses. -/
noncomputable def compTM2ComputableInPolyTime {α β γ αΓ βΓ γΓ : Type}
    {ea : α → List αΓ} {eb : β → List βΓ} {ec : γ → List γΓ}
    {f : α → β} {g : β → γ}
    (hg : @TM2ComputableInPolyTime β γ βΓ γΓ eb ec g)
    (hf : @TM2ComputableInPolyTime α β αΓ βΓ ea eb f) :
    @TM2ComputableInPolyTime α γ αΓ γΓ ea ec (g ∘ f) := by
  classical
  exact if hNonempty : Nonempty (hg.tm.Γ hg.tm.k₀) then
    let hbound := tm2_polytime_output_length_bound hf
    let q : Polynomial ℕ := Classical.choose hbound
    let hq : ∀ a : α, (eb (f a)).length ≤ q.eval (ea a).length := Classical.choose_spec hbound
    let d0 : hg.tm.Γ hg.tm.k₀ := Classical.choice hNonempty
    let bridge : hf.tm.Γ hf.tm.k₁ ≃ hg.tm.Γ hg.tm.k₀ := hf.outputAlphabet.trans hg.inputAlphabet.symm
    let C := compFinTM2 hf.tm hg.tm bridge d0
    { tm := C
      inputAlphabet := hf.inputAlphabet
      outputAlphabet := hg.outputAlphabet
      time := hf.time + Polynomial.C 2 * q + Polynomial.C 2 + hg.time.comp q
      outputsFun := fun a =>
        let ev1 := hf.outputsFun a
        let ev2 := hg.outputsFun (f a)
        let lin : List (hf.tm.Γ hf.tm.k₀) := List.map hf.inputAlphabet.invFun (ea a)
        let out1 : List (hf.tm.Γ hf.tm.k₁) := List.map hf.outputAlphabet.invFun (eb (f a))
        let in2 : List (hg.tm.Γ hg.tm.k₀) := List.map hg.inputAlphabet.invFun (eb (f a))
        let out2 : List (hg.tm.Γ hg.tm.k₁) := List.map hg.outputAlphabet.invFun (ec (g (f a)))
        let totalSteps := ev2.steps + (out1.length + 1 + (out1.length + 1 + ev1.steps))
        { steps := totalSteps
          evals_in_steps := by
            have hp1 :
                (flip bind C.step)^[ev1.steps] (some (initList C lin)) =
                  some { l := some (Sum.inr false), var := (hf.tm.initialState, hg.tm.initialState, none),
                         stk := revStk hf.tm hg.tm out1 [] } := by
              have hinit : initList C lin = phase1Cfg hf.tm hg.tm bridge d0 (initList hf.tm lin) := by
                refine congrArg (TM2.Cfg.mk (some (Sum.inl (Sum.inl hf.tm.main)))
                  (hf.tm.initialState, hg.tm.initialState, none)) ?_
                funext k
                rcases k with _ | (k1 | k2)
                · exact initList_stk_ne C lin (k := (none : C.K)) (by intro h; cases h)
                · by_cases hk : k1 = hf.tm.k₀
                  · subst hk
                    exact (initList_stk_self C lin).trans (initList_stk_self hf.tm lin).symm
                  · exact (initList_stk_ne C lin (k := (some (Sum.inl k1) : C.K))
                      (by intro h; exact hk (Sum.inl.inj (Option.some.inj h)))).trans
                      (initList_stk_ne hf.tm lin hk).symm
                · exact initList_stk_ne C lin (k := (some (Sum.inr k2) : C.K)) (by intro h; cases h)
              have hhalt : phase1Cfg hf.tm hg.tm bridge d0 (haltList hf.tm out1) =
                  { l := some (Sum.inr false), var := (hf.tm.initialState, hg.tm.initialState, none),
                    stk := revStk hf.tm hg.tm out1 [] } := by
                refine congrArg (TM2.Cfg.mk (some (Sum.inr false)) (hf.tm.initialState, hg.tm.initialState, none)) ?_
                funext k
                rcases k with _ | (k1 | k2)
                · rfl
                · by_cases hk : k1 = hf.tm.k₁
                  · subst hk; dsimp [liftStk₁]; rw [haltList_stk_self hf.tm out1, revStk_inl_self]
                  · dsimp [liftStk₁]; rw [haltList_stk_ne hf.tm out1 hk, revStk_inl_ne hf.tm hg.tm out1 [] hk]
                · rfl
              rw [hinit, phase1_run hf.tm hg.tm bridge d0 ev1.steps (initList hf.tm lin) (haltList hf.tm out1)
                hf.tm.main rfl ev1.evals_in_steps, hhalt]
            have hmap : out1.map bridge = in2 := by
              simp only [out1, in2, List.map_map]
              congr 1
              funext x
              simp [bridge]
            have htr1 := transfer_rev hf.tm hg.tm bridge d0 out1 []
            have htr2 := transfer_fwd hf.tm hg.tm bridge d0 (out1.reverse.map bridge) []
            have hrev_id : (out1.reverse.map bridge).reverse ++ [] = in2 := by
              rw [← List.map_reverse, List.reverse_reverse, List.append_nil, hmap]
            rw [hrev_id] at htr2
            have hp2 := phase2_run hf.tm hg.tm bridge d0 ev2.steps (initList hg.tm in2) (haltList hg.tm out2)
              hg.tm.main rfl ev2.evals_in_steps
            have hhalt2 : phase2Cfg hf.tm hg.tm bridge d0 (haltList hg.tm out2) = haltList C out2 := by
              refine congrArg (TM2.Cfg.mk none (hf.tm.initialState, hg.tm.initialState, none)) ?_
              funext k
              rcases k with _ | (k1 | k2)
              · exact (haltList_stk_ne C out2 (k := (none : C.K)) (by intro h; cases h)).symm
              · exact (haltList_stk_ne C out2 (k := (some (Sum.inl k1) : C.K)) (by intro h; cases h)).symm
              · by_cases hk : k2 = hg.tm.k₁
                · subst hk
                  exact (haltList_stk_self hg.tm out2).trans (haltList_stk_self C out2).symm
                · exact (haltList_stk_ne hg.tm out2 hk).trans
                    (haltList_stk_ne C out2 (k := (some (Sum.inr k2) : C.K))
                      (by intro h; exact hk (Sum.inr.inj (Option.some.inj h)))).symm
            rw [hhalt2] at hp2
            change (flip bind C.step)^[ev2.steps + (out1.length + 1 + (out1.length + 1 + ev1.steps))]
              (some (initList C lin)) = some (haltList C out2)
            rw [Function.iterate_add_apply (f := flip bind C.step) ev2.steps (out1.length + 1 + (out1.length + 1 + ev1.steps))]
            rw [Function.iterate_add_apply (f := flip bind C.step) (out1.length + 1) (out1.length + 1 + ev1.steps)]
            rw [Function.iterate_add_apply (f := flip bind C.step) (out1.length + 1) ev1.steps]
            rw [hp1, htr1, List.append_nil]
            have hlenrev : (out1.reverse.map bridge).length = out1.length := by simp
            rw [← hlenrev, htr2, hp2]
          steps_le_m := by
            have hs1 : ev1.steps ≤ hf.time.eval (ea a).length := by
              simpa [lin, List.length_map] using ev1.steps_le_m
            have hs2 : ev2.steps ≤ hg.time.eval (eb (f a)).length := by
              simpa [in2, List.length_map] using ev2.steps_le_m
            have hmono : hg.time.eval (eb (f a)).length ≤ hg.time.eval (q.eval (ea a).length) :=
              nat_poly_eval_mono hg.time (hq a)
            have hout1 : out1.length ≤ q.eval (ea a).length := by
              simpa [out1, List.length_map] using hq a
            simp only [totalSteps, Polynomial.eval_add, Polynomial.eval_mul, Polynomial.eval_C,
              Polynomial.eval_comp]
            omega } }
  else
    let D := drainFinTM2 hf.tm hg.tm
    { tm := D
      inputAlphabet := hf.inputAlphabet
      outputAlphabet := hg.outputAlphabet
      time := Polynomial.X + 1 + Polynomial.C (hg.time.eval 0)
      outputsFun := fun a =>
        let lin := List.map hf.inputAlphabet.invFun (ea a)
        let ev2 := hg.outputsFun (f a)
        let out2 := List.map hg.outputAlphabet.invFun (ec (g (f a)))
        { steps := ev2.steps + (lin.length + 1)
          evals_in_steps := by
            have hEmpty : ∀ x : hg.tm.Γ hg.tm.k₀, False := fun x => hNonempty ⟨x⟩
            have heb_nil : eb (f a) = [] := by
              cases hy : eb (f a) with
              | nil => rfl
              | cons b _ => exact False.elim (hEmpty (hg.inputAlphabet.invFun b))
            have hev2_raw := ev2.evals_in_steps
            simp only [heb_nil, List.map_nil] at hev2_raw
            have hev2 : (flip bind hg.tm.step)^[ev2.steps] (some (initList hg.tm [])) = some (haltList hg.tm out2) :=
              hev2_raw
            have hinitD : initList D lin = ⟨some none, (hg.tm.initialState, false), drainStk hf.tm hg.tm lin⟩ := by
              refine congrArg (TM2.Cfg.mk (some none) (hg.tm.initialState, false)) ?_
              funext k
              rcases k with u | k2
              · rcases u with ⟨⟩
                exact initList_stk_self D lin
              · exact initList_stk_ne D lin (k := (Sum.inr k2 : D.K)) (by intro h; cases h)
            have hmidD : dCfg hf.tm hg.tm (initList hg.tm []) =
                ⟨some (some hg.tm.main), (hg.tm.initialState, false), liftDrainStk hf.tm hg.tm (initList hg.tm []).stk⟩ := rfl
            have hhaltD : dCfg hf.tm hg.tm (haltList hg.tm out2) = haltList D out2 := by
              refine congrArg (TM2.Cfg.mk none (hg.tm.initialState, false)) ?_
              funext k
              rcases k with u | k2
              · rcases u with ⟨⟩
                exact (haltList_stk_ne D out2 (k := (Sum.inl PUnit.unit : D.K)) (by intro h; cases h)).symm
              · by_cases hk : k2 = hg.tm.k₁
                · subst hk
                  exact (haltList_stk_self hg.tm out2).trans (haltList_stk_self D out2).symm
                · exact (haltList_stk_ne hg.tm out2 hk).trans
                    (haltList_stk_ne D out2 (k := (Sum.inr k2 : D.K))
                      (by intro h; exact hk (Sum.inr.inj h))).symm
            change (flip bind D.step)^[ev2.steps + (lin.length + 1)] (some (initList D lin)) = some (haltList D out2)
            rw [Function.iterate_add_apply, hinitD, drainLoop hf.tm hg.tm lin false, ← hmidD,
              drainRun hf.tm hg.tm ev2.steps (initList hg.tm []) (haltList hg.tm out2) hg.tm.main rfl hev2, hhaltD]
          steps_le_m := by
            have hEmpty : ∀ x : hg.tm.Γ hg.tm.k₀, False := fun x => hNonempty ⟨x⟩
            have heb_nil : eb (f a) = [] := by
              cases hy : eb (f a) with
              | nil => rfl
              | cons b _ => exact False.elim (hEmpty (hg.inputAlphabet.invFun b))
            have hs2_raw := ev2.steps_le_m
            simp only [heb_nil, List.length_nil] at hs2_raw
            simp only [lin, List.length_map, Polynomial.eval_add, Polynomial.eval_X, Polynomial.eval_one, Polynomial.eval_C]
            omega } }

/-- Alias for `compTM2ComputableInPolyTime` matching Mathlib naming conventions. -/
noncomputable def comp {α β γ αΓ βΓ γΓ : Type}
    {ea : α → List αΓ} {eb : β → List βΓ} {ec : γ → List γΓ}
    {f : α → β} {g : β → γ}
    (hg : @TM2ComputableInPolyTime β γ βΓ γΓ eb ec g)
    (hf : @TM2ComputableInPolyTime α β αΓ βΓ ea eb f) :
    @TM2ComputableInPolyTime α γ αΓ γΓ ea ec (g ∘ f) :=
  compTM2ComputableInPolyTime hg hf

/-- Nonempty existential wrapper for polytime TM2 composition. -/
theorem tm2_polytime_comp {α β γ αΓ βΓ γΓ : Type}
    {ea : α → List αΓ} {eb : β → List βΓ} {ec : γ → List γΓ}
    {f : α → β} {g : β → γ}
    (hg : Nonempty (@TM2ComputableInPolyTime β γ βΓ γΓ eb ec g))
    (hf : Nonempty (@TM2ComputableInPolyTime α β αΓ βΓ ea eb f)) :
    Nonempty (@TM2ComputableInPolyTime α γ αΓ γΓ ea ec (g ∘ f)) :=
  let ⟨g'⟩ := hg
  let ⟨f'⟩ := hf
  ⟨compTM2ComputableInPolyTime g' f'⟩

end Composition

section Combinators

/-- Extensional transport along `∀ a, f a = g a` for `TM2ComputableInPolyTime`. -/
noncomputable def congrTM2ComputableInPolyTime {α β αΓ βΓ : Type}
    {ea : α → List αΓ} {eb : β → List βΓ} {f g : α → β}
    (h : ∀ a, f a = g a) (hf : @TM2ComputableInPolyTime α β αΓ βΓ ea eb f) :
    @TM2ComputableInPolyTime α β αΓ βΓ ea eb g where
  tm := hf.tm
  inputAlphabet := hf.inputAlphabet
  outputAlphabet := hf.outputAlphabet
  time := hf.time
  outputsFun a := by
    have hfun : f a = g a := h a
    rw [← hfun]
    exact hf.outputsFun a

/-- If `f` is polytime TM2-computable and `M ∈ P`, then `fun x => M (f x)` is in `P`. -/
theorem inP_comp_polytime (M : Lang) (f : List Bool → List Bool)
    (hf : Nonempty (@TM2ComputableInPolyTime (List Bool) (List Bool) Bool Bool id id f))
    (hM : InP M) :
    InP (fun x => M (f x)) := by
  rcases hf with ⟨fTM⟩
  rcases hM with ⟨mTM⟩
  exact ⟨compTM2ComputableInPolyTime mTM fTM⟩

/-- `InP` is invariant under pointwise extensional equality. -/
theorem inP_congr {L M : Lang} (h : ∀ x, L x = M x) : InP L ↔ InP M := by
  constructor
  · rintro ⟨hL⟩
    exact ⟨congrTM2ComputableInPolyTime h hL⟩
  · rintro ⟨hM⟩
    exact ⟨congrTM2ComputableInPolyTime (fun x => (h x).symm) hM⟩

/-- `InNP` is invariant under pointwise extensional equality. -/
theorem inNP_congr {L M : Lang} (h : ∀ x, L x = M x) : InNP L ↔ InNP M := by
  constructor
  · rintro ⟨p, V, hV, hSpec⟩
    refine ⟨p, V, hV, fun x => ?_⟩
    rw [← h x]
    exact hSpec x
  · rintro ⟨p, V, hV, hSpec⟩
    refine ⟨p, V, hV, fun x => ?_⟩
    rw [h x]
    exact hSpec x

private def notBoolFinTM2 : FinTM2 where
  K := Bool
  k₀ := false
  k₁ := true
  Γ _ := Bool
  Λ := Bool
  main := false
  σ := Bool
  initialState := false
  m
    | false =>
        TM2.Stmt.pop false (fun _ o => match o with | some b => !b | none => true)
          (TM2.Stmt.goto (fun _ => true))
    | true =>
        TM2.Stmt.push true (fun v => v)
          (TM2.Stmt.load (fun _ => false) TM2.Stmt.halt)

/-- Polytime TM2 machine computing Boolean negation on 1-bit `encodeBoolOut`. -/
noncomputable def notBoolTM2 :
    @TM2ComputableInPolyTime Bool Bool Bool Bool encodeBoolOut encodeBoolOut Bool.not where
  tm := notBoolFinTM2
  inputAlphabet := Equiv.refl _
  outputAlphabet := Equiv.refl _
  time := 2
  outputsFun b :=
    { steps := 2
      evals_in_steps := by
        have hstep1 :
            notBoolFinTM2.step (initList notBoolFinTM2 [b]) =
              some ⟨some true, !b, fun _ => []⟩ := by
          simp only [FinTM2.step, TM2.step, initList, notBoolFinTM2, TM2.stepAux]
          refine congrArg some (congrArg (TM2.Cfg.mk (some true) (!b)) ?_)
          funext k
          cases k <;> rfl
        have hstep2 :
            notBoolFinTM2.step ⟨some true, !b, fun _ => []⟩ =
              some (haltList notBoolFinTM2 [!b]) := by
          simp only [FinTM2.step, TM2.step, haltList, notBoolFinTM2, TM2.stepAux]
          refine congrArg some (congrArg (TM2.Cfg.mk none false) ?_)
          funext k
          cases k <;> rfl
        change (flip bind notBoolFinTM2.step)^[2] (some (initList notBoolFinTM2 [b])) =
          some (haltList notBoolFinTM2 [!b])
        rw [Function.iterate_succ_apply, Function.iterate_one]
        have hb1 : flip bind notBoolFinTM2.step (some (initList notBoolFinTM2 [b])) = notBoolFinTM2.step (initList notBoolFinTM2 [b]) := rfl
        rw [hb1, hstep1]
        exact hstep2
      steps_le_m := by simp }

/-- `P` is closed under Boolean complement. -/
theorem inP_not {L : Lang} (hL : InP L) : InP (fun x => !(L x)) := by
  rcases hL with ⟨lTM⟩
  exact ⟨compTM2ComputableInPolyTime notBoolTM2 lTM⟩

end Combinators

end PvsNP.TM2Lib
