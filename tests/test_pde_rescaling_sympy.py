"""SymPy verification of the spatial rescaling between the unit and quarter heat PDE (Round 12, Sonnet R11 B3)."""
import unittest

import sympy as sp

t, z, x, k = sp.symbols("t z x k", positive=True)


def unit_residual(K, tt, zz):
    return sp.simplify(sp.diff(K, tt) + sp.diff(K, zz, 2))


def quarter_residual(G, tt, xx):
    return sp.simplify(sp.diff(G, tt) + sp.Rational(1, 4) * sp.diff(G, xx, 2))


class TestPdeSpatialRescaling(unittest.TestCase):
    K = sp.exp(k**2 * t) * sp.cos(k * z)  # solves d_t K = -d_zz K

    def test_test_function_solves_unit_pde(self):
        self.assertEqual(unit_residual(self.K, t, z), 0)

    def test_G_x_equals_K_2x_solves_quarter_pde(self):
        G = self.K.subs(z, 2 * x)
        self.assertEqual(quarter_residual(G, t, x), 0)

    def test_G_x_equals_K_x_over_2_does_not_solve_quarter_pde(self):
        G = self.K.subs(z, x / 2)
        self.assertNotEqual(quarter_residual(G, t, x), 0)
        # it solves d_t G = -4 d_xx G instead
        self.assertEqual(sp.simplify(sp.diff(G, t) + 4 * sp.diff(G, x, 2)), 0)

    def test_time_unchanged_so_lambda_invariant(self):
        G = self.K.subs(z, 2 * x)
        # zeros of G(.,t) in x are exactly zeros of K(.,t) in z scaled by 1/2; t enters identically
        self.assertEqual(sp.simplify(sp.diff(G, t) - sp.diff(self.K, t).subs(z, 2 * x)), 0)


if __name__ == "__main__":
    unittest.main()
