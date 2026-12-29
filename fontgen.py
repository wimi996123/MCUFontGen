#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fontgen.py - 用 FreeType 把 TTF/OTF/TTC 字体转换为 1–8bpp 点阵字体.

输出:
  * 依赖 mcu_font.h 的 C99 头文件 (static const 位图/索引 + mfg_font_t 描述符)
  * XFG1 字形详情与位图文件 (.bin) + 配套 binmap.h 索引表

依赖:
  python -m pip install -r requirements.txt
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Sequence

try:
    import freetype
except ImportError:  # pragma: no cover - 依赖缺失时给出可操作提示
    sys.stderr.write("fontgen: PyPI package 'freetype-py' is required. Install it with:\n"
                     "    python -m pip install freetype-py\n")
    raise SystemExit(2)

from mfg.charset import CHARSETS, collect_codepoints, scanned_codepoints
from mfg.output import (build_bin_image, build_header, resolve_header_path,
                        resolve_output_path, write_text)
# Preserve imports used by existing clients of the single-file generator.
from mfg.raster import (BPP_CHOICES, DEFAULT_BPP, DEFAULT_THRESHOLD, MAX_FONT_PIXELS,
                        MIN_FONT_PIXELS, FontBuild, Glyph, pack_glyph_bitmap, render_font)


def _print_missing_warning(missing: Sequence[int], custom: bool) -> None:
    if not missing:
        return
    if custom:
        shown = " ".join("U+%04X" % cp for cp in missing[:16])
        more = "" if len(missing) <= 16 else " ... (%d total)" % len(missing)
        sys.stderr.write("fontgen: warning: %d character(s) not in font: %s%s\n" %
                         (len(missing), shown, more))
    else:
        sys.stderr.write("fontgen: warning: %d requested character(s) not in font were skipped\n" %
                         len(missing))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Convert TTF/OTF/TTC fonts to 1-8 bpp bitmap fonts (C99 or BIN).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python fontgen.py --font NotoSans-Regular.ttf --size 16 --charset alnum --format c -o latin16_alnum.h\n"
            "  python fontgen.py --font SourceHanSansSC-Regular.otf --size 24 --charset cjk --format bin -o fonts/cjk24_cjk.bin\n"
            "  python fontgen.py --font NotoSans-Regular.ttf --size 16 --charset ascii --format c -o out/latin16_ascii.h\n"
            "  python fontgen.py --font \"NotoSans-Regular.ttf\" --size 16 --charset ascii --format bin -o out/latin16.bin\n"
            "  python fontgen.py --font SourceHanSansSC-Regular.otf --size 20 --text \"ABC123中文\" --format c -o out/custom.h\n"
            "\n"
            "Charsets:\n"
            "  alnum  space + 0-9 + A-Z + a-z\n"
            "  ascii  printable ASCII 0x20..0x7E\n"
            "  cjk    printable ASCII + GB2312 level-1 hanzi (3755)\n"
            "  full   all displayable codepoints mapped by the font's Unicode charmap\n"
        ),
    )
    parser.add_argument("--font", required=True, help="TTF/OTF/TTC font file path")
    parser.add_argument("--cell-width", type=int, help="fixed cell width in pixels (requires --cell-height)")
    parser.add_argument("--cell-height", type=int, help="fixed cell height in pixels (requires --cell-width)")
    parser.add_argument("--face-index", type=int, default=0, help="face index inside a TTC file (default: 0)")
    parser.add_argument("--size", type=int, default=16, help="pixel height, 4..512 (default: 16)")
    parser.add_argument("--charset", choices=CHARSETS, default="ascii",
                        help="predefined character set (default: ascii)")
    parser.add_argument("--text", default=None,
                        help="custom text; overrides --charset and exports its unique characters")
    parser.add_argument("--scan", action="append", type=Path, default=[], metavar="PATH",
                        help="add strings from a C/C++ file or directory (repeatable)")
    parser.add_argument("--scan-encoding", choices=("utf-8-sig", "utf-8", "gbk"), default="utf-8-sig",
                        help="source encoding for --scan (default: UTF-8 with optional BOM)")
    parser.add_argument("--format", choices=("c", "bin"), default="c",
                        help="output format: C99 header using mcu_font.h, or BIN + binmap.h (default: c)")
    parser.add_argument("--output", "-o", default=None,
                        help="output file or existing directory (default: <font>_<size>_<charset>.<ext>)")
    parser.add_argument("--header", default=None,
                        help="bin mode only: index header path (default: binmap.h beside the .bin)")
    parser.add_argument("--name", default=None,
                        help="C identifier prefix for arrays/macros (default: output file stem)")
    parser.add_argument("--threshold", type=int, default=DEFAULT_THRESHOLD,
                        help="alpha threshold 1..255 for 1bpp conversion (default: 128)")
    parser.add_argument("--bpp", type=int, choices=BPP_CHOICES, default=DEFAULT_BPP,
                        help="bits per pixel: 1 = monochrome, 2..8 = grayscale (default: 1)")
    parser.add_argument("--version", action="version", version="fontgen 1.2.0")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.size < MIN_FONT_PIXELS or args.size > MAX_FONT_PIXELS:
        parser.error("--size must be in range %d..%d pixels" % (MIN_FONT_PIXELS, MAX_FONT_PIXELS))
    if args.threshold < 1 or args.threshold > 255:
        parser.error("--threshold must be in range 1..255")
    if args.face_index < 0:
        parser.error("--face-index must be >= 0")
    if args.header is not None and args.format != "bin":
        parser.error("--header is only valid with --format bin")

    if (args.cell_width is None) != (args.cell_height is None):
        parser.error("specify both --cell-width and --cell-height")
    if args.cell_width is not None and not (1 <= args.cell_width <= 512 and 1 <= args.cell_height <= 512):
        parser.error("cell dimensions must both be 1..512")
    font_path = Path(args.font)
    if not font_path.is_file():
        parser.error("font file not found: %s" % font_path)

    charset_label = "text" if args.text is not None else args.charset
    scanned = set()
    if args.scan:
        try:
            scanned, count = scanned_codepoints(args.scan, args.scan_encoding)
        except ImportError as exc:
            parser.error(f"{exc}; run python -m pip install -r requirements-scan.txt")
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        print(f"Scan: {count} files, {len(scanned)} unique printable characters before merging")
        charset_label += "_scan"
    font_file = None
    try:
        # 用文件对象打开，避免 FreeType 在 Windows 上无法处理非 ASCII 路径。
        font_file = font_path.open("rb")
        face = freetype.Face(font_file, args.face_index)
        face.set_pixel_sizes(0, args.size)
    except Exception as exc:  # freetype 的异常类型随版本变化, 统一转为可读错误
        if font_file is not None:
            font_file.close()
        sys.stderr.write("fontgen: error: cannot load font %s (face %d): %s\n" %
                         (font_path, args.face_index, exc))
        return 1

    codepoints = collect_codepoints(face, args.charset, args.text)
    if scanned:
        codepoints = sorted(scanned.union(codepoints))
    if not codepoints:
        font_file.close()
        sys.stderr.write("fontgen: error: no characters selected\n")
        return 1
    try:
        build, missing = render_font(face, codepoints, args.size, args.threshold, args.bpp)
    except Exception as exc:
        font_file.close()
        sys.stderr.write("fontgen: error: rendering failed: %s\n" % exc)
        return 1
    font_file.close()
    if not build.glyphs:
        sys.stderr.write("fontgen: error: none of the selected characters exist in this font\n")
        return 1
    _print_missing_warning(missing, args.text is not None)
    if args.cell_width is not None:
        from mfg.fixed import fixed_cells
        try:
            build = fixed_cells(build, args.cell_width, args.cell_height)
        except ValueError as exc:
            parser.error(str(exc))
        charset_label += f"_fixed{build.cell_width}x{build.line_height}"
        print(f"Fixed: {build.cell_width}x{build.line_height}, baseline {build.ascent}, "
              f"{build.glyphs[0].stride * build.line_height} bytes/glyph")

    extension = ".h" if args.format == "c" else ".bin"
    out_path = resolve_output_path(args.output, font_path, args.size, charset_label, extension)
    name = args.name or out_path.stem
    if not re.search(r"[A-Za-z_]", name):
        parser.error("--name must contain at least one ASCII letter or underscore")

    freetype_version = ".".join(str(part) for part in freetype.version())
    source_label = "%s (face %d, size %d px, charset %s)" % (
        font_path.name, args.face_index, args.size, charset_label)

    if args.format == "bin":
        non_bmp = [glyph.codepoint for glyph in build.glyphs if glyph.codepoint > 0xFFFF]
        if non_bmp:
            sys.stderr.write(
                "fontgen: error: bin format uses a 16-bit codepoint index; "
                "%d non-BMP glyph(s) are not supported (first: U+%X). Use --charset cjk/ascii or --format c.\n" %
                (len(non_bmp), non_bmp[0]))
            return 1
        try:
            image = build_bin_image(build)
        except ValueError as exc:
            sys.stderr.write("fontgen: error: %s\n" % exc)
            return 1
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(image)
        header_path = resolve_header_path(args.header, out_path)
        header = build_header(build, name, "bin", out_path.name, source_label,
                             charset_label, freetype_version)
        write_text(header_path, header)
        sys.stdout.write(
            "OK: wrote %s (%d bytes; %s; %d bitmap bytes; %d glyphs)\n"
            "OK: wrote %s (compact uint16 index, %d entries; metrics: line=%d ascent=%d descent=%d)\n" %
            (out_path, len(image), 'raw cells' if build.cell_width else 'XFG1', len(build.bitmap), len(build.glyphs),
             header_path, len(build.glyphs), build.line_height, build.ascent, build.descent)
        )
    else:
        header = build_header(build, name, "c", "", source_label, charset_label, freetype_version)
        write_text(out_path, header)
        sys.stdout.write(
            "OK: wrote %s (%d glyphs, %d bitmap bytes, %d header lines; metrics: line=%d ascent=%d descent=%d)\n" %
            (out_path, len(build.glyphs), len(build.bitmap), header.count("\n"),
             build.line_height, build.ascent, build.descent)
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
