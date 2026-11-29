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
import PvsNP.Verified.V_V7_W005_A0020_T3_940176
import PvsNP.Verified.V_V7_W005_A0019_T5_593681
import PvsNP.Verified.V_V7_W007_A0026_T3_41406
import PvsNP.Verified.V_V7_W008_A0032_T1_165337
import PvsNP.Verified.V_V7_W008_A0030_T1_504709
import PvsNP.Verified.V_V7_W009_A0036_T2_442360
import PvsNP.Verified.V_V7_W009_A0035_T3_201699
import PvsNP.Verified.V_V7_W010_A0040_T2_439361
import PvsNP.Verified.V_V7_W010_A0038_T5_492015
import PvsNP.Verified.V_V7_W010_A0039_T4_896330
import PvsNP.Verified.V_V7_W011_A0041_T4_494678
import PvsNP.Verified.V_V7_W011_A0042_T4_34997
namespace PvsNP.Verified.Attempt_V7_W012_A0045

/-- Cook–Levin tableau construction, exposing the generated SAT instance through
polynomial-time length and output-bit oracles. -/
abbrev Sub_1 : Prop :=
  ∀ (L : _root_.Statement.Lang) (p : Polynomial ℕ)
    (V : List Bool × List Bool → Bool),
    Nonempty (@Turing.TM2ComputableInPolyTime
      (List Bool × List Bool) Bool (Option Bool) Bool
      _root_.Statement.encodeWitnessPair _root_.Statement.encodeBoolOut V) →
    (∀ x : List Bool,
      L x = true ↔
        ∃ w : List Bool, w.length ≤ p.eval x.length ∧ V (x, w) = true) →
    ∃ (len : List Bool → List Bool)
      (bit : List Bool × List Bool → Bool) (q : Polynomial ℕ),
      Nonempty (@Turing.TM2ComputableInPolyTime
        (List Bool) (List Bool) Bool Bool id id len) ∧
      Nonempty (@Turing.TM2ComputableInPolyTime
        (List Bool × List Bool) Bool (Option Bool) Bool
        _root_.Statement.encodeWitnessPair _root_.Statement.encodeBoolOut bit) ∧
      (∀ x : List Bool, (len x).length ≤ q.eval x.length) ∧
      (∀ x : List Bool,
        L x = _root_.PvsNP.Problems.satLang
          (_root_.PvsNP.Verified.Attempt_V7_W010_A0038.assembleBits len bit x))

/-- Bounded assembly of a polynomial-time length oracle and a polynomial-time
output-bit oracle into one polynomial-time list-output computation. -/
abbrev Sub_2 : Prop :=
  ∀ (len : List Bool → List Bool)
    (bit : List Bool × List Bool → Bool) (q : Polynomial ℕ),
    Nonempty (@Turing.TM2ComputableInPolyTime
      (List Bool) (List Bool) Bool Bool id id len) →
    Nonempty (@Turing.TM2ComputableInPolyTime
      (List Bool × List Bool) Bool (Option Bool) Bool
      _root_.Statement.encodeWitnessPair _root_.Statement.encodeBoolOut bit) →
    (∀ x : List Bool, (len x).length ≤ q.eval x.length) →
    Nonempty (@Turing.TM2ComputableInPolyTime
      (List Bool) (List Bool) Bool Bool id id
      (_root_.PvsNP.Verified.Attempt_V7_W010_A0038.assembleBits len bit))

theorem cook_levin_verifier_polytime_reduction
    (h₁ : Sub_1) (h₂ : Sub_2) :
    ∀ (L : _root_.Statement.Lang) (p : Polynomial ℕ)
      (V : List Bool × List Bool → Bool),
      Nonempty (@Turing.TM2ComputableInPolyTime
        (List Bool × List Bool) Bool (Option Bool) Bool
        _root_.Statement.encodeWitnessPair _root_.Statement.encodeBoolOut V) →
      (∀ x : List Bool,
        L x = true ↔
          ∃ w : List Bool, w.length ≤ p.eval x.length ∧ V (x, w) = true) →
      ∃ f : List Bool → List Bool,
        (∀ x : List Bool, L x = _root_.PvsNP.Problems.satLang (f x)) ∧
        Nonempty (@Turing.TM2ComputableInPolyTime
          (List Bool) (List Bool) Bool Bool id id f) := by
  intro L p V hV hspec
  obtain ⟨len, bit, q, hlen, hbit, hbound, hcorrect⟩ :=
    h₁ L p V hV hspec
  refine
    ⟨_root_.PvsNP.Verified.Attempt_V7_W010_A0038.assembleBits len bit,
      hcorrect, ?_⟩
  exact h₂ len bit q hlen hbit hbound

end PvsNP.Verified.Attempt_V7_W012_A0045
