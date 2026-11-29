import FrontierLeanV5.ComplexityClasses
import FrontierLeanV5.AlgebraicVP
import FrontierLeanV5.V5Foundations

theorem mcsp_locality_calibration :
    (2 : ℕ) ^ 12 = 4096 ∧
    (8 : ℕ) * 8 = 64 ∧
    (8 : ℕ) * 8 < (2 : ℕ) ^ 12 ∧
    (2 : ℕ) ^ 12 - (8 : ℕ) * 8 = 4032 ∧
    (2 : ℚ) ^ 12 / ((8 : ℚ) * 8) = 64 := by
  have h₁ : (2 : ℕ) ^ 12 = 4096 := by norm_num
  have h₂ : (8 : ℕ) * 8 = 64 := by norm_num
  have h₃ : (8 : ℕ) * 8 < (2 : ℕ) ^ 12 := by norm_num
  have h₄ : (2 : ℕ) ^ 12 - (8 : ℕ) * 8 = 4032 := by norm_num
  have h₅ : (2 : ℚ) ^ 12 / ((8 : ℚ) * 8) = 64 := by norm_num
  exact ⟨h₁, h₂, h₃, h₄, h₅⟩
