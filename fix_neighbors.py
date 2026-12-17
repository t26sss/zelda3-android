#!/usr/bin/env python3
# Fixes the dungeon rooms drawn next to the room (instead of black bars):
#  - every room is read from the game's own full room map (RAM), never from VRAM,
#    which still holds old tiles of earlier rooms in the half that was not uploaded yet
#  - the margins are always filled, so nothing stale can show up there
#  - the room behind a door is shown while standing still exactly as it will be when
#    the scroll to it starts (same lookup by position in the dungeon)
#  - rooms behind the neighbours are drawn in advance too, one per frame
import os, sys

Z = 'app/jni/src/src/zelda_rtl.c'
if not os.path.isfile(Z):
    sys.exit('รันสคริปต์นี้ในโฟลเดอร์ zelda3-android')

START = '// Halves of one 512 pixel wide room can be unrelated places.'
END = 'static void ConfigurePpuSideSpace() {'

CODE = r'''// Halves of one 512 pixel wide room can be unrelated places. Remember where the
// player stands and which halves he can really walk between.
static bool g_dn_half_link[kDungRooms];
static int g_dn_half_room = -1, g_dn_half, g_dn_half_x;
static bool g_dn_full;        // the room goes on into the other half from where he stands
static bool g_dn_edge_trans;  // the last room change was a walk through a door in the room's edge

static void DungNeighbor_TrackHalf() {
  int room = dungeon_room_index;
  if (main_module_index != 7 || (submodule_index != 0 && submodule_index != 1) || room >= kDungRooms)
    return;
  int half = link_quadrant_x & 1, x = link_x_coord;
  int dx = x - g_dn_half_x;
  if (dx < 0)
    dx = -dx;
  // Only walking from one half into the other joins them. Stairs move him much further at once.
  if (room == g_dn_half_room && half != g_dn_half && dx <= 32)
    g_dn_half_link[room] = true;
  g_dn_half_room = room, g_dn_half = half, g_dn_half_x = x;
  g_dn_full = quadrant_fullsize_x != 0;
}

typedef struct DungDoors {
  uint16 addr[16];
  uint8 type[16], dir[16];
} DungDoors;

static void DungNeighbor_ReadDoors(DungDoors *d) {
  for (int i = 0; i < 16; i++) {
    d->addr[i] = dung_door_tilemap_address[i];
    d->type[i] = door_type_and_slot[i] & 0xff;
    d->dir[i] = dung_door_direction[i] & 3;
  }
}

// Let the game's own room builder draw a room that has not been visited, then
// put all of its memory back, so nothing in the running game changes.
static bool DungNeighbor_Preload(int room, DungDoors *doors) {
  if (g_dn_snap[room])
    return false;  // a copy taken while walking there is more up to date
  uint8 *bak = (uint8 *)malloc(0x20000);
  uint16 *snap = (uint16 *)malloc(2 * 4096 * sizeof(uint16));
  if (!bak || !snap) {
    free(bak);
    free(snap);
    return false;
  }
  memcpy(bak, g_ram, 0x20000);
  dungeon_room_index = room;
  Dungeon_LoadRoom();
  memcpy(snap, dung_bg1, 4096 * sizeof(uint16));
  memcpy(snap + 4096, dung_bg2, 4096 * sizeof(uint16));
  DungNeighbor_ReadDoors(doors);
  memcpy(g_ram, bak, 0x20000);
  free(bak);
  g_dn_snap[room] = snap;
  return true;
}

// Rooms that are still to be drawn in advance. One is done per frame.
enum { kDnQueueSize = 8 };
static struct {
  int room, depth;
} g_dn_queue[kDnQueueSize];
static int g_dn_queue_len;

static void DungNeighbor_Enqueue(int room, int depth) {
  if (g_dn_snap[room] || g_dn_queue_len >= kDnQueueSize)
    return;
  for (int i = 0; i < g_dn_queue_len; i++) {
    if (g_dn_queue[i].room == room)
      return;
  }
  g_dn_queue[g_dn_queue_len].room = room;
  g_dn_queue[g_dn_queue_len].depth = depth;
  g_dn_queue_len++;
}

// The doors of a room tell which rooms and halves are really connected
static void DungNeighbor_UseDoors(int room, const DungDoors *d, int depth) {
  for (int i = 0; i < 16; i++) {
    int type = d->type[i], dir = d->dir[i];
    // Only west and east doors matter; skip ways outside and walls not yet bombed
    if (!d->addr[i] || dir < 2 || (type >= kDoorType_EntranceDoor && type <= kDoorType_ExitToOw) ||
        type == kDoorType_BreakableWall || type == kDoorType_LgExplosion)
      continue;
    bool left_half = (d->addr[i] / 2 & 63) < 32;
    if (left_half != (dir == 2)) {
      g_dn_half_link[room] = true;  // a door in the middle joins the two halves
    } else if (dir == 2 && (room & 15) != 0) {
      g_dn_link_left[room] = g_dn_link_right[room - 1] = true;
      if (depth > 0)
        DungNeighbor_Enqueue(room - 1, depth - 1);
    } else if (dir == 3 && (room & 15) != 15 && room + 1 < kDungRooms) {
      g_dn_link_right[room] = g_dn_link_left[room + 1] = true;
      if (depth > 0)
        DungNeighbor_Enqueue(room + 1, depth - 1);
    }
  }
}

static void DungNeighbor_ScanDoors(int room) {
  if ((uint8)cur_palace_index_x2 == 0xff)
    return;
  DungDoors d;
  DungNeighbor_ReadDoors(&d);
  // Two steps: the neighbours, and the rooms behind them (seen at the edge after a scroll)
  DungNeighbor_UseDoors(room, &d, 2);
}

static void DungNeighbor_RunQueue() {
  if (!g_dn_queue_len)
    return;
  int room = g_dn_queue[0].room, depth = g_dn_queue[0].depth;
  for (int i = 1; i < g_dn_queue_len; i++)
    g_dn_queue[i - 1] = g_dn_queue[i];
  g_dn_queue_len--;
  DungDoors d;
  if (DungNeighbor_Preload(room, &d))
    DungNeighbor_UseDoors(room, &d, depth);
}

static void DungNeighbor_Snapshot() {
  if (main_module_index == 7 && submodule_index == 2)
    g_dn_edge_trans = true;
  DungNeighbor_TrackHalf();
  int room = dungeon_room_index;
  if (main_module_index != 7 || submodule_index != 0 || room >= kDungRooms) {
    g_dn_room = -1;
    return;
  }
  if (room != g_dn_room) {
    // Remember which rooms are really connected left/right. Stairs and holes do not count.
    if (g_dn_last_room >= 0 && g_dn_last_room != room && g_dn_edge_trans) {
      if (room == g_dn_last_room + 1 && (room & 15) != 0)
        g_dn_link_right[g_dn_last_room] = g_dn_link_left[room] = true;
      else if (room == g_dn_last_room - 1 && (g_dn_last_room & 15) != 0)
        g_dn_link_left[g_dn_last_room] = g_dn_link_right[room] = true;
    }
    g_dn_edge_trans = false;
    g_dn_queue_len = 0;
    g_dn_last_room = room;
    g_dn_room = room;
    g_dn_stable = 0;
    return;
  }
  g_dn_stable++;
  if (g_dn_stable == 2)
    DungNeighbor_ScanDoors(room);
  if (g_dn_stable >= 3)
    DungNeighbor_RunQueue();
  // First copy once the room has been stable for a few frames, then refresh about once a second.
  if (g_dn_stable != 10 && g_dn_stable % 60 != 0)
    return;
  if (g_dn_stable > 1000000)
    g_dn_stable = 60;
  if (!g_dn_snap[room]) {
    g_dn_snap[room] = (uint16 *)calloc(2 * 64 * 64, sizeof(uint16));
    if (!g_dn_snap[room])
      return;
  }
  // The game keeps the whole room (all four quadrants) in RAM. VRAM only has the halves
  // that were uploaded so far, the rest is left over from other rooms.
  memcpy(g_dn_snap[room], dung_bg1, 4096 * sizeof(uint16));
  memcpy(g_dn_snap[room] + 4096, dung_bg2, 4096 * sizeof(uint16));
}

// Whether Link can walk out of room 'x' through the door in its west (left) or east edge
static bool DungNeighbor_EdgeOpen(int x, bool left, int half, bool full) {
  if (x < 0 || x >= kDungRooms || !(left ? g_dn_link_left[x] : g_dn_link_right[x]))
    return false;
  return full || g_dn_half_link[x] || half == (left ? 0 : 1);
}

// Whether a tile (in tile column half 'half' of 'room') may be shown while the game is
// in room 'old' and going to room 'now' (the same room when standing still).
static bool DungNeighbor_MayShow(int room, int half, int old, int now) {
  bool old_full = g_dn_full;
  bool now_full = subsubmodule_index >= 4 && quadrant_fullsize_x != 0;
  int now_half = link_quadrant_x & 1;
  if (room == old)
    return half == g_dn_half || old_full || g_dn_half_link[room];
  if (room == now)
    return half == now_half || now_full || g_dn_half_link[room];
  // Behind an outer door only the half that faces the door is ever in view
  if (half == 1 && ((room == old - 1 && DungNeighbor_EdgeOpen(old, true, g_dn_half, old_full)) ||
                    (room == now - 1 && DungNeighbor_EdgeOpen(now, true, now_half, now_full))))
    return true;
  if (half == 0 && ((room == old + 1 && DungNeighbor_EdgeOpen(old, false, g_dn_half, old_full)) ||
                    (room == now + 1 && DungNeighbor_EdgeOpen(now, false, now_half, now_full))))
    return true;
  return false;
}

// The tile of layer l at a tile position of the dungeon (wc, wr: each room is 64x64
// tiles, the room number is row * 16 + column), or -1 when nothing may be shown there.
// (tx, ty) is where the tile sits in the room's own 64x64 map. 'live' is the room whose
// map is in the game's RAM right now.
static int DungNeighbor_TileAt(int l, int wc, int wr, int tx, int ty, int old, int now, int live) {
  if (wc < 0 || wr < 0 || (wc >> 6) >= 16)
    return -1;
  int room = (wr >> 6) * 16 + (wc >> 6);
  if (room >= kDungRooms || !DungNeighbor_MayShow(room, tx >> 5, old, now))
    return -1;
  int idx = ty * 64 + tx;
  if (room == live)
    return (l ? dung_bg2 : dung_bg1)[idx];
  const uint16 *s = g_dn_snap[room];
  return s ? s[l * 4096 + idx] : -1;
}

// Fills the margins on both sides of the picture, on both layers, with the tiles of the
// rooms that really lie there. What is not known is filled by repeating the two columns
// next to it. The picture itself is never touched.
static void DungNeighbor_FillMargins(Ppu *ppu, int old, int now, int live) {
  int max_extra = ppu->extraLeftRight;
  for (int l = 0; l < 2; l++) {
    const BgLayer *bg = &ppu->bgLayer[l];
    int hs = bg->hScroll, vs = bg->vScroll;
    int wx0 = BG2HOFS_copy2 - hs, wy0 = BG2VOFS_copy2 - vs;  // layer position -> dungeon position
    int in_lo = hs >> 3, in_hi = (hs + 255) >> 3;
    int c_lo = (hs - max_extra) >> 3, c_hi = (hs + 255 + max_extra) >> 3;
    int n = c_hi - c_lo + 1;
    if (n > 80)
      return;
    for (int tr = vs >> 3; tr <= (vs + 239) >> 3; tr++) {
      uint16 tile[80];
      bool ok[80];
      int ty = tr & 63;
      for (int i = 0; i < n; i++) {
        int tc = c_lo + i, tx = tc & 63;
        if (tc >= in_lo && tc <= in_hi) {
          tile[i] = ppu->vram[DungTileAddr(bg, tx, ty)];
          ok[i] = true;
          continue;
        }
        int t = DungNeighbor_TileAt(l, (wx0 >> 3) + tc, (wy0 >> 3) + tr, tx, ty, old, now, live);
        ok[i] = t >= 0;
        tile[i] = t;
      }
      int first = in_lo - c_lo, last = in_hi - c_lo;
      for (int i = first - 1, e = first; i >= 0; i--) {
        if (ok[i])
          e = i;
        else
          tile[i] = tile[e + ((e - i - 1) & 1)];
      }
      for (int i = last + 1, e = last; i < n; i++) {
        if (ok[i])
          e = i;
        else
          tile[i] = tile[e - ((i - e - 1) & 1)];
      }
      for (int i = 0; i < n; i++) {
        int tc = c_lo + i;
        if (tc >= in_lo && tc <= in_hi)
          continue;
        int addr = DungTileAddr(bg, tc & 63, ty);
        if (ppu->vram[addr] == tile[i])
          continue;
        if (g_ow_nb_patch_count >= kOwNbMaxPatches)
          return;
        g_ow_nb_patch_addr[g_ow_nb_patch_count] = addr;
        g_ow_nb_patch_old[g_ow_nb_patch_count] = ppu->vram[addr];
        g_ow_nb_patch_count++;
        ppu->vram[addr] = tile[i];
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
  bool house = (uint8)cur_palace_index_x2 == 0xff;
  // Submodule 2 scrolls into the next room
  if (main_module_index == 7 && sub == 2) {
    int old = g_dn_half_room;
    if (!house && old >= 0) {
      DungNeighbor_FillMargins(ppu, old, room, -1);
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
  if (!house) {
    if (settled)
      DungNeighbor_FillMargins(ppu, room, room, room);
    else
      DungNeighbor_FillMargins(ppu, -1, -1, -1);
  }
  *extra_left = ppu->extraLeftRight;
  *extra_right = ppu->extraLeftRight;
}

'''

text = open(Z, 'rb').read().decode()
crlf = '\r\n' in text
text = text.replace('\r\n', '\n')
if 'DungNeighbor_FillMargins' in text:
    sys.exit('แก้ไว้แล้ว')
if 'DungNeighbor_Preload' not in text:
    sys.exit('ต้องรัน add_preload.py ก่อน')

a = text.find(START)
b = text.find(END)
if a < 0 or b < 0 or b < a or text.count(START) != 1 or text.count(END) != 1:
    sys.exit('แก้ไม่ได้ (โค้ดไม่ตรง): ' + Z)
text = text[:a] + CODE + text[b:]

# The margins are patched in full now, so the list of patches needs more room
if 'kOwNbMaxPatches = 2048,' in text:
    text = text.replace('kOwNbMaxPatches = 2048,', 'kOwNbMaxPatches = 4096,')

if crlf:
    text = text.replace('\n', '\r\n')
open(Z, 'wb').write(text.encode())
print('ok:', Z)
print('เสร็จ')
