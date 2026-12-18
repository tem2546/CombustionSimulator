"""Shared desktop and headless Matplotlib views; English plot labels avoid font dependencies."""
import numpy as np
from matplotlib.figure import Figure
from matplotlib.colors import to_rgba
from subaru_core import evaluate

BLUE, GREEN, RED, AMBER = "#2563ab", "#16876a", "#c3453b", "#c17b11"


def _style(ax):
    ax.grid(True, alpha=.22)
    ax.spines[['top', 'right']].set_visible(False)


def draw_comparison(fig, r, p, result):
    fig.clear()
    axes = fig.subplots(2, 2)
    pc = np.linspace(*result['pressure_interval_MPa'], 601)
    d = evaluate(r, p, pc)
    x = result['point']
    for ax in axes.flat:
        _style(ax)
        for a, b in result['feasible_intervals_MPa']:
            ax.axvspan(a, b, color=GREEN, alpha=.10)
        ax.axvline(x['pc_MPa'], color="#182c44", linestyle=":", linewidth=1.3)
        ax.set_xlabel("Chamber pressure Pc [MPa]")
    ax = axes[0, 0]
    ax.plot(pc, d['oxidizer_kg_s'], color=BLUE, label="Supply/model oxidizer")
    ax.plot(pc, d['required_ox_kg_s'], color=RED, linestyle="--", label="Minimum for required thrust")
    ax.plot(pc, d['diameter_flow_kg_s'], color=AMBER, linestyle="-.", label="Minimum for throat diameter")
    ax.scatter([x['pc_MPa']], [x['oxidizer_kg_s']], color=BLUE, zorder=4)
    ax.set_ylabel("Oxidizer mass flow [kg/s]")
    ax.set_title("Flow comparison")
    ax.legend(fontsize=7, loc="best")
    ax = axes[0, 1]
    ax.plot(pc, d['throat_mm'], color=BLUE, label="Calculated throat")
    ax.axhline(r.throat_min_mm, color=RED, linestyle="--", label="Minimum diameter")
    ax.scatter([x['pc_MPa']], [x['throat_mm']], color=BLUE, zorder=4)
    ax.set_ylabel("Throat diameter [mm]")
    ax.set_title("Diameter comparison")
    ax.legend(fontsize=8)
    ax = axes[1, 0]
    ax.plot(pc, d['thrust_N'], color=BLUE, label="Initial model thrust")
    ax.axhline(r.required_thrust_N, color=RED, linestyle="--", label="Required INITIAL thrust")
    ax.axhline(r.average_thrust_N, color=AMBER, linestyle=":", label="Target mean (not predicted)")
    ax.set_ylabel("Thrust [N]")
    ax.set_title("Initial thrust, not a burn history")
    ax.legend(fontsize=7)
    ax = axes[1, 1]
    ax.clear()
    _style(ax)
    ratios = [x['oxidizer_kg_s']/x['required_ox_kg_s'],
              x['throat_mm']/r.throat_min_mm]
    ax.barh(["Flow /\nrequired flow", "Throat /\nminimum throat"], ratios,
            color=[GREEN if v > 1.00001 else AMBER if v >= 1-1e-9 else RED for v in ratios])
    ax.axvline(1, color=RED, linestyle="--", label="Constraint boundary = 1")
    ax.set_xlim(0, max(1.35, max(ratios)*1.25))
    for i, v in enumerate(ratios):
        ax.text(v + .025, i, f"{v:.5f}", va="center", fontsize=9)
    ax.set_xlabel("Dimensionless ratio [-]")
    ax.set_title(f"Selected Pc = {x['pc_MPa']:.4f} MPa | {result['status']}")
    ax.legend(fontsize=7, loc="lower right")
    fig.suptitle("SUBARU initial-state comparison | shaded = feasible initial states", fontsize=12, weight="bold")
    fig.subplots_adjust(left=.105, right=.975, top=.89, bottom=.095, wspace=.36, hspace=.48)


def draw_design_space(fig, r, p, result):
    fig.clear()
    ax = fig.add_subplot(111, projection="3d")
    pc = np.linspace(*result['pressure_interval_MPa'], 95)
    supply = evaluate(r, p, pc)
    qmax = max(float(np.max(supply[k])) for k in ['available_ox_kg_s', 'required_ox_kg_s', 'diameter_flow_kg_s'])*1.25
    q = np.linspace(max(qmax/160, 1e-7), qmax, 85)
    xx, yy = np.meshgrid(pc, q)
    d = evaluate(r, p, xx, yy)
    ok = ((yy <= d['available_ox_kg_s']) & (yy >= d['required_ox_kg_s']) &
          (d['throat_mm'] >= r.throat_min_mm))
    colors = np.empty(ok.shape + (4,))
    colors[:] = to_rgba(BLUE, .27)
    colors[ok] = to_rgba(GREEN, .87)
    ax.plot_surface(xx, yy, d['throat_mm'], facecolors=colors, rstride=2, cstride=2,
                    linewidth=0, shade=False, antialiased=True)
    # Boundary curves lie on the same diameter surface.
    for values, color, label in [(supply['available_ox_kg_s'], BLUE, "Available oxidizer"),
                                (supply['required_ox_kg_s'], RED, "Required thrust boundary"),
                                (supply['diameter_flow_kg_s'], AMBER, "Minimum throat boundary")]:
        z = evaluate(r, p, pc, values)['throat_mm']
        ax.plot(pc, values, z, color=color, linewidth=2.3, label=label)
    x = result['point']
    ax.scatter(x['pc_MPa'], x['oxidizer_kg_s'], x['throat_mm'], s=65, color="#172b43", label="Selected state", depthshade=False)
    ax.set_xlabel("Pc [MPa]", labelpad=10)
    ax.set_ylabel("Oxidizer flow [kg/s]", labelpad=10)
    ax.set_zlabel("Throat diameter [mm]", labelpad=9)
    ax.set_title("3D design space | green = satisfies flow, diameter and supply limits\nDifferent points are different initial designs, not times in a burn", pad=18, fontsize=11)
    ax.view_init(elev=25, azim=-125)
    ax.legend(loc="upper left", fontsize=8)
    fig.subplots_adjust(left=.035, right=.92, bottom=.06, top=.84)


def draw_throat_geometry(fig, r, p, result):
    fig.clear()
    ax = fig.add_subplot(111, projection="3d")
    theta = np.linspace(0, 2*np.pi, 100)
    length = r.throat_min_mm * .65  # arbitrary visualization length, NOT a design dimension
    zz, tt = np.meshgrid(np.linspace(0, length, 10), theta)
    actual = result['point']['throat_mm']
    radius = actual/2
    ax.plot_surface(radius*np.cos(tt), radius*np.sin(tt), zz, color=BLUE, alpha=.48, linewidth=0)
    rr = r.throat_min_mm/2
    for z in [0, length]:
        ax.plot(rr*np.cos(theta), rr*np.sin(theta), z, color=RED, linestyle="--", linewidth=2)
        ax.plot(radius*np.cos(theta), radius*np.sin(theta), z, color=BLUE, linewidth=2)
    for t in np.linspace(0, 2*np.pi, 10, endpoint=False):
        ax.plot([rr*np.cos(t)]*2, [rr*np.sin(t)]*2, [0, length], color=RED, alpha=.6, linestyle="--")
    ax.plot([], [], [], color=BLUE, label=f"Calculated: {actual:.4f} mm")
    ax.plot([], [], [], color=RED, linestyle="--", label=f"Minimum: {r.throat_min_mm:.4f} mm")
    lim = max(actual, r.throat_min_mm)*.65
    ax.set(xlim=(-lim,lim), ylim=(-lim,lim), zlim=(0,length), xlabel="x [mm]", ylabel="y [mm]", zlabel="Illustrative axial length [mm]")
    ax.set_box_aspect((2*lim,2*lim,length))
    ax.view_init(elev=30, azim=-50)
    ax.set_title("Coaxial diameter comparison (equal x/y scale)\nCylinder length is arbitrary; this is not a nozzle construction drawing", fontsize=11, pad=18)
    ax.legend(loc="upper left", fontsize=9)
    fig.subplots_adjust(left=.04, right=.92, bottom=.06, top=.84)


def make_figures(r, p, result):
    views = [("comparison_2d", draw_comparison), ("design_space_3d", draw_design_space),
             ("throat_comparison_3d", draw_throat_geometry)]
    figures = {}
    for name, draw in views:
        fig = Figure(figsize=(11, 7), dpi=110)
        draw(fig, r, p, result)
        figures[name] = fig
    return figures
