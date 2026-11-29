import Statement
import PvsNP.Core
import PvsNP.Problems
import PvsNP.Bridge
import PvsNP.Verified.V_V7_W001_A0004_T2_489357
import PvsNP.Verified.V_V7_W001_A0003_T5_877049
import PvsNP.Verified.V_V7_W002_A0007_T4_702727
namespace PvsNP.Verified.Attempt_V7_W004_A0015

/-- Cook–Levin in a circuit-computable, exactly padded reduction format. -/
abbrev Sub_1 : Prop :=
  ∀ L : _root_.Statement.Lang, _root_.Statement.InNP L →
    ∃ (f : List Bool → List Bool) (q r : Polynomial ℕ),
      (∀ x : List Bool, L x = _root_.PvsNP.Problems.satLang (f x)) ∧
      (∀ x : List Bool, (f x).length = q.eval x.length) ∧
      (∀ n k : ℕ,
        _root_.Statement.ComputesB2 n
          (fun x : Fin n → Bool =>
            _root_.PvsNP.Problems.getBit (f (List.ofFn x)) k)
          (r.eval n))

/-- Circuit composition transfers polynomial circuit complexity across such a reduction. -/
abbrev Sub_2 : Prop :=
  ∀ (L M : _root_.Statement.Lang) (f : List Bool → List Bool)
    (q r : Polynomial ℕ),
    (∀ x : List Bool, L x = M (f x)) →
    (∀ x : List Bool, (f x).length = q.eval x.length) →
    (∀ n k : ℕ,
      _root_.Statement.ComputesB2 n
        (fun x : Fin n → Bool =>
          _root_.PvsNP.Problems.getBit (f (List.ofFn x)) k)
        (r.eval n)) →
    _root_.Statement.InPpoly M → _root_.Statement.InPpoly L

theorem sat_ppoly_transfer_reduction :
    Sub_1 → Sub_2 →
      _root_.Statement.InPpoly _root_.PvsNP.Problems.satLang →
        ∀ L : _root_.Statement.Lang, _root_.Statement.InNP L →
          _root_.Statement.InPpoly L := by
  intro hCookLevin hCompose hSat L hL
  obtain ⟨f, q, r, hCorrect, hLength, hBits⟩ := hCookLevin L hL
  exact hCompose L _root_.PvsNP.Problems.satLang f q r
    hCorrect hLength hBits hSat

end PvsNP.Verified.Attempt_V7_W004_A0015
