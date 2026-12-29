"""FreeType rasterization, packed rows and glyph data."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Tuple

import freetype

MAX_FONT_PIXELS = 512
MIN_FONT_PIXELS = 4
DEFAULT_THRESHOLD = 128
DEFAULT_BPP = 1
BPP_CHOICES = tuple(range(1, 9))


@dataclass
class Glyph:
    """一个已光栅化字符的索引项."""

    codepoint: int
    offset: int
    width: int
    height: int
    left: int
    top: int
    advance: int
    stride: int


@dataclass
class FontBuild:
    """一次光栅化的全部结果."""

    glyphs: List[Glyph]
    bitmap: bytes
    pixel_size: int
    line_height: int
    ascent: int
    descent: int
    face_label: str
    bpp: int = DEFAULT_BPP
    cell_width: int = 0  # zero = variable metrics; fixed height uses line_height


def _decode_name(value: object) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value or "")


def pack_glyph_bitmap(bitmap: object, threshold: int, bpp: int = DEFAULT_BPP) -> bytes:
    """单色按阈值取样，其余位深按最近灰度级量化。"""
    if bpp not in BPP_CHOICES:
        raise ValueError("bpp must be 1..8")
    maximum = (1 << bpp) - 1
    width = int(bitmap.width)
    rows = int(bitmap.rows)
    if width <= 0 or rows <= 0:
        return b""
    stride = (width * bpp + 7) // 8
    out = bytearray(stride * rows)
    buffer = bitmap.buffer
    if buffer is None:
        return bytes(out)
    raw = bytes(buffer)
    pitch = int(bitmap.pitch)
    pixel_mode = int(getattr(bitmap, "pixel_mode", 2))
    mode_mono = int(getattr(freetype, "FT_PIXEL_MODE_MONO", 1))
    mode_gray = int(getattr(freetype, "FT_PIXEL_MODE_GRAY", 2))
    if pixel_mode not in (mode_mono, mode_gray):
        raise ValueError("unsupported FreeType pixel mode: %d" % pixel_mode)
    for y in range(rows):
        if pitch >= 0:
            row_start = y * pitch
        else:
            row_start = (rows - 1 - y) * (-pitch)
        base = y * stride
        if bpp == 8 and pixel_mode == mode_gray:
            out[base:base+width] = raw[row_start:row_start+width]
            continue
        for x in range(width):
            if pixel_mode == mode_mono:
                bit = (raw[row_start + x // 8] >> (7 - x % 8)) & 1
                level = bit * maximum
            else:
                value = raw[row_start + x]
                level = int(value >= threshold) if bpp == 1 else (value * maximum + 127) // 255
            byte, used = divmod(x * bpp, 8)
            shift = 8 - used - bpp
            if shift >= 0:
                out[base + byte] |= level << shift
            else:
                # 高位填完当前字节，剩余低位从下一字节的最高位开始。
                out[base + byte] |= level >> -shift
                out[base + byte + 1] = (level << (8 + shift)) & 0xff
    return bytes(out)


def render_font(face: "freetype.Face", codepoints: Iterable[int], pixel_size: int,
                threshold: int, bpp: int = DEFAULT_BPP) -> Tuple[FontBuild, List[int]]:
    """光栅化字符, 返回构建结果和字体中不存在的码点列表."""
    glyphs: List[Glyph] = []
    blob = bytearray()
    missing: List[int] = []
    load_flags = int(freetype.FT_LOAD_RENDER)
    if bpp > 1:
        # 多级灰度优先走轮廓抗锯齿渲染; 内嵌点阵只有 1bpp, 会丢掉灰阶。
        load_flags |= int(getattr(freetype, "FT_LOAD_NO_BITMAP", 8))

    for cp in codepoints:
        if face.get_char_index(cp) == 0:
            missing.append(cp)
            continue
        face.load_char(cp, load_flags)
        slot = face.glyph
        bitmap = slot.bitmap
        width = int(bitmap.width)
        rows = int(bitmap.rows)
        if width > 0xFFFF or rows > 0xFFFF:
            raise ValueError("glyph bitmap is unexpectedly large: U+%04X" % cp)
        bits = pack_glyph_bitmap(bitmap, threshold, bpp)
        offset = len(blob)
        blob.extend(bits)
        left = int(slot.bitmap_left)
        top = int(slot.bitmap_top)
        if left < -32768 or left > 32767 or top < -32768 or top > 32767:
            raise ValueError("glyph bearing out of int16 range: U+%04X" % cp)
        advance = (int(slot.advance.x) + 32) >> 6
        advance = max(0, min(0xFFFF, advance))
        glyphs.append(Glyph(cp, offset, width, rows, left, top, advance, (width * bpp + 7) // 8))

    def metric(value: int) -> int:
        return (int(value) + 32) >> 6

    family = _decode_name(getattr(face, "family_name", b""))
    style = _decode_name(getattr(face, "style_name", b""))
    label = " ".join(part for part in (family, style) if part)
    build = FontBuild(
        glyphs=glyphs,
        bitmap=bytes(blob),
        pixel_size=pixel_size,
        line_height=metric(face.size.height),
        ascent=metric(face.size.ascender),
        descent=metric(-face.size.descender),
        face_label=label or "font",
        bpp=bpp,
    )
    return build, missing
