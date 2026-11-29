import Statement
import PvsNP.Core
import PvsNP.Problems
import Mathlib.Tactic

/-!
# PvsNP.Bridge — Clean Deduped Circuit Composition & Separation Spine

Consolidated non-trivial circuit and complexity-separation bridges built atop `Statement`,
`PvsNP.Core`, and `PvsNP.Problems`. Zero `sorry`, standard axioms only.
-/

namespace PvsNP.Bridge

open Statement

/-- Any two `baseWire n` functions agree on all wires `i < 2 + n`. -/
theorem baseWire_eq_of_lt {n : ℕ} {w v : ℕ → (Fin n → Bool) → Bool}
    (hw : baseWire n w) (hv : baseWire n v) {i : ℕ} (hi : i < 2 + n) :
    w i = v i := by
  rcases hw with ⟨hw0, hw1, hwr⟩
  rcases hv with ⟨hv0, hv1, hvr⟩
  by_cases hi0 : i = 0
  · subst i
    rw [hw0, hv0]
  by_cases hi1 : i = 1
  · subst i
    rw [hw1, hv1]
  let r : Fin n := ⟨i - 2, by omega⟩
  have hir : i = 2 + r.1 := by
    dsimp [r]
    omega
  rw [hir, hwr r, hvr r]

/-- Negating the output of a size-`s` B2 circuit requires at most `s + 1` gates. -/
theorem computesB2_not {n s : ℕ} {f : (Fin n → Bool) → Bool}
    (hc : ComputesB2 n f s) :
    ComputesB2 n (fun x => !(f x)) (s + 1) := by
  rcases hc with ⟨w, hb, hgates, out, hout, hwf⟩
  let w' : ℕ → (Fin n → Bool) → Bool := fun k =>
    if k < 2 + n + s then w k
    else if k = 2 + n + s then (fun x => !(w out x))
    else (fun _ => false)
  refine ⟨w', ?_, ?_, 2 + n + s, by omega, ?_⟩
  · have h0 : 0 < 2 + n + s := by omega
    have h1 : 1 < 2 + n + s := by omega
    refine ⟨?_, ?_, fun r => ?_⟩
    · simp [w', h0, hb.1]
    · simp [w', h1, hb.2.1]
    · have hr : 2 + r.1 < 2 + n + s := by omega
      simp [w', hr, hb.2.2 r]
  · intro g hg
    by_cases hgs : g < s
    · rcases hgates g hgs with ⟨op, i, j, hi, hj, hwg⟩
      have hwg' : 2 + n + g < 2 + n + s := by omega
      have hi' : i < 2 + n + s := by omega
      have hj' : j < 2 + n + s := by omega
      refine ⟨op, i, j, hi, hj, ?_⟩
      simp [w', hwg', hi', hj', hwg]
    · have hge : g = s := by omega
      rcases hge with rfl
      refine ⟨(fun a _ => !a), out, 0, hout, by omega, ?_⟩
      simp [w', hout]
  · simp [w', hwf]

/-- `P/poly` is closed under Boolean complement. -/
theorem inPpoly_not {L : Lang} (hL : InPpoly L) : InPpoly (fun x => !(L x)) := by
  rcases hL with ⟨p, hp⟩
  refine ⟨p + 1, fun n => ?_⟩
  rw [Polynomial.eval_add, Polynomial.eval_one]
  exact computesB2_not (hp n)

/-- Concatenate two circuits and combine their outputs with one additional gate. -/
theorem computesB2_append {n s t : ℕ} {f g : (Fin n → Bool) → Bool}
    (hf : ComputesB2 n f s) (hg : ComputesB2 n g t)
    (op : Bool → Bool → Bool) :
    ComputesB2 n (fun x => op (f x) (g x)) (s + t + 1) := by
  rcases hf with ⟨wf, hwf, hgatesf, outf, houtf, houtfEq⟩
  rcases hg with ⟨wg, hwg, hgatesg, outg, houtg, houtgEq⟩
  let shift : ℕ → ℕ := fun i => if i < 2 + n then i else i + s
  let W : ℕ → (Fin n → Bool) → Bool := fun k =>
    if k < 2 + n + s then wf k
    else if k < 2 + n + s + t then wg (k - s)
    else fun x => op (wf outf x) (wg outg x)
  have hWfirst : ∀ k : ℕ, k < 2 + n + s → W k = wf k := by
    intro k hk
    simp [W, hk]
  have hWshift : ∀ (i h : ℕ), h ≤ t → i < 2 + n + h →
      W (shift i) = wg i := by
    intro i h hht hi
    by_cases hib : i < 2 + n
    · have hsi : shift i = i := by simp [shift, hib]
      rw [hsi, hWfirst i (by omega)]
      exact baseWire_eq_of_lt hwf hwg hib
    · have hsi : shift i = i + s := by simp [shift, hib]
      rw [hsi]
      have hnot : ¬ i + s < 2 + n + s := by omega
      have hlt : i + s < 2 + n + s + t := by omega
      have hsub : i + s - s = i := by omega
      simp [W, hnot, hlt, hsub]
  have hWbase : baseWire n W := by
    refine ⟨?_, ?_, ?_⟩
    · rw [hWfirst 0 (by omega)]
      exact hwf.1
    · rw [hWfirst 1 (by omega)]
      exact hwf.2.1
    · intro r
      rw [hWfirst (2 + r.1) (by have := r.isLt; omega)]
      exact hwf.2.2 r
  have hWlast : W (2 + n + (s + t)) =
      fun x => op (wf outf x) (wg outg x) := by
    have hnot1 : ¬ 2 + n + (s + t) < 2 + n + s := by omega
    have hnot2 : ¬ 2 + n + (s + t) < 2 + n + s + t := by omega
    simp [W, hnot1, hnot2]
  refine ⟨W, hWbase, ?_, ?_⟩
  · intro G hG
    by_cases hGf : G < s
    · rcases hgatesf G hGf with ⟨u, i, j, hi, hj, hwire⟩
      refine ⟨u, i, j, hi, hj, ?_⟩
      rw [hWfirst (2 + n + G) (by omega), hwire,
        hWfirst i (by omega), hWfirst j (by omega)]
    by_cases hGg : G < s + t
    · let h := G - s
      have hGs : s ≤ G := by omega
      have hGdef : G = s + h := by
        dsimp [h]
        omega
      have hht : h < t := by
        dsimp [h]
        omega
      rcases hgatesg h hht with ⟨u, i, j, hi, hj, hwire⟩
      refine ⟨u, shift i, shift j, ?_, ?_, ?_⟩
      · by_cases hib : i < 2 + n
        · simp [shift, hib]
          omega
        · simp [shift, hib]
          omega
      · by_cases hjb : j < 2 + n
        · simp [shift, hjb]
          omega
        · simp [shift, hjb]
          omega
      · have hWgate : W (2 + n + G) = wg (2 + n + h) := by
          have hnot : ¬ 2 + n + G < 2 + n + s := by omega
          have hlt : 2 + n + G < 2 + n + s + t := by omega
          have hsub : 2 + n + G - s = 2 + n + h := by omega
          simp [W, hnot, hlt, hsub]
        rw [hWgate, hwire,
          hWshift i h hht.le hi, hWshift j h hht.le hj]
    · have hGdef : G = s + t := by omega
      subst G
      refine ⟨op, outf, shift outg, ?_, ?_, ?_⟩
      · omega
      · by_cases hob : outg < 2 + n
        · simp [shift, hob]
          omega
        · simp [shift, hob]
          omega
      · rw [hWlast, hWfirst outf houtf,
          hWshift outg t (le_refl t) houtg]
  · refine ⟨2 + n + (s + t), by omega, ?_⟩
    rw [hWlast, houtfEq, houtgEq]

/-- `P/poly` is closed under every pointwise binary Boolean operation. -/
theorem inPpoly_binary {L M : Lang} (hL : InPpoly L) (hM : InPpoly M)
    (op : Bool → Bool → Bool) :
    InPpoly (fun x => op (L x) (M x)) := by
  rcases hL with ⟨p, hp⟩
  rcases hM with ⟨q, hq⟩
  refine ⟨p + q + 1, ?_⟩
  intro n
  have h := computesB2_append (hp n) (hq n) op
  rw [Polynomial.eval_add, Polynomial.eval_add, Polynomial.eval_one]
  change ComputesB2 n
    (fun x : Fin n → Bool => op (L (List.ofFn x)) (M (List.ofFn x)))
    (p.eval n + q.eval n + 1)
  exact h

/-- Fixing input zero to a Boolean constant does not increase B2 circuit size. -/
theorem computesB2_restrict_zero {n s : ℕ} {f : (Fin (n + 1) → Bool) → Bool}
    (b : Bool) (hf : ComputesB2 (n + 1) f s) :
    ComputesB2 n (fun x => f (Fin.cases b x)) s := by
  rcases hf with ⟨w, ⟨hw0, hw1, hwvar⟩, hwgates, out, houtlt, hwout⟩
  let insertWire : ℕ → ℕ := fun k => if k < 2 then k else k + 1
  let dropWire : ℕ → ℕ := fun k =>
    if k = 2 then (if b then 1 else 0) else if 2 < k then k - 1 else k
  let v : ℕ → (Fin n → Bool) → Bool :=
    fun k x => w (insertWire k) (Fin.cases b x)
  have hv0 : v 0 = (fun _ => false) := by
    funext x
    change w (insertWire 0) (Fin.cases b x) = false
    have hi : insertWire 0 = 0 := by simp [insertWire]
    rw [hi]
    exact congrFun hw0 (Fin.cases b x)
  have hv1 : v 1 = (fun _ => true) := by
    funext x
    change w (insertWire 1) (Fin.cases b x) = true
    have hi : insertWire 1 = 1 := by simp [insertWire]
    rw [hi]
    exact congrFun hw1 (Fin.cases b x)
  have hvinput : ∀ r : Fin n, v (2 + r.1) = (fun x => x r) := by
    intro r
    funext x
    change w (insertWire (2 + r.1)) (Fin.cases b x) = x r
    have hidx : insertWire (2 + r.1) = 2 + (Fin.succ r).1 := by
      simp [insertWire, Fin.succ, Nat.add_assoc]; omega
    rw [hidx]
    have hr := congrFun (hwvar (Fin.succ r)) (Fin.cases b x)
    simpa using hr
  have hw2 : w 2 = (fun y => y 0) := by
    simpa using hwvar (0 : Fin (n + 1))
  have hdrop_insert (k : ℕ) (hk : k ≠ 2) : insertWire (dropWire k) = k := by
    by_cases hkt : 2 < k
    · have hdrop : dropWire k = k - 1 := by
        simp [dropWire, hk, hkt]
      calc
        insertWire (dropWire k) = insertWire (k - 1) := by rw [hdrop]
        _ = (k - 1) + 1 := by simp [insertWire]; omega
        _ = k := by omega
    · have hkl : k < 2 := by omega
      have hdrop : dropWire k = k := by
        simp [dropWire, hk, hkt]
      calc
        insertWire (dropWire k) = insertWire k := by rw [hdrop]
        _ = k := by simp [insertWire]; omega
  have hmap (k : ℕ) :
      v (dropWire k) = (fun x => w k (Fin.cases b x)) := by
    by_cases hk : k = 2
    · subst k
      cases b <;> simp [dropWire, v, insertWire, hw0, hw1, hw2]
    · funext x
      change w (insertWire (dropWire k)) (Fin.cases b x) = w k (Fin.cases b x)
      rw [hdrop_insert k hk]
  have hdrop_lt (k K : ℕ) (hK : 2 ≤ K) (hk : k < K + 1) :
      dropWire k < K := by
    by_cases hk2 : k = 2
    · subst k
      cases b <;> simp [dropWire] <;> omega
    · by_cases hkt : 2 < k
      · have hdrop : dropWire k = k - 1 := by
          simp [dropWire, hk2, hkt]
        rw [hdrop]
        omega
      · have hdrop : dropWire k = k := by
          simp [dropWire, hk2, hkt]
        rw [hdrop]
        omega
  refine ⟨v, ⟨hv0, hv1, hvinput⟩, ?_, ?_⟩
  · intro g hg
    rcases hwgates g hg with ⟨op, i, j, hi, hj, hwg⟩
    refine ⟨op, dropWire i, dropWire j, ?_, ?_, ?_⟩
    · exact hdrop_lt i (2 + n + g) (by omega) (by omega)
    · exact hdrop_lt j (2 + n + g) (by omega) (by omega)
    · have hsrc : insertWire (2 + n + g) = 2 + (n + 1) + g := by
        simp only [insertWire]
        split_ifs <;> omega
      funext x
      change w (insertWire (2 + n + g)) (Fin.cases b x) =
        op (v (dropWire i) x) (v (dropWire j) x)
      rw [hsrc]
      rw [congrFun (hmap i) x, congrFun (hmap j) x]
      exact congrFun hwg (Fin.cases b x)
  · refine ⟨dropWire out, hdrop_lt out (2 + n + s) (by omega) (by omega), ?_⟩
    calc
      v (dropWire out) = (fun x => w out (Fin.cases b x)) := hmap out
      _ = (fun x => f (Fin.cases b x)) := by rw [hwout]

/-- A size lower bound for either zero-input restriction yields the same lower bound for `f`. -/
theorem not_computesB2_of_restrict_zero {n s : ℕ}
    {f : (Fin (n + 1) → Bool) → Bool} (b : Bool)
    (h : ¬ ComputesB2 n (fun x => f (Fin.cases b x)) s) :
    ¬ ComputesB2 (n + 1) f s :=
  fun hf => h (computesB2_restrict_zero b hf)

/-- Every 0-input slice is constant (`L []`) and hence computed with `s` gates for any `s`. -/
theorem computesB2_slice_zero (L : Lang) (s : ℕ) : ComputesB2 0 (sliceLang L 0) s := by
  have hfn : sliceLang L 0 = fun _ => L [] := by
    funext x
    simp [sliceLang, List.ofFn_zero]
  rw [hfn]
  cases hL : L []
  · exact PvsNP.Core.computesB2_mono (Nat.zero_le s) (PvsNP.Core.computesB2_false 0)
  · exact PvsNP.Core.computesB2_mono (Nat.zero_le s) (PvsNP.Core.computesB2_true 0)

/-- `NP ⊈ P/poly` directly implies super-polynomial circuit lower bounds for an NP language. -/
theorem np_not_in_ppoly_implies_superpoly_np_circuit_lb :
    Statement.NP_not_in_Ppoly → Statement.SuperPoly_NP_Circuit_LB := by
  rintro ⟨L, hNP, hNotPpoly⟩
  refine ⟨L, hNP, fun d => ?_⟩
  by_contra hAll
  push Not at hAll
  refine hNotPpoly ⟨Polynomial.X ^ d, fun n => ?_⟩
  by_cases hn : n = 0
  · subst hn
    exact computesB2_slice_zero L _
  · have hge : n ≥ 1 := Nat.pos_of_ne_zero hn
    simpa [Polynomial.eval_pow, Polynomial.eval_X] using hAll n hge

/-- Classical equivalence `P ≠ NP ↔ ¬ (P = NP)`. -/
theorem p_ne_np_iff_not_p_eq_np : Statement.P_ne_NP ↔ ¬ Statement.P_eq_NP := by
  unfold Statement.P_ne_NP Statement.P_eq_NP
  push Not
  rfl

/-- Under `P ⊆ P/poly`, non-membership in `P/poly` implies non-membership in `P`. -/
theorem not_inP_of_not_inPpoly
    (hSim : ∀ L : Lang, InP L → InPpoly L)
    {L : Lang} (hHard : ¬ InPpoly L) : ¬ InP L :=
  fun hP => hHard (hSim L hP)

/-- Karp-Lipton baseline separation bridge: `(P ⊆ P/poly) → (NP ⊈ P/poly) → P ≠ NP`. -/
theorem p_ne_np_of_np_not_in_ppoly
    (hSim : ∀ L : Lang, InP L → InPpoly L)
    (hNP : Statement.NP_not_in_Ppoly) : Statement.P_ne_NP := by
  rcases hNP with ⟨L, hL_np, hL_hard⟩
  exact ⟨L, hL_np, not_inP_of_not_inPpoly hSim hL_hard⟩

/-- Concrete SAT witness bridge into `NP_not_in_Ppoly`. -/
theorem np_not_in_ppoly_of_sat
    (hSatNP : Statement.InNP PvsNP.Problems.satLang)
    (hSatHard : ¬ Statement.InPpoly PvsNP.Problems.satLang) :
    Statement.NP_not_in_Ppoly :=
  ⟨PvsNP.Problems.satLang, hSatNP, hSatHard⟩

/-- Root Spine Theorem: `InNP satLang → (P ⊆ P/poly) → (¬ InPpoly satLang) → P ≠ NP`. -/
theorem p_ne_np_of_sat_spine
    (hSatNP : Statement.InNP PvsNP.Problems.satLang)
    (hSim : ∀ L : Lang, InP L → InPpoly L)
    (hSatHard : ¬ Statement.InPpoly PvsNP.Problems.satLang) :
    Statement.P_ne_NP :=
  p_ne_np_of_np_not_in_ppoly hSim (np_not_in_ppoly_of_sat hSatNP hSatHard)

end PvsNP.Bridge
