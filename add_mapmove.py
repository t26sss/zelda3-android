#!/usr/bin/env python3
# Movable minimap, and no neighbouring rooms inside houses and caves
import os, sys

J = 'app/src/main/java/com/dishii/zelda3/TouchControls.java'
Z = 'app/jni/src/src/zelda_rtl.c'
M = 'app/jni/src/src/minimap.c'
if not os.path.isfile(M):
    sys.exit('รันสคริปต์นี้ในโฟลเดอร์ zelda3-android (ต้องรัน add_minimap.py ก่อน)')

MINIMAP = r'''#include "minimap.h"
#include "zelda_rtl.h"
#include "variables.h"
#include "assets.h"
#include "snes/ppu.h"

// Placement chosen in the button editor, as fractions of the screen. One minimap
// pixel covers 16 world pixels, so a bigger minimap shows a bigger area.
static volatile float g_map_fx = 0.896f, g_map_fy = 0.339f;  // centre
static volatile float g_map_size = 0.24f;                    // of the screen height
static volatile float g_view_aspect = 2.167f;                // screen width / height

#ifdef __ANDROID__
#include <jni.h>
JNIEXPORT void JNICALL Java_com_dishii_zelda3_TouchControls_nativeSetMinimap(
    JNIEnv *env, jclass cls, jfloat fx, jfloat fy, jfloat size, jfloat aspect) {
  g_map_fx = fx, g_map_fy = fy, g_map_size = size, g_view_aspect = aspect;
}
#endif

static int Clamp(int v, int lo, int hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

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
  int height = render_flags & kPpuRenderFlags_Height240 ? 240 : 224;
  // Convert screen fractions to game pixels. The picture is scaled to fit the
  // screen and centred. Lengths here are in units of the screen height.
  float view = g_view_aspect;
  float scale = view / width < 1.0f / height ? view / width : 1.0f / height;
  int size = Clamp((int)(g_map_size / scale), 24, 120);
  float cx_px = (g_map_fx * view - (view - width * scale) / 2) / scale;
  float cy_px = (g_map_fy - (1.0f - height * scale) / 2) / scale;
  int left = Clamp((int)cx_px - size / 2, 1, width - size - 1);
  int top = Clamp((int)cy_px - size / 2, 1, height - size - 1);
  bool dark = (overworld_screen_index & 0x40) != 0;
  // Map pixel under the player
  int cx = (link_x_coord >> 4) + 128, cy = (link_y_coord >> 4) + 128;

  for (int y = -1; y <= size; y++) {
    uint32 *dst = (uint32 *)(pixels + (top + y) * pitch) + left;
    for (int x = -1; x <= size; x++) {
      int dx = x - size / 2, dy = y - size / 2;
      uint32 color;
      if (x < 0 || y < 0 || x == size || y == size)
        color = 0xd0d0d0;  // frame
      else if (dx >= -1 && dx <= 1 && dy >= -1 && dy <= 1)
        color = (frame_counter & 0x10) ? 0xffffff : 0xff2020;  // player
      else
        color = WorldMapColor((cx + dx) & 511, (cy + dy) & 511, dark);
      dst[x] = Fade(color, brightness);
    }
  }
}
'''

result = {M: MINIMAP}
for path, edits in ((J, [('    private static native void nativeSetButtons(int mask);\n', '    private static native void nativeSetButtons(int mask);\n    private static native void nativeSetMinimap(float fx, float fy, float size, float aspect);\n'), ('    private final Control[] all;\n', '    // Drawn by the game itself; listed here so that the editor can move and resize it\n    private final Control map = new Control("map", "MAP", 0, 43, 0.896f, 0.339f);\n    private final Control[] all;\n'), ('        all = new Control[buttons.length + 3];\n', '        all = new Control[buttons.length + 4];\n        all[buttons.length + 3] = map;\n'), ('(c == hide || c == gear ? 1f : buttonSize)', '(c == hide || c == gear || c == map ? 1f : buttonSize)'), ('        float s = unit;\n        float pw', '        if (viewH > 0)\n            nativeSetMinimap(map.x / viewW, map.y / viewH, 2 * map.r / viewH, (float) viewW / viewH);\n        float s = unit;\n        float pw')]), (Z, [('  int in_right = IntMax(origin + 512 - (hs + 256), 0);\n', '  int in_right = IntMax(origin + 512 - (hs + 256), 0);\n  // Houses and caves share one tilemap with unrelated areas, so stop at the room bounds\n  bool house = (uint8)cur_palace_index_x2 == 0xff;\n  if (house)\n    in_left = *extra_left, in_right = *extra_right;\n'), ('(linked && room > 0)', '(linked && !house && room > 0)'), ('(linked && room + 1 < kDungRooms)', '(linked && !house && room + 1 < kDungRooms)')])):
    text = open(path, 'rb').read().decode()
    crlf = '\r\n' in text
    text = text.replace('\r\n', '\n')
    for old, new in edits:
        if new in text:
            continue
        if text.count(old) != 1:
            sys.exit('แก้ไม่ได้ (โค้ดไม่ตรง): ' + path)
        text = text.replace(old, new)
    result[path] = text.replace('\n', '\r\n') if crlf else text

for path, data in result.items():
    open(path, 'wb').write(data.encode())
    print('ok:', path)
print('เสร็จ')
