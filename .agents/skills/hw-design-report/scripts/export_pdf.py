#!/usr/bin/env python3
"""
Enterprise Monochrome IPD/LLD Markdown-to-PDF Exporter (export_pdf.py)
======================================================================
Converts a formal monochrome Hardware Detailed Design Document (.md) —
with embedded images (PNG/SVG) and raw inline SVG diagrams — into an
A4 print-ready enterprise PDF using Microsoft Edge / Chrome headless.

Standard library only (Python 3.8+). Zero external CDN dependencies.
"""

from __future__ import annotations

import argparse
import base64
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import List, Optional


PRINT_CSS = """
@page {
    size: A4;
    margin: 18mm 16mm 18mm 16mm;
    @top-right {
        content: "硬件详细设计说明书（受控文档）";
        font-family: "Microsoft YaHei", "SimSun", sans-serif;
        font-size: 7.5pt;
        color: #555555;
    }
    @bottom-left {
        content: "机密等级：内部公开 | 正式黑白打印版";
        font-family: "Microsoft YaHei", "SimSun", sans-serif;
        font-size: 7.5pt;
        color: #555555;
    }
    @bottom-right {
        content: "第 " counter(page) " 页 / 共 " counter(pages) " 页";
        font-family: "Microsoft YaHei", "SimSun", sans-serif;
        font-size: 7.5pt;
        color: #333333;
    }
}

* {
    box-sizing: border-box;
}

body {
    font-family: "Microsoft YaHei", "SimSun", "Noto Serif SC", sans-serif;
    font-size: 9.5pt;
    line-height: 1.55;
    color: #111111;
    background: #FFFFFF;
    margin: 0;
    padding: 0;
}

h1 {
    font-size: 17pt;
    font-weight: 700;
    color: #000000;
    text-align: center;
    border-bottom: 2px solid #000000;
    padding-bottom: 8px;
    margin-top: 0;
    margin-bottom: 14px;
    letter-spacing: 0.5px;
}

h2 {
    font-size: 12.5pt;
    font-weight: 700;
    color: #000000;
    border-bottom: 1.2px solid #333333;
    padding-bottom: 3px;
    margin-top: 18px;
    margin-bottom: 8px;
    page-break-after: avoid;
    break-after: avoid;
}

h3 {
    font-size: 10.5pt;
    font-weight: 700;
    color: #111111;
    margin-top: 12px;
    margin-bottom: 6px;
    page-break-after: avoid;
    break-after: avoid;
}

p {
    margin: 5px 0 7px 0;
    text-align: justify;
}

ul, ol {
    margin: 4px 0 8px 0;
    padding-left: 20px;
}

li {
    margin: 2.5px 0;
}

code {
    font-family: "Consolas", "Courier New", monospace;
    font-size: 8.5pt;
    background: #F4F4F4;
    border: 0.5px solid #DDDDDD;
    padding: 0.5px 3px;
    border-radius: 2px;
    color: #000000;
}

pre {
    font-family: "Consolas", "Courier New", monospace;
    font-size: 8pt;
    line-height: 1.4;
    background: #F7F7F7;
    border: 1px solid #444444;
    border-left: 3px solid #111111;
    padding: 8px 10px;
    overflow-x: auto;
    white-space: pre-wrap;
    word-break: break-all;
    break-inside: avoid;
    page-break-inside: avoid;
}

pre code {
    background: none;
    border: none;
    padding: 0;
}

blockquote {
    margin: 8px 0;
    padding: 6px 10px;
    background: #F8F8F8;
    border-left: 3px solid #222222;
    color: #222222;
    font-size: 9pt;
    break-inside: avoid;
}

table {
    width: 100%;
    border-collapse: collapse;
    margin: 8px 0 12px 0;
    font-size: 8.4pt;
    line-height: 1.4;
}

thead {
    display: table-header-group;
}

tr {
    break-inside: avoid;
    page-break-inside: avoid;
}

th, td {
    border: 0.8px solid #333333;
    padding: 4.5px 6px;
    vertical-align: top;
    text-align: left;
}

th {
    background: #EFEFEF;
    font-weight: 700;
    color: #000000;
}

hr {
    border: none;
    border-top: 1px solid #666666;
    margin: 12px 0;
}

.figure-block {
    text-align: center;
    margin: 10px 0 12px 0;
    break-inside: avoid;
    page-break-inside: avoid;
}

.figure-block img {
    max-width: 100%;
    height: auto;
    border: 0.8px solid #444444;
    padding: 3px;
    background: #FFFFFF;
}

.figure-caption {
    font-size: 8.5pt;
    color: #333333;
    margin-top: 4px;
    font-weight: 600;
}

.svg-diagram {
    text-align: center;
    margin: 10px 0 12px 0;
    break-inside: avoid;
    page-break-inside: avoid;
}

.svg-diagram svg {
    max-width: 100%;
    height: auto;
}

.page-break {
    page-break-before: always;
    break-before: page;
}

.toc-page {
    padding: 4px 2px;
}

.toc-title {
    font-size: 14pt;
    font-weight: 700;
    text-align: center;
    letter-spacing: 6px;
    color: #000000;
    border-bottom: 1.5px solid #111111;
    padding-bottom: 6px;
    margin: 10px 0 12px 0;
}

.toc-list {
    list-style: none;
    margin: 0;
    padding: 0;
}

.toc-item {
    display: flex;
    align-items: baseline;
    margin: 4px 0;
    font-size: 9.2pt;
    line-height: 1.45;
}

.toc-item.toc-l1 {
    font-weight: 700;
    margin-top: 7px;
    font-size: 9.6pt;
}

.toc-item.toc-l2 {
    padding-left: 18px;
    font-weight: 400;
    font-size: 8.9pt;
    color: #222222;
}

.toc-item a {
    color: inherit;
    text-decoration: none;
    display: flex;
    align-items: baseline;
    width: 100%;
}

.toc-text {
    flex: 0 1 auto;
    padding-right: 6px;
}

.toc-dots {
    flex: 1 1 auto;
    border-bottom: 1px dotted #666666;
    margin: 0 4px;
    position: relative;
    top: -3px;
}

.toc-pno {
    flex: 0 0 auto;
    font-family: "Consolas", "Courier New", monospace;
    font-size: 8.8pt;
    padding-left: 4px;
    min-width: 22px;
    text-align: right;
}
"""


def _embed_image_data_uri(img_path: Path) -> str:
    if not img_path.exists():
        return ""
    ext = img_path.suffix.lower()
    mime = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".svg": "image/svg+xml",
        ".webp": "image/webp",
    }.get(ext, "application/octet-stream")
    b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _format_inline(text: str, base_dir: Path) -> str:
    # Preserve inline code spans first
    code_tokens: List[str] = []

    def _repl_code(m: re.Match[str]) -> str:
        code_tokens.append(f"<code>{html.escape(m.group(1))}</code>")
        return f"\x00CODE{len(code_tokens)-1}\x00"

    text = re.sub(r"`([^`]+)`", _repl_code, text)
    text = html.escape(text)
    # Bold & Italic
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", text)
    # Markdown links [text](url)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", text)
    # Restore code tokens
    for idx, tok in enumerate(code_tokens):
        text = text.replace(f"\x00CODE{idx}\x00", tok)
    return text


def md_to_html(md_text: str, base_dir: Path, title: str) -> tuple[str, List[tuple[int, str]]]:
    lines = md_text.splitlines()
    out: List[str] = []
    headings: List[tuple[int, str]] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        # Pass through raw HTML blocks (<div ...> ... </div> or <svg ...> ... </svg>) with proper nesting depth
        if stripped.startswith("<div") or stripped.startswith("<svg"):
            tag = "svg" if stripped.startswith("<svg") else "div"
            open_re = re.compile(rf"<{tag}\b[^>]*>", re.IGNORECASE)
            close_re = re.compile(rf"</{tag}>", re.IGNORECASE)
            block_lines: List[str] = []
            depth = 0
            while i < n:
                cur = lines[i]
                block_lines.append(cur)
                depth += len(open_re.findall(cur)) - len(close_re.findall(cur))
                i += 1
                if depth <= 0:
                    break
            out.append("\n".join(block_lines))
            continue

        # Fenced code block
        if stripped.startswith("```"):
            i += 1
            code_lines: List[str] = []
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1  # skip closing fence
            out.append(f"<pre><code>{html.escape(chr(10).join(code_lines))}</code></pre>")
            continue

        # Blank line
        if not stripped:
            i += 1
            continue

        # Horizontal rule
        if re.match(r"^[-*_]{3,}$", stripped):
            out.append("<hr/>")
            i += 1
            continue

        # Headings
        hm = re.match(r"^(#{1,3})\s+(.*)$", stripped)
        if hm:
            lvl = len(hm.group(1))
            raw_title = hm.group(2).strip()
            plain_title = re.sub(r"`([^`]+)`", r"\1", raw_title)
            plain_title = re.sub(r"\*\*([^*]+)\*\*", r"\1", plain_title)
            hid = f"sec-{len(headings) + 1}"
            headings.append((lvl, plain_title, hid))
            out.append(f'<h{lvl} id="{hid}">{_format_inline(raw_title, base_dir)}</h{lvl}>')
            i += 1
            continue

        # Standalone image ![caption](path)
        im = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)$", stripped)
        if im:
            caption = im.group(1).strip()
            rel_path = im.group(2).strip()
            img_file = (base_dir / rel_path).resolve() if not Path(rel_path).is_absolute() else Path(rel_path)
            uri = _embed_image_data_uri(img_file)
            if uri:
                cap_html = f'<div class="figure-caption">{html.escape(caption)}</div>' if caption else ""
                out.append(f'<div class="figure-block"><img src="{uri}" alt="{html.escape(caption)}"/>{cap_html}</div>')
            else:
                out.append(f"<p>[Missing Image: {html.escape(rel_path)}]</p>")
            i += 1
            continue

        # Blockquote
        if stripped.startswith(">"):
            q_lines: List[str] = []
            while i < n and lines[i].strip().startswith(">"):
                q_lines.append(lines[i].strip().lstrip(">").strip())
                i += 1
            out.append(f"<blockquote>{'<br/>'.join(_format_inline(q, base_dir) for q in q_lines)}</blockquote>")
            continue

        # Markdown Table
        if "|" in stripped and i + 1 < n and re.match(r"^\|?[\s:\-|]+\|?$", lines[i + 1].strip()):
            header_cells = [c.strip() for c in stripped.strip("|").split("|")]
            i += 2  # skip header + separator
            body_rows: List[List[str]] = []
            while i < n and "|" in lines[i].strip() and lines[i].strip():
                row_cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                body_rows.append(row_cells)
                i += 1
            t_html = ["<table><thead><tr>"]
            for hc in header_cells:
                t_html.append(f"<th>{_format_inline(hc, base_dir)}</th>")
            t_html.append("</tr></thead><tbody>")
            for row in body_rows:
                t_html.append("<tr>")
                for c_idx in range(len(header_cells)):
                    val = row[c_idx] if c_idx < len(row) else ""
                    t_html.append(f"<td>{_format_inline(val, base_dir)}</td>")
                t_html.append("</tr>")
            t_html.append("</tbody></table>")
            out.append("".join(t_html))
            continue

        # Unordered list
        if re.match(r"^[-*+]\s+", stripped):
            out.append("<ul>")
            while i < n and re.match(r"^[-*+]\s+", lines[i].strip()):
                item = re.sub(r"^[-*+]\s+", "", lines[i].strip())
                out.append(f"<li>{_format_inline(item, base_dir)}</li>")
                i += 1
            out.append("</ul>")
            continue

        # Ordered list
        if re.match(r"^\d+\.\s+", stripped):
            out.append("<ol>")
            while i < n and re.match(r"^\d+\.\s+", lines[i].strip()):
                item = re.sub(r"^\d+\.\s+", "", lines[i].strip())
                out.append(f"<li>{_format_inline(item, base_dir)}</li>")
                i += 1
            out.append("</ol>")
            continue

        # Paragraph
        p_lines: List[str] = [stripped]
        i += 1
        while (
            i < n
            and lines[i].strip()
            and not lines[i].strip().startswith(("#", "```", ">", "<div", "<svg", "!["))
            and not re.match(r"^([-*+]|\d+\.)\s+", lines[i].strip())
            and not re.match(r"^[-*_]{3,}$", lines[i].strip())
        ):
            if "|" in lines[i] and i + 1 < n and re.match(r"^\|?[\s:\-|]+\|?$", lines[i + 1].strip()):
                break
            p_lines.append(lines[i].strip())
            i += 1
        out.append(f"<p>{_format_inline(' '.join(p_lines), base_dir)}</p>")

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<title>{html.escape(title)}</title>
<style>{PRINT_CSS}</style>
</head>
<body>
{chr(10).join(out)}
</body>
</html>
"""
    return html_doc, headings


def _build_toc_html(
    doc_title: str,
    headings: List[tuple[int, str, str]],
    page_map: Optional[dict[str, int]] = None,
) -> str:
    page_map = page_map or {}
    min_lvl = min((lvl for lvl, _, _ in headings), default=1)
    h1_count = sum(1 for lvl, _, _ in headings if lvl == 1)
    shift = 1 if (min_lvl == 1 and h1_count == 1 and len(headings) > 1) else (min_lvl - 1)

    rows: List[str] = []
    for lvl, text, hid in headings:
        if shift == 1 and lvl == 1:
            continue
        toc_lvl = max(1, min(2, lvl - shift))
        pno = str(page_map.get(hid, "00"))
        rows.append(
            f'<li class="toc-item toc-l{toc_lvl}">'
            f'<a href="#{hid}">'
            f'<span class="toc-text">{html.escape(text)}</span>'
            f'<span class="toc-dots"></span>'
            f'<span class="toc-pno">{pno}</span>'
            f"</a></li>"
        )
    return (
        f'<div class="toc-page">'
        f'<h1>{html.escape(doc_title)}</h1>'
        f'<div class="toc-title">目 录</div>'
        f'<ul class="toc-list">{chr(10).join(rows)}</ul>'
        f'</div><div class="page-break"></div>'
    )


def _locate_headings_in_pdf(
    pdf_path: Path,
    headings: List[tuple[int, str, str]],
    start_page_idx: int = 0,
) -> tuple[dict[str, int], List[list]]:
    """Locate each heading's exact page and Y coordinate using PyMuPDF."""
    try:
        import pymupdf  # type: ignore
    except ImportError:
        try:
            import fitz as pymupdf  # type: ignore
        except ImportError:
            return {}, []

    doc = pymupdf.open(str(pdf_path))
    page_map: dict[str, int] = {}
    toc: List[list] = []
    search_start_page = min(start_page_idx, max(0, len(doc) - 1))

    min_lvl = min((lvl for lvl, _, _ in headings), default=1)
    h1_count = sum(1 for lvl, _, _ in headings if lvl == 1)
    shift = 1 if (min_lvl == 1 and h1_count == 1 and len(headings) > 1) else (min_lvl - 1)

    for lvl, text, hid in headings:
        if shift == 1 and lvl == 1:
            continue
        toc_lvl = max(1, lvl - shift)
        if toc and toc_lvl > toc[-1][0] + 1:
            toc_lvl = toc[-1][0] + 1
        if not toc:
            toc_lvl = 1

        found_page = search_start_page + 1
        found_y: Optional[float] = None
        query_short = text[:24].strip()
        for pno in range(search_start_page, len(doc)):
            page = doc[pno]
            rects = page.search_for(text) or page.search_for(query_short)
            if rects:
                found_page = pno + 1
                found_y = max(0.0, rects[0].y0 - 8.0)
                search_start_page = pno
                break

        page_map[hid] = found_page
        if found_y is not None:
            toc.append([toc_lvl, text, found_page, found_y])
        else:
            toc.append([toc_lvl, text, found_page])

    doc.close()
    return page_map, toc


def _inject_pdf_bookmarks(pdf_path: Path, toc: List[list]) -> int:
    if not toc:
        return 0
    try:
        import pymupdf  # type: ignore
    except ImportError:
        try:
            import fitz as pymupdf  # type: ignore
        except ImportError:
            return 0

    doc = pymupdf.open(str(pdf_path))
    doc.set_toc(toc)
    tmp_path = pdf_path.with_suffix(".toc_tmp.pdf")
    doc.save(str(tmp_path), garbage=3, deflate=True)
    doc.close()
    tmp_path.replace(pdf_path)
    return len(toc)


def find_browser() -> Optional[str]:
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for c in candidates:
        if Path(c).exists():
            return c
    for name in ("msedge", "chrome", "chromium", "google-chrome"):
        found = shutil.which(name)
        if found:
            return found
    return None


def _render_html_to_pdf(browser: str, html_str: str, html_path: Path, pdf_path: Path) -> None:
    html_path.write_text(html_str, encoding="utf-8")
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    file_url = html_path.resolve().as_uri()
    cmd = [
        browser,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--no-pdf-header-footer",
        "--generate-pdf-document-outline",
        f"--print-to-pdf={str(pdf_path.resolve())}",
        file_url,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not pdf_path.exists():
        raise RuntimeError(f"PDF export failed (rc={proc.returncode}): {proc.stderr}")


def export_pdf(md_path: Path, pdf_path: Path, keep_html: bool = False, with_toc: bool = True) -> None:
    browser = find_browser()
    if not browser:
        raise RuntimeError("Neither Microsoft Edge nor Google Chrome was found for headless PDF rendering.")

    md_text = md_path.read_text(encoding="utf-8")
    body_html, headings = md_to_html(md_text, md_path.parent, md_path.stem)
    doc_title = next((t for lvl, t, _ in headings if lvl == 1), md_path.stem)

    html_path = pdf_path.with_suffix(".html") if keep_html else Path(tempfile.gettempdir()) / f"{md_path.stem}_report.html"

    if with_toc and headings:
        # Pass 1: render with placeholder TOC page on Page 1 to measure exact heading page numbers
        toc_placeholder = _build_toc_html(doc_title, headings, None)
        pass1_html = body_html.replace("<body>", f"<body>\n{toc_placeholder}", 1)
        _render_html_to_pdf(browser, pass1_html, html_path, pdf_path)

        # Skip Page 1 (index 0) when locating body headings so TOC text itself isn't matched
        page_map, _ = _locate_headings_in_pdf(pdf_path, headings, start_page_idx=1)

        # Pass 2: render final PDF with exact page numbers in clickable TOC page
        toc_final = _build_toc_html(doc_title, headings, page_map)
        pass2_html = body_html.replace("<body>", f"<body>\n{toc_final}", 1)
        _render_html_to_pdf(browser, pass2_html, html_path, pdf_path)

        _, final_toc = _locate_headings_in_pdf(pdf_path, headings, start_page_idx=1)
        # Prepend TOC page itself as top-level bookmark
        full_toc = [[1, "目 录", 1, 0.0]] + final_toc
        bm_count = _inject_pdf_bookmarks(pdf_path, full_toc)
        if bm_count:
            print(f"[OK] Generated clickable Page-1 TOC + {bm_count} sidebar bookmarks (/Outlines)")
    else:
        _render_html_to_pdf(browser, body_html, html_path, pdf_path)
        _, final_toc = _locate_headings_in_pdf(pdf_path, headings, start_page_idx=0)
        bm_count = _inject_pdf_bookmarks(pdf_path, final_toc)
        if bm_count:
            print(f"[OK] Injected {bm_count} sidebar bookmarks (/Outlines)")

    if not keep_html and html_path.exists():
        try:
            html_path.unlink()
        except OSError:
            pass


def main() -> int:
    parser = argparse.ArgumentParser(description="Export formal monochrome IPD/LLD Markdown report to A4 PDF.")
    parser.add_argument("--input", "-i", required=True, help="Input Markdown file path")
    parser.add_argument("--output", "-o", required=True, help="Output PDF file path")
    parser.add_argument("--keep-html", action="store_true", help="Also keep intermediate HTML file")
    parser.add_argument("--no-toc", action="store_true", help="Disable clickable Page-1 printable TOC page")
    args = parser.parse_args()

    export_pdf(Path(args.input), Path(args.output), keep_html=args.keep_html, with_toc=not args.no_toc)
    out = Path(args.output)
    print(f"[OK] Exported PDF: {out} ({out.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
