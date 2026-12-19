# AGENTS.md — EasyEDA Pro Hardware Review & Design Report Workspace

This repository provides Agent Skills compliant with the open Agent Skills specification (`.agents/skills/`), compatible with **OpenAI Codex (CLI / App)**, **Antigravity**, and other standard coding agents.

## Global Hardware Redlines (Mandatory)

1. **No GUI Automation**: Never invoke desktop/GUI/mouse/keyboard automation tools to operate EasyEDA Pro. If input files are missing, ask the user in text to export `.epro2` or `.enet` + `bom.csv`.
2. **Zero-Hallucination Parsing**: Never guess schematic connections from PDFs or images. Always parse `.epro2` or `.enet` + `bom.csv` into `circuit_context.json` first using `.agents/skills/easyeda-hw-review/scripts/parse_easyeda.py`.
3. **Zero Mental Math & Schematic Value Precedence**: Never compute electrical, thermal, or high-speed parameters mentally. Always execute `.agents/skills/easyeda-hw-review/scripts/calc_hw.py` (12 subcommands: `divider`, `ldo`, `mosfet`, `buck`, `rc`, `trace`, `pdn`, `i2c`, `opto`, `rs485`, `xtal`, `ddr`). If a component's schematic value conflicts with its bound LCSC/BOM part description, emit `[WARN]` for BOM/SMT verification and always use the **schematic value** as authoritative for all calculations.
4. **Evidence-Anchored & Graded Output**: Every finding must include `[Net Name] + [Designator.Pin] + [Script Calculation or Datasheet Basis]`, graded by board tier (`L1` / `L2` default / `L3`) and severity (`P0` blocker / `P1` engineering risk / `P2` folded).

## Available Skills

- **`$easyeda-hw-review`** (`.agents/skills/easyeda-hw-review/SKILL.md`): Deterministic EasyEDA Pro schematic & PCB review SOP (includes live EasyEDA Pro MCP bridge support and specialized checklists in `references/special_circuits.md` for isolated power/optocouplers, RS485/CAN, Ethernet PHY, and DDR3/DDR4).
- **`$easyeda-modular-design`** (`.agents/skills/easyeda-modular-design/SKILL.md`): High-speed modular collaborative schematic design SOP for EasyEDA Pro V4.1+ via official built-in CLI (`lceda-pro`) & Source APIs (`lceda_cli.mjs`), enforcing physical-first intra-module wiring, bus-merged parallel pins, directional dynamic-stub non-overlapping net labels, and title-block/detail-table keepout avoidance.
- **`$hw-design-report`** (`.agents/skills/hw-design-report/SKILL.md`): Formal monochrome enterprise hardware detailed design report generator with native `.epro2` HD schematic/PCB extraction (`render_epro2_views.py`), analytical PDN/SI/thermal simulation plots (`sim_hw.py`), and A4 PDF export with clickable Page-1 TOC & sidebar bookmarks (`export_pdf.py`).

## Quick Commands (Out-of-the-Box 1-Command Flow)

```bash
# 1. One-command parse + automated pre-audit + HD schematic/PCB views + 2D thermal/PDN/SI plots
python .agents/skills/easyeda-hw-review/scripts/run_pipeline.py --epro2 <project.epro2> --out-dir review_output

# 2. Quantitative verification (zero mental math)
python .agents/skills/easyeda-hw-review/scripts/calc_hw.py --help

# 3. Export formal A4 PDF (auto Page-1 clickable TOC + sidebar bookmarks; no emojis or raw LaTeX in PDF)
python .agents/skills/hw-design-report/scripts/export_pdf.py -i <report.md> -o <report.pdf>
```

> **Out-of-the-Box Delivery Rule**: Always run `run_pipeline.py` first and read `review_output/audit_summary.json` instead of writing ad-hoc scripts to inspect raw `circuit_context.json`. Unless the user explicitly asks for text-only output, always generate and deliver the complete A4 PDF with embedded HD schematic/PCB images and 2D thermal/PDN/SI plots.
