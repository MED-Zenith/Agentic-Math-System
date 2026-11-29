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
namespace PvsNP.Verified.Attempt_V7_W005_A0019

open Statement
open PvsNP.Problems

theorem satLang_iff_linear_evaluation_witness :
    ∀ x : List Bool,
      _root_.PvsNP.Problems.satLang x = true ↔
        ∃ w : List Bool, w.length ≤ x.length ∧
          _root_.PvsNP.Verified.Attempt_V7_W004_A0013.satVerifier (x, w) = true := by
  intro x
  unfold PvsNP.Problems.satLang
  unfold _root_.PvsNP.Verified.Attempt_V7_W004_A0013.satVerifier
  unfold PvsNP.Problems.decodeCNF?
  cases h : decodePairs x ([], [], 0) with
  | none =>
      simp [h]
  | some F =>
      simp only [h]
      have hspec : ∀ (n : ℕ) (acc : List Bool),
          existsAssignUpTo n F acc = true ↔
            ∃ w : List Bool,
              w.length ≤ n ∧ evalCNF (acc ++ w) F = true := by
        intro n
        induction n with
        | zero =>
            intro acc
            constructor
            · intro hSat
              refine ⟨[], by simp, ?_⟩
              simpa [existsAssignUpTo] using hSat
            · rintro ⟨w, hw, heval⟩
              cases w with
              | nil =>
                  simpa [existsAssignUpTo] using heval
              | cons b w =>
                  simp at hw
        | succ n ih =>
            intro acc
            constructor
            · intro hSat
              by_cases hnow : evalCNF acc F = true
              · exact ⟨[], by simp, by simpa using hnow⟩
              · by_cases hf :
                    existsAssignUpTo n F (acc ++ [false]) = true
                · obtain ⟨w, hw, heval⟩ := (ih (acc ++ [false])).mp hf
                  refine ⟨false :: w, Nat.succ_le_succ hw, ?_⟩
                  simpa [List.append_assoc] using heval
                · have ht :
                      existsAssignUpTo n F (acc ++ [true]) = true := by
                    simpa [existsAssignUpTo, hnow, hf] using hSat
                  obtain ⟨w, hw, heval⟩ := (ih (acc ++ [true])).mp ht
                  refine ⟨true :: w, Nat.succ_le_succ hw, ?_⟩
                  simpa [List.append_assoc] using heval
            · rintro ⟨w, hw, heval⟩
              cases w with
              | nil =>
                  have hnow : evalCNF acc F = true := by
                    simpa using heval
                  simp [existsAssignUpTo, hnow]
              | cons b w =>
                  have hw' : w.length ≤ n := Nat.le_of_succ_le_succ hw
                  cases b with
                  | false =>
                      have hrec :
                          existsAssignUpTo n F (acc ++ [false]) = true := by
                        apply (ih (acc ++ [false])).mpr
                        refine ⟨w, hw', ?_⟩
                        simpa [List.append_assoc] using heval
                      simp [existsAssignUpTo, hrec]
                  | true =>
                      have hrec :
                          existsAssignUpTo n F (acc ++ [true]) = true := by
                        apply (ih (acc ++ [true])).mpr
                        refine ⟨w, hw', ?_⟩
                        simpa [List.append_assoc] using heval
                      simp [existsAssignUpTo, hrec]
      simpa using hspec x.length []

end PvsNP.Verified.Attempt_V7_W005_A0019
