"""M01: initial state of a pure-N2O tank in vapour-liquid equilibrium.

Implements design document "燃焼シミュレータV2 SE向け設計資料 v1.3" M01 (pp. 8-10)
together with the M01-related parts of checks D01 and D02.

    P_abs = P_gauge + P_a                (only when the pressure is given as gauge)
    T0    = T_sat(P_t0)
    m_l0  = rho_l(T0) * alpha_l * V
    m_g0  = rho_g(T0) * (1 - alpha_l) * V
    M0    = m_l0 + m_g0
    U0    = m_l0 * u_l(T0) + m_g0 * u_g(T0)

Internal units are SI and pressures are absolute. Output field names follow the
code names in the design document. Saturated properties come from CoolProp through
the plain function n2o_saturated_state(); both phases come from the same call and
therefore share the same energy reference. initialize_tank() accepts a replacement
function, because the document leaves the property method "to be confirmed".
"""
from __future__ import annotations

import argparse
import json
import math
from dataclasses import asdict, dataclass
from typing import Optional

import CoolProp
from CoolProp import CoolProp as CP

#: Ambient pressure is a fixed environment constant (common setting) [Pa].
AMBIENT_PRESSURE_PA = 101325.0

#: Relative tolerance for the D02 mass/volume closure check (value to be confirmed).
VOLUME_CLOSURE_RTOL = 1e-9

# CoolProp fluid name for pure N2O.
FLUID = "NitrousOxide"

# D01 Error
class TankInputError(ValueError):
    """
    D01: missing or invalid input / model setting. The run must not start.
    """

# D02 Error
class TankInitializationError(RuntimeError):
    """
    D02: the initial state could not be established. The run must not start.
    """

# Saturated properties data structures
@dataclass(frozen=True)
class SaturatedState:
    """Saturated properties of both phases at one temperature (SI units)."""
    saturation_temperature_k: float
    liquid_density_kg_m3: float
    vapor_density_kg_m3: float
    liquid_specific_internal_energy_j_kg: float
    vapor_specific_internal_energy_j_kg: float
    property_source: str   # label stored in the results, e.g. "CoolProp 8.1.0 NitrousOxide"

# Used in D01: the absolute pressure range where liquid and vapor N2O can coexist.
def n2o_saturation_range_pa() -> tuple[float, float]:
    """Open interval (triple-point, critical) of absolute pressures [Pa] where
    liquid and vapor N2O can coexist. Used by D01."""
    return CP.PropsSI("ptriple", FLUID), CP.PropsSI("pcrit", FLUID)

# Used in M01: get n2o saturated properties at one absolute pressure [Pa].
def n2o_saturated_state(pressure_pa: float) -> SaturatedState:
    """T0 = T_sat(P), then rho_l, rho_g, u_l, u_g at T0, from CoolProp.

    A replacement passed to initialize_tank(saturated_state=...) must take an
    absolute pressure [Pa] and return a SaturatedState, with both phases from the
    same property model and energy reference.
    """
    t0 = CP.PropsSI("T", "P", pressure_pa, "Q", 0, FLUID)   # T0 = T_sat(P_t0)

    def sat(key: str, quality: int) -> float:               # quality 0 = liquid, 1 = vapor
        return CP.PropsSI(key, "T", t0, "Q", quality, FLUID)

    return SaturatedState(
        saturation_temperature_k=t0,
        liquid_density_kg_m3=sat("D", 0),
        vapor_density_kg_m3=sat("D", 1),
        liquid_specific_internal_energy_j_kg=sat("U", 0),
        vapor_specific_internal_energy_j_kg=sat("U", 1),
        property_source=f"CoolProp {CoolProp.__version__} {FLUID}",
    )

# D01, M01, D02: input and output data structures.
@dataclass(frozen=True)
class TankInitInputs:
    """User inputs for M01. Give exactly one of the two pressures."""
    tank_volume_m3: float
    initial_liquid_volume_fraction: float
    initial_tank_pressure_pa: Optional[float] = None   # absolute
    gauge_pressure_pa: Optional[float] = None          # gauge, converted with P_a
    ambient_pressure_pa: float = AMBIENT_PRESSURE_PA

# D01, M01, D02: output data structure.
@dataclass(frozen=True)
class TankInitialState:
    """M01 results, named with the design document's code names."""
    # Pressure
    gauge_pressure_pa: Optional[float]
    ambient_pressure_pa: float
    absolute_pressure_pa: Optional[float]   # only set when converted from gauge
    initial_tank_pressure_pa: float
    # Temperature
    saturation_temperature_k: float
    initial_tank_temperature_k: float
    # Inputs carried into the results
    tank_volume_m3: float
    initial_liquid_volume_fraction: float
    # Property lookups at T0
    liquid_density_kg_m3: float
    vapor_density_kg_m3: float
    liquid_specific_internal_energy_j_kg: float
    vapor_specific_internal_energy_j_kg: float
    # Model outputs
    initial_liquid_mass_kg: float
    initial_vapor_mass_kg: float
    initial_tank_mass_kg: float
    initial_tank_internal_energy_j: float
    property_source: str

    def to_dict(self) -> dict:
        return asdict(self)

# used in D01: finite numbers, pressure conversion, and input validation.
def _finite(name: str, value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise TankInputError(f"{name}: a finite number is required / 有限の数値が必要です")
    return float(value)

# Get absolute pressure
def absolute_pressure(gauge_pressure_pa: float, ambient_pressure_pa: float) -> float:
    """P_abs = P_gauge + P_a."""
    return gauge_pressure_pa + ambient_pressure_pa

# D01 checks and returns the initial absolute tank pressure P_t0 [Pa].
def check_inputs(inp: TankInitInputs) -> float:
    """D01 checks relevant to M01. Returns the initial absolute tank pressure P_t0 [Pa]."""
    volume = _finite("tank_volume_m3", inp.tank_volume_m3)
    alpha = _finite("initial_liquid_volume_fraction", inp.initial_liquid_volume_fraction)
    ambient = _finite("ambient_pressure_pa", inp.ambient_pressure_pa)
    if volume <= 0:
        raise TankInputError("tank_volume_m3 must be > 0 / タンク内容積は正の値が必要です")
    if not 0 < alpha < 1:
        raise TankInputError("0 < initial_liquid_volume_fraction < 1 is required / 初期液相容積割合は0と1の間が必要です")
    if ambient < 0:
        raise TankInputError("ambient_pressure_pa must be >= 0 / 外気圧は0以上が必要です")

    has_abs = inp.initial_tank_pressure_pa is not None
    has_gauge = inp.gauge_pressure_pa is not None
    if has_abs == has_gauge:
        raise TankInputError(
            "Give exactly one of initial_tank_pressure_pa (absolute) or gauge_pressure_pa / "
            "絶対圧かゲージ圧のどちらか一方を入力してください")
    if has_gauge:
        p_t0 = absolute_pressure(_finite("gauge_pressure_pa", inp.gauge_pressure_pa), ambient)
    else:
        p_t0 = _finite("initial_tank_pressure_pa", inp.initial_tank_pressure_pa)

    if not p_t0 > ambient:
        raise TankInputError(
            f"P_t0 = {p_t0:.6g} Pa must exceed ambient {ambient:.6g} Pa / 初期タンク絶対圧は外気圧より高い必要があります")
    low, high = n2o_saturation_range_pa()
    if not low < p_t0 < high:
        raise TankInputError(
            f"P_t0 = {p_t0:.6g} Pa is outside the N2O saturation range ({low:.6g}, {high:.6g}) Pa"
            f" / 初期圧力が飽和物性の有効域外です")
    return p_t0

# D01, M01, D02: run the checks and formulas, return the initial state.
def initialize_tank(inp: TankInitInputs,
                    saturated_state=n2o_saturated_state,
                    volume_rtol: float = VOLUME_CLOSURE_RTOL) -> TankInitialState:
    """Run M01: D01 input checks, the six M01 formulas, then the D02 checks."""
    p_t0 = check_inputs(inp)
    alpha = float(inp.initial_liquid_volume_fraction)
    volume = float(inp.tank_volume_m3)

    try:
        props = saturated_state(p_t0)
    except (ValueError, RuntimeError) as exc:
        raise TankInitializationError(f"Saturated property lookup failed / 物性取得に失敗しました: {exc}") from exc
    t_sat = props.saturation_temperature_k                       # T_sat(P_t0)
    t0 = t_sat                                                   # T0 = T_sat(P_t0)

    rho_l, rho_g = props.liquid_density_kg_m3, props.vapor_density_kg_m3
    u_l, u_g = props.liquid_specific_internal_energy_j_kg, props.vapor_specific_internal_energy_j_kg

    m_l0 = rho_l * alpha * volume                                # m_l0 = rho_l(T0) alpha_l V
    m_g0 = rho_g * (1 - alpha) * volume                          # m_g0 = rho_g(T0) (1-alpha_l) V
    total_mass = m_l0 + m_g0                                     # M0 = m_l0 + m_g0
    energy = m_l0 * u_l + m_g0 * u_g                             # U0 = m_l0 u_l + m_g0 u_g

    # D02: property lookups succeeded and gave a physical state.
    values = (t0, rho_l, rho_g, u_l, u_g, m_l0, m_g0, total_mass, energy)
    if not all(math.isfinite(v) for v in values):
        raise TankInitializationError("Non-finite initial state / 初期状態に有限でない値があります")
    if not (t0 > 0 and rho_l > rho_g > 0):
        raise TankInitializationError(
            "Saturated properties are not physical (need T0 > 0 and rho_l > rho_g > 0) / 飽和物性が不正です")
    if not (m_l0 > 0 and m_g0 > 0):
        raise TankInitializationError("m_l0 > 0 and m_g0 > 0 are required / 初期液相・気相質量は正の値が必要です")
    # D02: the mass/volume relation of M01 closes within tolerance.
    occupied = m_l0 / rho_l + m_g0 / rho_g
    if abs(occupied - volume) > volume_rtol * volume:
        raise TankInitializationError(
            f"Mass/volume closure error {abs(occupied - volume):.3g} m3 exceeds tolerance / 質量・容積関係が許容誤差外です")

    return TankInitialState(
        gauge_pressure_pa=None if inp.gauge_pressure_pa is None else float(inp.gauge_pressure_pa),
        ambient_pressure_pa=float(inp.ambient_pressure_pa),
        absolute_pressure_pa=p_t0 if inp.gauge_pressure_pa is not None else None,
        initial_tank_pressure_pa=p_t0,
        saturation_temperature_k=t_sat,
        initial_tank_temperature_k=t0,
        tank_volume_m3=volume,
        initial_liquid_volume_fraction=alpha,
        liquid_density_kg_m3=rho_l,
        vapor_density_kg_m3=rho_g,
        liquid_specific_internal_energy_j_kg=u_l,
        vapor_specific_internal_energy_j_kg=u_g,
        initial_liquid_mass_kg=m_l0,
        initial_vapor_mass_kg=m_g0,
        initial_tank_mass_kg=total_mass,
        initial_tank_internal_energy_j=energy,
        property_source=props.property_source,
    )


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="M01: initial pure-N2O tank state (SI units, JSON output)")
    ap.add_argument("--volume-m3", type=float, required=True, help="tank internal volume V [m3]")
    ap.add_argument("--liquid-fraction", type=float, required=True, help="initial liquid volume fraction alpha_l [-]")
    pressure = ap.add_mutually_exclusive_group(required=True)
    pressure.add_argument("--pressure-pa", type=float, help="initial tank pressure, absolute [Pa]")
    pressure.add_argument("--gauge-pa", type=float, help="initial tank pressure, gauge [Pa]")
    ap.add_argument("--ambient-pa", type=float, default=AMBIENT_PRESSURE_PA, help="ambient absolute pressure [Pa]")
    a = ap.parse_args(argv)
    try:
        state = initialize_tank(TankInitInputs(
            tank_volume_m3=a.volume_m3, initial_liquid_volume_fraction=a.liquid_fraction,
            initial_tank_pressure_pa=a.pressure_pa, gauge_pressure_pa=a.gauge_pa,
            ambient_pressure_pa=a.ambient_pa))
    except (TankInputError, TankInitializationError) as exc:
        print(f"{type(exc).__name__}: {exc}")
        return 1
    print(json.dumps(state.to_dict(), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
