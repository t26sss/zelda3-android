#pragma once
#include "types.h"

// Thai dialogue, read at run time from the user's own patched ROM
// (zelda3_thai.sfc). No game data is stored in this repository.
enum {
  kThaiGlyphFlag = 0x200,  // marks a Thai glyph code: flag | page << 7 | index
  kThaiPrefix = 0x63,      // 0x63..0x66 select font page 0..3
};

bool Thai_IsActive(void);
const uint8 *Thai_GetMessage(uint32 index, size_t *size);
const uint8 *Thai_GetFont(int page);
uint8 Thai_GetWidth(int page, int index);

static inline bool Thai_IsPrefix(uint8 c) {
  return (uint8)(c - kThaiPrefix) < 4;
}
