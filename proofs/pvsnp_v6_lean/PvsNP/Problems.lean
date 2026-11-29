import Statement
import Mathlib.Tactic

/-!
# PvsNP.Problems — Concrete Binary CNF-SAT Problem Spine

Defines a concrete prefix-decodable binary CNF representation (`satLang : Statement.Lang`)
over `{0,1}*` without changing `Statement.lean`. Zero `sorry`, standard axioms only.
-/

namespace PvsNP.Problems

open Statement

/-- Literal `(polarity, variableIndex)` where `true` denotes a positive literal. -/
abbrev Lit : Type := Bool × ℕ

/-- Disjunctive clause of literals. -/
abbrev Clause : Type := List Lit

/-- Conjunctive normal form formula. -/
abbrev CNF : Type := List Clause

/-- Safe out-of-bounds-defaulting bit lookup in a Boolean assignment. -/
def getBit : List Bool → ℕ → Bool
  | [], _ => false
  | b :: _, 0 => b
  | _ :: rest, n + 1 => getBit rest n

/-- Evaluate a literal under assignment `assign`. -/
def evalLit (assign : List Bool) (l : Lit) : Bool :=
  (getBit assign l.2) == l.1

/-- Evaluate a clause under `assign`. -/
def evalClause (assign : List Bool) (c : Clause) : Bool :=
  c.any (evalLit assign)

/-- Evaluate a CNF formula under `assign`. -/
def evalCNF (assign : List Bool) (F : CNF) : Bool :=
  F.all (evalClause assign)

/--
2-bit streaming CNF decoder step on `(clauses, curClause, curVar)`:
- `(false, false)`: finish `curClause` and append to `clauses`
- `(true, true)`: increment unary variable index `curVar`
- `(true, false)`: emit positive literal `(true, curVar)` and reset `curVar := 0`
- `(false, true)`: emit negative literal `(false, curVar)` and reset `curVar := 0`
-/
def decodeStep (st : CNF × Clause × ℕ) (b1 b2 : Bool) : CNF × Clause × ℕ :=
  let clauses := st.1
  let curClause := st.2.1
  let curVar := st.2.2
  match b1, b2 with
  | false, false => (clauses ++ [curClause], [], 0)
  | true, true => (clauses, curClause, curVar + 1)
  | true, false => (clauses, curClause ++ [(true, curVar)], 0)
  | false, true => (clauses, curClause ++ [(false, curVar)], 0)

/-- Decode pairs of bits into an optional CNF formula. -/
def decodePairs : List Bool → CNF × Clause × ℕ → Option CNF
  | [], (clauses, [], 0) => some clauses
  | [], _ => none
  | [_], _ => none
  | b1 :: b2 :: rest, st => decodePairs rest (decodeStep st b1 b2)

/-- Canonical decoder `decodeCNF? : {0,1}* → Option CNF`. -/
def decodeCNF? (x : List Bool) : Option CNF :=
  decodePairs x ([], [], 0)

/-- Exhaustive bounded check for an extension `tail` of length `≤ k` satisfying `F`. -/
def existsAssignUpTo : ℕ → CNF → List Bool → Bool
  | 0, F, acc => evalCNF acc F
  | k + 1, F, acc =>
      evalCNF acc F || existsAssignUpTo k F (acc ++ [false]) || existsAssignUpTo k F (acc ++ [true])

/-- Soundness and completeness of `existsAssignUpTo` over witness length `≤ k`. -/
theorem existsAssignUpTo_iff (k : ℕ) (F : CNF) (acc : List Bool) :
    existsAssignUpTo k F acc = true ↔
      ∃ tail : List Bool, tail.length ≤ k ∧ evalCNF (acc ++ tail) F = true := by
  induction k generalizing acc with
  | zero =>
    simp only [existsAssignUpTo]
    constructor
    · intro h
      exact ⟨[], by simp, by simpa using h⟩
    · rintro ⟨tail, hlen, ht⟩
      cases tail with
      | nil => simpa using ht
      | cons _ _ => simp at hlen
  | succ k ih =>
    simp only [existsAssignUpTo, Bool.or_eq_true]
    constructor
    · intro h
      rcases h with (h0 | hF) | hT
      · exact ⟨[], by simp, by simpa using h0⟩
      · rcases (ih (acc ++ [false])).mp hF with ⟨tail, hlen, hok⟩
        refine ⟨false :: tail, by simp [hlen], ?_⟩
        simpa [List.append_assoc] using hok
      · rcases (ih (acc ++ [true])).mp hT with ⟨tail, hlen, hok⟩
        refine ⟨true :: tail, by simp [hlen], ?_⟩
        simpa [List.append_assoc] using hok
    · rintro ⟨tail, hlen, hok⟩
      cases tail with
      | nil =>
        left; left
        simpa using hok
      | cons b rest =>
        have hlen' : rest.length ≤ k := by
          simp only [List.length_cons] at hlen
          omega
        cases b
        · left; right
          rw [ih (acc ++ [false])]
          refine ⟨rest, hlen', ?_⟩
          simpa [List.append_assoc] using hok
        · right
          rw [ih (acc ++ [true])]
          refine ⟨rest, hlen', ?_⟩
          simpa [List.append_assoc] using hok

/-- Concrete binary CNF-SAT decision language over `Statement.Lang`. -/
def satLang (x : List Bool) : Bool :=
  match decodeCNF? x with
  | none => false
  | some F => existsAssignUpTo x.length F []

/-- Membership in `satLang` is equivalent to decodability plus a bounded satisfying assignment. -/
theorem satLang_iff_exists_witness (x : List Bool) :
    satLang x = true ↔
      ∃ F : CNF, decodeCNF? x = some F ∧ ∃ w : List Bool, w.length ≤ x.length ∧ evalCNF w F = true := by
  unfold satLang
  cases hdec : decodeCNF? x with
  | none =>
    simp
  | some F =>
    simp only [existsAssignUpTo_iff, List.nil_append]
    constructor
    · intro hw
      exact ⟨F, rfl, hw⟩
    · rintro ⟨F', hEq, hw⟩
      cases hEq
      exact hw

/-- Empty formula (`[]`) is trivially satisfiable. -/
theorem satLang_nil : satLang [] = true := rfl

/-- Single empty clause `[false, false]` is unsatisfiable. -/
theorem satLang_empty_clause : satLang [false, false] = false := rfl

/-- Single positive unit clause `[true, false, false, false]` is satisfiable. -/
theorem satLang_single_pos_sat : satLang [true, false, false, false] = true := rfl

/-- `satLang` is non-constant (`satLang ≠ fun _ => b` for every `b : Bool`). -/
theorem satLang_ne_const (b : Bool) : satLang ≠ (fun _ => b) := by
  intro h
  cases b
  · have h0 : satLang [] = false := congrFun h []
    simp [satLang_nil] at h0
  · have h1 : satLang [false, false] = true := congrFun h [false, false]
    simp [satLang_empty_clause] at h1

end PvsNP.Problems
