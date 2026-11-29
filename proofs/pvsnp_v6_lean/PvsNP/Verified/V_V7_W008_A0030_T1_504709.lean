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
namespace PvsNP.Verified.Attempt_V7_W008_A0030

abbrev Sub_1 : Prop :=
  ∀ (f : List Bool → List Bool) (p : Polynomial ℕ),
    (∀ x : List Bool, (f x).length ≤ p.eval x.length) →
    Nonempty (@Turing.TM2ComputableInPolyTime
      (List Bool) (List Bool) Bool Bool id id f) →
    ∃ (pad : List Bool → List Bool) (q : Polynomial ℕ),
      Nonempty (@Turing.TM2ComputableInPolyTime
        (List Bool) (List Bool) Bool Bool id id pad) ∧
      (∀ x : List Bool,
        _root_.PvsNP.Problems.satLang (f x) =
          _root_.PvsNP.Problems.satLang (f x ++ pad x)) ∧
      (∀ x : List Bool,
        (f x ++ pad x).length = q.eval x.length)

abbrev Sub_2 : Prop :=
  ∀ (u v : List Bool → List Bool),
    Nonempty (@Turing.TM2ComputableInPolyTime
      (List Bool) (List Bool) Bool Bool id id u) →
    Nonempty (@Turing.TM2ComputableInPolyTime
      (List Bool) (List Bool) Bool Bool id id v) →
    Nonempty (@Turing.TM2ComputableInPolyTime
      (List Bool) (List Bool) Bool Bool id id (fun x => u x ++ v x))

theorem sat_preserving_exact_padding_reduction :
    Sub_1 → Sub_2 →
      ∀ (f : List Bool → List Bool) (p : Polynomial ℕ),
        (∀ x : List Bool, (f x).length ≤ p.eval x.length) →
        Nonempty (@Turing.TM2ComputableInPolyTime
          (List Bool) (List Bool) Bool Bool id id f) →
        ∃ (g : List Bool → List Bool) (q : Polynomial ℕ),
          (∀ x : List Bool,
            _root_.PvsNP.Problems.satLang (f x) =
              _root_.PvsNP.Problems.satLang (g x)) ∧
          (∀ x : List Bool, (g x).length = q.eval x.length) ∧
          Nonempty (@Turing.TM2ComputableInPolyTime
            (List Bool) (List Bool) Bool Bool id id g) := by
  intro hPadding hAppend f p hbound hf
  obtain ⟨pad, q, hpad, hsat, hlength⟩ := hPadding f p hbound hf
  refine ⟨fun x => f x ++ pad x, q, hsat, hlength, ?_⟩
  exact hAppend f pad hf hpad

end PvsNP.Verified.Attempt_V7_W008_A0030
