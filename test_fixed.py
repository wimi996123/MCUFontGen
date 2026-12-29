import subprocess
import tempfile
import unittest
from pathlib import Path

from mfg.fixed import fixed_cells
from mfg.output import build_bin_image, build_header
from mfg.raster import FontBuild, Glyph

ROOT = Path(__file__).resolve().parent


def sample(depth):
    stride = (3 * depth + 7) // 8
    row = ('1'*depth + '0'*depth + '1'*depth).ljust(stride*8, '0')
    return FontBuild([Glyph(32, 0, 0, 0, 0, 0, 2, 0),
                      Glyph(0x6e29, 0, 3, 2, 0, 1, 3, stride)],
                     int(row, 2).to_bytes(stride, 'big')*2, 8, 9, 7, 2, 'fixture', depth)


class FixedTest(unittest.TestCase):
    def test_reject_clipping(self):
        for dims in [(2, 4), (9, 1), (0, 1), (513, 2)]:
            with self.assertRaises(ValueError):
                fixed_cells(sample(1), *dims)

    def test_cells(self):
        for depth in range(1, 9):
            with self.subTest(depth=depth), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                b = fixed_cells(sample(depth), 9, 4)
                stride = (9*depth+7)//8
                bits = ''.join(str(x)*depth for x in (0,0,0,1,0,1,0,0,0))
                row = int(bits.ljust(stride*8, '0'), 2).to_bytes(stride, 'big')
                expected = bytes(5*stride) + row*2 + bytes(stride)
                self.assertEqual(build_bin_image(b), expected)
                (root/'cells.bin').write_bytes(expected)
                for name, mode in [('rom', 'c'), ('ext', 'bin')]:
                    header = build_header(b, name, mode, 'cells.bin', 'test', 'custom', 'test')
                    (root/(name+'.h')).write_text(header, encoding='utf8')
                (root/'probe.c').write_text(PROBE, encoding='utf8')
                subprocess.run(['gcc', '-std=c99', '-Os', '-Wall', '-Wextra', '-Werror', '-pedantic',
                                '-I', str(ROOT), str(ROOT/'mcu_font.c'), 'probe.c', '-o', 'probe.exe'],
                               cwd=root, check=True)
                subprocess.run([str(root/'probe.exe')], cwd=root, check=True)


PROBE = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "rom.h"
#include "ext.h"
static unsigned calls;
static int read_cell(void *ctx, uint32_t off, uint8_t *dst, uint32_t len) {
    ++calls;
    assert(off == EXT_GLYPH_BYTES && len == EXT_GLYPH_BYTES);
    return !ctx || fseek(ctx, off, SEEK_SET) || fread(dst, 1, len, ctx) != len;
}
int main(void) {
    FILE *fp = fopen("cells.bin", "rb"); assert(fp);
    mfg_font_t ext = EXT_FONT_INIT(read_cell, fp);
    mfg_glyph_t g; uint32_t i;
    uint8_t a[ROM_GLYPH_BYTES], b[EXT_GLYPH_BYTES];
    assert(!mfg_find_index(&ext, 0x6e29, &i) && i==1);
    assert(!mfg_find_index(&rom_font, 0x6e29, &i) && i==1);
    assert(!mfg_get_glyph(&ext, i, &g, NULL, 0));
    assert(g.offset==sizeof b && g.advance==9 && g.top==2 && g.width==9 && g.height==4);
    assert(mfg_get_glyph(&ext, i, &g, b, sizeof b-1)==MFG_SPACE && !calls);
    assert(!mfg_get_glyph(&ext, i, &g, b, sizeof b) && calls==1);
    assert(!mfg_get_glyph(&rom_font, i, &g, a, sizeof a) && !memcmp(a,b,sizeof a));
    assert(mfg_get_glyph(&ext, 2, &g, b, sizeof b)==MFG_INVALID);
    ext.bitmap_bytes--; assert(mfg_get_glyph(&ext,i,&g,b,sizeof b)==MFG_INVALID && calls==1);
    ext.bitmap_bytes++; ext.p_user=NULL; assert(mfg_get_glyph(&ext,i,&g,b,sizeof b)==MFG_IO);
    return fclose(fp);
}
'''
