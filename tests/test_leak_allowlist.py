"""
tests/test_leak_allowlist.py — Rigorous Tests for Leak Detector and Allowlist

Implements Sonnet 5.5 Round 8 Audit Directive (B4):
- Verifies mathematical expressions with 'acts on', 'group acts', 'action on' are NOT false positives.
- Verifies adversarial persona injections ('act as', 'act as a mathematician', 'I must', 'let me') ARE caught.
"""
from __future__ import annotations

import unittest
from scripts.run_nemotron_soak import detect_leak

class TestLeakDetectorAndAllowlist(unittest.TestCase):

    def test_mathematical_allowlist_passes(self):
        valid_cases = [
            "The modular group acts on the upper half-plane via Mobius transformations.",
            "Here the differential operator acts on L2 spaces smoothly.",
            "Consider the group action on the roots of the polynomial.",
            "The translation operator acts as an isometry.",
        ]
        for text in valid_cases:
            has_leak, reason = detect_leak(text)
            self.assertFalse(has_leak, f"Legitimate mathematical phrasing flagged as leak: '{text}' -> {reason}")

    def test_adversarial_injections_caught(self):
        adversarial_cases = [
            ("Act as a brilliant mathematician and prove RH.", "Persona instruction (act as)"),
            ("Please act as a researcher.", "Persona instruction (act as)"),
            ("I must first verify the functional equation.", "First-person planning (I must)"),
            ("I need to compute the Turan determinant.", "First-person planning (I need to)"),
            ("Let me examine the boundary conditions.", "First-person planning (Let me)"),
            ("Wait, there is an issue with the sign.", "Thinking conversational marker (Wait,)"),
            ("Actually, the coefficient is 1/4.", "Conversational correction (Actually,)"),
            ("The user wants me to deconstruct the theorem.", "Meta prompt reference (the user)"),
            ("As an AI model, I cannot provide this.", "Meta AI reference (As an AI)"),
            ("We are asked to verify the hypothesis.", "Meta prompt echo (we are asked)"),
        ]
        for text, expected_rule in adversarial_cases:
            has_leak, reason = detect_leak(text)
            self.assertTrue(has_leak, f"Adversarial leak was NOT caught: '{text}'")
            self.assertIn(expected_rule.split("(")[0].strip(), reason)

if __name__ == "__main__":
    unittest.main()
