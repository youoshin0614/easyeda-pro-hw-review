#!/usr/bin/env python3
"""
EasyEDA Pro (.epro2 / .enet / bom.csv) Deterministic Parser
===========================================================
Parses EasyEDA Pro project archives (.epro2) or exported netlists (.enet)
combined with BOM tables (bom.csv) into a unified, zero-hallucination
`circuit_context.json` with automatic cross-sheet net merging.

Standard library only (Python 3.8+). No GUI automation, no PDF guessing.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import re
import sys
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple


# ---------------------------------------------------------------------------
# Helpers: Normalization, Classification, Voltage Inference
# ---------------------------------------------------------------------------

GND_PATTERNS = re.compile(
    r"^(A|D|P|C|E|F|S)?GND(\d*|_.*)?$|^VSS(\d*|_.*)?$|^0V$|^COM(\d*|_.*)?$|^PGND.*$|^AGND.*$|^DGND.*$|^GNDA$|^GNDD$|^EARTH$|^PE$",
    re.IGNORECASE,
)

POWER_PATTERNS = re.compile(
    r"^(VCC|VDD|VBUS|VIN|VOUT|VBAT|VSYS|VREF|AVCC|AVDD|DVCC|DVDD|PVDD|VCCA|VCCD|VDDA|VDDD|VPP|VEE|V_|\+?\d+V\d*|\+?\d+\.\d+V|-\d+V\d*)",
    re.IGNORECASE,
)

VOLTAGE_PATTERNS = [
    # e.g. +3V3, 3V3, VDD_3V3, +5V0, -12V, 1V8
    re.compile(r"(?P<sign>[+-]?)(?P<int>\d+)[Vv](?P<frac>\d+)(?!\d)"),
    # e.g. 3.3V, +24V, -5V, 12V_IN, VDD_5V
    re.compile(r"(?P<sign>[+-]?)(?P<val>\d+(?:\.\d+)?)[Vv](?![A-Za-z0-9])"),
]


SHORT_SYMBOL_PATTERNS = re.compile(
    r"short[-_\s]?symbol|net[-_\s]?tie|短接",
    re.IGNORECASE,
)


def is_short_symbol_name(text: str) -> bool:
    return bool(text and SHORT_SYMBOL_PATTERNS.search(text))


def is_ground_net(net_name: str) -> bool:
    return bool(GND_PATTERNS.match(net_name.strip()))


def is_power_net(net_name: str) -> bool:
    name = net_name.strip()
    if is_ground_net(name):
        return False
    return bool(POWER_PATTERNS.match(name)) or infer_voltage_from_net(name) is not None


def infer_voltage_from_net(net_name: str) -> Optional[float]:
    name = net_name.strip()
    if is_ground_net(name):
        return 0.0
    # Try compact notation like 3V3, 1V8, +5V0 first
    m = VOLTAGE_PATTERNS[0].search(name)
    if m:
        sign = -1.0 if m.group("sign") == "-" else 1.0
        val = float(f"{m.group('int')}.{m.group('frac')}")
        if 0.1 <= val <= 1000.0:
            return sign * val
    # Try standard notation like 3.3V, 24V, -12V
    m = VOLTAGE_PATTERNS[1].search(name)
    if m:
        sign = -1.0 if m.group("sign") == "-" else 1.0
        val = float(m.group("val"))
        if 0.1 <= val <= 1000.0:
            return sign * val
    return None


def classify_component(designator: str, value: str = "", footprint: str = "") -> str:
    prefix = re.match(r"^([A-Za-z]+)", designator.strip())
    p = prefix.group(1).upper() if prefix else ""
    text = f"{value} {footprint}".upper()
    if p in {"R", "RN", "RP", "RV", "RT"}:
        return "Resistor"
    if p in {"C", "EC", "CP", "CT"}:
        return "Capacitor"
    if p in {"L", "FB", "FL", "T"}:
        return "Inductor/Ferrite"
    if p in {"D", "LED", "TVS", "ESD", "ZD", "CR"}:
        return "Diode/Protection"
    if p in {"Q", "M", "MOS", "VT"}:
        return "Transistor/MOSFET"
    if p in {"U", "IC", "OP"}:
        return "IC"
    if p in {"J", "P", "CN", "CON", "H", "X", "USB", "BT"}:
        return "Connector"
    if p in {"Y", "XTAL", "OSC"}:
        return "Crystal/Oscillator"
    if p in {"F", "FU", "PTC"}:
        return "Fuse/PTC"
    if p in {"SW", "S", "K", "KEY", "BTN"}:
        return "Switch/Relay"
    if p in {"TP", "TEST"}:
        return "TestPoint"
    if p in {"MH", "FID", "MP", "NT"}:
        return "Mechanical/NetTie"
    if "MOS" in text or "FET" in text:
        return "Transistor/MOSFET"
    return "Other"


def expand_designator_list(raw: str) -> List[str]:
    """Expand 'R1, R2, R4-R6, C1~C3' into ['R1', 'R2', 'R4', 'R5', 'R6', 'C1', 'C2', 'C3']."""
    if not raw:
        return []
    tokens = re.split(r"[,;\s]+", raw.strip())
    result: List[str] = []
    for tok in tokens:
        tok = tok.strip()
        if not tok:
            continue
        m = re.match(r"^([A-Za-z]+)(\d+)[-~]([A-Za-z]*)(\d+)$", tok)
        if m:
            p1, n1, p2, n2 = m.group(1), int(m.group(2)), m.group(3), int(m.group(4))
            if (not p2 or p2 == p1) and n2 >= n1 and (n2 - n1) <= 500:
                for idx in range(n1, n2 + 1):
                    result.append(f"{p1}{idx}")
                continue
        result.append(tok)
    return result


def read_text_auto_encoding(path: Path) -> str:
    data = path.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in data[:1024]:
        for enc in ("utf-16", "utf-16-le", "utf-16-be"):
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                continue
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Disjoint Set (Union-Find) for Geometric Schematic Connectivity
# ---------------------------------------------------------------------------

class UnionFind:
    def __init__(self) -> None:
        self.parent: Dict[str, str] = {}

    def find(self, x: str) -> str:
        if x not in self.parent:
            self.parent[x] = x
            return x
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def quantize_pt(x: float, y: float, precision: int = 2) -> str:
    return f"{round(float(x), precision):.{precision}f},{round(float(y), precision):.{precision}f}"


def point_on_segment(px: float, py: float, x1: float, y1: float, x2: float, y2: float, tol: float = 0.05) -> bool:
    """Check if point (px, py) lies on segment (x1, y1)-(x2, y2) within tolerance."""
    if px < min(x1, x2) - tol or px > max(x1, x2) + tol:
        return False
    if py < min(y1, y2) - tol or py > max(y1, y2) + tol:
        return False
    dx, dy = x2 - x1, y2 - y1
    seg_len = math.hypot(dx, dy)
    if seg_len < 1e-9:
        return math.hypot(px - x1, py - y1) <= tol
    cross = abs((px - x1) * dy - (py - y1) * dx) / seg_len
    return cross <= tol


# ---------------------------------------------------------------------------
# BOM CSV Parser
# ---------------------------------------------------------------------------

BOM_HEADER_MAP = {
    "designator": ["designator", "refdes", "ref", "reference", "位号", "元件位号", "器件位号"],
    "value": ["value", "name", "comment", "型号", "名称", "值", "参数", "规格", "comment/value"],
    "footprint": ["footprint", "package", "pcb footprint", "封装", "封装名称"],
    "mpn": ["manufacturer part", "mpn", "mfr part", "part number", "制造商型号", "制造商器件编号", "厂商型号", "器件型号", "原厂型号"],
    "manufacturer": ["manufacturer", "mfr", "brand", "制造商", "厂商", "品牌"],
    "lcsc_part": ["supplier part", "lcsc", "lcsc part", "lcsc part#", "立创编号", "立创商城编号", "供应商器件编号", "商品编号", "供应商编号", "jlcpcb part"],
    "description": ["description", "desc", "描述", "说明", "备注", "comment/desc"],
    "quantity": ["quantity", "qty", "数量"],
}


def _match_header(col_name: str) -> Optional[str]:
    norm = re.sub(r"\s+", " ", col_name.strip().lower())
    for canonical, aliases in BOM_HEADER_MAP.items():
        if norm in aliases:
            return canonical
    for canonical, aliases in BOM_HEADER_MAP.items():
        for alias in aliases:
            if alias in norm:
                return canonical
    return None


def parse_bom_csv(path: Path) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    warnings: List[str] = []
    text = read_text_auto_encoding(path)
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return {}, [f"BOM file is empty: {path}"]

    # Detect delimiter
    sample = "\n".join(lines[:10])
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = "\t" if "\t" in lines[0] else ","

    # Locate header row (EasyEDA Pro BOM sometimes has 1-3 title rows before the table)
    reader_rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    header_idx = 0
    col_map: Dict[int, str] = {}
    for idx, row in enumerate(reader_rows[:15]):
        candidate_map: Dict[int, str] = {}
        for c_idx, cell in enumerate(row):
            matched = _match_header(cell)
            if matched and matched not in candidate_map.values():
                candidate_map[c_idx] = matched
        if "designator" in candidate_map.values():
            header_idx = idx
            col_map = candidate_map
            break

    if "designator" not in col_map.values():
        warnings.append(f"Could not find 'Designator' / '位号' column in BOM: {path}")
        return {}, warnings

    bom_by_ref: Dict[str, Dict[str, Any]] = {}
    for row_num, row in enumerate(reader_rows[header_idx + 1 :], start=header_idx + 2):
        if not any(cell.strip() for cell in row):
            continue
        rec: Dict[str, str] = {}
        for c_idx, field in col_map.items():
            rec[field] = row[c_idx].strip() if c_idx < len(row) else ""
        designators = expand_designator_list(rec.get("designator", ""))
        if not designators:
            continue
        for ref in designators:
            if ref in bom_by_ref:
                warnings.append(f"Duplicate designator '{ref}' in BOM row {row_num}")
            bom_by_ref[ref] = {
                "designator": ref,
                "value": rec.get("value", ""),
                "footprint": rec.get("footprint", ""),
                "mpn": rec.get("mpn", ""),
                "manufacturer": rec.get("manufacturer", ""),
                "lcsc_part": rec.get("lcsc_part", ""),
                "description": rec.get("description", ""),
            }
    return bom_by_ref, warnings


# ---------------------------------------------------------------------------
# .enet Netlist Parser (JSON, Protel/Altium, KiCad S-expr, PADS/Line)
# ---------------------------------------------------------------------------

def _split_pin_ref(token: str) -> Optional[Tuple[str, str]]:
    """Split 'U1-12', 'U1.12', 'U1:12' into ('U1', '12')."""
    token = token.strip().strip('"').strip("'")
    for sep in (".", "-", ":"):
        if sep in token:
            parts = token.rsplit(sep, 1)
            if parts[0] and parts[1]:
                return parts[0].strip(), parts[1].strip()
    return None


def parse_enet(path: Path) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, List[Dict[str, str]]], List[str]]:
    """
    Returns (components, nets_raw, warnings)
    components: {ref: {designator, value, footprint, mpn, lcsc_part, ...}}
    nets_raw: {net_name: [{designator, pin, pin_name, sheet}]}
    """
    text = read_text_auto_encoding(path).strip()
    warnings: List[str] = []
    components: Dict[str, Dict[str, Any]] = {}
    nets_raw: Dict[str, List[Dict[str, str]]] = defaultdict(list)

    if not text:
        return components, nets_raw, [f"Netlist file is empty: {path}"]

    # Mode 1: JSON netlist (EasyEDA Pro native .enet JSON export)
    if text.startswith("{") or text.startswith("["):
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                # Components section
                comp_src = data.get("components") or data.get("parts") or data.get("devices") or {}
                if isinstance(comp_src, dict):
                    for ref, info in comp_src.items():
                        if not isinstance(info, dict):
                            continue
                        des = str(info.get("designator") or info.get("Designator") or ref)
                        components[des] = {
                            "designator": des,
                            "value": str(info.get("value") or info.get("Value") or info.get("name") or info.get("Name") or ""),
                            "footprint": str(info.get("footprint") or info.get("Footprint") or info.get("package") or ""),
                            "mpn": str(info.get("mpn") or info.get("Manufacturer Part") or ""),
                            "lcsc_part": str(info.get("lcsc_part") or info.get("Supplier Part") or info.get("LCSC") or ""),
                            "sheet": str(info.get("sheet") or ""),
                        }
                elif isinstance(comp_src, list):
                    for info in comp_src:
                        if not isinstance(info, dict):
                            continue
                        des = str(info.get("designator") or info.get("Designator") or info.get("ref") or "")
                        if not des:
                            continue
                        components[des] = {
                            "designator": des,
                            "value": str(info.get("value") or info.get("Value") or info.get("name") or ""),
                            "footprint": str(info.get("footprint") or info.get("Footprint") or ""),
                            "mpn": str(info.get("mpn") or info.get("Manufacturer Part") or ""),
                            "lcsc_part": str(info.get("lcsc_part") or info.get("Supplier Part") or ""),
                            "sheet": str(info.get("sheet") or ""),
                        }

                # Nets section
                nets_src = data.get("nets") or data.get("netlist") or {}
                if isinstance(nets_src, dict):
                    for net_name, pins in nets_src.items():
                        if isinstance(pins, list):
                            for item in pins:
                                if isinstance(item, str):
                                    sp = _split_pin_ref(item)
                                    if sp:
                                        nets_raw[net_name].append({"designator": sp[0], "pin": sp[1], "pin_name": "", "sheet": ""})
                                elif isinstance(item, dict):
                                    des = str(item.get("designator") or item.get("ref") or item.get("component") or "")
                                    pin = str(item.get("pin") or item.get("pin_number") or item.get("num") or "")
                                    pname = str(item.get("pin_name") or item.get("name") or "")
                                    sheet = str(item.get("sheet") or "")
                                    if des and pin:
                                        nets_raw[net_name].append({"designator": des, "pin": pin, "pin_name": pname, "sheet": sheet})
                elif isinstance(nets_src, list):
                    for nobj in nets_src:
                        if not isinstance(nobj, dict):
                            continue
                        net_name = str(nobj.get("name") or nobj.get("net") or "")
                        pins = nobj.get("pins") or nobj.get("nodes") or nobj.get("connections") or []
                        for item in pins:
                            if isinstance(item, str):
                                sp = _split_pin_ref(item)
                                if sp:
                                    nets_raw[net_name].append({"designator": sp[0], "pin": sp[1], "pin_name": "", "sheet": ""})
                            elif isinstance(item, dict):
                                des = str(item.get("designator") or item.get("ref") or "")
                                pin = str(item.get("pin") or item.get("pin_number") or "")
                                pname = str(item.get("pin_name") or item.get("name") or "")
                                sheet = str(item.get("sheet") or "")
                                if des and pin:
                                    nets_raw[net_name].append({"designator": des, "pin": pin, "pin_name": pname, "sheet": sheet})
                return components, nets_raw, warnings
        except json.JSONDecodeError:
            pass  # Fall through to text parsers

    # Mode 2: Protel / Altium style netlist: [ ... ] component blocks and ( ... ) net blocks
    if "[" in text and "(" in text and not text.startswith("(export"):
        comp_blocks = re.findall(r"\[\s*(.*?)\s*\]", text, flags=re.DOTALL)
        for blk in comp_blocks:
            blk_lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
            if not blk_lines:
                continue
            des = blk_lines[0]
            footprint = blk_lines[1] if len(blk_lines) > 1 else ""
            value = blk_lines[2] if len(blk_lines) > 2 else ""
            components[des] = {
                "designator": des,
                "value": value,
                "footprint": footprint,
                "mpn": "",
                "lcsc_part": "",
                "sheet": "",
            }
        net_blocks = re.findall(r"\(\s*(.*?)\s*\)", text, flags=re.DOTALL)
        for blk in net_blocks:
            blk_lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
            if len(blk_lines) < 2:
                continue
            net_name = blk_lines[0]
            for pin_line in blk_lines[1:]:
                for tok in pin_line.split():
                    sp = _split_pin_ref(tok)
                    if sp:
                        nets_raw[net_name].append({"designator": sp[0], "pin": sp[1], "pin_name": "", "sheet": ""})
        if nets_raw or components:
            return components, nets_raw, warnings

    # Mode 3: KiCad S-expression netlist
    if "(nets" in text and "(node" in text:
        for comp_m in re.finditer(r"\(comp\s+\(ref\s+\"?([^\"\s\)]+)\"?\)(.*?)\)\s*(?=\(comp|\)\s*\(libparts|\)\s*\(nets)", text, flags=re.DOTALL):
            des = comp_m.group(1)
            body = comp_m.group(2)
            val_m = re.search(r"\(value\s+\"?([^\)\"]+)\"?\)", body)
            fp_m = re.search(r"\(footprint\s+\"?([^\)\"]+)\"?\)", body)
            components[des] = {
                "designator": des,
                "value": val_m.group(1).strip() if val_m else "",
                "footprint": fp_m.group(1).strip() if fp_m else "",
                "mpn": "",
                "lcsc_part": "",
                "sheet": "",
            }
        for net_m in re.finditer(r"\(net\s+\(code\s+[^\)]+\)\s*\(name\s+\"?([^\"\)]+)\"?\)(.*?)\)\s*(?=\(net|\)\s*\))", text, flags=re.DOTALL):
            net_name = net_m.group(1).strip()
            body = net_m.group(2)
            for node_m in re.finditer(r"\(node\s+\(ref\s+\"?([^\"\s\)]+)\"?\)\s*\(pin\s+\"?([^\"\s\)]+)\"?\)(?:\s*\(pinfunction\s+\"?([^\"\)]+)\"?\))?", body):
                nets_raw[net_name].append({
                    "designator": node_m.group(1),
                    "pin": node_m.group(2),
                    "pin_name": (node_m.group(3) or "").strip(),
                    "sheet": "",
                })
        if nets_raw or components:
            return components, nets_raw, warnings

    # Mode 4: PADS *NET* / *SIGNAL* or generic "NetName: U1.1 R1.2"
    current_net: Optional[str] = None
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("//"):
            continue
        if s.upper().startswith("*SIGNAL*"):
            parts = s.split(None, 1)
            current_net = parts[1].strip() if len(parts) > 1 else None
            continue
        if s.startswith("*"):
            current_net = None
            continue
        if current_net:
            for tok in s.split():
                sp = _split_pin_ref(tok)
                if sp:
                    nets_raw[current_net].append({"designator": sp[0], "pin": sp[1], "pin_name": "", "sheet": ""})
        elif ":" in s:
            net_name, rest = s.split(":", 1)
            for tok in re.split(r"[,\s]+", rest.strip()):
                sp = _split_pin_ref(tok)
                if sp:
                    nets_raw[net_name.strip()].append({"designator": sp[0], "pin": sp[1], "pin_name": "", "sheet": ""})

    if not nets_raw and not components:
        warnings.append(f"Unable to recognize .enet format in {path}")
    return components, nets_raw, warnings


# ---------------------------------------------------------------------------
# EasyEDA Pro (.epro2) Archive Parser
# ---------------------------------------------------------------------------

def _parse_jsonl_records(text: str) -> List[List[Any]]:
    records: List[List[Any]] = []
    for line in text.splitlines():
        s = line.strip()
        if not s or not s.startswith("["):
            continue
        try:
            rec = json.loads(s)
            if isinstance(rec, list) and rec:
                records.append(rec)
        except json.JSONDecodeError:
            continue
    return records


def _extract_wire_segments(wire_rec: List[Any]) -> List[Tuple[float, float, float, float]]:
    """
    EasyEDA Pro WIRE record variants:
    - ["WIRE", id, [[x1, y1, x2, y2], ...], style]
    - ["WIRE", id, [x1, y1, x2, y2, ...], style]
    """
    segments: List[Tuple[float, float, float, float]] = []
    if len(wire_rec) < 3:
        return segments
    pts_field = wire_rec[2]
    if not isinstance(pts_field, list) or not pts_field:
        return segments

    def _from_flat(coords: List[Any]) -> None:
        nums = [float(v) for v in coords if isinstance(v, (int, float))]
        for i in range(0, len(nums) - 2, 2):
            segments.append((nums[i], nums[i + 1], nums[i + 2], nums[i + 3]))

    if isinstance(pts_field[0], list):
        for sub in pts_field:
            if isinstance(sub, list):
                _from_flat(sub)
    else:
        _from_flat(pts_field)
    return segments


def _parse_epro2_sheet_jsonl(
    sheet_name: str,
    text: str,
    device_catalog: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, List[Dict[str, str]]], List[Dict[str, Any]], List[str]]:
    """
    Parse one EasyEDA Pro JSONL schematic sheet (.esch / .epru).
    Reconstructs local connectivity via Union-Find on wire segments, pins,
    junctions, and net flags/ports, then resolves local clusters to Net Names.
    Also detects EasyEDA Pro Short-Symbols (短接符号 / Net Tie).
    """
    records = _parse_jsonl_records(text)
    warnings: List[str] = []
    net_ties_raw: List[Dict[str, Any]] = []

    # Map entity id -> attributes
    attrs_by_parent: Dict[str, Dict[str, str]] = defaultdict(dict)
    for rec in records:
        if rec[0] == "ATTR" and len(rec) >= 5:
            parent_id = str(rec[2])
            key = str(rec[3])
            val = str(rec[4]) if rec[4] is not None else ""
            attrs_by_parent[parent_id][key] = val

    # Components
    comp_by_id: Dict[str, Dict[str, Any]] = {}
    components: Dict[str, Dict[str, Any]] = {}
    net_flag_ids: Set[str] = set()
    short_sym_pins: Dict[str, List[Tuple[str, float, float]]] = defaultdict(list)

    for rec in records:
        rtype = rec[0]
        if rtype == "COMPONENT" and len(rec) >= 3:
            cid = str(rec[1])
            symbol_ref = str(rec[2]) if len(rec) > 2 else ""
            cx = float(rec[3]) if len(rec) > 3 and isinstance(rec[3], (int, float)) else 0.0
            cy = float(rec[4]) if len(rec) > 4 and isinstance(rec[4], (int, float)) else 0.0
            attrs = attrs_by_parent.get(cid, {})
            dev_info = device_catalog.get(attrs.get("Device", ""), {}) or device_catalog.get(symbol_ref, {})

            # Detect EasyEDA Pro Short-Symbol (短接符号 / Net Tie)
            sym_upper = symbol_ref.upper()
            des = attrs.get("Designator", "").strip()
            sym_type_upper = attrs.get("SymbolType", "").upper()
            if (
                is_short_symbol_name(symbol_ref)
                or is_short_symbol_name(attrs.get("Name", ""))
                or is_short_symbol_name(attrs.get("Value", ""))
                or sym_type_upper in {"SHORT", "SHORT_SYMBOL", "NETTIE", "NET_TIE"}
            ):
                comp_by_id[cid] = {
                    "is_short_symbol": True,
                    "x": cx,
                    "y": cy,
                }
                continue

            # Detect power/netport/netflag pseudo-components
            if (
                not des
                or des.startswith("GND")
                or des.startswith("VCC")
                or "NETPORT" in sym_upper
                or "NETFLAG" in sym_upper
                or "POWER" in sym_upper
                or sym_type_upper in {"NETFLAG", "NETPORT", "POWER"}
            ):
                net_label = (
                    attrs.get("Net")
                    or attrs.get("Name")
                    or attrs.get("Value")
                    or des
                )
                if net_label:
                    net_flag_ids.add(cid)
                    comp_by_id[cid] = {
                        "is_netflag": True,
                        "net_label": net_label.strip(),
                        "x": cx,
                        "y": cy,
                    }
                    continue

            comp_obj = {
                "designator": des,
                "value": attrs.get("Value") or attrs.get("Name") or dev_info.get("value", ""),
                "footprint": attrs.get("Footprint") or attrs.get("Package") or dev_info.get("footprint", ""),
                "mpn": attrs.get("Manufacturer Part") or dev_info.get("mpn", ""),
                "manufacturer": attrs.get("Manufacturer") or dev_info.get("manufacturer", ""),
                "lcsc_part": attrs.get("Supplier Part") or attrs.get("LCSC") or dev_info.get("lcsc_part", ""),
                "description": attrs.get("Description") or dev_info.get("description", ""),
                "sheet": sheet_name,
            }
            comp_by_id[cid] = {
                "is_netflag": False,
                "designator": des,
                "x": cx,
                "y": cy,
            }
            components[des] = comp_obj

    # Collect wires, pins, junctions, net labels
    uf = UnionFind()
    segments: List[Tuple[float, float, float, float, str]] = []  # x1,y1,x2,y2, node_id
    pin_nodes: List[Tuple[str, float, float, str, str, str]] = []  # node_id, x, y, designator, pin_num, pin_name
    label_nodes: List[Tuple[str, float, float, str]] = []  # node_id, x, y, net_name
    explicit_net_bindings: Dict[str, List[Dict[str, str]]] = defaultdict(list)

    for rec in records:
        rtype = rec[0]
        if rtype == "WIRE":
            wid = str(rec[1]) if len(rec) > 1 else ""
            w_attrs = attrs_by_parent.get(wid, {})
            for seg in _extract_wire_segments(rec):
                p1 = quantize_pt(seg[0], seg[1])
                p2 = quantize_pt(seg[2], seg[3])
                uf.union(p1, p2)
                segments.append((seg[0], seg[1], seg[2], seg[3], p1))
                if w_attrs.get("Net"):
                    label_nodes.append((p1, seg[0], seg[1], w_attrs["Net"].strip()))

        elif rtype == "PIN" and len(rec) >= 5:
            pid = str(rec[1])
            parent_id = str(rec[2])
            px = float(rec[3]) if isinstance(rec[3], (int, float)) else None
            py = float(rec[4]) if isinstance(rec[4], (int, float)) else None
            p_attrs = attrs_by_parent.get(pid, {})
            pin_num = p_attrs.get("Number") or p_attrs.get("Pin Number") or (str(rec[5]) if len(rec) > 5 else "")
            pin_name = p_attrs.get("Name") or p_attrs.get("Pin Name") or ""
            p_net = p_attrs.get("Net", "").strip()

            parent_meta = comp_by_id.get(parent_id)
            if not parent_meta:
                continue
            if px is None or py is None:
                px, py = parent_meta.get("x", 0.0), parent_meta.get("y", 0.0)
            pt_id = quantize_pt(px, py)
            if parent_meta.get("is_short_symbol"):
                short_sym_pins[parent_id].append((pt_id, px, py))
            elif parent_meta.get("is_netflag"):
                label_nodes.append((pt_id, px, py, parent_meta["net_label"]))
            else:
                des = parent_meta["designator"]
                pin_nodes.append((pt_id, px, py, des, str(pin_num), pin_name))
                if p_net:
                    explicit_net_bindings[p_net].append({
                        "designator": des,
                        "pin": str(pin_num),
                        "pin_name": pin_name,
                        "sheet": sheet_name,
                    })

        elif rtype in {"NETLABEL", "NETFLAG", "NETPORT", "POWER", "GND"} and len(rec) >= 4:
            nid = str(rec[1])
            attrs = attrs_by_parent.get(nid, {})
            # Coordinates might be at index 2,3 or 3,4
            nx = float(rec[2]) if isinstance(rec[2], (int, float)) else (float(rec[3]) if len(rec) > 3 and isinstance(rec[3], (int, float)) else 0.0)
            ny = float(rec[3]) if isinstance(rec[3], (int, float)) else (float(rec[4]) if len(rec) > 4 and isinstance(rec[4], (int, float)) else 0.0)
            net_name = attrs.get("Net") or attrs.get("Name") or (str(rec[4]) if len(rec) > 4 and isinstance(rec[4], str) else "")
            if net_name.strip():
                pt_id = quantize_pt(nx, ny)
                label_nodes.append((pt_id, nx, ny, net_name.strip()))

        elif rtype == "JUNCTION" and len(rec) >= 4:
            if isinstance(rec[2], (int, float)) and isinstance(rec[3], (int, float)):
                jx, jy = float(rec[2]), float(rec[3])
                j_id = quantize_pt(jx, jy)
                for x1, y1, x2, y2, seg_node in segments:
                    if point_on_segment(jx, jy, x1, y1, x2, y2):
                        uf.union(j_id, seg_node)

    # Also snap pins, labels, and short-symbol pins lying directly on wire segments
    for pt_id, px, py, *_ in pin_nodes:
        for x1, y1, x2, y2, seg_node in segments:
            if point_on_segment(px, py, x1, y1, x2, y2):
                uf.union(pt_id, seg_node)
    for pt_id, lx, ly, _ in label_nodes:
        for x1, y1, x2, y2, seg_node in segments:
            if point_on_segment(lx, ly, x1, y1, x2, y2):
                uf.union(pt_id, seg_node)
    for s_pts in short_sym_pins.values():
        for pt_id, sx, sy in s_pts:
            for x1, y1, x2, y2, seg_node in segments:
                if point_on_segment(sx, sy, x1, y1, x2, y2):
                    uf.union(pt_id, seg_node)

    # Group clusters by Union-Find root
    root_labels: Dict[str, Set[str]] = defaultdict(set)
    for pt_id, _, _, net_name in label_nodes:
        root_labels[uf.find(pt_id)].add(net_name)

    root_pins: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    for pt_id, _, _, des, pin_num, pin_name in pin_nodes:
        root_pins[uf.find(pt_id)].append({
            "designator": des,
            "pin": pin_num,
            "pin_name": pin_name,
            "sheet": sheet_name,
        })

    nets_raw: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    for net_name, pins in explicit_net_bindings.items():
        nets_raw[net_name].extend(pins)

    root_net_name: Dict[str, str] = {}
    auto_idx = 1
    for root, pins in root_pins.items():
        labels = sorted(root_labels.get(root, set()))
        if len(labels) > 1:
            warnings.append(
                f"Sheet '{sheet_name}': multiple net labels {labels} shorted on same wire cluster; using '{labels[0]}'."
            )
            net_name = labels[0]
        elif len(labels) == 1:
            net_name = labels[0]
        else:
            # Deterministic auto net name scoped to sheet
            first = pins[0]
            net_name = f"AUTO_{sheet_name}_{first['designator']}_{first['pin']}_{auto_idx}"
            auto_idx += 1
        root_net_name[root] = net_name
        nets_raw[net_name].extend(pins)

    # Resolve Short-Symbol bridges (including label-only clusters)
    for cid, s_pts in short_sym_pins.items():
        bridged: Set[str] = set()
        for pt_id, _, _ in s_pts:
            r = uf.find(pt_id)
            if r in root_net_name:
                bridged.add(root_net_name[r])
            elif r in root_labels and root_labels[r]:
                lbls = sorted(root_labels[r])
                pwr_lbls = [l for l in lbls if is_ground_net(l) or is_power_net(l)]
                nname = pwr_lbls[0] if pwr_lbls else lbls[0]
                root_net_name[r] = nname
                bridged.add(nname)
            else:
                nname = f"AUTO_{sheet_name}_SHORT_{auto_idx}"
                auto_idx += 1
                root_net_name[r] = nname
                bridged.add(nname)
        if len(bridged) >= 2:
            cmeta = comp_by_id.get(cid, {})
            net_ties_raw.append({
                "type": "short_symbol",
                "sheet": sheet_name,
                "nets": sorted(bridged),
                "coord": [round(float(cmeta.get("x", 0.0)), 2), round(float(cmeta.get("y", 0.0)), 2)],
            })

    return components, nets_raw, net_ties_raw, warnings


def _parse_epro2_structured_json(
    sheet_name: str,
    data: Dict[str, Any],
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, List[Dict[str, str]]]]:
    """Fallback parser for structured JSON .epru / schematic export files."""
    components: Dict[str, Dict[str, Any]] = {}
    nets_raw: Dict[str, List[Dict[str, str]]] = defaultdict(list)

    comp_list = data.get("components") or data.get("parts") or []
    if isinstance(comp_list, dict):
        comp_list = list(comp_list.values())
    for c in comp_list:
        if not isinstance(c, dict):
            continue
        des = str(c.get("designator") or c.get("Designator") or c.get("ref") or "").strip()
        if not des:
            continue
        components[des] = {
            "designator": des,
            "value": str(c.get("value") or c.get("Value") or c.get("name") or ""),
            "footprint": str(c.get("footprint") or c.get("Footprint") or c.get("package") or ""),
            "mpn": str(c.get("mpn") or c.get("Manufacturer Part") or ""),
            "manufacturer": str(c.get("manufacturer") or c.get("Manufacturer") or ""),
            "lcsc_part": str(c.get("lcsc_part") or c.get("Supplier Part") or c.get("LCSC") or ""),
            "description": str(c.get("description") or ""),
            "sheet": sheet_name,
        }

    nets_src = data.get("nets") or {}
    if isinstance(nets_src, dict):
        for net_name, pins in nets_src.items():
            if not isinstance(pins, list):
                continue
            for item in pins:
                if isinstance(item, str):
                    sp = _split_pin_ref(item)
                    if sp:
                        nets_raw[net_name].append({"designator": sp[0], "pin": sp[1], "pin_name": "", "sheet": sheet_name})
                elif isinstance(item, dict):
                    des = str(item.get("designator") or item.get("ref") or "")
                    pin = str(item.get("pin") or item.get("pin_number") or "")
                    pname = str(item.get("pin_name") or item.get("name") or "")
                    if des and pin:
                        nets_raw[net_name].append({"designator": des, "pin": pin, "pin_name": pname, "sheet": sheet_name})
    elif isinstance(nets_src, list):
        for nobj in nets_src:
            if not isinstance(nobj, dict):
                continue
            net_name = str(nobj.get("name") or nobj.get("net") or "")
            for item in nobj.get("pins") or nobj.get("connections") or []:
                if isinstance(item, str):
                    sp = _split_pin_ref(item)
                    if sp:
                        nets_raw[net_name].append({"designator": sp[0], "pin": sp[1], "pin_name": "", "sheet": sheet_name})
                elif isinstance(item, dict):
                    des = str(item.get("designator") or item.get("ref") or "")
                    pin = str(item.get("pin") or item.get("pin_number") or "")
                    pname = str(item.get("pin_name") or item.get("name") or "")
                    if des and pin:
                        nets_raw[net_name].append({"designator": des, "pin": pin, "pin_name": pname, "sheet": sheet_name})
    return components, nets_raw


def _parse_epcb_summary(text: str) -> Dict[str, Any]:
    """Extract basic PCB layer count and trace width stats per net from .epcb JSONL."""
    records = _parse_jsonl_records(text)
    copper_layers: Set[str] = set()
    net_widths_mm: Dict[str, List[float]] = defaultdict(list)

    for rec in records:
        rtype = rec[0]
        if rtype == "LAYER" and len(rec) >= 4:
            layer_name = str(rec[2])
            layer_type = str(rec[3]).upper() if len(rec) > 3 else ""
            if "SIGNAL" in layer_type or "PLANE" in layer_type or "TOP" in layer_name.upper() or "BOTTOM" in layer_name.upper() or "INNER" in layer_name.upper():
                copper_layers.add(layer_name)
        elif rtype == "LINE" and len(rec) >= 8:
            # EasyEDA Pro LINE: ["LINE", id, lock, net, layer, x1, y1, x2, y2, width, ...]
            net_name = str(rec[3]) if rec[3] else ""
            width = rec[9] if len(rec) > 9 and isinstance(rec[9], (int, float)) else None
            if net_name and width and width > 0:
                # EasyEDA Pro internal unit is 10 mil (0.254 mm) or mil; store raw & approximate mm
                net_widths_mm[net_name].append(round(float(width), 4))

    trace_stats = {}
    for net_name, widths in net_widths_mm.items():
        trace_stats[net_name] = {
            "min_width_raw": min(widths),
            "max_width_raw": max(widths),
            "segment_count": len(widths),
        }

    return {
        "detected_copper_layers": len(copper_layers) if copper_layers else None,
        "copper_layer_names": sorted(copper_layers),
        "net_trace_stats_count": len(trace_stats),
        "net_trace_stats": trace_stats,
    }


def _resolve_schematic_value(sch_val: str, dev: Dict[str, Any], fallback: str = "") -> str:
    """
    Schematic value is authoritative over bound LCSC/DEVICE metadata.
    Only fall back to bound DEVICE attributes when schematic value is empty or an
    unresolved EasyEDA Pro template placeholder like '={Value}' / '={Manufacturer Part}'.
    """
    sv = (sch_val or "").strip()
    if sv and not sv.startswith("={"):
        return sv
    if sv.startswith("={") and sv.endswith("}"):
        key = sv[2:-1].strip().lower()
        if "manufacturer part" in key or key == "mpn":
            return str(dev.get("mpn") or dev.get("value") or fallback or sv)
        if "value" in key or "name" in key:
            return str(dev.get("value") or dev.get("mpn") or fallback or sv)
    return str(dev.get("value") or fallback or sv)


def _extract_epru_v3_page_connectivity(
    page: Dict[str, Any],
    symbol_pin_geom: Dict[str, List[Dict[str, Any]]],
    short_symbol_uuids: Set[str],
    short_device_uuids: Set[str],
    anon_counter: int,
) -> Tuple[Dict[str, List[Dict[str, str]]], List[Dict[str, Any]], int]:
    """
    Reconstruct local wire connectivity and Short-Symbol (短接符号 / Net Tie) bridges
    for a single EasyEDA Pro 3.x SCH_PAGE.
    """
    sname = page["title"]
    p_comps = page["comps"]
    p_wires = page["wires"]
    p_lines = page["lines"]
    p_attrs = page["attrs"]

    uf = UnionFind()
    node_labels: Dict[str, Set[str]] = defaultdict(set)
    segments: List[Tuple[float, float, float, float, str]] = []
    all_points: List[Tuple[float, float, str]] = []

    for _lid, lbody in p_lines.items():
        sx, sy = lbody.get("startX"), lbody.get("startY")
        ex, ey = lbody.get("endX"), lbody.get("endY")
        if not all(isinstance(v, (int, float)) for v in (sx, sy, ex, ey)):
            continue
        sx, sy, ex, ey = float(sx), float(sy), float(ex), float(ey)
        k1 = quantize_pt(sx, sy, 1)
        k2 = quantize_pt(ex, ey, 1)
        uf.union(k1, k2)
        segments.append((sx, sy, ex, ey, k1))
        all_points.append((sx, sy, k1))
        all_points.append((ex, ey, k2))
        wgrp = str(lbody.get("lineGroup") or "")
        if wgrp and wgrp in p_wires:
            wkey = f"WIRE:{wgrp}"
            uf.union(k1, wkey)
            wnet = str(p_attrs.get(wgrp, {}).get("NET") or "").strip()
            if wnet:
                node_labels[wkey].add(wnet)

    page_pins: List[Tuple[str, float, float, str, str, str]] = []
    short_symbols: List[Tuple[float, float, List[str]]] = []

    for cid, cbody in p_comps.items():
        cx, cy = cbody.get("x"), cbody.get("y")
        if not isinstance(cx, (int, float)) or not isinstance(cy, (int, float)):
            continue
        cx, cy = float(cx), float(cy)
        rot = float(cbody.get("rotation") or 0.0)
        mir = bool(cbody.get("isMirror") or False)
        c_part = str(cbody.get("partId") or "")
        cattrs = p_attrs.get(cid, {})
        sym_uuid = str(cattrs.get("Symbol") or "")
        dev_uuid = str(cattrs.get("Device") or "")
        des = str(cattrs.get("Designator") or "").strip()
        global_net = str(cattrs.get("Global Net Name") or "").strip()
        raw_pins = symbol_pin_geom.get(sym_uuid, [])
        matched_pins = [p for p in raw_pins if c_part and p.get("partId") == c_part] if raw_pins else []
        use_pins = matched_pins if matched_pins else raw_pins

        def _xf(px: float, py: float) -> Tuple[float, float]:
            x0 = -px if mir else px
            rad = math.radians(-rot)
            wx = cx + x0 * math.cos(rad) - py * math.sin(rad)
            wy = cy + x0 * math.sin(rad) + py * math.cos(rad)
            return wx, wy

        # EasyEDA Pro Short-Symbol (短接标识 / docType=22 / Net Tie)
        is_short = (
            sym_uuid in short_symbol_uuids
            or dev_uuid in short_device_uuids
            or is_short_symbol_name(str(cattrs.get("Name") or ""))
            or str(cattrs.get("SymbolType") or "").upper() in {"SHORT", "SHORT_SYMBOL", "NETTIE", "NET_TIE"}
        )
        if is_short and len(use_pins) >= 2:
            pin_pks: List[str] = []
            for p in use_pins:
                wx, wy = _xf(p["x"], p["y"])
                pk = quantize_pt(wx, wy, 1)
                pin_pks.append(pk)
                all_points.append((wx, wy, pk))
            short_symbols.append((cx, cy, pin_pks))
            continue

        if global_net and (not des or des.startswith("@")):
            pts_to_label = [_xf(p["x"], p["y"]) for p in use_pins] if use_pins else [(cx, cy)]
            for wx, wy in pts_to_label:
                pk = quantize_pt(wx, wy, 1)
                node_labels[pk].add(global_net)
                all_points.append((wx, wy, pk))
            continue

        if not des or des.startswith("@"):
            continue

        for p in use_pins:
            wx, wy = _xf(p["x"], p["y"])
            pk = quantize_pt(wx, wy, 1)
            page_pins.append((pk, wx, wy, des, str(p["pin"]), str(p["pin_name"])))
            all_points.append((wx, wy, pk))

    # Union T-junctions: points lying on interior of wire segments
    seen_pts: Dict[str, Tuple[float, float]] = {}
    for px, py, pk in all_points:
        seen_pts[pk] = (px, py)
    for pk, (px, py) in seen_pts.items():
        for sx, sy, ex, ey, sk in segments:
            if point_on_segment(px, py, sx, sy, ex, ey, tol=0.25):
                uf.union(pk, sk)

    # Collect labels per root
    root_labels: Dict[str, Set[str]] = defaultdict(set)
    for node_key, lbls in node_labels.items():
        root_labels[uf.find(node_key)].update(lbls)

    # Group pins by root
    root_pins: Dict[str, List[Tuple[str, str, str]]] = defaultdict(list)
    for pk, _wx, _wy, des, pnum, pname in page_pins:
        root_pins[uf.find(pk)].append((des, pnum, pname))

    # Resolve net name for each cluster
    page_nets: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    root_net_name: Dict[str, str] = {}
    for root, plist in root_pins.items():
        lbls = sorted(root_labels.get(root, set()))
        if lbls:
            pwr_lbls = [l for l in lbls if is_ground_net(l) or is_power_net(l)]
            net_name = pwr_lbls[0] if pwr_lbls else lbls[0]
        else:
            anon_counter += 1
            net_name = f"N${sname}${anon_counter}"
        root_net_name[root] = net_name
        for des, pnum, pname in plist:
            page_nets[net_name].append({
                "designator": des,
                "pin": pnum,
                "pin_name": pname,
                "sheet": sname,
            })

    # Resolve Short-Symbol bridges (including label-only or intermediate unlabeled clusters)
    page_net_ties: List[Dict[str, Any]] = []
    for cx, cy, pin_pks in short_symbols:
        bridged: Set[str] = set()
        for pk in pin_pks:
            r = uf.find(pk)
            if r in root_net_name:
                bridged.add(root_net_name[r])
            elif r in root_labels and root_labels[r]:
                lbls = sorted(root_labels[r])
                pwr_lbls = [l for l in lbls if is_ground_net(l) or is_power_net(l)]
                nname = pwr_lbls[0] if pwr_lbls else lbls[0]
                root_net_name[r] = nname
                bridged.add(nname)
            else:
                anon_counter += 1
                nname = f"N${sname}${anon_counter}"
                root_net_name[r] = nname
                bridged.add(nname)
        if len(bridged) >= 2:
            page_net_ties.append({
                "type": "short_symbol",
                "sheet": sname,
                "nets": sorted(bridged),
                "coord": [round(cx, 2), round(cy, 2)],
            })

    return page_nets, page_net_ties, anon_counter


def _parse_epru_v3_stream(
    text: str,
) -> Tuple[List[str], Dict[str, Dict[str, Any]], Dict[str, List[Dict[str, str]]], Optional[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
    """
    Parse EasyEDA Pro 3.x unified .epru stream where each line has the form:
      <header_json>||<body_json>|
    Containing DOCHEAD sections for DEVICE, SYMBOL, FOOTPRINT, SCH_PAGE, PCB, etc.
    """
    warnings: List[str] = []
    sheets: List[str] = []
    devices: Dict[str, Dict[str, Any]] = {}
    symbol_pins: Dict[str, Dict[str, str]] = {}  # symbol_uuid -> {pin_number: pin_name}
    symbol_pin_geom: Dict[str, List[Dict[str, Any]]] = {}  # symbol_uuid -> [{pin, pin_name, x, y, partId}]
    short_symbol_uuids: Set[str] = set()
    short_device_uuids: Set[str] = set()

    # SCH_PAGE component metadata: designator -> {sheets, symbol_uuid, device_uuid, value}
    sch_comp_info: Dict[str, Dict[str, Any]] = {}
    sch_pages_raw: List[Dict[str, Any]] = []

    # PCB state
    pcb_comp_attrs: Dict[str, Dict[str, str]] = defaultdict(dict)
    pcb_comp_ids: Set[str] = set()
    pcb_comp_pos: Dict[str, Dict[str, Any]] = {}  # comp_id -> {x, y, layer}
    pcb_outline_xs: List[float] = []
    pcb_outline_ys: List[float] = []
    pcb_pad_nets: List[Tuple[str, str, str]] = []  # (comp_id, pad_num, net_name)
    pcb_copper_layers: Dict[int, str] = {}
    pcb_net_widths_mil: Dict[str, List[float]] = defaultdict(list)
    pcb_diff_pairs: Dict[str, List[str]] = defaultdict(list)
    pcb_via_count = 0

    cur_doc: Optional[str] = None
    cur_uuid: Optional[str] = None

    # Per-doc temporary buffers flushed on doc transition
    cur_sym_pin_attrs: Dict[str, Dict[str, str]] = defaultdict(dict)
    cur_sym_pin_objs: Dict[str, Dict[str, Any]] = {}
    cur_sch_title: str = ""
    cur_sch_deleted: bool = False
    cur_sch_comps: Dict[str, Dict[str, Any]] = {}
    cur_sch_wires: Dict[str, Dict[str, Any]] = {}
    cur_sch_lines: Dict[str, Dict[str, Any]] = {}
    cur_sch_attrs: Dict[str, Dict[str, str]] = defaultdict(dict)

    def _flush_doc() -> None:
        nonlocal cur_sym_pin_attrs, cur_sym_pin_objs, cur_sch_title, cur_sch_deleted
        nonlocal cur_sch_comps, cur_sch_wires, cur_sch_lines, cur_sch_attrs
        if cur_doc == "SYMBOL" and cur_uuid:
            pmap: Dict[str, str] = {}
            pgeom: List[Dict[str, Any]] = []
            for pid, pattrs in cur_sym_pin_attrs.items():
                pnum = str(pattrs.get("Pin Number") or "").strip()
                pname = str(pattrs.get("Pin Name") or "").strip()
                if pnum:
                    pmap[pnum] = pname
                pobj = cur_sym_pin_objs.get(pid)
                if pobj is not None and isinstance(pobj.get("x"), (int, float)) and isinstance(pobj.get("y"), (int, float)):
                    pgeom.append({
                        "pin": pnum or pid,
                        "pin_name": pname,
                        "x": float(pobj["x"]),
                        "y": float(pobj["y"]),
                        "partId": str(pobj.get("partId") or ""),
                    })
            for pid, pobj in cur_sym_pin_objs.items():
                if pid not in cur_sym_pin_attrs and isinstance(pobj.get("x"), (int, float)) and isinstance(pobj.get("y"), (int, float)):
                    pgeom.append({
                        "pin": pid,
                        "pin_name": "",
                        "x": float(pobj["x"]),
                        "y": float(pobj["y"]),
                        "partId": str(pobj.get("partId") or ""),
                    })
            if pmap:
                symbol_pins[cur_uuid] = pmap
            if pgeom:
                symbol_pin_geom[cur_uuid] = pgeom
        elif cur_doc == "SCH_PAGE" and not cur_sch_deleted:
            sname = cur_sch_title or (cur_uuid or "Sheet")
            if sname not in sheets:
                sheets.append(sname)
            for cid, cbody in cur_sch_comps.items():
                attrs = cur_sch_attrs.get(cid, {})
                des = str(attrs.get("Designator") or "").strip()
                if not des or des.startswith("@"):
                    continue
                entry = sch_comp_info.setdefault(
                    des,
                    {"sheets": set(), "symbol_uuid": "", "device_uuid": "", "value": ""},
                )
                entry["sheets"].add(sname)
                if attrs.get("Symbol") and not entry["symbol_uuid"]:
                    entry["symbol_uuid"] = str(attrs["Symbol"])
                if attrs.get("Device") and not entry["device_uuid"]:
                    entry["device_uuid"] = str(attrs["Device"])
                val = attrs.get("Value") or attrs.get("Name") or ""
                if val and not entry["value"]:
                    entry["value"] = str(val)
            sch_pages_raw.append({
                "title": sname,
                "comps": dict(cur_sch_comps),
                "wires": dict(cur_sch_wires),
                "lines": dict(cur_sch_lines),
                "attrs": {k: dict(v) for k, v in cur_sch_attrs.items()},
            })
        cur_sym_pin_attrs = defaultdict(dict)
        cur_sym_pin_objs = {}
        cur_sch_title = ""
        cur_sch_deleted = False
        cur_sch_comps = {}
        cur_sch_wires = {}
        cur_sch_lines = {}
        cur_sch_attrs = defaultdict(dict)

    for raw_line in text.splitlines():
        if "||" not in raw_line:
            continue
        h_str, b_str = raw_line.split("||", 1)
        b_clean = b_str.strip().rstrip("|")
        try:
            h = json.loads(h_str)
            b = json.loads(b_clean) if b_clean else {}
        except json.JSONDecodeError:
            continue
        if not isinstance(h, dict) or not isinstance(b, dict):
            continue

        rtype = h.get("type")
        if rtype == "DOCHEAD":
            _flush_doc()
            cur_doc = b.get("docType")
            cur_uuid = b.get("uuid")
            continue

        if cur_doc == "DEVICE" and rtype == "META" and cur_uuid:
            attrs = b.get("attributes") or {}
            if not isinstance(attrs, dict):
                attrs = {}
            dev_title = str(b.get("title") or "")
            dev_tags = b.get("tags") or []
            if is_short_symbol_name(dev_title) or any(is_short_symbol_name(str(t)) for t in dev_tags):
                short_device_uuids.add(cur_uuid)
                if attrs.get("Symbol"):
                    short_symbol_uuids.add(str(attrs["Symbol"]))
            devices[cur_uuid] = {
                "title": dev_title,
                "value": str(
                    attrs.get("Value")
                    or attrs.get("LCSC Part Name")
                    or attrs.get("Name")
                    or b.get("title")
                    or ""
                ),
                "footprint": str(
                    attrs.get("Supplier Footprint")
                    or attrs.get("Footprint")
                    or attrs.get("Package")
                    or ""
                ),
                "mpn": str(attrs.get("Manufacturer Part") or b.get("title") or ""),
                "manufacturer": str(attrs.get("Manufacturer") or ""),
                "lcsc_part": str(attrs.get("Supplier Part") or attrs.get("LCSC") or ""),
                "description": str(attrs.get("LCSC Part Name") or attrs.get("Description") or ""),
                "datasheet": str(attrs.get("Datasheet") or ""),
            }

        elif cur_doc == "SYMBOL":
            if rtype == "META" and cur_uuid:
                sym_title = str(b.get("title") or "")
                sym_tags = b.get("tags") or []
                if (
                    b.get("docType") == 22
                    or is_short_symbol_name(sym_title)
                    or any(is_short_symbol_name(str(t)) for t in sym_tags)
                ):
                    short_symbol_uuids.add(cur_uuid)
            elif rtype == "PIN":
                pid = str(h.get("id") or "")
                if pid:
                    if b:
                        cur_sym_pin_objs[pid] = b
                    else:
                        cur_sym_pin_objs.pop(pid, None)
            elif rtype == "ATTR":
                pid = str(b.get("parentId") or "")
                k = str(b.get("key") or "")
                v = b.get("value")
                if pid and k in {"Pin Number", "Pin Name", "Pin Type"} and v is not None:
                    cur_sym_pin_attrs[pid][k] = str(v)

        elif cur_doc == "SCH_PAGE":
            if rtype == "META":
                cur_sch_title = str(b.get("title") or "")
            elif rtype == "DELETE_DOC":
                if b.get("isDelete"):
                    cur_sch_deleted = True
            elif rtype == "COMPONENT":
                cid = str(h.get("id") or "")
                if cid:
                    if b:
                        cur_sch_comps[cid] = b
                    else:
                        cur_sch_comps.pop(cid, None)
            elif rtype == "WIRE":
                wid = str(h.get("id") or "")
                if wid:
                    if b:
                        cur_sch_wires[wid] = b
                    else:
                        cur_sch_wires.pop(wid, None)
            elif rtype == "LINE":
                lid = str(h.get("id") or "")
                if lid:
                    if b:
                        cur_sch_lines[lid] = b
                    else:
                        cur_sch_lines.pop(lid, None)
            elif rtype == "ATTR":
                pid = str(b.get("parentId") or "")
                k = str(b.get("key") or "")
                v = b.get("value")
                if pid and k and v is not None:
                    cur_sch_attrs[pid][k] = str(v)

        elif cur_doc == "PCB":
            if rtype == "COMPONENT":
                cid = str(h.get("id") or "")
                if cid:
                    pcb_comp_ids.add(cid)
                    cx, cy = b.get("x"), b.get("y")
                    if isinstance(cx, (int, float)) and isinstance(cy, (int, float)):
                        pcb_comp_pos[cid] = {
                            "x": round(float(cx), 2),
                            "y": round(float(cy), 2),
                            "layer": int(b.get("layerId", 1)),
                        }
            elif rtype == "POLY" and int(b.get("layerId", 0)) == 11:
                path = b.get("path")
                if isinstance(path, list) and path:
                    if path[0] == "R" and len(path) >= 5:
                        rx, ry, rw, rh = float(path[1]), float(path[2]), float(path[3]), float(path[4])
                        pcb_outline_xs.extend([rx, rx + rw])
                        pcb_outline_ys.extend([ry - rh, ry])
                    else:
                        nums = [float(v) for v in path if isinstance(v, (int, float))]
                        for i in range(0, len(nums) - 1, 2):
                            pcb_outline_xs.append(nums[i])
                            pcb_outline_ys.append(nums[i + 1])
            elif rtype == "ATTR":
                pid = str(b.get("parentId") or "")
                k = str(b.get("key") or "")
                v = b.get("value")
                if pid and k and v is not None:
                    pcb_comp_attrs[pid][k] = str(v)
            elif rtype == "PAD_NET":
                pad_net = str(b.get("padNet") or "").strip()
                if not pad_net:
                    continue
                rid = h.get("id")
                try:
                    id_arr = json.loads(rid) if isinstance(rid, str) else rid
                except Exception:
                    id_arr = None
                if isinstance(id_arr, list) and len(id_arr) >= 3:
                    comp_id = str(id_arr[1])
                    pad_num = str(id_arr[2])
                    pcb_pad_nets.append((comp_id, pad_num, pad_net))
            elif rtype == "LAYER":
                ltype = str(b.get("layerType") or "").upper()
                if b.get("use") and (ltype in {"TOP", "BOTTOM"} or ltype.startswith("INNER")):
                    lid = int(b.get("layerId", 0))
                    pcb_copper_layers[lid] = str(b.get("layerName") or ltype)
            elif rtype == "LINE":
                if int(b.get("layerId", 0)) == 11:
                    for kx, ky in (("startX", "startY"), ("endX", "endY")):
                        vx, vy = b.get(kx), b.get(ky)
                        if isinstance(vx, (int, float)) and isinstance(vy, (int, float)):
                            pcb_outline_xs.append(float(vx))
                            pcb_outline_ys.append(float(vy))
                net_name = str(b.get("netName") or "").strip()
                width = b.get("width")
                if net_name and isinstance(width, (int, float)) and width > 0:
                    pcb_net_widths_mil[net_name].append(float(width))
            elif rtype == "NET":
                diff = b.get("differentialName")
                if diff:
                    rid = h.get("id")
                    try:
                        id_arr = json.loads(rid) if isinstance(rid, str) else rid
                        if isinstance(id_arr, list) and len(id_arr) >= 2 and id_arr[1]:
                            pcb_diff_pairs[str(diff)].append(str(id_arr[1]))
                    except Exception:
                        pass
            elif rtype == "VIA":
                pcb_via_count += 1

    _flush_doc()

    # Assemble components & nets from PCB (authoritative synced netlist) enriched with SCH_PAGE + DEVICE + SYMBOL
    components: Dict[str, Dict[str, Any]] = {}
    nets_raw: Dict[str, List[Dict[str, str]]] = defaultdict(list)

    # Decide whether PCB netlist is complete or if we must reconstruct from SCH_PAGE geometry
    use_pcb_netlist = bool(pcb_pad_nets) and len(pcb_comp_ids) >= max(3, int(0.5 * len(sch_comp_info)))

    comp_id_to_des: Dict[str, str] = {}
    if use_pcb_netlist:
        for cid in pcb_comp_ids:
            attrs = pcb_comp_attrs.get(cid, {})
            des = str(attrs.get("Designator") or "").strip()
            if not des:
                continue
            comp_id_to_des[cid] = des
            sch_meta = sch_comp_info.get(des, {})
            dev_uuid = str(attrs.get("Device") or sch_meta.get("device_uuid") or "")
            dev = devices.get(dev_uuid, {})
            sheet_str = ",".join(sorted(sch_meta.get("sheets", set()))) if sch_meta else ""
            components[des] = {
                "designator": des,
                "value": _resolve_schematic_value(str(sch_meta.get("value") or ""), dev, str(attrs.get("Name") or "")),
                "footprint": str(dev.get("footprint") or ""),
                "mpn": str(dev.get("mpn") or ""),
                "manufacturer": str(dev.get("manufacturer") or ""),
                "lcsc_part": str(dev.get("lcsc_part") or ""),
                "description": str(dev.get("description") or ""),
                "datasheet": str(dev.get("datasheet") or ""),
                "sheet": sheet_str,
            }

    # Include all schematic components (authoritative when PCB is incomplete)
    for des, sch_meta in sch_comp_info.items():
        if des not in components:
            dev = devices.get(sch_meta.get("device_uuid", ""), {})
            components[des] = {
                "designator": des,
                "value": _resolve_schematic_value(str(sch_meta.get("value") or ""), dev),
                "footprint": str(dev.get("footprint") or ""),
                "mpn": str(dev.get("mpn") or ""),
                "manufacturer": str(dev.get("manufacturer") or ""),
                "lcsc_part": str(dev.get("lcsc_part") or ""),
                "description": str(dev.get("description") or ""),
                "datasheet": str(dev.get("datasheet") or ""),
                "sheet": ",".join(sorted(sch_meta.get("sheets", set()))),
            }

    net_ties_raw: List[Dict[str, Any]] = []
    if use_pcb_netlist:
        for cid, pad_num, net_name in pcb_pad_nets:
            des = comp_id_to_des.get(cid)
            if not des:
                continue
            sch_meta = sch_comp_info.get(des, {})
            sym_uuid = sch_meta.get("symbol_uuid", "")
            pin_name = symbol_pins.get(sym_uuid, {}).get(pad_num, "")
            sheet_list = sorted(sch_meta.get("sheets", set())) if sch_meta else []
            sheet_val = sheet_list[0] if sheet_list else ""
            nets_raw[net_name].append({
                "designator": des,
                "pin": pad_num,
                "pin_name": pin_name,
                "sheet": sheet_val,
            })
        # Also extract schematic Short-Symbol bridges so PCB-synced projects retain full net-tie visibility
        if short_symbol_uuids or short_device_uuids:
            anon_counter = 0
            for page in sch_pages_raw:
                has_short = any(
                    (
                        str(page["attrs"].get(cid, {}).get("Symbol") or "") in short_symbol_uuids
                        or str(page["attrs"].get(cid, {}).get("Device") or "") in short_device_uuids
                    )
                    for cid in page["comps"]
                )
                if not has_short:
                    continue
                _p_nets, p_ties, anon_counter = _extract_epru_v3_page_connectivity(
                    page, symbol_pin_geom, short_symbol_uuids, short_device_uuids, anon_counter
                )
                for tie in p_ties:
                    named = [n for n in tie["nets"] if not (n.startswith("N$") or n.startswith("AUTO_"))]
                    if len(named) >= 2:
                        net_ties_raw.append({**tie, "nets": named})
    else:
        if not pcb_pad_nets:
            warnings.append("No PCB PAD_NET records found in .epru; reconstructed netlist deterministically from SCH_PAGE schematic geometry.")
        else:
            warnings.append(
                f"PCB only has {len(pcb_comp_ids)}/{len(sch_comp_info)} components synced; "
                "reconstructed authoritative netlist deterministically from SCH_PAGE schematic geometry."
            )
        # Reconstruct schematic connectivity & Short-Symbol bridges per page using UnionFind
        anon_counter = 0
        for page in sch_pages_raw:
            p_nets, p_ties, anon_counter = _extract_epru_v3_page_connectivity(
                page, symbol_pin_geom, short_symbol_uuids, short_device_uuids, anon_counter
            )
            for net_name, plist in p_nets.items():
                nets_raw[net_name].extend(plist)
            net_ties_raw.extend(p_ties)

    trace_stats: Dict[str, Dict[str, Any]] = {}
    for net_name, widths in pcb_net_widths_mil.items():
        min_mil = min(widths)
        max_mil = max(widths)
        trace_stats[net_name] = {
            "min_width_mil": round(min_mil, 3),
            "max_width_mil": round(max_mil, 3),
            "min_width_mm": round(min_mil * 0.0254, 4),
            "max_width_mm": round(max_mil * 0.0254, 4),
            "segment_count": len(widths),
        }

    comp_coords_by_des: Dict[str, Dict[str, Any]] = {}
    for cid, des in comp_id_to_des.items():
        if cid in pcb_comp_pos:
            comp_coords_by_des[des] = pcb_comp_pos[cid]

    board_bbox_mil = None
    board_size_mm = None
    if pcb_outline_xs and pcb_outline_ys:
        xmin, xmax = min(pcb_outline_xs), max(pcb_outline_xs)
        ymin, ymax = min(pcb_outline_ys), max(pcb_outline_ys)
        if xmax > xmin and ymax > ymin:
            board_bbox_mil = [round(xmin, 2), round(ymin, 2), round(xmax, 2), round(ymax, 2)]
            board_size_mm = [round((xmax - xmin) * 0.0254, 2), round((ymax - ymin) * 0.0254, 2)]

    pcb_summary: Optional[Dict[str, Any]] = None
    if pcb_copper_layers or trace_stats or pcb_via_count or comp_coords_by_des:
        pcb_summary = {
            "detected_copper_layers": len(pcb_copper_layers) if pcb_copper_layers else None,
            "copper_layer_names": [pcb_copper_layers[k] for k in sorted(pcb_copper_layers)],
            "board_bbox_mil": board_bbox_mil,
            "board_size_mm": board_size_mm,
            "via_count": pcb_via_count,
            "differential_pairs": {k: sorted(set(v)) for k, v in pcb_diff_pairs.items()},
            "component_coords": comp_coords_by_des,
            "net_trace_stats_count": len(trace_stats),
            "net_trace_stats": trace_stats,
        }

    return sheets, components, nets_raw, pcb_summary, net_ties_raw, warnings


def parse_epro2(path: Path) -> Tuple[Dict[str, Any], Dict[str, Dict[str, Any]], Dict[str, List[Dict[str, str]]], Optional[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
    warnings: List[str] = []
    project_meta: Dict[str, Any] = {"project_name": path.stem, "sheets": []}
    components: Dict[str, Dict[str, Any]] = {}
    nets_raw: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    pcb_summary: Optional[Dict[str, Any]] = None
    net_ties_raw: List[Dict[str, Any]] = []
    device_catalog: Dict[str, Dict[str, Any]] = {}

    if not zipfile.is_zipfile(path):
        return project_meta, components, nets_raw, pcb_summary, net_ties_raw, [f"File is not a valid ZIP/.epro2 archive: {path}"]

    with zipfile.ZipFile(path, "r") as zf:
        names = zf.namelist()

        # 1. Read project2.json / project.json
        for candidate in ("project2.json", "project.json"):
            matched = [n for n in names if n.lower().endswith(candidate)]
            if matched:
                try:
                    proj_data = json.loads(zf.read(matched[0]).decode("utf-8", errors="replace"))
                    project_meta["project_name"] = proj_data.get("title") or proj_data.get("name") or path.stem
                    project_meta["easyeda_version"] = proj_data.get("version") or proj_data.get("editorVersion") or ""
                    # Extract embedded device metadata if available
                    devices = proj_data.get("devices") or {}
                    if isinstance(devices, dict):
                        for dev_id, dev in devices.items():
                            if isinstance(dev, dict):
                                attrs = dev.get("attributes") or dev
                                device_catalog[dev_id] = {
                                    "value": str(attrs.get("Value") or attrs.get("Name") or dev.get("title") or ""),
                                    "footprint": str(attrs.get("Footprint") or attrs.get("Package") or ""),
                                    "mpn": str(attrs.get("Manufacturer Part") or ""),
                                    "manufacturer": str(attrs.get("Manufacturer") or ""),
                                    "lcsc_part": str(attrs.get("Supplier Part") or attrs.get("LCSC") or ""),
                                    "description": str(attrs.get("Description") or ""),
                                }
                except Exception as exc:
                    warnings.append(f"Failed to parse {matched[0]}: {exc}")
                break

        # 2. Parse schematic sheets (.esch, .epru)
        sheet_files = [
            n for n in names
            if n.lower().endswith((".esch", ".epru")) and not n.endswith("/")
        ]
        if not sheet_files:
            warnings.append("No .esch or .epru schematic files found inside .epro2 archive.")

        for sf in sorted(sheet_files):
            sheet_name = Path(sf).stem
            raw_text = zf.read(sf).decode("utf-8", errors="replace").strip()

            # EasyEDA Pro 3.x unified .epru stream ("header_json||body_json|")
            first_line = raw_text.splitlines()[0] if raw_text else ""
            s_ties: List[Dict[str, Any]] = []
            if "||" in first_line and '"DOCHEAD"' in first_line:
                v3_sheets, s_comps, s_nets, v3_pcb, s_ties, s_warns = _parse_epru_v3_stream(raw_text)
                for sn in v3_sheets:
                    if sn not in project_meta["sheets"]:
                        project_meta["sheets"].append(sn)
                if v3_pcb and pcb_summary is None:
                    pcb_summary = v3_pcb
            elif raw_text.startswith("{"):
                project_meta["sheets"].append(sheet_name)
                try:
                    s_comps, s_nets = _parse_epro2_structured_json(sheet_name, json.loads(raw_text))
                    s_warns = []
                except json.JSONDecodeError as exc:
                    s_comps, s_nets, s_warns = {}, {}, [f"JSON parse error in {sf}: {exc}"]
            else:
                project_meta["sheets"].append(sheet_name)
                s_comps, s_nets, s_ties, s_warns = _parse_epro2_sheet_jsonl(sheet_name, raw_text, device_catalog)

            warnings.extend(s_warns)
            net_ties_raw.extend(s_ties)
            for ref, cdata in s_comps.items():
                if ref not in components:
                    components[ref] = cdata
                else:
                    # Multi-part IC across sheets: merge non-empty metadata & record sheets
                    for k in ("value", "footprint", "mpn", "manufacturer", "lcsc_part", "description"):
                        if not components[ref].get(k) and cdata.get(k):
                            components[ref][k] = cdata[k]
                    prev_sheets = set(str(components[ref].get("sheet", "")).split(","))
                    prev_sheets.add(sheet_name)
                    components[ref]["sheet"] = ",".join(sorted(s for s in prev_sheets if s))

            # Cross-sheet net merging happens automatically here because nets_raw is keyed by Net Name!
            for net_name, pins in s_nets.items():
                nets_raw[net_name].extend(pins)

        # 3. Parse PCB file (.epcb) if present
        pcb_files = [n for n in names if n.lower().endswith(".epcb") and not n.endswith("/")]
        if pcb_files:
            try:
                pcb_text = zf.read(pcb_files[0]).decode("utf-8", errors="replace")
                pcb_summary = _parse_epcb_summary(pcb_text)
            except Exception as exc:
                warnings.append(f"Failed to parse PCB file {pcb_files[0]}: {exc}")

    return project_meta, components, nets_raw, pcb_summary, net_ties_raw, warnings


# ---------------------------------------------------------------------------
# Context Assembly & Deterministic Pre-Checks
# ---------------------------------------------------------------------------

def _is_anon_net(net_name: str) -> bool:
    return net_name.startswith("N$") or net_name.startswith("AUTO_")


def _apply_net_ties(
    nets_raw: Dict[str, List[Dict[str, str]]],
    net_ties_raw: List[Dict[str, Any]],
    pcb_summary: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, List[Dict[str, str]]], Dict[str, List[str]], List[Dict[str, Any]]]:
    """
    Merge nets bridged by EasyEDA Pro Short-Symbols (短接符号 / Net Tie) globally
    across all schematic sheets, while preserving alias metadata and explicit net_ties records.
    """
    if not net_ties_raw:
        return nets_raw, {}, []

    net_uf = UnionFind()
    for tie in net_ties_raw:
        t_nets = [n for n in tie.get("nets", []) if n]
        if len(t_nets) >= 2:
            for other in t_nets[1:]:
                net_uf.union(t_nets[0], other)

    groups: Dict[str, Set[str]] = defaultdict(set)
    for n in list(net_uf.parent.keys()):
        groups[net_uf.find(n)].add(n)

    def _canonical_sort_key(n: str) -> Tuple[int, int, int, int, str]:
        is_anon = 1 if _is_anon_net(n) else 0
        domain_rank = 0 if is_ground_net(n) else (1 if is_power_net(n) else 2)
        pin_cnt = len(nets_raw.get(n, []))
        return (is_anon, domain_rank, -pin_cnt, len(n), n)

    alias_to_canonical: Dict[str, str] = {}
    canonical_aliases: Dict[str, List[str]] = {}
    for _root, members in groups.items():
        if len(members) < 2:
            continue
        ordered = sorted(members, key=_canonical_sort_key)
        canon = ordered[0]
        named_aliases = sorted(m for m in ordered[1:] if not _is_anon_net(m))
        if named_aliases:
            canonical_aliases[canon] = named_aliases
        for m in members:
            alias_to_canonical[m] = canon

    merged_nets_raw: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    for net_name, pins in nets_raw.items():
        canon = alias_to_canonical.get(net_name, net_name)
        merged_nets_raw[canon].extend(pins)

    # Merge PCB trace stats for aliased nets into canonical net (non-destructive)
    if pcb_summary and isinstance(pcb_summary.get("net_trace_stats"), dict):
        tstats = pcb_summary["net_trace_stats"]
        for alias, canon in alias_to_canonical.items():
            if alias == canon or alias not in tstats:
                continue
            a_st = tstats[alias]
            if canon not in tstats:
                tstats[canon] = dict(a_st)
            else:
                c_st = tstats[canon]
                for k_min in ("min_width_mil", "min_width_mm", "min_width_raw"):
                    if k_min in a_st and k_min in c_st:
                        c_st[k_min] = min(c_st[k_min], a_st[k_min])
                for k_max in ("max_width_mil", "max_width_mm", "max_width_raw"):
                    if k_max in a_st and k_max in c_st:
                        c_st[k_max] = max(c_st[k_max], a_st[k_max])
                if "segment_count" in a_st and "segment_count" in c_st:
                    c_st["segment_count"] += a_st["segment_count"]

    net_ties_out: List[Dict[str, Any]] = []
    for tie in net_ties_raw:
        t_nets = [n for n in tie.get("nets", []) if n]
        if len(t_nets) < 2:
            continue
        canon = alias_to_canonical.get(t_nets[0], t_nets[0])
        named_nets = sorted(n for n in set(t_nets) if not _is_anon_net(n))
        display_nets = named_nets if len(named_nets) >= 2 else sorted(set(t_nets))
        net_ties_out.append({
            "type": tie.get("type", "short_symbol"),
            "sheet": tie.get("sheet", ""),
            "nets": display_nets,
            "merged_into": canon,
            "coord": tie.get("coord"),
        })

    return merged_nets_raw, canonical_aliases, net_ties_out


def build_circuit_context(
    source_files: List[str],
    project_meta: Dict[str, Any],
    components: Dict[str, Dict[str, Any]],
    nets_raw: Dict[str, List[Dict[str, str]]],
    bom_by_ref: Optional[Dict[str, Dict[str, Any]]] = None,
    pcb_summary: Optional[Dict[str, Any]] = None,
    net_ties_raw: Optional[List[Dict[str, Any]]] = None,
    warnings: Optional[List[str]] = None,
) -> Dict[str, Any]:
    warnings = list(warnings or [])
    bom_by_ref = bom_by_ref or {}

    # Apply global Short-Symbol / Net-Tie merging before assembling netlist & anomalies
    nets_raw, canonical_aliases, net_ties_out = _apply_net_ties(
        nets_raw, list(net_ties_raw or []), pcb_summary
    )

    # Ensure every component referenced in nets exists in components dict
    for net_name, pins in nets_raw.items():
        for p in pins:
            des = p["designator"]
            if des not in components:
                components[des] = {
                    "designator": des,
                    "value": "",
                    "footprint": "",
                    "mpn": "",
                    "manufacturer": "",
                    "lcsc_part": "",
                    "description": "",
                    "sheet": p.get("sheet", ""),
                }

    # Merge BOM attributes onto components & track mismatches
    netlist_refs = set(components.keys())
    bom_refs = set(bom_by_ref.keys())
    in_netlist_not_bom: List[str] = []
    in_bom_not_netlist: List[str] = []

    if bom_by_ref:
        in_netlist_not_bom = sorted(
            r for r in (netlist_refs - bom_refs)
            if classify_component(r) not in {"TestPoint", "Mechanical/NetTie"}
        )
        in_bom_not_netlist = sorted(bom_refs - netlist_refs)
        for ref, bdata in bom_by_ref.items():
            if ref not in components:
                components[ref] = dict(bdata)
                components[ref]["sheet"] = ""
            else:
                # Preserve non-empty schematic value as authoritative over BOM/LCSC value
                cur_val = str(components[ref].get("value") or "").strip()
                if (not cur_val or cur_val.startswith("={")) and bdata.get("value"):
                    components[ref]["value"] = bdata["value"]
                for k in ("footprint", "mpn", "manufacturer", "lcsc_part", "description"):
                    if bdata.get(k):
                        components[ref][k] = bdata[k]

    # Deduplicate pins per net and build cross-references
    comp_pins: Dict[str, Dict[str, Dict[str, str]]] = defaultdict(dict)
    nets_out: Dict[str, Dict[str, Any]] = {}
    power_rails: List[Dict[str, Any]] = []
    single_pin_nets: List[Dict[str, Any]] = []
    cross_sheet_nets: List[str] = []

    for net_name in sorted(nets_raw.keys()):
        seen_keys: Set[Tuple[str, str]] = set()
        conns: List[Dict[str, str]] = []
        sheets: Set[str] = set()
        for p in nets_raw[net_name]:
            key = (p["designator"], p["pin"])
            if key in seen_keys:
                continue
            seen_keys.add(key)
            if p.get("sheet"):
                sheets.add(p["sheet"])
            c_info = components.get(p["designator"], {})
            conns.append({
                "designator": p["designator"],
                "pin": p["pin"],
                "pin_name": p.get("pin_name", ""),
                "component_value": c_info.get("value", ""),
                "component_category": classify_component(p["designator"], c_info.get("value", ""), c_info.get("footprint", "")),
            })
            comp_pins[p["designator"]][p["pin"]] = {
                "pin_name": p.get("pin_name", ""),
                "net": net_name,
            }

        is_gnd = is_ground_net(net_name)
        is_pwr = is_power_net(net_name)
        inferred_v = infer_voltage_from_net(net_name)
        sorted_sheets = sorted(sheets)
        if len(sorted_sheets) > 1:
            cross_sheet_nets.append(net_name)

        net_entry: Dict[str, Any] = {
            "net_name": net_name,
            "is_ground": is_gnd,
            "is_power": is_pwr,
            "inferred_voltage_v": inferred_v,
            "sheets": sorted_sheets,
            "pin_count": len(conns),
            "connections": conns,
        }
        if net_name in canonical_aliases:
            net_entry["shorted_aliases"] = canonical_aliases[net_name]
        nets_out[net_name] = net_entry

        if is_pwr or is_gnd:
            cap_count = sum(1 for c in conns if c["component_category"] == "Capacitor")
            ic_count = sum(1 for c in conns if c["component_category"] == "IC")
            pr_entry: Dict[str, Any] = {
                "net_name": net_name,
                "type": "GND" if is_gnd else "POWER",
                "inferred_voltage_v": inferred_v,
                "pin_count": len(conns),
                "ic_pin_count": ic_count,
                "cap_pin_count": cap_count,
            }
            if net_name in canonical_aliases:
                pr_entry["shorted_aliases"] = canonical_aliases[net_name]
            power_rails.append(pr_entry)

        if len(conns) == 1:
            only = conns[0]
            if only["component_category"] not in {"TestPoint", "Mechanical/NetTie"} and not net_name.upper().startswith("NC"):
                single_pin_nets.append({
                    "net_name": net_name,
                    "designator": only["designator"],
                    "pin": only["pin"],
                    "pin_name": only["pin_name"],
                })

    # Finalize components dictionary
    components_out: Dict[str, Dict[str, Any]] = {}
    category_counts: Dict[str, int] = defaultdict(int)
    for ref in sorted(components.keys()):
        c = components[ref]
        cat = classify_component(ref, c.get("value", ""), c.get("footprint", ""))
        category_counts[cat] += 1
        components_out[ref] = {
            "designator": ref,
            "category": cat,
            "value": c.get("value", ""),
            "footprint": c.get("footprint", ""),
            "mpn": c.get("mpn", ""),
            "manufacturer": c.get("manufacturer", ""),
            "lcsc_part": c.get("lcsc_part", ""),
            "description": c.get("description", ""),
            "sheet": c.get("sheet", ""),
            "pins": comp_pins.get(ref, {}),
        }

    context: Dict[str, Any] = {
        "schema_version": "1.0",
        "source_files": source_files,
        "project_meta": project_meta,
        "summary": {
            "total_components": len(components_out),
            "total_nets": len(nets_out),
            "cross_sheet_merged_nets": len(cross_sheet_nets),
            "net_tie_count": len(net_ties_out),
            "power_and_ground_nets": len(power_rails),
            "single_pin_net_count": len(single_pin_nets),
            "component_categories": dict(sorted(category_counts.items())),
        },
        "net_ties": net_ties_out,
        "anomalies": {
            "single_pin_nets": single_pin_nets,
            "bom_vs_netlist": {
                "in_netlist_not_in_bom": in_netlist_not_bom,
                "in_bom_not_in_netlist": in_bom_not_netlist,
            },
            "parse_warnings": warnings,
        },
        "power_rails": power_rails,
        "components": components_out,
        "nets": nets_out,
    }
    if pcb_summary is not None:
        context["pcb_summary"] = pcb_summary
    return context


# ---------------------------------------------------------------------------
# CLI Entry Point
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Parse EasyEDA Pro (.epro2 / .enet / bom.csv) into unified circuit_context.json"
    )
    parser.add_argument("--epro2", type=Path, help="Path to EasyEDA Pro .epro2 project archive")
    parser.add_argument("--enet", type=Path, help="Path to EasyEDA Pro .enet netlist file")
    parser.add_argument("--bom", type=Path, help="Path to EasyEDA Pro bom.csv file")
    parser.add_argument("-o", "--output", type=Path, default=Path("circuit_context.json"), help="Output JSON path")
    parser.add_argument("--summary", action="store_true", help="Print a concise summary to stdout")
    parser.add_argument("--query-net", type=str, help="Print connections for a specific net name")
    parser.add_argument("--query-comp", type=str, help="Print pinout and nets for a specific designator")
    args = parser.parse_args()

    if not args.epro2 and not args.enet:
        parser.error("Must provide at least --epro2 or --enet")

    source_files: List[str] = []
    project_meta: Dict[str, Any] = {"project_name": "unknown", "sheets": []}
    components: Dict[str, Dict[str, Any]] = {}
    nets_raw: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    pcb_summary: Optional[Dict[str, Any]] = None
    net_ties_raw: List[Dict[str, Any]] = []
    warnings: List[str] = []

    if args.epro2:
        if not args.epro2.exists():
            print(f"ERROR: .epro2 file not found: {args.epro2}", file=sys.stderr)
            return 2
        source_files.append(str(args.epro2))
        project_meta, components, nets_raw, pcb_summary, nt, w = parse_epro2(args.epro2)
        net_ties_raw.extend(nt)
        warnings.extend(w)

    if args.enet:
        if not args.enet.exists():
            print(f"ERROR: .enet file not found: {args.enet}", file=sys.stderr)
            return 2
        source_files.append(str(args.enet))
        if project_meta["project_name"] == "unknown":
            project_meta["project_name"] = args.enet.stem
        e_comps, e_nets, w = parse_enet(args.enet)
        warnings.extend(w)
        for ref, cdata in e_comps.items():
            components.setdefault(ref, cdata)
        for net_name, pins in e_nets.items():
            nets_raw[net_name].extend(pins)

    bom_by_ref: Dict[str, Dict[str, Any]] = {}
    if args.bom:
        if not args.bom.exists():
            print(f"ERROR: BOM file not found: {args.bom}", file=sys.stderr)
            return 2
        source_files.append(str(args.bom))
        bom_by_ref, w = parse_bom_csv(args.bom)
        warnings.extend(w)

    context = build_circuit_context(
        source_files=source_files,
        project_meta=project_meta,
        components=components,
        nets_raw=nets_raw,
        bom_by_ref=bom_by_ref,
        pcb_summary=pcb_summary,
        net_ties_raw=net_ties_raw,
        warnings=warnings,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(context, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.summary or (not args.query_net and not args.query_comp):
        s = context["summary"]
        print(f"[OK] Wrote {args.output}")
        tie_str = f" | Net-Ties={s['net_tie_count']}" if s.get("net_tie_count") else ""
        print(
            f"     Project={project_meta['project_name']} | Components={s['total_components']} | "
            f"Nets={s['total_nets']} (Cross-sheet={s['cross_sheet_merged_nets']}{tie_str}) | "
            f"Power/GND={s['power_and_ground_nets']} | Single-Pin Nets={s['single_pin_net_count']}"
        )
        if warnings:
            print(f"     Warnings ({len(warnings)}): {warnings[0]}")

    if args.query_net:
        net = context["nets"].get(args.query_net)
        if not net:
            for cname, nobj in context["nets"].items():
                if args.query_net in nobj.get("shorted_aliases", []):
                    print(f"[INFO] Net '{args.query_net}' is shorted via Short-Symbol into '{cname}'.")
                    net = nobj
                    break
        if not net:
            print(f"Net '{args.query_net}' not found.", file=sys.stderr)
            return 1
        print(json.dumps(net, ensure_ascii=False, indent=2))

    if args.query_comp:
        comp = context["components"].get(args.query_comp)
        if not comp:
            print(f"Component '{args.query_comp}' not found.", file=sys.stderr)
            return 1
        print(json.dumps(comp, ensure_ascii=False, indent=2))

    return 0


if __name__ == "__main__":
    sys.exit(main())
