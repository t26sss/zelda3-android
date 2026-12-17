#!/usr/bin/env python3
# Dungeon side fill: only show places that were actually walked between.
# Replaces the side-fill functions, so it also includes the stairs and scrolling fixes.
import os, sys

Z = 'app/jni/src/src/zelda_rtl.c'
if not os.path.isfile(Z):
    sys.exit('รันสคริปต์นี้ในโฟลเดอร์ zelda3-android')

TRACK = '''// Halves of one 512 pixel wide room can be unrelated places. Remember the ones the
// player has walked between, and where he last stood.
static bool g_dn_half_link[kDungRooms];
static int g_dn_half_room = -1, g_dn_half;

static void DungNeighbor_TrackHalf() {
  int room = dungeon_room_index;
  if (main_module_index != 7 || submodule_index != 0 || room >= kDungRooms)
    return;
  int half = (link_x_coord >> 8) & 1;
  if (room == g_dn_half_room && half != g_dn_half)
    g_dn_half_link[room] = true;
  g_dn_half_room = room, g_dn_half = half;
}

'''

APPLY = '''// Whether a cached tile may be shown while scrolling from room 'old' to room 'now'
static bool DungNeighbor_MayShow(int room, int half, int old, int now) {
  if (room == old)
    return g_dn_half_link[room] || half == g_dn_half;
  if (room == now)
    return g_dn_half_link[room] || half == ((link_x_coord >> 8) & 1);
  return (room == old - 1 && g_dn_link_left[old]) || (room == old + 1 && g_dn_link_right[old]) ||
         (room == now - 1 && g_dn_link_left[now]) || (room == now + 1 && g_dn_link_right[now]);
}

// While scrolling between rooms, look up every margin tile by its position in the
// dungeon: each room covers 512x512 pixels and the room number is row * 16 + column.
static void DungNeighbor_Scrolling(Ppu *ppu, int old, int now) {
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
          bool valid = wx >= 0 && wy >= 0 && (wx >> 9) < 16 && room < kDungRooms &&
                       DungNeighbor_MayShow(room, (wx >> 8) & 1, old, now);
          const uint16 *snap = valid ? g_dn_snap[room] : NULL;
          int tx = tc & 63, ty = tr & 63;
          // Anything else continues the outer edge of the room being left
          uint16 tile = snap ? snap[l * 4096 + ty * 64 + tx]
                             : g_dn_snap[old][l * 4096 + ty * 64 + (side ? 63 : 0)];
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

static void DungNeighbor_Apply(int qm, int *extra_left, int *extra_right) {
  g_ow_nb_patch_count = 0;
  Ppu *ppu = g_zenv.ppu;
  int room = dungeon_room_index;
  int sub = submodule_index;
  if (room >= kDungRooms)
    return;
  // Submodule 2 scrolls into the next room
  if (main_module_index == 7 && sub == 2) {
    int old = g_dn_half_room;
    if ((uint8)cur_palace_index_x2 != 0xff && old >= 0 && g_dn_snap[old]) {
      DungNeighbor_Scrolling(ppu, old, room);
      *extra_left = *extra_right = ppu->extraLeftRight;
    }
    return;
  }
  bool playing = main_module_index == 7;
  bool menu = main_module_index == 14 && saved_module_for_menu == 7 && (sub == 1 || sub == 2);
  if (!(playing || menu))
    return;
  // While changing floors the room number runs ahead of the picture
  bool settled = menu || sub == 0 || sub == 1 || sub == 3 || sub == 4 || sub == 5 ||
                 sub == 8 || sub == 9 || sub == 0x10 || sub == 0x16 || sub == 0x17;
  bool house = (uint8)cur_palace_index_x2 == 0xff;
  int max_extra = ppu->extraLeftRight;
  // The room's tilemap is 512 wide and starts at a multiple of 0x200
  int hs = BG2HOFS_copy2, origin = hs & ~0x1ff;
  int in_left = hs - origin;
  int in_right = IntMax(origin + 512 - (hs + 256), 0);
  // The game's camera stops inside the tilemap: beyond that lies the other half
  bool walled_left = hs - *extra_left > origin && (house || !g_dn_half_link[room]);
  bool walled_right = hs + 256 + *extra_right < origin + 512 && (house || !g_dn_half_link[room]);
  if (walled_left)
    in_left = *extra_left;
  if (walled_right)
    in_right = *extra_right;
  if (in_left < max_extra) {
    // A neighbour is shown only after walking between the two rooms
    bool linked = settled && !house && !walled_left && room > 0 && g_dn_link_left[room];
    DungNeighbor_PatchSide(ppu, linked ? g_dn_snap[room - 1] : NULL, true, -max_extra, -in_left);
  }
  if (in_right < max_extra) {
    bool linked = settled && !house && !walled_right && room + 1 < kDungRooms && g_dn_link_right[room];
    DungNeighbor_PatchSide(ppu, linked ? g_dn_snap[room + 1] : NULL, false, 256 + in_right, 256 + max_extra);
  }
  *extra_left = max_extra;
  *extra_right = max_extra;
}

'''

text = open(Z, 'rb').read().decode()
crlf = '\r\n' in text
text = text.replace('\r\n', '\n')
if 'DungNeighbor_MayShow' in text:
    sys.exit('แก้ไว้แล้ว')

snapshot = 'static void DungNeighbor_Snapshot() {\n'
apply = 'static void DungNeighbor_Apply('
scroll = '// While scrolling between rooms'
end = 'static void ConfigurePpuSideSpace() {\n'
if any(text.count(s) != 1 for s in (snapshot, apply, end)):
    sys.exit('แก้ไม่ได้ (โค้ดไม่ตรง): ' + Z)
a = text.index(scroll) if scroll in text else text.index(apply)
text = text[:a] + APPLY + text[text.index(end):]
text = text.replace(snapshot, TRACK + snapshot + '  DungNeighbor_TrackHalf();\n')

if crlf:
    text = text.replace('\n', '\r\n')
open(Z, 'wb').write(text.encode())
print('ok:', Z)
print('เสร็จ')
