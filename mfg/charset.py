"""Character presets and Unicode selection."""
from __future__ import annotations

import string
from typing import List, TYPE_CHECKING

if TYPE_CHECKING:
    import freetype

USABLE_ASCII_MIN = 0x20
USABLE_ASCII_MAX = 0x7E
CHARSETS = ("alnum", "ascii", "cjk", "full")


def _gb2312_level1_codepoints() -> List[int]:
    """返回 GB2312 一级汉字 (3755 个) 的 Unicode 码点."""
    result: List[int] = []
    for hi in range(0xB0, 0xD8):
        for lo in range(0xA1, 0xFF):
            try:
                ch = bytes((hi, lo)).decode("gb2312")
            except UnicodeDecodeError:
                continue
            result.append(ord(ch))
    return result


def _is_display_codepoint(cp: int) -> bool:
    """排除控制字符、代理区和越界码点."""
    if cp < USABLE_ASCII_MIN or cp > 0x10FFFF:
        return False
    if 0x7F <= cp <= 0x9F:
        return False
    if 0xD800 <= cp <= 0xDFFF:
        return False
    return True


def collect_codepoints(face: "freetype.Face", charset: str, text: str | None) -> List[int]:
    """根据命令行选择生成去重并升序排列的码点列表."""
    if text is not None:
        cps = {ord(ch) for ch in text if _is_display_codepoint(ord(ch))}
        return sorted(cps)

    if charset == "alnum":
        cps = {ord(ch) for ch in (" " + string.ascii_letters + string.digits)}
    elif charset == "ascii":
        cps = set(range(USABLE_ASCII_MIN, USABLE_ASCII_MAX + 1))
    elif charset == "cjk":
        cps = set(range(USABLE_ASCII_MIN, USABLE_ASCII_MAX + 1))
        cps.update(_gb2312_level1_codepoints())
    else:  # full
        cps = set()
        for cp, glyph_index in face.get_chars():
            if glyph_index == 0:
                continue
            if _is_display_codepoint(cp):
                cps.add(cp)
    return sorted(cps)




def scanned_codepoints(paths, encoding):
    from .source_scan import scan_sources

    chars, count = scan_sources(paths, encoding)
    selected = {ord(ch) for ch in chars if _is_display_codepoint(ord(ch))}
    if not selected:
        raise ValueError("no printable string characters found in --scan sources")
    return selected, count
