"""Place packed glyphs in uniform cells without clipping or resampling."""
from dataclasses import replace

from .raster import FontBuild, Glyph


def fixed_cells(build: FontBuild, width: int, height: int) -> FontBuild:
    if not (1 <= width <= 512 and 1 <= height <= 512):
        raise ValueError('cell dimensions must both be 1..512')
    visible = [g for g in build.glyphs if g.width and g.height]
    above = max([0] + [g.top for g in visible])
    below = max([0] + [g.height - g.top for g in visible])
    widest = max((g.width for g in visible), default=0)
    if widest > width or above + below > height:
        raise ValueError(f'cell {width}x{height} too small; need at least {widest}x{above+below} '
                         'at this --size; enlarge the cell or reduce --size')
    baseline = above + (height - above - below) // 2
    stride = (width * build.bpp + 7) // 8
    size = stride * height
    total = size * len(build.glyphs)
    if total > 0xffffffff:
        raise ValueError('fixed bitmap exceeds 32-bit offsets')
    data = bytearray(total)
    glyphs = []
    for i, g in enumerate(build.glyphs):
        glyphs.append(Glyph(g.codepoint, i * size, width, height, 0, baseline, width, stride))
        if not g.width or not g.height:
            continue
        # Center the advance box, preserving punctuation bearings where possible.
        x = min(width - g.width, max(0, (width - g.advance) // 2 + g.left))
        y = baseline - g.top
        bits = g.width * build.bpp
        for row in range(g.height):
            src = g.offset + row * g.stride
            dst = i * size + (y + row) * stride
            packed = int.from_bytes(build.bitmap[src:src+g.stride], 'big')
            pixels = packed >> (8 * g.stride - bits)
            aligned = pixels << (8 * stride - x * build.bpp - bits)
            data[dst:dst+stride] = aligned.to_bytes(stride, 'big')
    return replace(build, glyphs=glyphs, bitmap=bytes(data), cell_width=width,
                   line_height=height, ascent=baseline, descent=height-baseline)
