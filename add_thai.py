#!/usr/bin/env python3
# Adds Thai dialogue support to zelda3-android (code only, no game data)
import os, sys

SRC = 'app/jni/src/src/messaging.c'
if not os.path.isfile(SRC):
    sys.exit('รันสคริปต์นี้ในโฟลเดอร์ zelda3-android')

NEW = {
'app/jni/src/src/thai.c': r'''#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "thai.h"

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
    FILE *f = fopen("zelda3_thai.sfc", "rb");
    if (!f)
      return false;
    uint8 *rom = (uint8 *)malloc(kRomSize);
    static const uint8 kHook[] = { 0xae, 0xd9, 0x1c, 0xbf, 0x00, 0x12, 0x7f, 0xc9 };
    if (rom && fread(rom, 1, kRomSize, f) == kRomSize &&
        memcmp(rom + kHookOffset, kHook, sizeof(kHook)) == 0)
      g_thai_rom = rom;
    else {
      fprintf(stderr, "zelda3_thai.sfc is not the expected Thai ROM, ignoring it\n");
      free(rom);
    }
    fclose(f);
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
''',
'app/jni/src/src/thai.h': r'''#pragma once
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
''',
}

EDITS = [('#include "assets.h"\n', '#include "assets.h"\n#include "thai.h"\n'), ('  uint8 *dst = messaging_text_buffer;\n  while (src < src_end) {\n    uint8 c = *src++;\n', '  uint8 *dst = messaging_text_buffer;\n  bool thai = false;\n  if ((g_zenv.dialogue_flags & 1) == 0) {\n    size_t thai_size;\n    const uint8 *thai_str = Thai_GetMessage(dialogue_message_index, &thai_size);\n    if (thai_str) {\n      thai = true;\n      src = thai_str, src_end = thai_str + thai_size;\n    }\n  }\n  while (src < src_end) {\n    uint8 c = *src++;\n    if (thai && Thai_IsPrefix(c)) {\n      // Copy both bytes untouched; the second one is a glyph index\n      *dst++ = c;\n      *dst++ = *src++;\n      continue;\n    }\n'), ('      &messaging_text_buffer[dialogue_msg_read_pos + 1]);\n', '      &messaging_text_buffer[dialogue_msg_read_pos + 1]);\n\n  uint8 first = messaging_text_buffer[dialogue_msg_read_pos];\n  if ((g_zenv.dialogue_flags & 1) == 0 && Thai_IsPrefix(first) && Thai_IsActive()) {\n    int glyph = kThaiGlyphFlag | (first - kThaiPrefix) << 7 |\n                (messaging_text_buffer[dialogue_msg_read_pos + 1] & 0x7f);\n    cmd = TEXTCMD_MK(glyph, kTextCmd_IsLetter, 1);\n  }\n'), ('  uint8 width = FindIndexInMemblk(g_zenv.dialogue_font_blk, 1).ptr[c];\n', '  uint8 width;\n  if (c & kThaiGlyphFlag) {\n    int page = (c >> 7) & 3;\n    c &= 0x7f;\n    kFontData = Thai_GetFont(page);\n    width = Thai_GetWidth(page, c);\n  } else {\n    width = FindIndexInMemblk(g_zenv.dialogue_font_blk, 1).ptr[c];\n  }\n')]

text = open(SRC, 'rb').read().decode()
crlf = '\r\n' in text
text = text.replace('\r\n', '\n')
for old, new in EDITS:
    if new in text:
        continue
    if text.count(old) != 1:
        sys.exit('แก้ไม่ได้ (โค้ดไม่ตรง): ' + SRC)
    text = text.replace(old, new)
if crlf:
    text = text.replace('\n', '\r\n')
NEW[SRC] = text

# Keep ROMs and extracted game data out of the public repository
ignore = open('.gitignore').read() if os.path.exists('.gitignore') else ''
missing = [p for p in ('*.sfc', '*.bps', '*.dat') if p not in ignore.split()]
if missing:
    NEW['.gitignore'] = ignore.rstrip('\n') + '\n' + '\n'.join(missing) + '\n'

for path, data in NEW.items():
    open(path, 'wb').write(data.encode())
    print('ok:', path)
print('เสร็จ')
