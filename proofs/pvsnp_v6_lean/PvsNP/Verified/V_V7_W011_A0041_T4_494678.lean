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
namespace PvsNP.Verified.Attempt_V7_W011_A0041

/-- Cook–Levin simulation of an arbitrary polynomial-time NP verifier. -/
def Sub_1 : Prop :=
  ∀ (L : _root_.Statement.Lang) (p : Polynomial ℕ)
    (V : List Bool × List Bool → Bool),
    Nonempty (@Turing.TM2ComputableInPolyTime
      (List Bool × List Bool) Bool (Option Bool) Bool
      _root_.Statement.encodeWitnessPair _root_.Statement.encodeBoolOut V) →
    (∀ x : List Bool,
      L x = true ↔
        ∃ w : List Bool,
          w.length ≤ p.eval x.length ∧ V (x, w) = true) →
    ∃ f : List Bool → List Bool,
      (∀ x : List Bool,
        L x = _root_.PvsNP.Problems.satLang (f x)) ∧
      Nonempty (@Turing.TM2ComputableInPolyTime
        (List Bool) (List Bool) Bool Bool id id f)

/-- A polytime list function admits an exact polytime length/bit-oracle decomposition. -/
def Sub_2 : Prop :=
  ∀ f : List Bool → List Bool,
    Nonempty (@Turing.TM2ComputableInPolyTime
      (List Bool) (List Bool) Bool Bool id id f) →
    ∃ (len : List Bool → List Bool)
      (bit : List Bool × List Bool → Bool),
      Nonempty (@Turing.TM2ComputableInPolyTime
        (List Bool) (List Bool) Bool Bool id id len) ∧
      Nonempty (@Turing.TM2ComputableInPolyTime
        (List Bool × List Bool) Bool (Option Bool) Bool
        _root_.Statement.encodeWitnessPair _root_.Statement.encodeBoolOut bit) ∧
      (∀ x : List Bool,
        f x = _root_.PvsNP.Verified.Attempt_V7_W010_A0038.assembleBits len bit x)

theorem cook_levin_length_bit_oracles_reduction
    (h₁ : Sub_1) (h₂ : Sub_2) :
    ∀ L : _root_.Statement.Lang, _root_.Statement.InNP L →
      ∃ (len : List Bool → List Bool)
        (bit : List Bool × List Bool → Bool),
        Nonempty (@Turing.TM2ComputableInPolyTime
          (List Bool) (List Bool) Bool Bool id id len) ∧
        Nonempty (@Turing.TM2ComputableInPolyTime
          (List Bool × List Bool) Bool (Option Bool) Bool
          _root_.Statement.encodeWitnessPair _root_.Statement.encodeBoolOut bit) ∧
        (∀ x : List Bool,
          L x = _root_.PvsNP.Problems.satLang
            (_root_.PvsNP.Verified.Attempt_V7_W010_A0038.assembleBits len bit x)) := by
  intro L hL
  rcases hL with ⟨p, V, hV, hspec⟩
  obtain ⟨f, hfred, hf⟩ := h₁ L p V hV hspec
  obtain ⟨len, bit, hlen, hbit, hassemble⟩ := h₂ f hf
  refine ⟨len, bit, hlen, hbit, ?_⟩
  intro x
  rw [← hassemble x]
  exact hfred x

end PvsNP.Verified.Attempt_V7_W011_A0041
