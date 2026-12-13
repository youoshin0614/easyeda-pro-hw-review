#!/usr/bin/env python3
"""
EasyEDA Pro (.epro2) Official Schematic & PCB Image Extractor (render_epro2_views.py)
=====================================================================================
Extracts the official 1920x1360 EasyEDA Pro rendered images embedded inside
`IMAGE/<uuid>.webp` of `.epro2` archives, matches each UUID to its exact
`SCH_PAGE` title or `PCB` document via `DOCHEAD`/`META`, auto-crops excess
uniform margins, and saves crisp print-ready PNGs (grayscale monochrome by
default for formal IPD/LLD reports, or `--color` for full-color).

ZERO GUI automation, ZERO external screenshots required.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from PIL import Image, ImageChops, ImageEnhance, ImageOps


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", name.strip())
    return cleaned or "sheet"


def _autocrop_uniform_border(im: Image.Image, pad: int = 24, tolerance: int = 12) -> Image.Image:
    """Trim excess uniform background border while keeping a clean margin."""
    rgb = im.convert("RGB")
    bg_color = rgb.getpixel((0, 0))
    bg = Image.new("RGB", rgb.size, bg_color)
    diff = ImageChops.difference(rgb, bg).convert("L")
    mask = diff.point(lambda p: 255 if p > tolerance else 0)
    bbox = mask.getbbox()
    if not bbox:
        return im
    w, h = im.size
    left = max(0, bbox[0] - pad)
    top = max(0, bbox[1] - pad)
    right = min(w, bbox[2] + pad)
    bottom = min(h, bbox[3] + pad)
    return im.crop((left, top, right, bottom))


def _prepare_print_image(raw_bytes: bytes, monochrome: bool = True) -> Image.Image:
    im = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
    im = _autocrop_uniform_border(im, pad=28, tolerance=10)
    if monochrome:
        gray = im.convert("L")
        # Check if background is dark (typical EasyEDA Pro PCB canvas)
        corners = [
            gray.getpixel((2, 2)),
            gray.getpixel((gray.width - 3, 2)),
            gray.getpixel((2, gray.height - 3)),
            gray.getpixel((gray.width - 3, gray.height - 3)),
        ]
        if sum(corners) / 4.0 < 80:
            # Keep crisp high-contrast dark PCB view (looks much clearer than inverted)
            gray = ImageEnhance.Contrast(gray).enhance(1.25)
        else:
            # White-background schematic: boost line contrast for crisp monochrome print
            gray = ImageEnhance.Contrast(gray).enhance(1.35)
        return gray
    return im


def extract_epro2_images(
    epro2_path: Path,
    out_dir: Path,
    monochrome: bool = True,
) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    schematics: List[Dict[str, Any]] = []
    pcbs: List[Dict[str, Any]] = []

    with zipfile.ZipFile(epro2_path, "r") as zf:
        names = set(zf.namelist())
        epru_files = [n for n in zf.namelist() if n.lower().endswith(".epru") and not n.endswith("/")]
        if not epru_files:
            raise FileNotFoundError(f"No .epru file found inside {epro2_path}")

        raw_text = zf.read(epru_files[0]).decode("utf-8", errors="replace")
        cur_doc: Optional[str] = None
        cur_uuid: Optional[str] = None
        doc_order: List[Dict[str, Any]] = []
        doc_by_uuid: Dict[str, Dict[str, Any]] = {}

        for ln in raw_text.splitlines():
            if "||" not in ln:
                continue
            h_s, b_s = ln.split("||", 1)
            b_c = b_s.strip().rstrip("|")
            try:
                h = json.loads(h_s)
                b = json.loads(b_c) if b_c else {}
            except json.JSONDecodeError:
                continue
            t = h.get("type")
            if t == "DOCHEAD":
                cur_doc = b.get("docType")
                cur_uuid = b.get("uuid")
                if cur_doc in ("SCH_PAGE", "PCB") and cur_uuid:
                    entry = {"docType": cur_doc, "uuid": cur_uuid, "title": "", "zIndex": 999}
                    doc_by_uuid[cur_uuid] = entry
                    doc_order.append(entry)
            elif t == "META" and cur_uuid and cur_uuid in doc_by_uuid:
                doc_by_uuid[cur_uuid]["title"] = str(b.get("title") or "")
                if isinstance(b.get("zIndex"), int):
                    doc_by_uuid[cur_uuid]["zIndex"] = b["zIndex"]

        # Sort schematic pages by zIndex
        sch_entries = sorted(
            [d for d in doc_order if d["docType"] == "SCH_PAGE"],
            key=lambda x: (x["zIndex"], x["title"]),
        )
        pcb_entries = [d for d in doc_order if d["docType"] == "PCB"]

        for idx, entry in enumerate(sch_entries, start=1):
            img_member = f"IMAGE/{entry['uuid']}.webp"
            if img_member not in names:
                continue
            im = _prepare_print_image(zf.read(img_member), monochrome=monochrome)
            # Skip completely blank sheets (no content after crop)
            if im.width < 120 or im.height < 120:
                continue
            fname = f"sch_{idx}_{_safe_filename(entry['title'] or f'sheet{idx}')}.png"
            out_file = out_dir / fname
            im.save(out_file, format="PNG", optimize=True)
            schematics.append({
                "index": idx,
                "title": entry["title"] or f"Sheet {idx}",
                "file": str(out_file),
                "size": f"{im.width}x{im.height}",
            })

        for idx, entry in enumerate(pcb_entries, start=1):
            img_member = f"IMAGE/{entry['uuid']}.webp"
            if img_member not in names:
                continue
            im = _prepare_print_image(zf.read(img_member), monochrome=monochrome)
            fname = f"pcb_{idx}_{_safe_filename(entry['title'] or 'PCB')}.png"
            out_file = out_dir / fname
            im.save(out_file, format="PNG", optimize=True)
            pcbs.append({
                "index": idx,
                "title": entry["title"] or f"PCB {idx}",
                "file": str(out_file),
                "size": f"{im.width}x{im.height}",
            })

    return {"schematics": schematics, "pcbs": pcbs}


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract official EasyEDA Pro schematic & PCB previews from .epro2.")
    parser.add_argument("--epro2", required=True, help="Path to EasyEDA Pro .epro2 archive")
    parser.add_argument("--out-dir", required=True, help="Output directory for extracted PNGs")
    parser.add_argument("--monochrome", action="store_true", help="Convert extracted images to monochrome grayscale (default keeps original color)")
    args = parser.parse_args()

    res = extract_epro2_images(Path(args.epro2), Path(args.out_dir), monochrome=args.monochrome)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
