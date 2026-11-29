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
namespace PvsNP.Verified.Attempt_V7_W011_A0042

/-- Polynomial-time TM2 computation has polynomially bounded encoded output length. -/
def Sub_1 : Prop :=
  ∀ {α β Γ Λ : Type} (ea : α → List Γ) (eb : β → List Λ) (f : α → β),
    Nonempty (@Turing.TM2ComputableInPolyTime α β Γ Λ ea eb f) →
    ∃ p : Polynomial ℕ, ∀ a : α, (eb (f a)).length ≤ p.eval (ea a).length

/-- Bounded assembly compiler: an explicit polynomial bound on the length oracle's
output suffices to assemble the bit-oracle outputs in polynomial time. -/
def Sub_2 : Prop :=
  ∀ (len : List Bool → List Bool) (bit : List Bool × List Bool → Bool)
    (p : Polynomial ℕ),
    Nonempty (@Turing.TM2ComputableInPolyTime
      (List Bool) (List Bool) Bool Bool id id len) →
    Nonempty (@Turing.TM2ComputableInPolyTime
      (List Bool × List Bool) Bool (Option Bool) Bool
      _root_.Statement.encodeWitnessPair _root_.Statement.encodeBoolOut bit) →
    (∀ x : List Bool, (len x).length ≤ p.eval x.length) →
    Nonempty (@Turing.TM2ComputableInPolyTime
      (List Bool) (List Bool) Bool Bool id id
      (_root_.PvsNP.Verified.Attempt_V7_W010_A0038.assembleBits len bit))

theorem assemble_bits_polytime_reduction (h₁ : Sub_1) (h₂ : Sub_2) :
    ∀ (len : List Bool → List Bool) (bit : List Bool × List Bool → Bool),
      Nonempty (@Turing.TM2ComputableInPolyTime
        (List Bool) (List Bool) Bool Bool id id len) →
      Nonempty (@Turing.TM2ComputableInPolyTime
        (List Bool × List Bool) Bool (Option Bool) Bool
        _root_.Statement.encodeWitnessPair _root_.Statement.encodeBoolOut bit) →
      Nonempty (@Turing.TM2ComputableInPolyTime
        (List Bool) (List Bool) Bool Bool id id
        (_root_.PvsNP.Verified.Attempt_V7_W010_A0038.assembleBits len bit)) := by
  intro len bit hlen hbit
  obtain ⟨p, hp⟩ := h₁ id id len hlen
  apply h₂ len bit p hlen hbit
  simpa only [id_eq] using hp

end PvsNP.Verified.Attempt_V7_W011_A0042
