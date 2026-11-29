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
namespace PvsNP.Verified.Attempt_V7_W010_A0038

/-- Collect the bits supplied by `bit` at unary-encoded indices `0, …, |len x| - 1`.
The second component of a bit query is `List.replicate k false`, so query size is
linear in the index. -/
def assembleBits (len : List Bool → List Bool)
    (bit : List Bool × List Bool → Bool) (x : List Bool) : List Bool :=
  List.ofFn (fun i : Fin ((len x).length) =>
    bit (x, List.replicate i.1 false))

/-- The Cook–Levin construction with its output presented by a polytime length
oracle and a uniformly polytime bit oracle. -/
def Sub_1 : Prop :=
  ∀ L : _root_.Statement.Lang, _root_.Statement.InNP L →
    ∃ (len : List Bool → List Bool) (bit : List Bool × List Bool → Bool),
      Nonempty (@Turing.TM2ComputableInPolyTime
        (List Bool) (List Bool) Bool Bool id id len) ∧
      Nonempty (@Turing.TM2ComputableInPolyTime
        (List Bool × List Bool) Bool (Option Bool) Bool
        _root_.Statement.encodeWitnessPair _root_.Statement.encodeBoolOut bit) ∧
      ∀ x : List Bool,
        L x = _root_.PvsNP.Problems.satLang (assembleBits len bit x)

/-- Polytime list-output assembly from polytime length and bit oracles. -/
def Sub_2 : Prop :=
  ∀ (len : List Bool → List Bool) (bit : List Bool × List Bool → Bool),
    Nonempty (@Turing.TM2ComputableInPolyTime
      (List Bool) (List Bool) Bool Bool id id len) →
    Nonempty (@Turing.TM2ComputableInPolyTime
      (List Bool × List Bool) Bool (Option Bool) Bool
      _root_.Statement.encodeWitnessPair _root_.Statement.encodeBoolOut bit) →
    Nonempty (@Turing.TM2ComputableInPolyTime
      (List Bool) (List Bool) Bool Bool id id (assembleBits len bit))

theorem cook_levin_bit_assembly_reduction (h₁ : Sub_1) (h₂ : Sub_2) :
    ∀ L : _root_.Statement.Lang, _root_.Statement.InNP L →
      ∃ f : List Bool → List Bool,
        (∀ x : List Bool,
          L x = _root_.PvsNP.Problems.satLang (f x)) ∧
        Nonempty (@Turing.TM2ComputableInPolyTime
          (List Bool) (List Bool) Bool Bool id id f) := by
  intro L hL
  obtain ⟨len, bit, hlen, hbit, hcorrect⟩ := h₁ L hL
  exact ⟨assembleBits len bit, hcorrect, h₂ len bit hlen hbit⟩

end PvsNP.Verified.Attempt_V7_W010_A0038
