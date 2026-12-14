#!/usr/bin/env python3
"""
One-Command EasyEDA Pro Out-of-the-Box Review & Report Pipeline (run_pipeline.py)
=================================================================================
Eliminates 30+ manual exploration steps for AI Agents (Codex / Antigravity).
Given an `.epro2` archive (or `.enet` + `bom.csv`), this single command executes:
  1. Deterministic netlist/BOM/PCB parsing       -> circuit_context.json
  2. Automated structural pre-audit & IC pinouts -> audit_summary.json
  3. Native HD color schematic & PCB extraction  -> report_assets/sch_*.png, pcb_*.png
  4. Visual 2D Thermal Heatmap + PDN + SI plots  -> report_assets/*_sim.png

Standard library + optional (numpy, matplotlib, Pillow) for steps 3-4.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List


SCRIPT_DIR = Path(__file__).resolve().parent
SKILLS_ROOT = SCRIPT_DIR.parent.parent  # .agents/skills
PARSE_SCRIPT = SCRIPT_DIR / "parse_easyeda.py"
RENDER_SCRIPT = SKILLS_ROOT / "hw-design-report" / "scripts" / "render_epro2_views.py"
SIM_SCRIPT = SKILLS_ROOT / "hw-design-report" / "scripts" / "sim_hw.py"

GPIO_NET_RE = re.compile(r"^P[A-K]\d{1,2}(_C)?$", re.IGNORECASE)


def _detect_value_bom_mismatches(ctx: Dict[str, Any]) -> List[Dict[str, str]]:
    """
    Flag components whose schematic value conflicts with bound LCSC/MPN description.
    Policy: emit [WARN] and always use schematic_value as authoritative for all calculations.
    """
    mismatches: List[Dict[str, str]] = []
    for ref, c in sorted(ctx.get("components", {}).items()):
        if c.get("category") not in ("Resistor", "Capacitor", "Inductor/Ferrite"):
            continue
        val = (c.get("value") or "").strip()
        desc = (c.get("description") or "").strip()
        mpn = (c.get("mpn") or "").strip()
        lcsc = (c.get("lcsc_part") or "").strip()
        if not val or val.startswith("={"):
            continue
        # Normalize value token (e.g. "22uF/16V" -> "22uf", "10kΩ" -> "10k", "10uH" -> "10uh")
        primary_val = re.split(r"[/\s]+", val)[0].lower().replace("ω", "").replace("ohm", "").replace("μ", "u").replace("µ", "u")
        if primary_val in ("nc", "dnp", "dnf") and lcsc:
            mismatches.append({
                "severity": "WARN",
                "designator": ref,
                "schematic_value": val,
                "effective_value": val,
                "calculation_basis": "schematic_value",
                "mpn": mpn,
                "lcsc_part": lcsc,
                "lcsc_description": desc,
                "reason": "Marked NC/DNP in schematic but bound to an LCSC part (follow schematic NC/DNP; mark DNP in SMT BOM)",
            })
            continue
        if desc:
            dl = desc.lower().replace("ω", "").replace("ohm", "").replace("μ", "u").replace("µ", "u")
            if primary_val and primary_val not in dl:
                mismatches.append({
                    "severity": "WARN",
                    "designator": ref,
                    "schematic_value": val,
                    "effective_value": val,
                    "calculation_basis": "schematic_value",
                    "mpn": mpn,
                    "lcsc_part": lcsc,
                    "lcsc_description": desc,
                    "reason": "Schematic value differs from bound LCSC description (WARN only; calculations use schematic_value)",
                })
        elif mpn and re.fullmatch(r"\d+(\.\d+)?[kKmMrRuUnNpPΩ]+[fFhH]?", mpn) and primary_val and primary_val != mpn.lower():
            mismatches.append({
                "severity": "WARN",
                "designator": ref,
                "schematic_value": val,
                "effective_value": val,
                "calculation_basis": "schematic_value",
                "mpn": mpn,
                "lcsc_part": lcsc,
                "lcsc_description": desc,
                "reason": "Schematic value differs from MPN (WARN only; calculations use schematic_value)",
            })
    return mismatches


def _build_audit_summary(ctx: Dict[str, Any]) -> Dict[str, Any]:
    comps = ctx.get("components", {})
    nets = ctx.get("nets", {})
    pcb = ctx.get("pcb_summary") or {}
    tstats = pcb.get("net_trace_stats") or {}

    # 1. Key components (non-R/C/TestPoint)
    key_components = []
    for ref, c in sorted(comps.items()):
        if c.get("category") not in ("Resistor", "Capacitor", "TestPoint", "Mechanical/NetTie"):
            key_components.append({
                "designator": ref,
                "category": c.get("category", ""),
                "mpn": c.get("mpn", ""),
                "value": c.get("value", ""),
                "footprint": c.get("footprint", ""),
                "lcsc_part": c.get("lcsc_part", ""),
                "sheet": c.get("sheet", ""),
            })

    # 2. Power rails enriched with PCB trace widths & cap values
    power_rails_audit = []
    for pr in ctx.get("power_rails", []):
        rname = pr["net_name"]
        ts = tstats.get(rname, {})
        cap_vals = []
        for conn in nets.get(rname, {}).get("connections", []):
            cd = comps.get(conn["designator"], {})
            if cd.get("category") == "Capacitor":
                cap_vals.append(f"{conn['designator']}({cd.get('value', '')})")
        power_rails_audit.append({
            **pr,
            "min_trace_mm": ts.get("min_width_mm"),
            "max_trace_mm": ts.get("max_width_mm"),
            "capacitors": sorted(set(cap_vals))[:16],
        })

    # 3. Filtered suspicious single-pin nets (exclude unused generic MCU PA/PB/PC... GPIOs)
    suspicious_floating = []
    for sp in ctx.get("anomalies", {}).get("single_pin_nets", []):
        nname = sp.get("net_name", "")
        if GPIO_NET_RE.match(nname):
            continue
        suspicious_floating.append(sp)

    # 4. Compact pinout map for all ICs, MOSFETs, Inductors/Transformers, Connectors
    ic_pinouts: Dict[str, List[Dict[str, Any]]] = {}
    target_refs = {
        ref for ref, c in comps.items()
        if c.get("category") in ("IC", "Transistor/MOSFET", "Connector", "Inductor/Ferrite", "Crystal/Oscillator")
    }
    for net_name, nd in sorted(nets.items()):
        conns = nd.get("connections", [])
        for conn in conns:
            ref = conn["designator"]
            if ref not in target_refs:
                continue
            # Skip single-pin generic GPIO noise on large MCUs
            if len(conns) == 1 and GPIO_NET_RE.match(net_name):
                continue
            neighbors = []
            if len(conns) <= 8 and net_name.upper() != "GND":
                for o in conns:
                    if o["designator"] != ref:
                        oc = comps.get(o["designator"], {})
                        oval = oc.get("value") or oc.get("mpn") or ""
                        neighbors.append(f"{o['designator']}.{o['pin']}({o.get('pin_name','')})[{oval}]")
            ic_pinouts.setdefault(ref, []).append({
                "pin": conn["pin"],
                "pin_name": conn.get("pin_name", ""),
                "net": net_name,
                "neighbors": neighbors,
            })

    # 5. Detect specialized circuit domains present on this board
    all_text = " ".join(
        f"{c.get('mpn','')} {c.get('value','')} {c.get('description','')}"
        for c in comps.values()
    ).upper()
    detected_domains = []
    if any(k in all_text for k in ("W5500", "RTL8", "LAN87", "DP838", "YT85", "KSZ", "RJ45", "SG24", "HR911")):
        detected_domains.append("ethernet_phy")
    if any(k in all_text for k in ("485", "3088", "MAX485", "SP3485", "TJA105", "SN65HVD", "CAN")):
        detected_domains.append("rs485_can")
    if any(k in all_text for k in ("B0505", "B1212", "SI823", "ADUM", "CA-IS", "PC817", "TLP", "EL357")):
        detected_domains.append("isolation_opto")
    if any(k in all_text for k in ("DDR3", "DDR4", "LPDDR")):
        detected_domains.append("ddr")

    return {
        "project_meta": ctx.get("project_meta", {}),
        "summary": ctx.get("summary", {}),
        "pcb_overview": {
            "detected_copper_layers": pcb.get("detected_copper_layers"),
            "copper_layer_names": pcb.get("copper_layer_names"),
            "via_count": pcb.get("via_count"),
            "differential_pairs": pcb.get("differential_pairs"),
        },
        "detected_special_domains": detected_domains,
        "net_ties": ctx.get("net_ties", []),
        "value_vs_bom_mismatches": _detect_value_bom_mismatches(ctx),
        "suspicious_floating_pins": suspicious_floating,
        "power_rails_audit": power_rails_audit,
        "key_components": key_components,
        "ic_pinouts": ic_pinouts,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="One-command EasyEDA Pro parsing, pre-audit, HD view extraction, and PDN/SI/Thermal simulation."
    )
    parser.add_argument("--epro2", help="Path to EasyEDA Pro .epro2 archive")
    parser.add_argument("--enet", help="Path to EasyEDA Pro .enet netlist")
    parser.add_argument("--bom", help="Path to BOM .csv file")
    parser.add_argument("--out-dir", default="review_output", help="Output directory (default: review_output)")
    parser.add_argument("--ta", type=float, default=55.0, help="Ambient temp Ta in C for thermal sim (default 55)")
    parser.add_argument("--monochrome", action="store_true", help="Render plots and schematic/PCB views in grayscale")
    args = parser.parse_args()

    if not args.epro2 and not args.enet:
        parser.error("Provide --epro2 or --enet (+ --bom).")

    out_dir = Path(args.out_dir)
    assets_dir = out_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    ctx_path = out_dir / "circuit_context.json"
    audit_path = out_dir / "audit_summary.json"

    # Step 1: Parse project into circuit_context.json
    parse_cmd = [sys.executable, str(PARSE_SCRIPT), "-o", str(ctx_path), "--summary"]
    if args.epro2:
        parse_cmd += ["--epro2", args.epro2]
    if args.enet:
        parse_cmd += ["--enet", args.enet]
    if args.bom:
        parse_cmd += ["--bom", args.bom]

    p1 = subprocess.run(parse_cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p1.stdout:
        print(p1.stdout.strip())
    if p1.returncode != 0:
        print(p1.stderr, file=sys.stderr)
        return p1.returncode

    # Step 2: Build deterministic audit_summary.json
    ctx = json.loads(ctx_path.read_text(encoding="utf-8"))
    audit = _build_audit_summary(ctx)
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")

    # Step 3: Extract native HD schematic & PCB images (if .epro2 provided)
    extracted_views: Dict[str, Any] = {}
    if args.epro2 and RENDER_SCRIPT.exists():
        render_cmd = [sys.executable, str(RENDER_SCRIPT), "--epro2", args.epro2, "--out-dir", str(assets_dir)]
        if args.monochrome:
            render_cmd.append("--monochrome")
        p3 = subprocess.run(render_cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if p3.returncode == 0 and p3.stdout.strip():
            try:
                extracted_views = json.loads(p3.stdout)
            except json.JSONDecodeError:
                pass
        elif p3.stderr:
            print(f"[WARN] View extraction skipped: {p3.stderr.strip()}", file=sys.stderr)

    # Step 4: Run analytical PDN / SI / 2D Thermal simulation plots (overlaid on real PCB image if extracted!)
    sim_ok = False
    if SIM_SCRIPT.exists():
        sim_cmd = [sys.executable, str(SIM_SCRIPT), "--context", str(ctx_path), "--out-dir", str(assets_dir), "--ta", str(args.ta)]
        pcb_list = extracted_views.get("pcbs", []) if isinstance(extracted_views, dict) else []
        if pcb_list and pcb_list[0].get("file"):
            sim_cmd += ["--pcb-image", str(pcb_list[0]["file"])]
        if args.monochrome:
            sim_cmd.append("--monochrome")
        p4 = subprocess.run(sim_cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if p4.returncode == 0:
            sim_ok = True
        elif p4.stderr:
            print(f"[WARN] Simulation plotting skipped: {p4.stderr.strip()}", file=sys.stderr)

    # Print concise, agent-ready manifest
    print(f"[OK] Audit summary: {audit_path}")
    print(
        f"     Layers={audit['pcb_overview'].get('detected_copper_layers')} | "
        f"KeyComps={len(audit['key_components'])} | "
        f"BOM_Mismatches={len(audit['value_vs_bom_mismatches'])} | "
        f"SuspiciousFloating={len(audit['suspicious_floating_pins'])} | "
        f"SpecialDomains={audit['detected_special_domains']}"
    )
    if audit["value_vs_bom_mismatches"]:
        refs = ", ".join(m["designator"] for m in audit["value_vs_bom_mismatches"][:10])
        more = f" (+{len(audit['value_vs_bom_mismatches']) - 10} more)" if len(audit["value_vs_bom_mismatches"]) > 10 else ""
        print(
            f"[WARN] {len(audit['value_vs_bom_mismatches'])} component(s) have schematic vs LCSC value mismatch "
            f"({refs}{more}) -> calculations use schematic_value; verify BOM before SMT."
        )
    if extracted_views:
        print(
            f"[OK] Extracted HD views: {len(extracted_views.get('schematics', []))} schematics, "
            f"{len(extracted_views.get('pcbs', []))} PCBs -> {assets_dir}"
        )
    if sim_ok:
        print(f"[OK] Generated 2D thermal heatmap + PDN + SI plots -> {assets_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
