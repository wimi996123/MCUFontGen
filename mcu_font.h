#ifndef MCU_FONT_H
#define MCU_FONT_H
#include <stdint.h>
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    uint32_t codepoint, offset; /* offset relative to bitmap area */
    uint16_t width, height;
    int16_t left, top;
    uint16_t advance, stride;
} mfg_glyph_t;

/* Read exactly len bytes relative to the start of the image. 0 = success. */
typedef int (*mfg_read_fn)(void *user, uint32_t offset, uint8_t *dst, uint32_t len);
enum { MFG_INDEX_FULL, MFG_INDEX_U16, MFG_FIXED_ROM, MFG_FIXED_BIN };
typedef struct {
    const void *p_index;
    const uint8_t *p_bitmap;
    mfg_read_fn read;
    void *p_user;
    uint32_t glyph_count, bitmap_bytes, bitmap_offset;
    uint16_t line_height, ascent, descent;
    uint8_t index_format, bpp;
    uint16_t cell_width; /* Fixed modes only: height = line_height, baseline = ascent. */
} mfg_font_t;

enum { MFG_OK = 0, MFG_INVALID = -1, MFG_IO = -2, MFG_MISSING = -3, MFG_SPACE = -4 };

/* Exact match only. No external reads. */
int mfg_find_index(const mfg_font_t *font, uint32_t codepoint, uint32_t *index);
/* Zero-based index. Pass NULL, 0 for metadata only. On MFG_SPACE the metadata
 * is valid and the destination is untouched. Required bytes = stride * height.
 * Keep glyph and dst separate. Discard both on other errors. */
int mfg_get_glyph(const mfg_font_t *font, uint32_t index, mfg_glyph_t *glyph,
                  uint8_t *dst, size_t capacity);
#ifdef __cplusplus
}
#endif
#endif
