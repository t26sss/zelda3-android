#!/usr/bin/env python3
# Adds an always-on overworld minimap centred on the player
import os, sys

SRC = 'app/jni/src/src/zelda_rtl.c'
if not os.path.isfile(SRC):
    sys.exit('รันสคริปต์นี้ในโฟลเดอร์ zelda3-android')

NEW = {
'app/jni/src/src/minimap.c': r'''#include "minimap.h"
#include "zelda_rtl.h"
#include "variables.h"
#include "assets.h"
#include "snes/ppu.h"

enum {
  kMapSize = 52,    // on-screen size in game pixels; one of them covers 16 world pixels
  kMapRight = 6,    // distance from the right edge
  kMapTop = 50,     // below the R button
};

// The world map is a 64x64 tile plane (512x512 pixels). The world itself sits in
// the middle 32x32 tiles, with clouds around it.
static uint32 WorldMapColor(int x, int y, bool dark) {
  int tx = x >> 3, ty = y >> 3;
  uint8 tile;
  if (dark && tx >= 16 && tx < 48 && ty >= 16 && ty < 48) {
    tile = kDarkOverworldTilemap[(ty - 16) * 32 + tx - 16];
  } else {
    // Stored as four 32x32 quadrants
    int quadrant = (ty >= 32) * 2 + (tx >= 32);
    tile = kLightOverworldTilemap[quadrant * 1024 + (ty & 31) * 32 + (tx & 31)];
  }
  uint8 pixel = kOverworldMapGfx[tile * 64 + (y & 7) * 8 + (x & 7)];
  uint16 c = kOverworldMapPaletteData[(dark ? 0x80 : 0) + (pixel & 0x7f)];
  int r = c & 31, g = (c >> 5) & 31, b = (c >> 10) & 31;
  return (r << 3 | r >> 2) << 16 | (g << 3 | g >> 2) << 8 | (b << 3 | b >> 2);
}

// Scale a color by the screen brightness so that the map fades with the game
static uint32 Fade(uint32 c, int brightness) {
  int r = (c >> 16 & 0xff) * brightness / 15;
  int g = (c >> 8 & 0xff) * brightness / 15;
  int b = (c & 0xff) * brightness / 15;
  return r << 16 | g << 8 | b;
}

void Minimap_Draw(uint8 *pixels, size_t pitch, uint32 render_flags) {
  // Outdoors only, including while a dialogue box is open
  bool walking = main_module_index == 9;
  bool talking = main_module_index == 14 && submodule_index == 2 && saved_module_for_menu == 9;
  if (!(walking || talking) || player_is_indoors || overworld_screen_index >= 0x80)
    return;
  int brightness = INIDISP_copy & 15;
  if ((INIDISP_copy & 0x80) || !brightness || g_zenv.ppu->mode == 7)
    return;

  int width = 256 + g_zenv.ppu->extraLeftRight * 2;
  int left = width - kMapRight - kMapSize;
  bool dark = (overworld_screen_index & 0x40) != 0;
  // Map pixel under the player
  int cx = (link_x_coord >> 4) + 128, cy = (link_y_coord >> 4) + 128;

  for (int y = -1; y <= kMapSize; y++) {
    uint32 *dst = (uint32 *)(pixels + (kMapTop + y) * pitch) + left;
    for (int x = -1; x <= kMapSize; x++) {
      int dx = x - kMapSize / 2, dy = y - kMapSize / 2;
      uint32 color;
      if (x < 0 || y < 0 || x == kMapSize || y == kMapSize)
        color = 0xd0d0d0;  // frame
      else if (dx >= -1 && dx <= 1 && dy >= -1 && dy <= 1)
        color = (frame_counter & 0x10) ? 0xffffff : 0xff2020;  // player
      else
        color = WorldMapColor((cx + dx) & 511, (cy + dy) & 511, dark);
      dst[x] = Fade(color, brightness);
    }
  }
}
''',
'app/jni/src/src/minimap.h': r'''#pragma once
#include "types.h"

// Always-on overworld minimap, drawn over the finished frame.
void Minimap_Draw(uint8 *pixels, size_t pitch, uint32 render_flags);
''',
}

EDITS = [
    ('#include "overworld.h"\n', '#include "overworld.h"\n#include "minimap.h"\n'),
    ('  OwNeighbor_Restore();\n}\n',
     '  OwNeighbor_Restore();\n  Minimap_Draw(pixel_buffer, pitch, render_flags);\n}\n'),
]

text = open(SRC, 'rb').read().decode()
crlf = '\r\n' in text
text = text.replace('\r\n', '\n')
for old, new in EDITS:
    if new not in text:
        if text.count(old) != 1:
            sys.exit('แก้ไม่ได้ (โค้ดไม่ตรง): ' + SRC)
        text = text.replace(old, new)
NEW[SRC] = text.replace('\n', '\r\n') if crlf else text

for path, data in NEW.items():
    open(path, 'wb').write(data.encode())
    print('ok:', path)
print('เสร็จ')
