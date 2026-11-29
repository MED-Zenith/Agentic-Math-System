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
namespace PvsNP.Verified.Attempt_V7_W005_A0020

/-- The uniform, exactly padded Cook–Levin construction. -/
def Sub_1 : Prop :=
  ∀ L : _root_.Statement.Lang, _root_.Statement.InNP L →
    ∃ (f : List Bool → List Bool) (q : Polynomial ℕ),
      (∀ x : List Bool, L x = _root_.PvsNP.Problems.satLang (f x)) ∧
      (∀ x : List Bool, (f x).length = q.eval x.length) ∧
      Nonempty
        (@Turing.TM2ComputableInPolyTime
          (List Bool) (List Bool) Bool Bool id id f)

/-- Polynomial-time TM2 output computations have polynomial-size output-bit circuits. -/
def Sub_2 : Prop :=
  ∀ (f : List Bool → List Bool) (q : Polynomial ℕ),
    Nonempty
      (@Turing.TM2ComputableInPolyTime
        (List Bool) (List Bool) Bool Bool id id f) →
    (∀ x : List Bool, (f x).length = q.eval x.length) →
    ∃ r : Polynomial ℕ,
      ∀ n k : ℕ,
        _root_.Statement.ComputesB2 n
          (fun x : Fin n → Bool =>
            _root_.PvsNP.Problems.getBit (f (List.ofFn x)) k)
          (r.eval n)

theorem cook_levin_exact_padding_output_bits_reduction :
    Sub_1 → Sub_2 →
      ∀ L : _root_.Statement.Lang, _root_.Statement.InNP L →
        ∃ (f : List Bool → List Bool) (q r : Polynomial ℕ),
          (∀ x : List Bool,
            L x = _root_.PvsNP.Problems.satLang (f x)) ∧
          (∀ x : List Bool, (f x).length = q.eval x.length) ∧
          (∀ n k : ℕ,
            _root_.Statement.ComputesB2 n
              (fun x : Fin n → Bool =>
                _root_.PvsNP.Problems.getBit (f (List.ofFn x)) k)
              (r.eval n)) := by
  intro hConstruct hCompile L hL
  obtain ⟨f, q, hCorrect, hLength, hPolyTime⟩ := hConstruct L hL
  obtain ⟨r, hCircuits⟩ := hCompile f q hPolyTime hLength
  exact ⟨f, q, r, hCorrect, hLength, hCircuits⟩

end PvsNP.Verified.Attempt_V7_W005_A0020
