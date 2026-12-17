#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "thai.h"
#include "util.h"

// LoROM layout of the Thai patch: banks $A0-$A3 are the second megabyte
enum {
  kRomSize = 0x200000,
  kFontOffset = 0x100000,     // $A0:8000, one bank per page
  kWidthOffset = 0x101000,    // $A0:9000, 256 bytes per page
  kPointerOffset = 0x102000,  // $A0:A000, 3 bytes per message
  kHookOffset = 0x107000,     // $A0:F000, patch code (used to identify the ROM)
  kMessageCount = 397,
};

static uint8 *g_thai_rom;

static size_t RomOffset(uint32 addr) {
  return ((addr >> 16) & 0x7f) * 0x8000 + (addr & 0x7fff);
}

bool Thai_IsActive(void) {
  static bool tried;
  if (!tried) {
    tried = true;
    // ReadWholeFile looks in the game's data folder; a plain fopen() would not,
    // because the working directory is never changed on Android
    size_t size = 0;
    uint8 *rom = ReadWholeFile("zelda3_thai.sfc", &size);
    if (!rom)
      return false;
    static const uint8 kHook[] = { 0xae, 0xd9, 0x1c, 0xbf, 0x00, 0x12, 0x7f, 0xc9 };
    if (size == kRomSize && memcmp(rom + kHookOffset, kHook, sizeof(kHook)) == 0) {
      g_thai_rom = rom;
    } else {
      fprintf(stderr, "zelda3_thai.sfc is not the expected Thai ROM, ignoring it\n");
      free(rom);
    }
  }
  return g_thai_rom != NULL;
}

// Returns the message without its 0x7f terminator, or NULL to use English
const uint8 *Thai_GetMessage(uint32 index, size_t *size) {
  if (!Thai_IsActive() || index >= kMessageCount)
    return NULL;
  const uint8 *p = g_thai_rom + kPointerOffset + index * 3;
  size_t start = RomOffset(p[0] | p[1] << 8 | p[2] << 16), i = start;
  if (start < kFontOffset)
    return NULL;
  while (i < kRomSize && g_thai_rom[i] != 0x7f) {
    uint8 c = g_thai_rom[i];
    // Skip over arguments so that they are not mistaken for the terminator
    bool has_arg = Thai_IsPrefix(c) || (c >= 0x6b && c <= 0x6e) || (c >= 0x77 && c <= 0x7a);
    i += has_arg ? 2 : 1;
  }
  if (i >= kRomSize)
    return NULL;
  *size = i - start;
  return g_thai_rom + start;
}

const uint8 *Thai_GetFont(int page) {
  return g_thai_rom + kFontOffset + page * 0x8000;
}

uint8 Thai_GetWidth(int page, int index) {
  return g_thai_rom[kWidthOffset + page * 0x100 + index];
}
