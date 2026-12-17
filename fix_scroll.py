#!/usr/bin/env python3
# Keeps the sides filled while the screen scrolls from one dungeon room to the next
import os, sys

Z = 'app/jni/src/src/zelda_rtl.c'
if not os.path.isfile(Z):
    sys.exit('รันสคริปต์นี้ในโฟลเดอร์ zelda3-android')

text = open(Z, 'rb').read().decode()
crlf = '\r\n' in text
text = text.replace('\r\n', '\n')
if 'DungNeighbor_Scrolling' in text:
    sys.exit('แก้ไว้แล้ว')

FUNC = '''// While scrolling between rooms, look up every margin tile by its position in the
// dungeon: each room covers 512x512 pixels and the room number is row * 16 + column.
static void DungNeighbor_Scrolling(Ppu *ppu, const uint16 *fallback) {
  int max_extra = ppu->extraLeftRight;
  int world_x = BG2HOFS_copy2, world_y = BG2VOFS_copy2;
  for (int l = 0; l < 2; l++) {
    const BgLayer *bg = &ppu->bgLayer[l];
    int hs = bg->hScroll, vs = bg->vScroll;
    for (int side = 0; side < 2; side++) {
      int x_from = side ? 256 : -max_extra, x_to = x_from + max_extra;
      for (int tc = (hs + x_from) >> 3; tc <= (hs + x_to - 1) >> 3; tc++) {
        for (int tr = vs >> 3; tr <= (vs + 239) >> 3; tr++) {
          if (g_ow_nb_patch_count >= kOwNbMaxPatches)
            return;
          int wx = world_x + tc * 8 - hs, wy = world_y + tr * 8 - vs;
          int room = (wy >> 9) * 16 + (wx >> 9);
          bool valid = wx >= 0 && wy >= 0 && (wx >> 9) < 16 && room < kDungRooms;
          const uint16 *snap = valid ? g_dn_snap[room] : NULL;
          int tx = tc & 63, ty = tr & 63;
          // A room not seen yet continues the outer edge of the room being left
          uint16 tile = snap ? snap[l * 4096 + ty * 64 + tx]
                             : fallback[l * 4096 + ty * 64 + (side ? 63 : 0)];
          int addr = DungTileAddr(bg, tx, ty);
          g_ow_nb_patch_addr[g_ow_nb_patch_count] = addr;
          g_ow_nb_patch_old[g_ow_nb_patch_count] = ppu->vram[addr];
          g_ow_nb_patch_count++;
          ppu->vram[addr] = tile;
        }
      }
    }
  }
}

'''

start = 'static void DungNeighbor_Apply(int qm, int *extra_left, int *extra_right) {\n'
body = '''  g_ow_nb_patch_count = 0;
  Ppu *ppu = g_zenv.ppu;
  int room = dungeon_room_index;
'''
call = '''  if (main_module_index == 7 && submodule_index == 2 && (uint8)cur_palace_index_x2 != 0xff &&
      g_dn_last_room >= 0 && g_dn_snap[g_dn_last_room]) {
    DungNeighbor_Scrolling(ppu, g_dn_snap[g_dn_last_room]);
    *extra_left = *extra_right = ppu->extraLeftRight;
    return;
  }
'''
if text.count(start + body) != 1:
    sys.exit('แก้ไม่ได้ (โค้ดไม่ตรง): ' + Z)
text = text.replace(start + body, FUNC + start + body + call)

if crlf:
    text = text.replace('\n', '\r\n')
open(Z, 'wb').write(text.encode())
print('ok:', Z)
print('เสร็จ')
