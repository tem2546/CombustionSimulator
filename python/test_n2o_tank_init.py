"""M01 tests: formulas, gauge conversion, D01/D02 checks and CoolProp cross-checks."""
import io
import json
import math
import unittest
from contextlib import redirect_stdout
from dataclasses import replace

from n2o_tank_init import (AMBIENT_PRESSURE_PA, CoolPropN2O, SaturatedState, TankInitInputs,
                           TankInitializationError, TankInputError, initialize_tank, main)


class FakeBackend:
    """Fixed, hand-checkable saturated properties (independent of CoolProp)."""
    name = "fake"

    def __init__(self, rho_l=800.0, rho_g=100.0, u_l=2.0e5, u_g=3.5e5, t_sat=280.0):
        self.values = (rho_l, rho_g, u_l, u_g, t_sat)

    def pressure_range_pa(self):
        return (1.0e5, 7.0e6)

    def saturation_temperature_k(self, pressure_pa):
        return self.values[4]

    def saturated_state(self, temperature_k):
        rho_l, rho_g, u_l, u_g, _ = self.values
        return SaturatedState(temperature_k, rho_l, rho_g, u_l, u_g)


BASE = TankInitInputs(tank_volume_m3=1.0e-3, initial_liquid_volume_fraction=0.8,
                      initial_tank_pressure_pa=4.1e6)


class FormulaTests(unittest.TestCase):
    def test_m01_formulas_with_fake_properties(self):
        s = initialize_tank(BASE, FakeBackend())
        self.assertEqual(s.initial_tank_temperature_k, 280.0)
        self.assertAlmostEqual(s.initial_liquid_mass_kg, 800.0 * 0.8 * 1e-3, places=12)   # 0.64 kg
        self.assertAlmostEqual(s.initial_vapor_mass_kg, 100.0 * 0.2 * 1e-3, places=12)    # 0.02 kg
        self.assertAlmostEqual(s.initial_tank_mass_kg, 0.66, places=12)
        self.assertAlmostEqual(s.initial_tank_internal_energy_j, 0.64 * 2.0e5 + 0.02 * 3.5e5, places=6)
        self.assertIsNone(s.absolute_pressure_pa)
        self.assertEqual(s.initial_tank_pressure_pa, 4.1e6)

    def test_gauge_pressure_is_converted_to_absolute(self):
        s = initialize_tank(replace(BASE, initial_tank_pressure_pa=None, gauge_pressure_pa=4.0e6), FakeBackend())
        self.assertEqual(s.absolute_pressure_pa, 4.0e6 + AMBIENT_PRESSURE_PA)
        self.assertEqual(s.initial_tank_pressure_pa, s.absolute_pressure_pa)
        self.assertEqual(s.gauge_pressure_pa, 4.0e6)

    def test_result_uses_document_code_names(self):
        d = initialize_tank(BASE, FakeBackend()).to_dict()
        for key in ("gauge_pressure_pa", "ambient_pressure_pa", "absolute_pressure_pa",
                    "initial_tank_pressure_pa", "saturation_temperature_k", "initial_tank_temperature_k",
                    "initial_liquid_volume_fraction", "tank_volume_m3", "liquid_density_kg_m3",
                    "vapor_density_kg_m3", "initial_liquid_mass_kg", "initial_vapor_mass_kg",
                    "initial_tank_mass_kg", "liquid_specific_internal_energy_j_kg",
                    "vapor_specific_internal_energy_j_kg", "initial_tank_internal_energy_j"):
            self.assertIn(key, d)


class D01InputTests(unittest.TestCase):
    def assert_input_error(self, inp):
        with self.assertRaises(TankInputError):
            initialize_tank(inp, FakeBackend())

    def test_liquid_fraction_strictly_between_0_and_1(self):
        for alpha in (0.0, 1.0, -0.1, 1.1):
            self.assert_input_error(replace(BASE, initial_liquid_volume_fraction=alpha))

    def test_tank_pressure_must_exceed_ambient(self):
        self.assert_input_error(replace(BASE, initial_tank_pressure_pa=AMBIENT_PRESSURE_PA))
        self.assert_input_error(replace(BASE, initial_tank_pressure_pa=None, gauge_pressure_pa=0.0))

    def test_exactly_one_pressure_input(self):
        self.assert_input_error(replace(BASE, initial_tank_pressure_pa=None))
        self.assert_input_error(replace(BASE, gauge_pressure_pa=4.0e6))

    def test_non_finite_or_non_positive_values(self):
        self.assert_input_error(replace(BASE, tank_volume_m3=0.0))
        self.assert_input_error(replace(BASE, tank_volume_m3=float("nan")))
        self.assert_input_error(replace(BASE, initial_tank_pressure_pa=float("inf")))
        self.assert_input_error(replace(BASE, ambient_pressure_pa=-1.0))
        self.assert_input_error(replace(BASE, tank_volume_m3=True))

    def test_pressure_outside_saturation_range(self):
        self.assert_input_error(replace(BASE, initial_tank_pressure_pa=8.0e6))


class D02InitializationTests(unittest.TestCase):
    def test_unphysical_properties_rejected(self):
        for backend in (FakeBackend(rho_g=-1.0), FakeBackend(rho_l=50.0), FakeBackend(u_l=float("nan"))):
            with self.assertRaises(TankInitializationError):
                initialize_tank(BASE, backend)

    def test_property_lookup_failure_is_initialization_error(self):
        class Broken(FakeBackend):
            def saturated_state(self, temperature_k):
                raise ValueError("lookup failed")
        with self.assertRaises(TankInitializationError):
            initialize_tank(BASE, Broken())


class CoolPropTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cp = __import__("CoolProp.CoolProp", fromlist=["PropsSI"])

    def test_matches_direct_coolprop_values(self):
        s = initialize_tank(BASE)
        P = self.cp.PropsSI
        t0 = P("T", "P", 4.1e6, "Q", 0, "NitrousOxide")
        self.assertAlmostEqual(s.initial_tank_temperature_k, t0, places=9)
        self.assertAlmostEqual(s.initial_tank_temperature_k, 284.17, places=2)   # about 11.0 C
        rho_l = P("D", "T", t0, "Q", 0, "NitrousOxide")
        rho_g = P("D", "T", t0, "Q", 1, "NitrousOxide")
        self.assertAlmostEqual(s.initial_liquid_mass_kg, rho_l * 0.8 * 1e-3, places=12)
        self.assertAlmostEqual(s.initial_vapor_mass_kg, rho_g * 0.2 * 1e-3, places=12)

    def test_mass_volume_and_energy_consistency(self):
        for p in (1.0e6, 3.0e6, 4.1e6, 6.0e6):
            for alpha in (0.05, 0.5, 0.95):
                s = initialize_tank(replace(BASE, initial_tank_pressure_pa=p, initial_liquid_volume_fraction=alpha))
                occupied = s.initial_liquid_mass_kg / s.liquid_density_kg_m3 + s.initial_vapor_mass_kg / s.vapor_density_kg_m3
                self.assertAlmostEqual(occupied, s.tank_volume_m3, delta=1e-12)
                # Specific internal energy of the mixture equals CoolProp's two-phase value at the same quality.
                x = s.initial_vapor_mass_kg / s.initial_tank_mass_kg
                u_mix = self.cp.PropsSI("U", "T", s.initial_tank_temperature_k, "Q", x, "NitrousOxide")
                self.assertTrue(math.isclose(s.initial_tank_internal_energy_j / s.initial_tank_mass_kg, u_mix, rel_tol=1e-9))

    def test_higher_pressure_means_warmer_and_less_dense_liquid(self):
        lo = initialize_tank(replace(BASE, initial_tank_pressure_pa=3.0e6))
        hi = initialize_tank(replace(BASE, initial_tank_pressure_pa=5.0e6))
        self.assertGreater(hi.initial_tank_temperature_k, lo.initial_tank_temperature_k)
        self.assertLess(hi.liquid_density_kg_m3, lo.liquid_density_kg_m3)
        self.assertGreater(hi.vapor_density_kg_m3, lo.vapor_density_kg_m3)

    def test_coolprop_saturation_range(self):
        low, high = CoolPropN2O().pressure_range_pa()
        self.assertAlmostEqual(high, 7.2448e6, delta=1e3)
        self.assertLess(low, AMBIENT_PRESSURE_PA)

    def test_cli_outputs_json(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(["--volume-m3", "0.001", "--liquid-fraction", "0.8", "--gauge-pa", "4.0e6"])
        self.assertEqual(code, 0)
        d = json.loads(buf.getvalue())
        self.assertAlmostEqual(d["initial_tank_pressure_pa"], 4.0e6 + AMBIENT_PRESSURE_PA)


if __name__ == "__main__":
    unittest.main()
