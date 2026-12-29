"""Run with python -m unittest test_bpp (requires GCC and freetype-py)."""
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
import fontgen as fg

ROOT = Path(__file__).resolve().parent


def reference(rows, depth, threshold):
    result = bytearray()
    for row in rows:
        levels = [int(v >= threshold) if depth == 1 else round(v * (2**depth - 1) / 255) for v in row]
        bits = ''.join(format(v, f'0{depth}b') for v in levels)
        result.extend(int(bits[i:i+8].ljust(8, '0'), 2) for i in range(0, len(bits), 8))
    return bytes(result)


class DepthTest(unittest.TestCase):
    def test_rows(self):
        for depth in range(1, 9):
            for width in (1, 3, 7, 8, 9, 17, 257):
                rows = [bytes(i % 256 for i in range(width)), bytes([255])*width]
                for pitch in (width+2, -width-2):
                    data = b''.join(row+b'xx' for row in (rows if pitch > 0 else rows[::-1]))
                    bitmap = SimpleNamespace(width=width, rows=2, pitch=pitch, buffer=data, pixel_mode=2)
                    self.assertEqual(fg.pack_glyph_bitmap(bitmap, 73, depth), reference(rows, depth, 73))
            mono = SimpleNamespace(width=3, rows=1, pitch=1, buffer=b'\xbf', pixel_mode=1)
            self.assertEqual(fg.pack_glyph_bitmap(mono, 128, depth), reference([[255,0,255]], depth, 128))

    def test_c_and_bin(self):
        for depth in range(1, 9):
            with self.subTest(depth=depth), tempfile.TemporaryDirectory() as folder:
                tmp = Path(folder)
                pixels = bytes(range(0, 256, 15))
                raw = SimpleNamespace(width=9, rows=2, pitch=9, buffer=pixels, pixel_mode=2)
                packed = fg.pack_glyph_bitmap(raw, 128, depth)
                expected = reference([pixels[:9], pixels[9:]], depth, 128)
                glyph = fg.Glyph(0x6e29, 0, 9, 2, -1, 2, 10, len(expected)//2)
                build = fg.FontBuild([glyph], packed, 12, 13, 10, 3, 'test', depth)
                for mode, name in [('c', 'rom'), ('bin', 'ext')]:
                    header = fg.build_header(build, name, mode, 'test.bin', 'test', 'custom', 'test')
                    (tmp / (name+'.h')).write_text(header, encoding='utf8')
                (tmp/'test.bin').write_bytes(fg.build_bin_image(build))
                src = tmp/'test.c'
                src.write_text(C_TEST, encoding='utf8')
                exe = tmp/'test.exe'
                subprocess.run(['gcc','-std=c99','-Wall','-Wextra','-Werror','-pedantic',
                                '-I',ROOT,ROOT/'mcu_font.c',src,'-o',exe],check=True)
                subprocess.run([exe], cwd=tmp, check=True)
                self.assertEqual((tmp/'result').read_bytes(), bytes([depth])+expected*2)


C_TEST = r'''
#include <assert.h>
#include <stdio.h>
#include "rom.h"
#include "ext.h"
static int read_bin(void *p, uint32_t off, uint8_t *dst, uint32_t n) {
    return fseek(p, off, SEEK_SET) || fread(dst, 1, n, p) != n;
}
int main(void) {
    FILE *in = fopen("test.bin", "rb"), *out = fopen("result", "wb");
    assert(in && out);
    mfg_font_t ext = EXT_FONT_INIT(read_bin, in);
    const mfg_font_t *fonts[] = { &rom_font, &ext };
    assert(ext.bpp == rom_font.bpp);
    fputc(ext.bpp, out);
    for (int k=0; k<2; k++) {
        uint32_t i;
        uint8_t data[18];
        mfg_glyph_t g;
        assert(mfg_find_index(fonts[k], 0x6e29, &i) == MFG_OK && i == 0);
        assert(mfg_get_glyph(fonts[k], i, &g, data, sizeof data) == MFG_OK);
        assert(g.stride == (9*ext.bpp+7)/8 && g.height == 2);
        fwrite(data, 1, g.stride*g.height, out);
    }
    fclose(in);
    return fclose(out);
}
'''
