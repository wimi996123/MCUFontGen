#include "mcu_font.h"
#include <string.h>

/* XFG1 records are little-endian and need not be aligned. */
static uint16_t u16(const uint8_t *p) { return p[0] | ((uint16_t)p[1] << 8); }
static uint32_t u32(const uint8_t *p) { return u16(p) | ((uint32_t)u16(p+2) << 16); }
static int16_t s16(const uint8_t *p) { return (int16_t)((int32_t)(u16(p) ^ 32768u) - 32768); }

static int valid_index(const mfg_font_t *f)
{
    return f && f->p_index && (f->index_format == MFG_INDEX_FULL ||
           f->index_format == MFG_FIXED_ROM ||
           ((f->index_format == MFG_INDEX_U16 || f->index_format == MFG_FIXED_BIN) &&
            f->glyph_count <= 65536u));
}

static uint32_t codepoint_at(const mfg_font_t *f, uint32_t i)
{
    if (f->index_format == MFG_INDEX_FULL) return ((const mfg_glyph_t *)f->p_index)[i].codepoint;
    if (f->index_format == MFG_FIXED_ROM) return ((const uint32_t *)f->p_index)[i];
    return ((const uint16_t *)f->p_index)[i];
}

int mfg_find_index(const mfg_font_t *f, uint32_t cp, uint32_t *index)
{
    if (!valid_index(f) || !index) return MFG_INVALID;
    uint32_t lo = 0, hi = f->glyph_count;
    while (lo < hi) {
        uint32_t i = lo + (hi-lo)/2;
        uint32_t key = codepoint_at(f, i);
        if (key == cp) { *index = i; return MFG_OK; }
        if (key < cp) lo = i+1;
        else hi = i;
    }
    return MFG_MISSING;
}

int mfg_get_glyph(const mfg_font_t *f, uint32_t index, mfg_glyph_t *glyph,
                  uint8_t *dst, size_t capacity)
{
    if (!valid_index(f) || !glyph || index >= f->glyph_count || (!dst && capacity) ||
        f->bpp < 1 || f->bpp > 8) return MFG_INVALID;
    mfg_glyph_t *g = glyph;
    if (f->index_format == MFG_FIXED_ROM || f->index_format == MFG_FIXED_BIN) {
        if (!f->cell_width || !f->line_height || f->cell_width > 512 || f->line_height > 512 ||
            f->ascent > f->line_height || f->bitmap_offset != 0 ||
            (f->index_format == MFG_FIXED_ROM ? !f->p_bitmap : !f->read)) return MFG_INVALID;
        uint16_t stride = (uint16_t)((f->cell_width * f->bpp + 7u) / 8u);
        uint32_t size = (uint32_t)stride * f->line_height;
        if (f->glyph_count > UINT32_MAX / size || size * f->glyph_count != f->bitmap_bytes)
            return MFG_INVALID;
        g->codepoint = codepoint_at(f, index);
        g->offset = index * size;
        g->width = g->advance = f->cell_width;
        g->height = f->line_height;
        g->left = 0;
        g->top = (int16_t)f->ascent;
        g->stride = stride;
    } else if (f->index_format == MFG_INDEX_FULL) {
        if (!f->p_bitmap) return MFG_INVALID;
        *g = ((const mfg_glyph_t *)f->p_index)[index];
    } else {
        /* The generated map supplies the offsets; no file header read per character. */
        if (!f->read || f->bitmap_offset != 32 + 16*f->glyph_count ||
            f->bitmap_bytes > UINT32_MAX - f->bitmap_offset) return MFG_INVALID;
        /* Reuse the caller's record. Decode backwards: each destination follows
         * its wire position by at least the leading 4-byte codepoint field. */
        uint8_t *d = (uint8_t *)g;
        if (f->read(f->p_user, 32 + 16*index, d, 16)) return MFG_IO;
        g->stride = u16(d+14);
        g->advance = u16(d+12);
        g->top = s16(d+10);
        g->left = s16(d+8);
        g->height = u16(d+6);
        g->width = u16(d+4);
        g->offset = u32(d);
        g->codepoint = codepoint_at(f, index);
    }
    uint32_t bytes = (uint32_t)g->stride * g->height;
    if (g->stride != ((uint32_t)g->width*f->bpp+7)/8 || g->offset > f->bitmap_bytes ||
        bytes > f->bitmap_bytes-g->offset) return MFG_INVALID;
    if (!dst || !bytes) return MFG_OK;
    if (bytes > capacity) return MFG_SPACE;
    if (f->index_format == MFG_INDEX_FULL || f->index_format == MFG_FIXED_ROM)
        memcpy(dst, f->p_bitmap+g->offset, bytes);
    else if (f->read(f->p_user, f->bitmap_offset+g->offset, dst, bytes)) return MFG_IO;
    return MFG_OK;
}
