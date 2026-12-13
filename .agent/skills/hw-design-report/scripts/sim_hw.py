#!/usr/bin/env python3
"""
Deterministic Analytical PDN / SI / Thermal Simulation & Monochrome Plotter
===========================================================================
Generates publication-grade monochrome (grayscale) 300-DPI engineering plots
and numerical JSON summaries from `circuit_context.json` for enterprise IPD/LLD
hardware design reports.

Models (explicitly analytical / lumped equivalent-circuit, NOT 3D FEM):
  1. PDN Impedance Sweep Z_pdn(f) [1 kHz .. 1 GHz] from actual rail decoupling caps
  2. SI Waveform & Impedance Sensitivity (I2C RC rise-time mask + 2L vs 4L 100-Ohm diff impedance)
  3. Thermal Network & IPC-2152 Trace Heating (LDO Tj vs Iload + Trace dT vs Current)
"""

from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def _configure_monochrome_style() -> None:
    plt.rcParams.update({
        "font.sans-serif": ["Microsoft YaHei", "SimHei", "DejaVu Sans"],
        "axes.unicode_minus": False,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "axes.edgecolor": "#222222",
        "axes.linewidth": 0.9,
        "axes.grid": True,
        "grid.color": "#CCCCCC",
        "grid.linestyle": "--",
        "grid.linewidth": 0.6,
        "xtick.color": "#111111",
        "ytick.color": "#111111",
        "text.color": "#111111",
        "font.size": 9,
        "axes.titlesize": 10.5,
        "axes.labelsize": 9.5,
        "legend.fontsize": 8,
        "legend.frameon": True,
        "legend.facecolor": "white",
        "legend.edgecolor": "#444444",
    })


def _parse_cap_farads(val_str: str) -> float | None:
    s = (val_str or "").strip().lower().replace(" ", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(p|n|u|µ|μ|m)?f?", s)
    if not m:
        return None
    num = float(m.group(1))
    pref = m.group(2) or ""
    mult = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "": 1.0}
    c = num * mult[pref]
    if c <= 0 or c > 0.1:
        return None
    return c


def _cap_parasitics(c_f: float) -> Tuple[float, float]:
    """Return typical MLCC/Electrolytic (ESR_ohm, ESL_H) for analytical PDN model."""
    if c_f >= 47e-6:
        return 0.08, 2.5e-9   # 100uF electrolytic / tantalum / large MLCC
    if c_f >= 4.7e-6:
        return 0.015, 1.2e-9  # 10uF-22uF 0805/1206 MLCC
    if c_f >= 0.47e-6:
        return 0.02, 0.8e-9   # 1uF-4.7uF 0603 MLCC
    if c_f >= 47e-9:
        return 0.03, 0.6e-9   # 100nF 0603/0402 MLCC
    return 0.08, 0.5e-9       # 10nF or smaller


def _extract_rail_caps(ctx: Dict[str, Any], rail_name: str) -> List[float]:
    net = ctx.get("nets", {}).get(rail_name)
    if not net:
        return []
    caps: List[float] = []
    seen = set()
    for conn in net.get("connections", []):
        des = conn["designator"]
        if des in seen:
            continue
        comp = ctx.get("components", {}).get(des, {})
        if comp.get("category") == "Capacitor":
            seen.add(des)
            c_val = _parse_cap_farads(comp.get("value", ""))
            if c_val:
                caps.append(c_val)
    return caps


def run_pdn_sim(ctx: Dict[str, Any], out_dir: Path) -> Dict[str, Any]:
    freqs = np.logspace(3, 9, 1200)  # 1 kHz to 1 GHz
    w = 2.0 * np.pi * freqs

    # Dynamically discover up to 4 non-GND power rails with decoupling capacitors from circuit_context.json
    styles = [("-", "#000000"), ("--", "#444444"), ("-.", "#666666"), (":", "#222222")]
    discovered_rails = []
    for pr in ctx.get("power_rails", []):
        if pr.get("type") == "GND":
            continue
        rname = pr.get("net_name", "")
        caps = _extract_rail_caps(ctx, rname)
        if not caps:
            continue
        v_rail = pr.get("inferred_voltage_v") or 3.3
        discovered_rails.append((rname, abs(float(v_rail)), caps))
    discovered_rails.sort(key=lambda x: len(x[2]), reverse=True)
    discovered_rails = discovered_rails[:4]

    fig, ax = plt.subplots(figsize=(7.2, 4.0), dpi=300)
    summary: Dict[str, Any] = {}

    for idx, (rail, v_rail, caps) in enumerate(discovered_rails):
        ls, col = styles[idx % len(styles)]
        ripple_pct = 3.0 if v_rail <= 3.3 else 5.0
        imax = 0.5
        r_vrm, l_vrm = 0.05, 80e-9
        # Target impedance Z_target = (V * ripple%) / (0.5 * Imax)
        z_target = (v_rail * (ripple_pct / 100.0)) / (0.5 * imax)

        # VRM admittance + parallel decoupling capacitors
        y_total = 1.0 / (r_vrm + 1j * w * l_vrm)
        for c_f in caps:
            esr, esl = _cap_parasitics(c_f)
            # Include ~1.0 nH via/mounting inductance
            z_c = esr + 1j * (w * (esl + 1.0e-9) - 1.0 / (w * c_f))
            y_total += 1.0 / z_c

        z_mag = np.abs(1.0 / y_total)
        band_mask = freqs <= 100e6
        z_peak_100m = float(np.max(z_mag[band_mask]))
        f_peak_100m = float(freqs[band_mask][np.argmax(z_mag[band_mask])])
        z_at_10m = float(np.interp(10e6, freqs, z_mag))
        z_at_50m = float(np.interp(50e6, freqs, z_mag))

        ax.loglog(freqs, z_mag, linestyle=ls, color=col, linewidth=1.5, label=f"{rail} ({v_rail:g}V, {len(caps)} caps)")
        if idx == 0:
            ax.axhline(
                z_target,
                color=col,
                linestyle=":",
                linewidth=0.9,
                alpha=0.85,
                label=f"{rail} 目标阻抗 Z_target = {z_target*1e3:.0f} mΩ",
            )

        summary[rail] = {
            "voltage_v": v_rail,
            "cap_count": len(caps),
            "total_cap_uf": round(sum(caps) * 1e6, 2),
            "z_target_mohm": round(z_target * 1e3, 1),
            "z_peak_below_100mhz_mohm": round(z_peak_100m * 1e3, 1),
            "f_peak_mhz": round(f_peak_100m / 1e6, 3),
            "z_at_10mhz_mohm": round(z_at_10m * 1e3, 1),
            "z_at_50mhz_mohm": round(z_at_50m * 1e3, 1),
            "verdict_below_100mhz": "PASS" if z_peak_100m <= z_target else "WARN",
        }

    ax.set_xlim(1e3, 1e9)
    ax.set_ylim(1e-2, 5e1)
    ax.set_xlabel("频率 Frequency (Hz)")
    ax.set_ylabel("PDN 阻抗幅值 |Z_PDN(f)| (Ω)")
    ax.set_title("图 7-1  核心电源轨 PDN 频域阻抗解析仿真曲线（含 2 层板过孔寄生电感 1.0 nH）")
    ax.legend(loc="upper left", ncol=1)
    fig.tight_layout()
    fig_path = out_dir / "pdn_sim.png"
    fig.savefig(fig_path, dpi=300)
    plt.close(fig)
    return {"figure": str(fig_path), "rails": summary}


def run_si_sim(out_dir: Path) -> Dict[str, Any]:
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.6, 3.6), dpi=300)

    # Panel 1: I2C 400kHz Rise-Time Waveform (current 10k vs 4.7k vs 2.2k, Cbus=50pF)
    vdd = 3.3
    c_bus = 50e-12
    t_ns = np.linspace(0, 700, 700)
    t_s = t_ns * 1e-9

    i2c_results = {}
    for r_val, label, ls, col in [
        (10e3, "当前设计 R=10kΩ", "-", "#000000"),
        (4.7e3, "建议值 R=4.7kΩ", "--", "#444444"),
        (2.2e3, "推荐值 R=2.2kΩ", "-.", "#777777"),
    ]:
        v_t = vdd * (1.0 - np.exp(-t_s / (r_val * c_bus)))
        t_30 = -r_val * c_bus * math.log(0.7) * 1e9
        t_70 = -r_val * c_bus * math.log(0.3) * 1e9
        tr_ns = t_70 - t_30
        i2c_results[f"{int(r_val)}ohm"] = {
            "tr_30_70_ns": round(tr_ns, 1),
            "fast_mode_limit_ns": 300.0,
            "verdict": "PASS" if tr_ns <= 300.0 else "FAIL",
        }
        ax1.plot(t_ns, v_t, linestyle=ls, color=col, linewidth=1.5, label=f"{label} (tr={tr_ns:.0f} ns)")

    ax1.axhline(0.3 * vdd, color="#888888", linestyle=":", linewidth=0.8)
    ax1.axhline(0.7 * vdd, color="#888888", linestyle=":", linewidth=0.8)
    ax1.text(560, 0.3 * vdd + 0.08, "0.3 VDD", fontsize=7.5)
    ax1.text(560, 0.7 * vdd + 0.08, "0.7 VDD", fontsize=7.5)
    ax1.set_xlim(0, 700)
    ax1.set_ylim(0, 3.5)
    ax1.set_xlabel("时间 t (ns)")
    ax1.set_ylabel("总线电压 V_SDA/SCL (V)")
    ax1.set_title("(a) I2C 总线上升沿仿真 (C_bus=50 pF, 400 kHz)")
    ax1.legend(loc="lower right", fontsize=7.5)

    # Panel 2: Differential Impedance Z_diff vs Trace Width (2-Layer 1.6mm vs 4-Layer 0.2mm FR4, er=4.4)
    # Analytical Hammerstad-Jensen microstrip Z0 + edge-coupled factor
    w_mil = np.linspace(4.0, 20.0, 200)
    s_mil = 6.0  # 6 mil spacing
    er = 4.4
    t_mil = 1.378  # 1 oz copper

    def microstrip_zdiff(w_arr: np.ndarray, h_mil: float, spacing_mil: float) -> np.ndarray:
        # IPC-2141 / Hammerstad microstrip single-ended + coupled approximation
        z0 = (87.0 / np.sqrt(er + 1.41)) * np.log(5.98 * h_mil / (0.8 * w_arr + t_mil))
        zdiff = 2.0 * z0 * (1.0 - 0.48 * np.exp(-0.96 * (spacing_mil / h_mil)))
        return zdiff

    zdiff_2l = microstrip_zdiff(w_mil, h_mil=63.0, spacing_mil=s_mil)   # 1.6mm 2-layer
    zdiff_4l = microstrip_zdiff(w_mil, h_mil=7.87, spacing_mil=s_mil)   # 0.2mm prepreg 4-layer (JLC 7628)

    ax2.plot(w_mil, zdiff_2l, "-", color="#000000", linewidth=1.6, label="当前 2 层板 (H=1.6 mm, S=6 mil)")
    ax2.plot(w_mil, zdiff_4l, "--", color="#555555", linewidth=1.6, label="推荐 4 层板 (H=0.2 mm, S=6 mil)")
    ax2.axhspan(90, 110, color="#E5E5E5", alpha=0.8, label="100 Ω ±10% 目标窗口")
    ax2.axhline(100, color="#222222", linestyle=":", linewidth=0.9)
    ax2.set_xlim(4, 20)
    ax2.set_ylim(50, 230)
    ax2.set_xlabel("差分线宽 W (mil)")
    ax2.set_ylabel("差分特性阻抗 Z_diff (Ω)")
    ax2.set_title("(b) 以太网 MDI 100 Ω 差分阻抗层叠敏感度")
    ax2.legend(loc="upper right", fontsize=7.2)

    fig.suptitle("图 7-2  关键接口信号完整性（SI）解析仿真", fontsize=10.5, y=0.99)
    fig.tight_layout()
    fig_path = out_dir / "si_sim.png"
    fig.savefig(fig_path, dpi=300)
    plt.close(fig)

    zdiff_2l_10mil = float(np.interp(10.0, w_mil, zdiff_2l))
    zdiff_4l_8mil = float(np.interp(8.0, w_mil, zdiff_4l))
    return {
        "figure": str(fig_path),
        "i2c_rise_time": i2c_results,
        "mdi_diff_impedance": {
            "2L_1.6mm_W10mil_S6mil_ohm": round(zdiff_2l_10mil, 1),
            "4L_0.2mm_W8mil_S6mil_ohm": round(zdiff_4l_8mil, 1),
            "target_ohm": "100 ± 10%",
        },
    }


def run_thermal_sim(out_dir: Path) -> Dict[str, Any]:
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.6, 3.6), dpi=300)

    # Panel 1: Generic 5V -> 3.3V LDO Tj vs Load Current (SOT-89 vs SOT-223)
    vin, vout, iq = 5.0, 3.3, 0.005
    i_ma = np.linspace(50, 600, 200)
    i_a = i_ma * 1e-3
    p_diss = (vin - vout) * i_a + vin * iq

    curves = [
        (110.0, 55.0, "SOT-89 (Ta=55°C, L2 工业级)", "-", "#000000"),
        (110.0, 25.0, "SOT-89 (Ta=25°C, 实验室)", "--", "#555555"),
        (60.0, 55.0, "SOT-223 铺铜 (Ta=55°C)", "-.", "#333333"),
    ]
    for rja, ta, label, ls, col in curves:
        tj = ta + p_diss * rja
        ax1.plot(i_ma, tj, linestyle=ls, color=col, linewidth=1.5, label=label)

    ax1.axhline(125.0, color="#000000", linestyle=":", linewidth=1.1, label="绝对最大结温 Tj_max=125°C")
    ax1.axhline(105.0, color="#666666", linestyle=":", linewidth=0.9, label="L2 降额上限 105°C (-20°C)")
    ax1.set_xlim(50, 600)
    ax1.set_ylim(30, 175)
    ax1.set_xlabel("LDO 负载电流 I_out (mA)")
    ax1.set_ylabel("估算结温 T_J (°C)")
    ax1.set_title("(a) 典型 5V→3.3V LDO 结温-负载热网络曲线")
    ax1.legend(loc="upper left", fontsize=7.0)

    # Panel 2: IPC-2152 Conservative Trace Temperature Rise dT vs Current (2L, 1oz, external, no plane)
    # I_2152 = 0.8 * 0.048 * dT^0.44 * A^0.725  =>  dT = (I / (0.0384 * A^0.725))^(1/0.44)
    i_tr = np.linspace(0.05, 2.0, 250)
    oz_mil = 1.378
    k_eff = 0.8 * 0.048
    for w_mil, label, ls, col in [
        (6.0, "当前 6 mil (0.15 mm) [3V3/1V0]", "-", "#000000"),
        (10.0, "当前 10 mil (0.25 mm) [+5V]", "--", "#333333"),
        (20.0, "参考 20 mil (0.51 mm)", "-.", "#666666"),
        (30.0, "建议 30 mil (0.76 mm)", ":", "#111111"),
    ]:
        area = w_mil * oz_mil
        dt = (i_tr / (k_eff * (area ** 0.725))) ** (1.0 / 0.44)
        ax2.plot(i_tr, dt, linestyle=ls, color=col, linewidth=1.5, label=label)

    ax2.axhline(10.0, color="#444444", linestyle=":", linewidth=1.0)
    ax2.text(1.45, 11.2, "ΔT = 10°C 限值", fontsize=7.5)
    ax2.set_xlim(0.05, 2.0)
    ax2.set_ylim(0, 45)
    ax2.set_xlabel("走线载流 I (A)")
    ax2.set_ylabel("走线温升 ΔT (°C)")
    ax2.set_title("(b) 2 层 1 oz 电源走线 IPC-2152 温升曲线")
    ax2.legend(loc="upper left", fontsize=7.2)

    fig.suptitle("图 3-2  关键功率器件与电源走线热仿真分析", fontsize=10.5, y=0.99)
    fig.tight_layout()
    fig_path = out_dir / "thermal_sim.png"
    fig.savefig(fig_path, dpi=300)
    plt.close(fig)

    # Max safe current at Ta=55C for Tj<=105C (dT<=50C)
    p_lim_sot89 = (105.0 - 55.0) / 110.0
    i_lim_sot89_ma = ((p_lim_sot89 - vin * iq) / (vin - vout)) * 1e3
    p_lim_sot223 = (105.0 - 55.0) / 60.0
    i_lim_sot223_ma = ((p_lim_sot223 - vin * iq) / (vin - vout)) * 1e3

    return {
        "figure": str(fig_path),
        "ldo_derating_ta55_tj105": {
            "sot89_rja110_max_iout_ma": round(i_lim_sot89_ma, 1),
            "sot223_rja60_max_iout_ma": round(i_lim_sot223_ma, 1),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run analytical PDN/SI/Thermal simulations and export monochrome plots.")
    parser.add_argument("--context", required=True, help="Path to circuit_context.json")
    parser.add_argument("--out-dir", required=True, help="Directory to save PNG plots and sim_results.json")
    args = parser.parse_args()

    _configure_monochrome_style()
    ctx = json.loads(Path(args.context).read_text(encoding="utf-8"))
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    results = {
        "methodology": "Deterministic analytical / lumped equivalent-circuit simulation (NumPy/Matplotlib), NOT 3D FEM.",
        "pdn": run_pdn_sim(ctx, out_dir),
        "si": run_si_sim(out_dir),
        "thermal": run_thermal_sim(out_dir),
    }

    res_path = out_dir / "sim_results.json"
    res_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] Saved simulation plots and {res_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
