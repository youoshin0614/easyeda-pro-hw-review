# AGENTS.md — EasyEDA Pro Hardware Review & Design Report Workspace

This repository provides Agent Skills compliant with the open Agent Skills specification (`.agents/skills/`), compatible with **OpenAI Codex (CLI / App)**, **Antigravity**, and other standard coding agents.

## Global Hardware Redlines (Mandatory)

1. **No GUI Automation**: Never invoke desktop/GUI/mouse/keyboard automation tools to operate EasyEDA Pro. If input files are missing, ask the user in text to export `.epro2` or `.enet` + `bom.csv`.
2. **Zero-Hallucination Parsing**: Never guess schematic connections from PDFs or images. Always parse `.epro2` or `.enet` + `bom.csv` into `circuit_context.json` first using `.agents/skills/easyeda-hw-review/scripts/parse_easyeda.py`.
3. **Zero Mental Math**: Never compute electrical, thermal, or high-speed parameters mentally. Always execute `.agents/skills/easyeda-hw-review/scripts/calc_hw.py` (12 subcommands: `divider`, `ldo`, `mosfet`, `buck`, `rc`, `trace`, `pdn`, `i2c`, `opto`, `rs485`, `xtal`, `ddr`).
4. **Evidence-Anchored & Graded Output**: Every finding must include `[Net Name] + [Designator.Pin] + [Script Calculation or Datasheet Basis]`, graded by board tier (`L1` / `L2` default / `L3`) and severity (`P0` blocker / `P1` engineering risk / `P2` folded).

## Available Skills

- **`$easyeda-hw-review`** (`.agents/skills/easyeda-hw-review/SKILL.md`): Deterministic EasyEDA Pro schematic & PCB review SOP (includes specialized checklists in `references/special_circuits.md` for isolated power/optocouplers, RS485/CAN, Ethernet PHY, and DDR3/DDR4).
- **`$hw-design-report`** (`.agents/skills/hw-design-report/SKILL.md`): Formal monochrome enterprise hardware detailed design report generator with native `.epro2` HD schematic/PCB extraction (`render_epro2_views.py`), analytical PDN/SI/thermal simulation plots (`sim_hw.py`), and A4 PDF export with clickable Page-1 TOC & sidebar bookmarks (`export_pdf.py`).

## Quick Commands

```bash
# Parse EasyEDA Pro project
python .agents/skills/easyeda-hw-review/scripts/parse_easyeda.py --epro2 <project.epro2> -o circuit_context.json --summary

# Quantitative verification
python .agents/skills/easyeda-hw-review/scripts/calc_hw.py --help

# Extract native HD schematic & PCB images from .epro2 (color default; --monochrome optional)
python .agents/skills/hw-design-report/scripts/render_epro2_views.py --epro2 <project.epro2> --out-dir report_assets

# Run analytical PDN / SI / thermal simulation plots
python .agents/skills/hw-design-report/scripts/sim_hw.py --context circuit_context.json --out-dir report_assets

# Export formal A4 PDF with clickable Page-1 TOC + sidebar bookmarks
python .agents/skills/hw-design-report/scripts/export_pdf.py -i <report.md> -o <report.pdf>
```
