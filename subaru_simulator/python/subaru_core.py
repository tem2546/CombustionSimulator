"""SUBARU initial-state feasibility model. Units at the public API: N, s, MPa, kg/s, mm.

This is an algebraic initial-state study, not a transient burn or measured-flow model.
The thermochemical profile is held constant. No NASA CEA calculation is run here.
"""
from dataclasses import asdict, dataclass, fields
from pathlib import Path
import csv
import json
import math
import numpy as np


@dataclass
class Requirements:
    total_impulse_Ns: float = 745.0
    average_thrust_N: float = 245.0
    burn_time_s: float = 3.0
    required_thrust_N: float = 300.0
    pc_min_MPa: float = 1.5
    oxidizer_flow_kg_s: float = 0.14082249495125135
    throat_min_mm: float = 12.5


@dataclass
class Profile:
    of_ratio: float = 3.5
    cstar_m_s: float = 1640.0
    eta_cstar: float = 0.8
    gamma: float = 1.151
    ambient_MPa: float = 0.1013
    tank_MPa: float = 4.1
    flow_reference_pc_MPa: float = 2.0
    structural_pc_max_MPa: float = 5.0
    pc_tank_ratio_max: float = 0.5
    flow_model: str = "pressure"  # pressure: calibrated sqrt(delta-P); constant: specified flow
    selection: str = "auto"       # auto: highest pressure satisfying initial constraints
    manual_pc_MPa: float = 2.0


def validate(r, p):
    for obj in (r, p):
        for f in fields(obj):
            v = getattr(obj, f.name)
            if isinstance(v, str):
                continue
            if isinstance(v, bool) or not isinstance(v, (int, float, np.number)) or not math.isfinite(v):
                raise ValueError(f"{f.name}: finite numeric value required / 有限の数値を入力してください")
            if v <= 0:
                raise ValueError(f"{f.name}: must be positive / 正の値を入力してください")
    if not 1 < p.gamma <= 2:
        raise ValueError("gamma must satisfy 1 < gamma <= 2")
    if not 0 < p.eta_cstar <= 1:
        raise ValueError("eta_cstar must satisfy 0 < eta_cstar <= 1")
    if not 0 < p.pc_tank_ratio_max < 1:
        raise ValueError("pc_tank_ratio_max must satisfy 0 < ratio < 1")
    if p.flow_model not in ("pressure", "constant"):
        raise ValueError("Unknown flow_model")
    if p.selection not in ("auto", "manual"):
        raise ValueError("Unknown selection")
    if p.flow_model == "pressure" and p.flow_reference_pc_MPa >= p.tank_MPa:
        raise ValueError("Flow reference Pc must be below tank pressure / 基準Pcはタンク圧未満が必要です")


def pressure_limits(r, p):
    """Exclude pressures where the optimal-expansion choked-nozzle assumption fails."""
    critical_ratio = (2 / (p.gamma + 1)) ** (p.gamma / (p.gamma - 1))
    choke_pc = p.ambient_MPa / critical_ratio
    lo = max(r.pc_min_MPa, choke_pc * (1 + 1e-8))
    hi = min(p.structural_pc_max_MPa, p.pc_tank_ratio_max * p.tank_MPa)
    if hi <= lo:
        raise ValueError("No pressure interval: check Pc minimum, upper limits and ambient pressure / 圧力探索範囲がありません")
    return lo, hi, choke_pc


def evaluate(r, p, pc_MPa, oxidizer_flow=None):
    """Vectorized steady-state equations; optional flow overrides the supply curve for maps."""
    pc = np.asarray(pc_MPa, dtype=float)
    if np.any(~np.isfinite(pc)) or np.any(pc <= p.ambient_MPa) or np.any(pc >= p.tank_MPa):
        raise ValueError("Evaluation requires ambient < Pc < tank pressure")
    g = p.gamma
    z = p.ambient_MPa / pc
    cf = np.sqrt(2 * g*g / (g - 1) * (2 / (g + 1)) ** ((g + 1) / (g - 1))
                 * (1 - z ** ((g - 1) / g)))
    available = np.full_like(pc, r.oxidizer_flow_kg_s)
    if p.flow_model == "pressure":
        available = available * np.sqrt((p.tank_MPa - pc) /
                                       (p.tank_MPa - p.flow_reference_pc_MPa))
    q = available if oxidizer_flow is None else np.asarray(oxidizer_flow, dtype=float)
    if np.any(~np.isfinite(q)) or np.any(q < 0):
        raise ValueError("Oxidizer flow must be finite and nonnegative")
    ceff = p.eta_cstar * p.cstar_m_s
    factor = 1 + 1 / p.of_ratio
    prop = q * factor
    fuel = q / p.of_ratio
    required_prop = r.required_thrust_N / (cf * ceff)
    required_ox = required_prop / factor
    diameter = 1000 * np.sqrt(4 * ceff * prop / (np.pi * pc * 1e6))
    diameter_flow = pc * 1e6 * (np.pi * (r.throat_min_mm / 1000)**2 / 4) / (ceff * factor)
    thrust = cf * ceff * prop
    return dict(pc_MPa=pc, cf=cf, available_ox_kg_s=available,
                oxidizer_kg_s=q, fuel_kg_s=fuel, propellant_kg_s=prop,
                required_propellant_kg_s=required_prop, required_ox_kg_s=required_ox,
                diameter_flow_kg_s=diameter_flow, throat_mm=diameter, thrust_N=thrust,
                flow_margin_kg_s=q-required_ox, diameter_margin_mm=diameter-r.throat_min_mm,
                thrust_margin_N=thrust-r.required_thrust_N)


def _constraint_vector(r, p, pc):
    e = evaluate(r, p, pc)
    return np.stack((e["flow_margin_kg_s"] / r.oxidizer_flow_kg_s,
                     e["diameter_margin_mm"] / r.throat_min_mm), axis=-1)


def _bisect(fun, a, b):
    fa = fun(a)
    for _ in range(55):
        m = (a+b)/2
        fm = fun(m)
        if (fa >= 0) == (fm >= 0):
            a, fa = m, fm
        else:
            b = m
    return (a+b)/2


def solve(r=None, p=None):
    r, p = r or Requirements(), p or Profile()
    validate(r, p)
    lo, hi, choke_pc = pressure_limits(r, p)
    scan = np.linspace(lo, hi, 4001)
    # With constant chemistry, thrust^2 in pressure mode is proportional to
    # (Pt-Pc)*(1-(Pa/Pc)^a), a=(gamma-1)/gamma. Its single maximum is included
    # explicitly so a narrow or tangent feasible thrust interval is not skipped.
    critical_points = []
    if p.flow_model == "pressure":
        a = (p.gamma-1)/p.gamma
        def derivative(pc):
            return -1 + (p.ambient_MPa/pc)**a * (1+a*(p.tank_MPa-pc)/pc)
        if derivative(lo) * derivative(hi) < 0:
            critical_points.append(_bisect(derivative,lo,hi))
            scan = np.unique(np.r_[scan,critical_points])
    margins = _constraint_vector(r, p, scan)
    roots = [lo, hi] + critical_points
    for col in range(2):
        change = np.where(margins[:-1, col] * margins[1:, col] < 0)[0]
        for i in change:
            roots.append(_bisect(lambda x: _constraint_vector(r, p, x)[col], scan[i], scan[i+1]))
        roots.extend(scan[margins[:, col] == 0].tolist())
    cuts = np.unique(roots)
    intervals = []
    for a, b in zip(cuts[:-1], cuts[1:]):
        if np.all(_constraint_vector(r, p, (a+b)/2) >= -1e-10):
            intervals.append([float(a), float(b)])
    # Closed-constraint endpoints may be feasible even with no feasible open interval.
    isolated = [float(x) for x in cuts if np.all(_constraint_vector(r, p, x) >= -1e-10)]
    automatic = max([b for _, b in intervals] + isolated, default=None)
    if p.selection == "manual":
        selected = p.manual_pc_MPa
        if not lo <= selected <= hi:
            raise ValueError(f"Manual Pc must be within {lo:.6g} .. {hi:.6g} MPa / 手動Pcが探索範囲外です")
    elif automatic is not None:
        selected = automatic
    else:
        # Show a diagnostic candidate without disguising it as a solution.
        index = int(np.argmax(np.min(margins, axis=1)))
        selected = float(scan[index])
    e = {k: float(v) for k, v in evaluate(r, p, selected).items()}
    normalized = _constraint_vector(r, p, selected)
    feasible = bool(np.all(normalized >= -1e-9))
    boundary = feasible and bool(np.any(normalized < 1e-5))
    status = "BOUNDARY" if boundary else "PASS" if feasible else "FAIL"
    impulse_from_average = r.average_thrust_N * r.burn_time_s
    delta = r.total_impulse_Ns - impulse_from_average
    warnings = []
    if abs(delta) > max(1e-9, 1e-6 * r.total_impulse_Ns):
        warnings.append(f"I != Favg*tb: difference {delta:+.6g} N s ({100*delta/r.total_impulse_Ns:+.3f}%).")
    if r.required_thrust_N < max(r.average_thrust_N, r.total_impulse_Ns/r.burn_time_s):
        warnings.append("Initial required thrust is below an average-thrust target; review the intended thrust history.")
    if choke_pc > r.pc_min_MPa:
        warnings.append("Part of the requested Pc range is outside the choked optimal-expansion assumption and was excluded.")
    if automatic is None:
        warnings.append("No feasible initial state in the pressure interval; the displayed point is diagnostic only.")
    if boundary:
        warnings.append("At least one initial-state constraint has zero numerical margin; no design allowance is included.")
    return dict(requirements=asdict(r), profile=asdict(p), point=e, status=status,
                feasible_initial_state=feasible, boundary=boundary,
                feasible_intervals_MPa=intervals, automatic_pc_MPa=automatic,
                pressure_interval_MPa=[lo, hi],
                performance=dict(impulse_from_average_Ns=impulse_from_average,
                                 impulse_residual_Ns=delta,
                                 mean_from_impulse_N=r.total_impulse_Ns/r.burn_time_s,
                                 constant_initial_thrust_impulse_Ns=e["thrust_N"]*r.burn_time_s,
                                 mean_impulse_achievement="UNDETERMINED: no transient burn model"),
                warnings=warnings,
                assumptions=["Initial-state algebraic model; no burn-time integration.",
                             "Constant O/F, c*, gamma and c* efficiency; CEA is not run.",
                             "Optimal expansion Pe=Pa at each pressure; the nozzle is not a fixed exit geometry.",
                             "Specified flow is a model/calibration value, not a measured result.",
                             "Pressure-flow scaling uses a single-phase sqrt(delta-P) approximation.",
                             "Pc/Ptank upper ratio is an editable example constraint, not a stability criterion."])


def report_text(result, japanese=True):
    x, r, perf = result["point"], result["requirements"], result["performance"]
    if japanese:
        title = {"PASS":"初期条件を満たす", "BOUNDARY":"初期条件の境界（余裕なし）", "FAIL":"初期条件を満たさない"}[result["status"]]
        lines = [title, "", f"選択燃焼室圧力  {x['pc_MPa']:.6f} MPa",
                 f"酸化剤流量（モデル） {x['oxidizer_kg_s']:.6f} kg/s",
                 f"必要最低酸化剤流量  {x['required_ox_kg_s']:.6f} kg/s",
                 f"流量余裕  {x['flow_margin_kg_s']:+.6f} kg/s",
                 f"計算スロート径  {x['throat_mm']:.4f} mm",
                 f"最小スロート径  {r['throat_min_mm']:.4f} mm",
                 f"径余裕  {x['diameter_margin_mm']:+.4f} mm",
                 f"初期推力  {x['thrust_N']:.3f} N  / 必要 {r['required_thrust_N']:.3f} N",
                 f"推進剤 / 燃料流量  {x['propellant_kg_s']:.6f} / {x['fuel_kg_s']:.6f} kg/s",
                 f"推力係数 CF  {x['cf']:.6f}", "",
                 f"指定 I = {r['total_impulse_Ns']:.3f} N s",
                 f"指定平均推力 × 時間 = {perf['impulse_from_average_Ns']:.3f} N s",
                 f"整合性残差 = {perf['impulse_residual_Ns']:+.3f} N s",
                 f"I / tb = {perf['mean_from_impulse_N']:.3f} N",
                 f"初期推力一定と仮定した参考力積 = {perf['constant_initial_thrust_impulse_Ns']:.3f} N s",
                 "平均推力・力積の達成：未判定（時間積分なし）", "",
                 "成立圧力区間 [MPa]: " + (str(result["feasible_intervals_MPa"]) if result["feasible_intervals_MPa"] else "なし"),
                 "", "O/F・c*・γ・効率は固定。各Pcで最適膨張を仮定。実測値ではありません。"]
    else:
        lines = [result["status"], json.dumps(x, indent=2)]
    return "\n".join(lines + (["", "Messages:"]+result["warnings"] if result["warnings"] else []))


def load_case(path):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    return Requirements(**data["requirements"]), Profile(**data["profile"])


def save_case(path, r, p):
    Path(path).write_text(json.dumps(dict(requirements=asdict(r), profile=asdict(p)),
                                     ensure_ascii=False, indent=2), encoding="utf-8")


def export_data(directory, r, p, result):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    save_case(directory/"case.json", r, p)
    (directory/"result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    (directory/"summary.txt").write_text(report_text(result), encoding="utf-8-sig")
    grid = np.linspace(*result["pressure_interval_MPa"], 601)
    data = evaluate(r, p, grid)
    data["feasible_initial"] = ((data["flow_margin_kg_s"] >= -1e-12) &
                                (data["diameter_margin_mm"] >= -1e-9)).astype(int)
    with (directory/"pressure_sweep.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(data)
        writer.writerows(zip(*data.values()))
    return directory
