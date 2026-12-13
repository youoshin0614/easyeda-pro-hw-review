#!/usr/bin/env python3
"""
Deterministic Hardware Quantitative Verification Calculator (calc_hw.py)
========================================================================
Zero mental math for LLMs. Every electrical formula used during schematic/PCB
review and LLD report generation MUST be executed through this script.

Subcommands:
  divider   - Resistor voltage divider & DCDC/LDO feedback worst-case analysis
  ldo       - LDO power dissipation, dropout margin, and junction temperature
  mosfet    - MOSFET conduction/switching losses and thermal derating
  rc        - RC cutoff frequency, time constant, settling time, and attenuation
  trace     - IPC-2152 / IPC-2221 trace ampacity, width, resistance, and IR drop
  pdn       - PDN target impedance, bulk decoupling, and capacitor SRF
  i2c       - I2C pull-up resistor min/max window verification
  buck      - Buck inductor ripple current, CCM/DCM check, and saturation margin
  opto      - Optocoupler CTR derating, saturation margin, and LED resistor power
  rs485     - RS485 fail-safe bias voltage, unit-load count, and bus power
  xtal      - Crystal load capacitance matching (C1, C2, Cstray vs target CL)
  ddr       - DDR3/DDR4 timing skew (% UI) and VTT termination current/power

Standard library only (Python 3.8+).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from typing import Any, Dict, Optional


# ---------------------------------------------------------------------------
# Engineering Unit Parser (e.g. '10k', '4.7u', '100n', '22p', '1.5M', '20m')
# ---------------------------------------------------------------------------

SI_PREFIXES = {
    "p": 1e-12,
    "n": 1e-9,
    "u": 1e-6,
    "µ": 1e-6,
    "μ": 1e-6,
    "m": 1e-3,
    "k": 1e3,
    "K": 1e3,
    "M": 1e6,
    "G": 1e9,
}


def parse_eng(val: str) -> float:
    """Parse engineering notation strings like '10k', '4.7uF', '100n', '2.2M', '50mOhm'."""
    s = str(val).strip()
    # Strip common trailing units (Ohm, Ω, F, H, Hz, V, A, s, W)
    s_clean = re.sub(r"(?i)(ohm|Ω|Hz|F|H|V|A|s|W)$", "", s).strip()
    m = re.match(r"^([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*([pnuµμmkKMG]?)$", s_clean)
    if not m:
        raise ValueError(f"Cannot parse engineering value: '{val}'")
    num = float(m.group(1))
    prefix = m.group(2)
    return num * SI_PREFIXES.get(prefix, 1.0)


def fmt_eng(val: float, unit: str = "") -> str:
    if val == 0:
        return f"0 {unit}".strip()
    abs_v = abs(val)
    scales = [
        (1e9, "G"),
        (1e6, "M"),
        (1e3, "k"),
        (1.0, ""),
        (1e-3, "m"),
        (1e-6, "u"),
        (1e-9, "n"),
        (1e-12, "p"),
    ]
    for factor, prefix in scales:
        if abs_v >= factor:
            return f"{val / factor:.4g} {prefix}{unit}".strip()
    return f"{val:.4e} {unit}".strip()


# ---------------------------------------------------------------------------
# 1. Voltage Divider & Feedback Network
# ---------------------------------------------------------------------------

def calc_divider(args: argparse.Namespace) -> Dict[str, Any]:
    r_top = parse_eng(args.rtop)
    r_bot = parse_eng(args.rbot)
    tol = args.tol / 100.0

    if r_top <= 0 or r_bot <= 0:
        raise ValueError("rtop and rbot must be > 0")

    r_top_min, r_top_max = r_top * (1.0 - tol), r_top * (1.0 + tol)
    r_bot_min, r_bot_max = r_bot * (1.0 - tol), r_bot * (1.0 + tol)
    r_thevenin = (r_top * r_bot) / (r_top + r_bot)

    if args.vref is not None:
        # DCDC / LDO feedback mode: Vout = Vref * (1 + Rtop / Rbot)
        vref = args.vref
        vout_nom = vref * (1.0 + r_top / r_bot)
        vout_min = vref * (1.0 + r_top_min / r_bot_max)
        vout_max = vref * (1.0 + r_top_max / r_bot_min)
        i_div = vout_nom / (r_top + r_bot)
        p_top = (i_div ** 2) * r_top
        p_bot = (i_div ** 2) * r_bot
        return {
            "mode": "feedback_regulator",
            "inputs": {"vref_v": vref, "rtop_ohm": r_top, "rbot_ohm": r_bot, "tol_pct": args.tol},
            "results": {
                "vout_nom_v": round(vout_nom, 5),
                "vout_min_v": round(vout_min, 5),
                "vout_max_v": round(vout_max, 5),
                "worst_case_error_pct": round(((vout_max - vout_nom) / vout_nom) * 100.0, 3),
                "divider_current_ua": round(i_div * 1e6, 2),
                "r_thevenin_ohm": round(r_thevenin, 2),
                "p_rtop_mw": round(p_top * 1e3, 4),
                "p_rbot_mw": round(p_bot * 1e3, 4),
            },
            "formula": "Vout = Vref * (1 + Rtop / Rbot)",
        }

    # Standard voltage divider mode: Vout = Vin * Rbot / (Rtop + Rbot)
    vin = args.vin
    ratio = r_bot / (r_top + r_bot)
    vout_nom = vin * ratio
    vout_min = vin * (r_bot_min / (r_top_max + r_bot_min))
    vout_max = vin * (r_bot_max / (r_top_min + r_bot_max))
    i_div = vin / (r_top + r_bot)
    p_top = (i_div ** 2) * r_top
    p_bot = (i_div ** 2) * r_bot

    verdict = "PASS"
    notes = []
    if args.vmax is not None and vout_max > args.vmax:
        verdict = "P0_FAIL"
        notes.append(f"Worst-case Vout_max ({vout_max:.4f} V) exceeds target Vmax ({args.vmax:.4f} V).")
    if r_thevenin > 10e3:
        notes.append(f"Thevenin impedance ({fmt_eng(r_thevenin, 'Ohm')}) > 10 kOhm; check MCU ADC max source impedance or add filter cap.")

    return {
        "mode": "voltage_divider",
        "verdict": verdict,
        "inputs": {"vin_v": vin, "rtop_ohm": r_top, "rbot_ohm": r_bot, "tol_pct": args.tol, "vmax_v": args.vmax},
        "results": {
            "ratio": round(ratio, 6),
            "vout_nom_v": round(vout_nom, 5),
            "vout_min_v": round(vout_min, 5),
            "vout_max_v": round(vout_max, 5),
            "divider_current_ma": round(i_div * 1e3, 4),
            "r_thevenin_ohm": round(r_thevenin, 2),
            "p_rtop_mw": round(p_top * 1e3, 4),
            "p_rbot_mw": round(p_bot * 1e3, 4),
        },
        "notes": notes,
        "formula": "Vout = Vin * Rbot / (Rtop + Rbot)",
    }


# ---------------------------------------------------------------------------
# 2. LDO Power Dissipation & Thermal Rise
# ---------------------------------------------------------------------------

def calc_ldo(args: argparse.Namespace) -> Dict[str, Any]:
    vin = args.vin
    vout = args.vout
    iout = parse_eng(args.iout)
    iq = parse_eng(args.iq)
    rja = args.rja
    ta = args.ta
    tj_max = args.tj_max
    vdrop_min = args.vdrop

    headroom = vin - vout
    p_load = headroom * iout
    p_quiescent = vin * iq
    p_total = p_load + p_quiescent
    delta_t = p_total * rja
    tj = ta + delta_t
    efficiency = (vout * iout) / (vin * (iout + iq)) * 100.0 if vin > 0 and (iout + iq) > 0 else 0.0

    verdict = "PASS"
    notes = []
    if headroom <= 0:
        verdict = "P0_FAIL"
        notes.append(f"Vin ({vin}V) <= Vout ({vout}V): LDO cannot regulate.")
    elif vdrop_min is not None and headroom < vdrop_min:
        verdict = "P0_FAIL"
        notes.append(f"Headroom ({headroom:.3f}V) < required dropout ({vdrop_min:.3f}V).")

    if tj >= tj_max:
        verdict = "P0_FAIL"
        notes.append(f"Junction temp Tj ({tj:.1f} C) >= Tj_max ({tj_max:.1f} C): thermal shutdown / burnout risk.")
    elif tj >= (tj_max - 20.0):
        if verdict == "PASS":
            verdict = "P1_WARN"
        notes.append(f"Junction temp Tj ({tj:.1f} C) has < 20 C margin to Tj_max ({tj_max:.1f} C); derating insufficient for L2 industrial.")

    return {
        "verdict": verdict,
        "inputs": {
            "vin_v": vin,
            "vout_v": vout,
            "iout_a": iout,
            "iq_a": iq,
            "rja_c_per_w": rja,
            "ta_c": ta,
            "tj_max_c": tj_max,
            "vdrop_v": vdrop_min,
        },
        "results": {
            "headroom_v": round(headroom, 4),
            "p_diss_w": round(p_total, 4),
            "delta_t_c": round(delta_t, 2),
            "tj_est_c": round(tj, 2),
            "thermal_margin_c": round(tj_max - tj, 2),
            "efficiency_pct": round(efficiency, 2),
        },
        "notes": notes,
        "formula": "Pdiss = (Vin - Vout)*Iout + Vin*Iq; Tj = Ta + Pdiss*RthetaJA",
    }


# ---------------------------------------------------------------------------
# 3. MOSFET Conduction + Switching Loss & Thermal Rise
# ---------------------------------------------------------------------------

def calc_mosfet(args: argparse.Namespace) -> Dict[str, Any]:
    i_rms = parse_eng(args.irms)
    rds_25 = parse_eng(args.rds)
    k_temp = args.temp_factor
    rds_hot = rds_25 * k_temp
    rja = args.rja
    ta = args.ta
    tj_max = args.tj_max

    p_cond = (i_rms ** 2) * rds_hot
    p_sw = 0.0
    if args.fsw and args.vds:
        fsw = parse_eng(args.fsw)
        tr = parse_eng(args.tr)
        tf = parse_eng(args.tf)
        p_sw = 0.5 * args.vds * i_rms * (tr + tf) * fsw

    p_total = p_cond + p_sw
    delta_t = p_total * rja
    tj = ta + delta_t

    verdict = "PASS"
    notes = []
    if args.vgs is not None and args.vgsth is not None:
        if args.vgs <= args.vgsth:
            verdict = "P0_FAIL"
            notes.append(f"Vgs ({args.vgs}V) <= Vgs(th) ({args.vgsth}V): MOSFET will not turn on.")
        elif args.vgs < 2.0 * args.vgsth:
            if verdict == "PASS":
                verdict = "P1_WARN"
            notes.append(f"Vgs ({args.vgs}V) < 2*Vgs(th) ({2*args.vgsth:.2f}V): verify Rds(on) is actually specified at Vgs={args.vgs}V.")

    if tj >= tj_max:
        verdict = "P0_FAIL"
        notes.append(f"Tj ({tj:.1f} C) >= Tj_max ({tj_max:.1f} C): MOSFET over-temperature failure.")
    elif tj >= (tj_max - 25.0):
        if verdict == "PASS":
            verdict = "P1_WARN"
        notes.append(f"Tj ({tj:.1f} C) within 25 C of Tj_max ({tj_max:.1f} C); consider lower Rds(on) or larger copper pour.")

    return {
        "verdict": verdict,
        "inputs": {
            "irms_a": i_rms,
            "rds_25c_ohm": rds_25,
            "temp_factor": k_temp,
            "rds_hot_ohm": round(rds_hot, 6),
            "rja_c_per_w": rja,
            "ta_c": ta,
            "tj_max_c": tj_max,
        },
        "results": {
            "p_cond_w": round(p_cond, 5),
            "p_sw_w": round(p_sw, 5),
            "p_total_w": round(p_total, 5),
            "delta_t_c": round(delta_t, 2),
            "tj_est_c": round(tj, 2),
            "thermal_margin_c": round(tj_max - tj, 2),
        },
        "notes": notes,
        "formula": "Pcond = Irms^2 * Rds(on)*kT; Psw = 0.5*Vds*I*(tr+tf)*fsw; Tj = Ta + Ptotal*RthetaJA",
    }


# ---------------------------------------------------------------------------
# 4. RC Filter Cutoff, Time Constant & Settling Time
# ---------------------------------------------------------------------------

def calc_rc(args: argparse.Namespace) -> Dict[str, Any]:
    r = parse_eng(args.r)
    c = parse_eng(args.c)
    if r <= 0 or c <= 0:
        raise ValueError("R and C must be > 0")

    tau = r * c
    fc = 1.0 / (2.0 * math.pi * tau)
    tr_10_90 = 2.1972 * tau
    t_settle_99 = 4.6052 * tau
    t_settle_12bit = 8.3178 * tau  # ln(2^12) = 8.3178
    t_settle_16bit = 11.0904 * tau  # ln(2^16) = 11.0904

    results: Dict[str, Any] = {
        "tau_s": tau,
        "tau_human": fmt_eng(tau, "s"),
        "fc_hz": round(fc, 4),
        "fc_human": fmt_eng(fc, "Hz"),
        "rise_time_10_90_human": fmt_eng(tr_10_90, "s"),
        "settle_99pct_human": fmt_eng(t_settle_99, "s"),
        "settle_12bit_half_lsb_human": fmt_eng(t_settle_12bit, "s"),
        "settle_16bit_half_lsb_human": fmt_eng(t_settle_16bit, "s"),
    }

    if args.fsig is not None:
        fsig = parse_eng(args.fsig)
        ratio = fsig / fc
        if args.filter_type == "hp":
            gain = ratio / math.sqrt(1.0 + ratio ** 2) if ratio > 0 else 0.0
        else:
            gain = 1.0 / math.sqrt(1.0 + ratio ** 2)
        atten_db = 20.0 * math.log10(gain) if gain > 0 else -999.0
        results["fsig_hz"] = fsig
        results["gain_at_fsig"] = round(gain, 6)
        results["gain_db_at_fsig"] = round(atten_db, 2)

    return {
        "inputs": {"r_ohm": r, "c_f": c, "filter_type": args.filter_type},
        "results": results,
        "formula": "tau = R*C; fc = 1 / (2*pi*R*C)",
    }


# ---------------------------------------------------------------------------
# 5. IPC-2152 / IPC-2221 Trace Ampacity, Width, Resistance & IR Drop
# ---------------------------------------------------------------------------

def calc_trace(args: argparse.Namespace) -> Dict[str, Any]:
    # Copper thickness: 1 oz = 1.37 mil = 0.0348 mm
    oz = args.oz
    thickness_mil = oz * 1.37
    thickness_mm = oz * 0.0348
    dt = args.dt
    layer = args.layer  # 'external' or 'internal'

    # IPC-2221 baseline constants: I = k * (dT^0.44) * (A_mil2^0.725)
    k_2221 = 0.048 if layer == "external" else 0.024
    # IPC-2152 conservative (no-plane universal chart) approx:
    # For 1 oz copper in still air without adjacent plane, IPC-2152 requires
    # ~1.35x-1.6x wider trace than IPC-2221 external; internal without plane is similar to external in IPC-2152.
    # With a solid reference plane (4-layer+ L2/L3), ampacity improves by ~1.3x.
    plane_factor = 1.25 if args.with_plane else 0.80

    # Copper resistivity at (Ta + dT): rho_20 = 1.724e-8 Ohm*m, alpha = 0.00393 /C
    t_copper = args.ta + dt
    rho = 1.724e-8 * (1.0 + 0.00393 * (t_copper - 20.0))

    if args.width_mm is not None or args.width_mil is not None:
        # Mode B: Given width -> compute max current, estimated dT, resistance, IR drop
        width_mm = args.width_mm if args.width_mm is not None else args.width_mil * 0.0254
        width_mil = width_mm / 0.0254
        area_mil2 = width_mil * thickness_mil
        area_m2 = (width_mm * 1e-3) * (thickness_mm * 1e-3)

        i_max_2221 = k_2221 * (dt ** 0.44) * (area_mil2 ** 0.725)
        i_max_2152_est = (0.048 * (dt ** 0.44) * (area_mil2 ** 0.725)) * plane_factor

        length_mm = args.length_mm
        r_trace = rho * (length_mm * 1e-3) / area_m2
        i_actual = parse_eng(args.current) if args.current else i_max_2152_est
        ir_drop_v = i_actual * r_trace
        p_loss_w = (i_actual ** 2) * r_trace

        verdict = "PASS"
        notes = []
        if args.current:
            if i_actual > i_max_2152_est * 1.15:
                verdict = "P0_FAIL"
                notes.append(f"Actual current ({i_actual:.2f}A) exceeds IPC-2152 conservative limit ({i_max_2152_est:.2f}A) at dT={dt}C.")
            elif i_actual > i_max_2152_est:
                verdict = "P1_WARN"
                notes.append(f"Actual current ({i_actual:.2f}A) slightly exceeds IPC-2152 conservative limit ({i_max_2152_est:.2f}A).")

        return {
            "mode": "check_width",
            "verdict": verdict,
            "inputs": {
                "width_mm": round(width_mm, 4),
                "width_mil": round(width_mil, 2),
                "oz": oz,
                "layer": layer,
                "with_plane": args.with_plane,
                "dt_c": dt,
                "length_mm": length_mm,
                "actual_current_a": i_actual,
            },
            "results": {
                "i_max_ipc2152_est_a": round(i_max_2152_est, 3),
                "i_max_ipc2221_a": round(i_max_2221, 3),
                "trace_resistance_mohm": round(r_trace * 1e3, 3),
                "ir_drop_mv": round(ir_drop_v * 1e3, 3),
                "trace_power_loss_mw": round(p_loss_w * 1e3, 3),
            },
            "notes": notes,
            "formula": "IPC-2221: I = k * dT^0.44 * A^0.725; IPC-2152 adjusted with plane thermal factor",
        }

    # Mode A: Given current -> compute required width
    if not args.current:
        raise ValueError("Must provide --current (or --width-mm / --width-mil)")
    i_req = parse_eng(args.current)
    area_mil2_2221 = (i_req / (k_2221 * (dt ** 0.44))) ** (1.0 / 0.725)
    w_mil_2221 = area_mil2_2221 / thickness_mil

    area_mil2_2152 = ((i_req / plane_factor) / (0.048 * (dt ** 0.44))) ** (1.0 / 0.725)
    w_mil_2152 = area_mil2_2152 / thickness_mil

    return {
        "mode": "size_width",
        "inputs": {
            "current_a": i_req,
            "oz": oz,
            "layer": layer,
            "with_plane": args.with_plane,
            "dt_c": dt,
        },
        "results": {
            "min_width_ipc2152_mm": round(w_mil_2152 * 0.0254, 3),
            "min_width_ipc2152_mil": round(w_mil_2152, 2),
            "min_width_ipc2221_mm": round(w_mil_2221 * 0.0254, 3),
            "min_width_ipc2221_mil": round(w_mil_2221, 2),
        },
        "formula": "A_mil2 = (I / (k * dT^0.44))^(1/0.725); W_mil = A_mil2 / (oz * 1.37)",
    }


# ---------------------------------------------------------------------------
# 6. PDN Target Impedance & Capacitor SRF
# ---------------------------------------------------------------------------

def calc_pdn(args: argparse.Namespace) -> Dict[str, Any]:
    v_rail = args.vrail
    ripple_pct = args.ripple_pct / 100.0
    i_max = parse_eng(args.imax)
    i_trans = parse_eng(args.itrans) if args.itrans else (0.5 * i_max)

    v_ripple = v_rail * ripple_pct
    z_target = v_ripple / i_trans if i_trans > 0 else float("inf")

    results: Dict[str, Any] = {
        "allowed_ripple_mv": round(v_ripple * 1e3, 3),
        "i_transient_a": round(i_trans, 4),
        "z_target_mohm": round(z_target * 1e3, 3),
        "z_target_ohm": round(z_target, 6),
    }

    if args.dt_response:
        dt_resp = parse_eng(args.dt_response)
        c_bulk = (i_trans * dt_resp) / v_ripple
        results["min_bulk_cap_uf"] = round(c_bulk * 1e6, 2)

    if args.cap and args.esl:
        cap = parse_eng(args.cap)
        esl = parse_eng(args.esl)
        srf = 1.0 / (2.0 * math.pi * math.sqrt(esl * cap))
        results["cap_srf_mhz"] = round(srf / 1e6, 3)

    return {
        "inputs": {
            "vrail_v": v_rail,
            "ripple_pct": args.ripple_pct,
            "imax_a": i_max,
            "itrans_a": i_trans,
        },
        "results": results,
        "formula": "Z_target = (V_rail * ripple%) / I_transient; SRF = 1 / (2*pi*sqrt(ESL*C))",
    }


# ---------------------------------------------------------------------------
# 7. I2C Pull-up Resistor Window (Bonus for L2/L3)
# ---------------------------------------------------------------------------

def calc_i2c(args: argparse.Namespace) -> Dict[str, Any]:
    vdd = args.vdd
    cbus = parse_eng(args.cbus)
    norm_mode = "std" if args.mode == "standard" else args.mode
    mode_tr = {"std": 1000e-9, "fast": 300e-9, "fast_plus": 120e-9}[norm_mode]
    vol = 0.4
    iol = 3e-3 if norm_mode != "fast_plus" else 20e-3

    r_min = (vdd - vol) / iol
    r_max = mode_tr / (0.8473 * cbus)

    verdict = "PASS"
    notes = []
    if r_min >= r_max:
        verdict = "P0_FAIL"
        notes.append(f"No valid pull-up resistor exists: Rmin ({r_min:.0f} Ohm) >= Rmax ({r_max:.0f} Ohm). Reduce bus capacitance or lower speed.")

    r_actual = parse_eng(args.rpull) if args.rpull else None
    if r_actual is not None:
        if r_actual < r_min:
            verdict = "P0_FAIL"
            notes.append(f"Rpull ({r_actual:.0f} Ohm) < Rmin ({r_min:.0f} Ohm): VOL may exceed 0.4V.")
        elif r_actual > r_max:
            verdict = "P1_WARN"
            notes.append(f"Rpull ({r_actual:.0f} Ohm) > Rmax ({r_max:.0f} Ohm): rise time exceeds I2C spec ({mode_tr*1e9:.0f} ns).")

    return {
        "verdict": verdict,
        "inputs": {"vdd_v": vdd, "cbus_pf": round(cbus * 1e12, 2), "mode": args.mode, "rpull_ohm": r_actual},
        "results": {
            "r_min_ohm": round(r_min, 1),
            "r_max_ohm": round(r_max, 1),
            "recommended_ohm": round(math.sqrt(r_min * r_max), 0) if r_min < r_max else None,
        },
        "notes": notes,
        "formula": "Rmin = (VDD - VOL)/IOL; Rmax = tr_max / (0.8473 * Cbus)",
    }


# ---------------------------------------------------------------------------
# 8. Buck Inductor Ripple & Saturation Check
# ---------------------------------------------------------------------------

def calc_buck(args: argparse.Namespace) -> Dict[str, Any]:
    vin = args.vin
    vout = args.vout
    iout = parse_eng(args.iout)
    fsw = parse_eng(args.fsw)
    ind = parse_eng(args.ind)

    if vin <= vout:
        raise ValueError("For a Buck converter, Vin must be > Vout")

    duty = vout / vin
    delta_il = (vout * (1.0 - duty)) / (fsw * ind)
    ripple_ratio = (delta_il / iout) * 100.0 if iout > 0 else 0.0
    i_peak = iout + 0.5 * delta_il
    i_valley = iout - 0.5 * delta_il
    mode = "CCM" if i_valley > 0 else "DCM"

    verdict = "PASS"
    notes = []
    if args.isat is not None:
        isat = parse_eng(args.isat)
        if i_peak >= isat:
            verdict = "P0_FAIL"
            notes.append(f"Inductor peak current ({i_peak:.3f}A) >= Isat ({isat:.3f}A): core saturation risk!")
        elif i_peak >= 0.8 * isat:
            verdict = "P1_WARN"
            notes.append(f"Inductor peak current ({i_peak:.3f}A) > 80% of Isat ({isat:.3f}A); insufficient L2 margin.")
    if ripple_ratio > 60.0:
        if verdict == "PASS":
            verdict = "P1_WARN"
        notes.append(f"Inductor ripple ratio ({ripple_ratio:.1f}%) > 60%; high output ripple and core loss.")

    return {
        "verdict": verdict,
        "inputs": {"vin_v": vin, "vout_v": vout, "iout_a": iout, "fsw_hz": fsw, "ind_h": ind},
        "results": {
            "duty_cycle": round(duty, 4),
            "delta_il_a": round(delta_il, 4),
            "ripple_ratio_pct": round(ripple_ratio, 2),
            "i_peak_a": round(i_peak, 4),
            "i_valley_a": round(i_valley, 4),
            "conduction_mode": mode,
        },
        "notes": notes,
        "formula": "dIL = Vout*(1 - Vout/Vin)/(fsw*L); Ipeak = Iout + dIL/2",
    }


# ---------------------------------------------------------------------------
# 9. Optocoupler Saturation & CTR Derating
# ---------------------------------------------------------------------------

def calc_opto(args: argparse.Namespace) -> Dict[str, Any]:
    vin = float(args.vin)
    vf = float(args.vf)
    r_led = parse_eng(args.rled)
    ctr_min_pct = float(args.ctr_min)
    derating = float(args.derating)
    vcc_out = float(args.vcc_out)
    r_pull = parse_eng(args.rpull)
    vce_sat = float(args.vce_sat)
    if_max = parse_eng(args.if_max)

    if r_led <= 0 or r_pull <= 0 or ctr_min_pct <= 0:
        raise ValueError("rled, rpull, and ctr_min must be positive.")

    i_f = max(0.0, (vin - vf) / r_led)
    p_rled = i_f * i_f * r_led
    i_c_req = max(0.0, (vcc_out - vce_sat) / r_pull)
    ctr_eff = (ctr_min_pct / 100.0) * derating
    i_c_max = i_f * ctr_eff
    k_sat = (i_c_max / i_c_req) if i_c_req > 0 else float("inf")

    verdict = "PASS"
    notes = []
    if i_f <= 0:
        verdict = "P0_LED_NOT_DRIVEN"
        notes.append(f"Vin ({vin} V) <= Vf ({vf} V); optocoupler LED cannot turn on.")
    elif i_f > if_max:
        verdict = "P0_IF_EXCEEDS_MAX"
        notes.append(f"LED forward current If={i_f*1e3:.2f} mA exceeds If_max={if_max*1e3:.1f} mA.")
    elif k_sat < 1.0:
        verdict = "P0_NO_SATURATION"
        notes.append(f"Overdrive factor Ksat={k_sat:.2f} < 1.0 under CTR_min*derating ({ctr_eff*100:.1f}%); output will NOT pull low reliably.")
    elif k_sat < 2.0:
        verdict = "P1_LOW_SAT_MARGIN"
        notes.append(f"Overdrive factor Ksat={k_sat:.2f} < 2.0; recommend >=2x saturation margin for industrial aging/temp.")

    if p_rled > 0.0625:
        notes.append(f"R_led power dissipation is {p_rled*1e3:.1f} mW (exceeds 0402 62.5mW rating; verify resistor package >= 0603/0805/1206).")

    return {
        "verdict": verdict,
        "inputs": {
            "vin_v": vin,
            "vf_v": vf,
            "r_led_ohm": r_led,
            "ctr_min_pct": ctr_min_pct,
            "derating_factor": derating,
            "vcc_out_v": vcc_out,
            "r_pullup_ohm": r_pull,
            "vce_sat_v": vce_sat,
            "if_max_ma": round(if_max * 1e3, 2),
        },
        "results": {
            "if_ma": round(i_f * 1e3, 3),
            "p_rled_mw": round(p_rled * 1e3, 2),
            "ctr_effective_pct": round(ctr_eff * 100.0, 2),
            "ic_required_ma": round(i_c_req * 1e3, 3),
            "ic_max_guaranteed_ma": round(i_c_max * 1e3, 3),
            "saturation_overdrive_factor": round(k_sat, 3) if math.isfinite(k_sat) else None,
        },
        "notes": notes,
        "formula": "If=(Vin-Vf)/Rled; Ic_max=If*CTR_min*derating; Ksat=Ic_max/((Vcc_out-Vce_sat)/Rpull)",
    }


# ---------------------------------------------------------------------------
# 10. RS485 Fail-Safe Bias & Unit Load Verification
# ---------------------------------------------------------------------------

def calc_rs485(args: argparse.Namespace) -> Dict[str, Any]:
    vcc = float(args.vcc)
    r_bias = parse_eng(args.rbias)
    r_term = parse_eng(args.rterm)
    n_terms = int(args.term_count)
    nodes = int(args.nodes)
    ul_per_node = float(args.ul)

    if r_bias <= 0 or r_term <= 0 or n_terms < 0:
        raise ValueError("rbias and rterm must be positive; term_count >= 0.")

    r_bus_eq = (r_term / n_terms) if n_terms > 0 else 1e9
    v_ab_idle = vcc * (r_bus_eq / (2.0 * r_bias + r_bus_eq))
    i_bias = vcc / (2.0 * r_bias + r_bus_eq)
    p_rbias = i_bias * i_bias * r_bias
    total_ul = nodes * ul_per_node

    verdict = "PASS"
    notes = []
    if total_ul > 32.0:
        verdict = "P0_EXCEEDS_32UL"
        notes.append(f"Total bus load {total_ul:.2f} UL exceeds RS-485 32 UL specification.")
    if v_ab_idle < 0.200:
        if verdict == "PASS":
            verdict = "P1_FAILSAFE_BELOW_200MV"
        notes.append(
            f"Idle differential voltage V_AB={v_ab_idle*1e3:.1f} mV < 200 mV RS-485 fail-safe threshold "
            f"(OK only if transceiver has built-in true fail-safe receiver threshold -200mV..-50mV)."
        )

    return {
        "verdict": verdict,
        "inputs": {
            "vcc_v": vcc,
            "r_bias_ohm": r_bias,
            "r_term_ohm": r_term,
            "term_count": n_terms,
            "nodes": nodes,
            "unit_load_per_node": ul_per_node,
        },
        "results": {
            "r_bus_eq_ohm": round(r_bus_eq, 2) if n_terms > 0 else None,
            "v_ab_idle_mv": round(v_ab_idle * 1e3, 2),
            "bias_current_ma": round(i_bias * 1e3, 3),
            "p_per_rbias_mw": round(p_rbias * 1e3, 2),
            "total_unit_loads": round(total_ul, 3),
        },
        "notes": notes,
        "formula": "V_AB_idle = Vcc * R_bus_eq / (2*R_bias + R_bus_eq); Total_UL = Nodes * UL_per_node <= 32",
    }


# ---------------------------------------------------------------------------
# 11. Crystal Load Capacitance Matching
# ---------------------------------------------------------------------------

def calc_xtal(args: argparse.Namespace) -> Dict[str, Any]:
    c1 = parse_eng(args.c1)
    c2 = parse_eng(args.c2)
    cstray = parse_eng(args.cstray)
    cl_target = parse_eng(args.cl_target)

    if c1 <= 0 or c2 <= 0 or cl_target <= 0:
        raise ValueError("c1, c2, and cl_target must be positive.")

    cl_actual = (c1 * c2) / (c1 + c2) + cstray
    err_pct = ((cl_actual - cl_target) / cl_target) * 100.0
    c_rec = max(0.0, 2.0 * (cl_target - cstray))

    verdict = "PASS"
    notes = []
    if abs(err_pct) > 25.0:
        verdict = "P1_CL_MISMATCH"
        notes.append(
            f"Actual CL={cl_actual*1e12:.2f} pF deviates {err_pct:+.1f}% from target {cl_target*1e12:.2f} pF "
            f"(may cause frequency ppm error or startup failure; recommended C1=C2~{c_rec*1e12:.1f} pF)."
        )

    return {
        "verdict": verdict,
        "inputs": {
            "c1_pf": round(c1 * 1e12, 2),
            "c2_pf": round(c2 * 1e12, 2),
            "cstray_pf": round(cstray * 1e12, 2),
            "cl_target_pf": round(cl_target * 1e12, 2),
        },
        "results": {
            "cl_actual_pf": round(cl_actual * 1e12, 2),
            "error_pct": round(err_pct, 2),
            "recommended_c1_c2_pf": round(c_rec * 1e12, 2),
        },
        "notes": notes,
        "formula": "CL_actual = (C1*C2)/(C1+C2) + Cstray; C1=C2=2*(CL_target - Cstray)",
    }


# ---------------------------------------------------------------------------
# 12. DDR3 / DDR4 Timing Skew & VTT Termination Check (L3)
# ---------------------------------------------------------------------------

def calc_ddr(args: argparse.Namespace) -> Dict[str, Any]:
    rate_mt = float(args.rate)
    vddq = float(args.vddq)
    rtt = parse_eng(args.rtt)
    n_lines = int(args.lines)
    skew_mm = float(args.skew_mm)
    prop_ps_mm = float(args.prop_delay)

    if rate_mt <= 0 or vddq <= 0 or rtt <= 0 or n_lines <= 0:
        raise ValueError("rate, vddq, rtt, and lines must be positive.")

    ui_ps = 1e6 / rate_mt  # 1 / (rate * 1e6) in ps
    skew_ps = skew_mm * prop_ps_mm
    skew_ui_pct = (skew_ps / ui_ps) * 100.0

    vtt = 0.5 * vddq
    # Worst-case all address/cmd lines high or low simultaneously
    i_vtt_max = n_lines * (vtt / rtt)
    p_vtt_max = n_lines * (vtt * vtt / rtt)

    verdict = "PASS"
    notes = []
    if skew_ui_pct > 10.0:
        verdict = "P0_SKEW_EXCEEDS_10PCT_UI"
        notes.append(f"Length mismatch {skew_mm} mm ({skew_ps:.1f} ps) is {skew_ui_pct:.1f}% of UI ({ui_ps:.1f} ps); high risk of DDR timing failure.")
    elif skew_ui_pct > 5.0:
        verdict = "P1_SKEW_TIGHT"
        notes.append(f"Length mismatch {skew_mm} mm ({skew_ps:.1f} ps) is {skew_ui_pct:.1f}% of UI; verify against controller DQ/DQS or Addr/CLK skew budget.")

    return {
        "verdict": verdict,
        "inputs": {
            "data_rate_mt_s": rate_mt,
            "vddq_v": vddq,
            "vtt_v": round(vtt, 3),
            "rtt_ohm": rtt,
            "terminated_lines": n_lines,
            "skew_mm": skew_mm,
            "prop_delay_ps_per_mm": prop_ps_mm,
        },
        "results": {
            "ui_ps": round(ui_ps, 2),
            "skew_ps": round(skew_ps, 2),
            "skew_pct_of_ui": round(skew_ui_pct, 2),
            "i_vtt_worst_case_a": round(i_vtt_max, 3),
            "p_vtt_worst_case_w": round(p_vtt_max, 3),
        },
        "notes": notes,
        "formula": "UI=1e6/Rate_MT; Skew_ps=Skew_mm*PropDelay; I_VTT_max=N*(0.5*VDDQ)/Rtt",
    }


# ---------------------------------------------------------------------------
# CLI Dispatcher
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Deterministic hardware quantitative verification calculator."
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    # divider
    p_div = sub.add_parser("divider", help="Voltage divider or DCDC/LDO feedback calculation")
    p_div.add_argument("--vin", type=parse_eng, default=5.0, help="Input voltage (V) for standard divider (e.g. 24, 24V)")
    p_div.add_argument("--vref", type=parse_eng, default=None, help="Feedback Vref (V); enables regulator FB mode (e.g. 0.8, 800mV)")
    p_div.add_argument("--rtop", required=True, help="Upper resistor (e.g. 10k, 47k)")
    p_div.add_argument("--rbot", required=True, help="Lower resistor (e.g. 2.2k, 10k)")
    p_div.add_argument("--tol", type=float, default=1.0, help="Resistor tolerance in %% (default 1.0)")
    p_div.add_argument("--vmax", type=parse_eng, default=None, help="Optional max allowed Vout (V) for P0 check")
    p_div.set_defaults(func=calc_divider)

    # ldo
    p_ldo = sub.add_parser("ldo", help="LDO power dissipation, dropout, and junction temperature")
    p_ldo.add_argument("--vin", type=parse_eng, required=True, help="Input voltage (V)")
    p_ldo.add_argument("--vout", type=parse_eng, required=True, help="Output voltage (V)")
    p_ldo.add_argument("--iout", required=True, help="Load current (e.g. 0.5, 300m)")
    p_ldo.add_argument("--iq", default="5m", help="Quiescent current (default 5m)")
    p_ldo.add_argument("--rja", type=float, required=True, help="Thermal resistance RthetaJA (C/W)")
    p_ldo.add_argument("--ta", type=float, default=55.0, help="Ambient temp Ta (C, default 55 for L2 industrial)")
    p_ldo.add_argument("--tj-max", type=float, default=125.0, help="Max junction temp Tj_max (C, default 125)")
    p_ldo.add_argument("--vdrop", type=parse_eng, default=None, help="Datasheet dropout voltage (V)")
    p_ldo.set_defaults(func=calc_ldo)

    # mosfet
    p_mos = sub.add_parser("mosfet", help="MOSFET conduction/switching loss and junction temperature")
    p_mos.add_argument("--irms", required=True, help="RMS drain current (e.g. 3, 500m)")
    p_mos.add_argument("--rds", required=True, help="Rds(on) at 25C (e.g. 25m, 0.05)")
    p_mos.add_argument("--temp-factor", type=float, default=1.5, help="Hot Rds(on) multiplier (default 1.5)")
    p_mos.add_argument("--rja", type=float, required=True, help="Thermal resistance RthetaJA (C/W)")
    p_mos.add_argument("--ta", type=float, default=55.0, help="Ambient temp Ta (C, default 55)")
    p_mos.add_argument("--tj-max", type=float, default=150.0, help="Max junction temp Tj_max (C, default 150)")
    p_mos.add_argument("--vds", type=parse_eng, default=None, help="Drain-source voltage (V) for switching loss")
    p_mos.add_argument("--fsw", default=None, help="Switching frequency (e.g. 100k)")
    p_mos.add_argument("--tr", default="20n", help="Rise time (default 20n)")
    p_mos.add_argument("--tf", default="20n", help="Fall time (default 20n)")
    p_mos.add_argument("--vgs", type=parse_eng, default=None, help="Applied gate drive voltage (V)")
    p_mos.add_argument("--vgsth", type=parse_eng, default=None, help="Max Vgs(th) from datasheet (V)")
    p_mos.set_defaults(func=calc_mosfet)

    # rc
    p_rc = sub.add_parser("rc", help="RC cutoff frequency, time constant, and settling time")
    p_rc.add_argument("--r", required=True, help="Resistance (e.g. 1k, 100)")
    p_rc.add_argument("--c", required=True, help="Capacitance (e.g. 100n, 1u)")
    p_rc.add_argument("--fsig", default=None, help="Optional signal frequency (e.g. 10k) for gain/attenuation")
    p_rc.add_argument("--filter-type", choices=["lp", "hp"], default="lp", help="Low-pass (lp) or High-pass (hp)")
    p_rc.set_defaults(func=calc_rc)

    # trace
    p_tr = sub.add_parser("trace", help="IPC-2152 / IPC-2221 trace width, ampacity, and IR drop")
    p_tr.add_argument("--current", default=None, help="Current (e.g. 2, 500m)")
    p_tr.add_argument("--width-mm", type=float, default=None, help="Existing trace width in mm")
    p_tr.add_argument("--width-mil", type=float, default=None, help="Existing trace width in mil")
    p_tr.add_argument("--oz", type=float, default=1.0, help="Copper weight in oz (default 1.0)")
    p_tr.add_argument("--layer", choices=["external", "internal"], default="external", help="Layer type")
    p_tr.add_argument("--with-plane", action="store_true", help="Adjacent solid copper plane present (4L/6L)")
    p_tr.add_argument("--dt", type=float, default=10.0, help="Allowed temperature rise dT in C (default 10)")
    p_tr.add_argument("--ta", type=float, default=25.0, help="Ambient temp Ta (C, default 25)")
    p_tr.add_argument("--length-mm", type=float, default=50.0, help="Trace length in mm for IR drop (default 50)")
    p_tr.set_defaults(func=calc_trace)

    # pdn
    p_pdn = sub.add_parser("pdn", help="PDN target impedance, bulk decoupling, and capacitor SRF")
    p_pdn.add_argument("--vrail", type=parse_eng, required=True, help="Power rail voltage (V)")
    p_pdn.add_argument("--ripple-pct", type=float, default=5.0, help="Allowed ripple in %% (default 5.0)")
    p_pdn.add_argument("--imax", required=True, help="Max load current (e.g. 2, 500m)")
    p_pdn.add_argument("--itrans", default=None, help="Transient step current (defaults to 0.5*Imax)")
    p_pdn.add_argument("--dt-response", default=None, help="VRM response time (e.g. 20u) for bulk cap sizing")
    p_pdn.add_argument("--cap", default=None, help="Single capacitor value (e.g. 100n) for SRF")
    p_pdn.add_argument("--esl", default=None, help="Capacitor ESL (e.g. 0.5n) for SRF")
    p_pdn.set_defaults(func=calc_pdn)

    # i2c
    p_i2c = sub.add_parser("i2c", help="I2C pull-up resistor window verification")
    p_i2c.add_argument("--vdd", type=parse_eng, default=3.3, help="Bus voltage VDD (V, default 3.3)")
    p_i2c.add_argument("--cbus", default="100p", help="Estimated bus capacitance (default 100p)")
    p_i2c.add_argument("--mode", choices=["std", "standard", "fast", "fast_plus"], default="fast", help="I2C speed mode")
    p_i2c.add_argument("--rpull", default=None, help="Actual pull-up resistor to verify (e.g. 4.7k)")
    p_i2c.set_defaults(func=calc_i2c)

    # buck
    p_buck = sub.add_parser("buck", help="Buck converter inductor ripple and saturation check")
    p_buck.add_argument("--vin", type=parse_eng, required=True, help="Input voltage (V)")
    p_buck.add_argument("--vout", type=parse_eng, required=True, help="Output voltage (V)")
    p_buck.add_argument("--iout", required=True, help="Load current (e.g. 2, 500m)")
    p_buck.add_argument("--fsw", required=True, help="Switching frequency (e.g. 500k, 1.2M)")
    p_buck.add_argument("--ind", required=True, help="Inductance (e.g. 4.7u, 10u)")
    p_buck.add_argument("--isat", default=None, help="Inductor saturation current Isat (e.g. 4.5)")
    p_buck.set_defaults(func=calc_buck)

    # opto
    p_opto = sub.add_parser("opto", help="Optocoupler CTR derating, saturation margin, and LED resistor power")
    p_opto.add_argument("--vin", type=parse_eng, required=True, help="Input drive voltage (V)")
    p_opto.add_argument("--vf", type=parse_eng, default=1.2, help="LED forward voltage Vf (V, default 1.2)")
    p_opto.add_argument("--rled", required=True, help="LED series current-limiting resistor (e.g. 4.7k)")
    p_opto.add_argument("--ctr-min", type=float, default=50.0, help="Datasheet minimum CTR in %% (default 50)")
    p_opto.add_argument("--derating", type=float, default=0.6, help="Temp/aging CTR derating factor (default 0.6)")
    p_opto.add_argument("--vcc-out", type=parse_eng, default=3.3, help="Output side pull-up supply Vcc (V, default 3.3)")
    p_opto.add_argument("--rpull", required=True, help="Output collector pull-up resistor (e.g. 10k)")
    p_opto.add_argument("--vce-sat", type=parse_eng, default=0.4, help="Collector-emitter saturation voltage (V, default 0.4)")
    p_opto.add_argument("--if-max", default="50m", help="Absolute max LED forward current (default 50m)")
    p_opto.set_defaults(func=calc_opto)

    # rs485
    p_485 = sub.add_parser("rs485", help="RS485 fail-safe bias voltage and unit-load verification")
    p_485.add_argument("--vcc", type=parse_eng, default=3.3, help="Transceiver supply Vcc (V, default 3.3)")
    p_485.add_argument("--rbias", required=True, help="Fail-safe pull-up/pull-down resistor on A/B (e.g. 1k, 4.7k)")
    p_485.add_argument("--rterm", default="120", help="Bus termination resistor (default 120)")
    p_485.add_argument("--term-count", type=int, default=2, help="Number of terminated bus ends (default 2 -> 60 ohm eq)")
    p_485.add_argument("--nodes", type=int, default=32, help="Number of bus nodes (default 32)")
    p_485.add_argument("--ul", type=float, default=0.125, help="Unit load per node (default 0.125 for 1/8 UL)")
    p_485.set_defaults(func=calc_rs485)

    # xtal
    p_xtal = sub.add_parser("xtal", help="Crystal load capacitance matching (C1, C2, Cstray vs target CL)")
    p_xtal.add_argument("--c1", required=True, help="Load capacitor C1 (e.g. 22p)")
    p_xtal.add_argument("--c2", required=True, help="Load capacitor C2 (e.g. 22p)")
    p_xtal.add_argument("--cstray", default="4p", help="PCB + pin stray capacitance (default 4p)")
    p_xtal.add_argument("--cl-target", required=True, help="Crystal datasheet target CL (e.g. 12p, 15p, 18p)")
    p_xtal.set_defaults(func=calc_xtal)

    # ddr
    p_ddr = sub.add_parser("ddr", help="DDR3/DDR4 timing skew (%% UI) and VTT termination current/power")
    p_ddr.add_argument("--rate", type=float, required=True, help="Data rate in MT/s (e.g. 1600, 2400, 3200)")
    p_ddr.add_argument("--vddq", type=parse_eng, default=1.2, help="VDDQ voltage (1.2 for DDR4, 1.35 for DDR3L)")
    p_ddr.add_argument("--rtt", default="39", help="Fly-by VTT termination resistor (default 39)")
    p_ddr.add_argument("--lines", type=int, default=24, help="Number of VTT-terminated addr/cmd lines (default 24)")
    p_ddr.add_argument("--skew-mm", type=float, required=True, help="Length mismatch in mm")
    p_ddr.add_argument("--prop-delay", type=float, default=6.5, help="Propagation delay in ps/mm (default 6.5)")
    p_ddr.set_defaults(func=calc_ddr)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        output = args.func(args)
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 2
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
