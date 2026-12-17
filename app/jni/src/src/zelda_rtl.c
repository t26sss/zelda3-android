#include "zelda_rtl.h"
#include "variables.h"
#include "misc.h"
#include "nmi.h"
#include "poly.h"
#include "attract.h"
#include "snes/ppu.h"
#include "snes/snes_regs.h"
#include "snes/dma.h"
#include "spc_player.h"
#include "util.h"
#include <SDL.h>
#include "audio.h"
#include "overworld.h"
#include "dungeon.h"
#include "minimap.h"
#include "assets.h"
#include "android_logging.h"
/*
 * The saving functions have been rewritten in this file to support saving to external storage on android.
 */

ZeldaEnv g_zenv;
uint8 g_ram[131072];

uint32 g_wanted_zelda_features;

static void Startup_InitializeMemory();

typedef struct SimpleHdma {
  const uint8 *table;
  const uint8 *indir_ptr;
  uint8 rep_count;
  uint8 mode;
  uint8 ppu_addr;
  uint8 indir_bank;
} SimpleHdma;
static void SimpleHdma_Init(SimpleHdma *c, DmaChannel *dc);
static void SimpleHdma_DoLine(SimpleHdma *c);

static const uint8 bAdrOffsets[8][4] = {
  {0, 0, 0, 0},
  {0, 1, 0, 1},
  {0, 0, 0, 0},
  {0, 0, 1, 1},
  {0, 1, 2, 3},
  {0, 1, 0, 1},
  {0, 0, 0, 0},
  {0, 0, 1, 1}
};
static const uint8 transferLength[8] = {
  1, 2, 2, 4, 4, 4, 2, 4
};
const uint16 kUpperBitmasks[] = { 0x8000, 0x4000, 0x2000, 0x1000, 0x800, 0x400, 0x200, 0x100, 0x80, 0x40, 0x20, 0x10, 8, 4, 2, 1 };
const uint8 kLitTorchesColorPlus[] = {31, 8, 4, 0};
const uint8 kDungeonCrystalPendantBit[13] = {0, 0, 4, 2, 0, 16, 2, 1, 64, 4, 1, 32, 8};
const int8 kGetBestActionToPerformOnTile_x[4] = { 7, 7, -3, 16 };
const int8 kGetBestActionToPerformOnTile_y[4] = { 6, 24, 12, 12 };
#define AT_WORD(x) (uint8)(x), (x)>>8
// direct
static const uint8 kAttractDmaTable0[13] = {0x20, AT_WORD(0x00ff), 0x50, AT_WORD(0xe018), 0x50, AT_WORD(0xe018), 1, AT_WORD(0x00ff), 0};
static const uint8 kAttractDmaTable1[10] = {0x48, AT_WORD(0x00ff), 0x30, AT_WORD(0xd830), 1, AT_WORD(0x00ff), 0};
static const uint8 kHdmaTableForEnding[19] = {
  0x52, AT_WORD(0x600), 8, AT_WORD(0xe2), 8, AT_WORD(0x602), 5, AT_WORD(0x604), 0x10, AT_WORD(0x606), 0x81, AT_WORD(0xe2), 0,
};
static const uint8 kSpotlightIndirectHdma[7] = {0xf8, AT_WORD(0x1b00), 0xf8, AT_WORD(0x1bf0), 0};
static const uint8 kMapModeHdma0[7] = {0xf0, AT_WORD(0xdd27), 0xf0, AT_WORD(0xde07), 0};
static const uint8 kMapModeHdma1[7] = {0xf0, AT_WORD(0xdee7), 0xf0, AT_WORD(0xdfc7), 0};
static const uint8 kAttractIndirectHdmaTab[7] = {0xf0, AT_WORD(0x1b00), 0xf0, AT_WORD(0x1be0), 0};
static const uint8 kHdmaTableForPrayingScene[7] = {0xf8, AT_WORD(0x1b00), 0xf8, AT_WORD(0x1bf0), 0};

void zelda_ppu_write(uint32_t adr, uint8_t val) {
  assert(adr >= INIDISP && adr <= STAT78);
  ppu_write(g_zenv.ppu, (uint8)adr, val);
}

void zelda_ppu_write_word(uint32_t adr, uint16_t val) {
  zelda_ppu_write(adr, val);
  zelda_ppu_write(adr + 1, val >> 8);
}

static const uint8 *SimpleHdma_GetPtr(uint32 p) {
  switch (p) {

  case 0xCFA87: return kAttractDmaTable0;
  case 0xCFA94: return kAttractDmaTable1;
  case 0xebd53: return kHdmaTableForEnding;
  case 0x0F2FB: return kSpotlightIndirectHdma;
  case 0xabdcf: return kMapModeHdma0;             // mode7
  case 0xabdd6: return kMapModeHdma1;             // mode7
  case 0xABDDD: return kAttractIndirectHdmaTab;   // mode7
  case 0x2c80c: return kHdmaTableForPrayingScene;

  case 0x1b00: return (uint8 *)hdma_table_dynamic;
  case 0x1be0: return (uint8 *)hdma_table_dynamic + 0xe0;
  case 0x1bf0: return (uint8 *)hdma_table_dynamic + 0xf0;
  case 0xadd27: return (uint8*)kMapMode_Zooms1;
  case 0xade07: return (uint8*)kMapMode_Zooms1 + 0xe0;
  case 0xadee7: return (uint8*)kMapMode_Zooms2;
  case 0xadfc7: return (uint8*)kMapMode_Zooms2 + 0xe0;
  case 0x600: return &g_ram[0x600];
  case 0x602: return &g_ram[0x602];
  case 0x604: return &g_ram[0x604];
  case 0x606: return &g_ram[0x606];
  case 0xe2: return &g_ram[0xe2];
  default:
    assert(0);
    return NULL;
  }
}

static void SimpleHdma_Init(SimpleHdma *c, DmaChannel *dc) {
  if (!dc->hdmaActive) {
    c->table = 0;
    return;
  }
  c->table = SimpleHdma_GetPtr(dc->aAdr | dc->aBank << 16);
  c->rep_count = 0;
  c->mode = dc->mode | dc->indirect << 6;
  c->ppu_addr = dc->bAdr;
  c->indir_bank = dc->indBank;
}

static void SimpleHdma_DoLine(SimpleHdma *c) {
  if (c->table == NULL)
    return;
  bool do_transfer = false;
  if ((c->rep_count & 0x7f) == 0) {
    c->rep_count = *c->table++;
    if (c->rep_count == 0) {
      c->table = NULL;
      return;
    }
    if(c->mode & 0x40) {
      c->indir_ptr = SimpleHdma_GetPtr(c->indir_bank << 16 | c->table[0] | c->table[1] * 256);
      c->table += 2;
    }
    do_transfer = true;
  }
  if(do_transfer || c->rep_count & 0x80) {
    for(int j = 0, j_end = transferLength[c->mode & 7]; j < j_end; j++) {
      uint8 v = c->mode & 0x40 ? *c->indir_ptr++ : *c->table++;
      zelda_ppu_write(0x2100 + c->ppu_addr + bAdrOffsets[c->mode & 7][j], v);
    }
  }
  c->rep_count--;
}

// ---------------------------------------------------------------------------
// Seamless overworld screen edges (widescreen)
//
// The game only keeps the current area's tiles in the 64x64 tile BG ring in
// VRAM, so the widescreen margins beyond the area's camera bounds used to be
// blanked out (black bars until the screen transition kicked in).
// Here, right before the frame is drawn, the margin columns are temporarily
// filled with the tiles of the neighbouring overworld area (taken straight from
// the world map data) and put back right after drawing. Game state, VRAM that
// the game DMAs, and savestates are never changed permanently.
// ---------------------------------------------------------------------------
enum {
  kOwNbCacheSize = 6,
  kOwNbMaxPatches = 2048,
  kOwNbScratchStart = 0x14000,
  kOwNbScratchSize = 0x600,
};

typedef struct OwNeighborArea {
  int key;  // area index + 1, 0 = empty
  uint16 map16[32 * 64];  // 32x32 map16 entries, row stride 64 (as written by the area decompressor)
} OwNeighborArea;

static OwNeighborArea g_ow_nb_cache[kOwNbCacheSize];
static int g_ow_nb_cache_next;
static uint16 g_ow_nb_patch_addr[kOwNbMaxPatches];
static uint16 g_ow_nb_patch_old[kOwNbMaxPatches];
static int g_ow_nb_patch_count;

static const uint16 *OwNeighbor_GetMap16(int area) {
  for (int i = 0; i < kOwNbCacheSize; i++) {
    if (g_ow_nb_cache[i].key == area + 1)
      return g_ow_nb_cache[i].map16;
  }
  OwNeighborArea *e = &g_ow_nb_cache[g_ow_nb_cache_next];
  g_ow_nb_cache_next = (g_ow_nb_cache_next + 1) % kOwNbCacheSize;
  // The decompressor uses (and leaves garbage in) a scratch area of the game RAM. Preserve it.
  uint8 bak[kOwNbScratchSize];
  memcpy(bak, g_ram + kOwNbScratchStart, kOwNbScratchSize);
  memset(e->map16, 0, sizeof(e->map16));
  Overworld_DecompressAndDrawOneQuadrant(e->map16, area);
  memcpy(g_ram + kOwNbScratchStart, bak, kOwNbScratchSize);
  e->key = area + 1;
  return e->map16;
}

static void OwNeighbor_PatchColumns(Ppu *ppu, int tc_first, int tc_last, int tr_first, int tr_last, int world_bit) {
  const uint16 *map8 = GetMap16toMap8Table();
  for (int tc = tc_first; tc <= tc_last; tc++) {
    for (int tr = tr_first; tr <= tr_last; tr++) {
      int wx = tc * 8, wy = tr * 8;
      if (wx < 0 || wx >= 0x1000 || wy < 0 || wy >= 0x1000 || g_ow_nb_patch_count >= kOwNbMaxPatches)
        continue;
      int area = world_bit | (wy >> 9) << 3 | (wx >> 9);
      const uint16 *m16 = OwNeighbor_GetMap16(area);
      int k = m16[((wy & 0x1ff) >> 4) * 64 + ((wx & 0x1ff) >> 4)];
      if (k >= 0xea8)
        continue;
      uint16 tile = map8[k * 4 + (tr & 1) * 2 + (tc & 1)];
      int tx = tc & 63, ty = tr & 63;
      int addr = ((ty & 32) ? 0x800 : 0) | ((tx & 32) ? 0x400 : 0) | (ty & 31) << 5 | (tx & 31);
      g_ow_nb_patch_addr[g_ow_nb_patch_count] = addr;
      g_ow_nb_patch_old[g_ow_nb_patch_count] = ppu->vram[addr];
      g_ow_nb_patch_count++;
      ppu->vram[addr] = tile;
    }
  }
}

// Fills the margins on every side that has a neighbouring area and widens the visible extra space.
static void OwNeighbor_Apply(int *extra_left, int *extra_right) {
  g_ow_nb_patch_count = 0;
  Ppu *ppu = g_zenv.ppu;
  if (main_module_index != 9 || overworld_screen_index >= 0x80)
    return;
  // The overworld ground lives on BG2: tilemap at VRAM word 0, 64x64 (BG1 is the overlay layer).
  if (ppu->bgLayer[1].tilemapAdr != 0 || !ppu->bgLayer[1].tilemapWider || !ppu->bgLayer[1].tilemapHigher)
    return;
  int xs = ow_scroll_vars0.xstart, xe = ow_scroll_vars0.xend;
  if ((xs & 0x1ff) != 0)
    return;
  int max_extra = ppu->extraLeftRight;
  bool has_left = xs > 0, has_right = xe + 256 < 0x1000;
  int hs = BG2HOFS_copy, vs = BG2VOFS_copy;  // the scroll values the PPU actually uses
  int tc_lo = (hs - max_extra) >> 3, tc_hi = (hs + 255 + max_extra) >> 3;
  int tr_lo = vs >> 3, tr_hi = (vs + 239) >> 3;
  int world_bit = overworld_screen_index & 0x40;
  if (has_left) {
    *extra_left = max_extra;
    OwNeighbor_PatchColumns(ppu, tc_lo, IntMin(tc_hi, (xs >> 3) - 1), tr_lo, tr_hi, world_bit);
  }
  if (has_right) {
    *extra_right = max_extra;
    OwNeighbor_PatchColumns(ppu, IntMax(tc_lo, (xe + 256) >> 3), tc_hi, tr_lo, tr_hi, world_bit);
  }
}

static void OwNeighbor_Restore() {
  Ppu *ppu = g_zenv.ppu;
  for (int i = g_ow_nb_patch_count - 1; i >= 0; i--)
    ppu->vram[g_ow_nb_patch_addr[i]] = g_ow_nb_patch_old[i];
  g_ow_nb_patch_count = 0;
}

// ---------------------------------------------------------------------------
// Seamless dungeon room edges (widescreen) for rooms that were already visited
//
// While the player stands in a room the two BG tilemaps are copied into a per-room
// cache. When a neighbouring room (index -1 / +1) has been seen before, its cached
// tiles are drawn (temporarily, like the overworld patch) in the margin that used to be
// black next to the room's outer edge.
// ---------------------------------------------------------------------------
enum { kDungRooms = 0x128 };
static uint16 *g_dn_snap[kDungRooms];  // 2 layers * 64*64 tiles, allocated on demand
static int g_dn_room = -1, g_dn_stable, g_dn_last_room = -1;
static bool g_dn_link_left[kDungRooms], g_dn_link_right[kDungRooms];  // room pairs seen connected by walking

static int DungTileAddr(const BgLayer *l, int tx, int ty) {
  int a = l->tilemapAdr + ((ty & 0x1f) << 5 | (tx & 0x1f));
  if ((tx & 0x20) && l->tilemapWider) a += 0x400;
  if ((ty & 0x20) && l->tilemapHigher) a += l->tilemapWider ? 0x800 : 0x400;
  return a & 0x7fff;
}

// Halves of one 512 pixel wide room can be unrelated places. Remember the ones the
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

// Let the game's own room builder draw a room that has not been visited, then
// put all of its memory back, so nothing in the running game changes.
static void DungNeighbor_Preload(int room) {
  if (g_dn_snap[room])
    return;  // a copy taken while walking there is more up to date
  uint8 *bak = (uint8 *)malloc(0x20000);
  uint16 *snap = (uint16 *)malloc(2 * 4096 * sizeof(uint16));
  if (!bak || !snap) {
    free(bak);
    free(snap);
    return;
  }
  memcpy(bak, g_ram, 0x20000);
  dungeon_room_index = room;
  Dungeon_LoadRoom();
  memcpy(snap, dung_bg1, 4096 * sizeof(uint16));
  memcpy(snap + 4096, dung_bg2, 4096 * sizeof(uint16));
  memcpy(g_ram, bak, 0x20000);
  free(bak);
  g_dn_snap[room] = snap;
}

// The doors of the current room tell which rooms and halves are really connected
static void DungNeighbor_ScanDoors(int room) {
  if ((uint8)cur_palace_index_x2 == 0xff)
    return;
  // Preloading replaces the door list, so copy it first
  uint16 addrs[16], types[16], dirs[16];
  for (int i = 0; i < 16; i++) {
    addrs[i] = dung_door_tilemap_address[i];
    types[i] = door_type_and_slot[i] & 0xff;
    dirs[i] = dung_door_direction[i] & 3;
  }
  for (int i = 0; i < 16; i++) {
    int type = types[i], dir = dirs[i];
    // Only west and east doors matter; skip ways outside and walls not yet bombed
    if (!addrs[i] || dir < 2 || (type >= kDoorType_EntranceDoor && type <= kDoorType_ExitToOw) ||
        type == kDoorType_BreakableWall || type == kDoorType_LgExplosion)
      continue;
    bool left_half = (addrs[i] / 2 & 63) < 32;
    if (left_half != (dir == 2)) {
      g_dn_half_link[room] = true;  // a door in the middle joins the two halves
    } else if (dir == 2 && room > 0) {
      g_dn_link_left[room] = g_dn_link_right[room - 1] = true;
      DungNeighbor_Preload(room - 1);
    } else if (dir == 3 && room + 1 < kDungRooms) {
      g_dn_link_right[room] = g_dn_link_left[room + 1] = true;
      DungNeighbor_Preload(room + 1);
    }
  }
}

static void DungNeighbor_Snapshot() {
  DungNeighbor_TrackHalf();
  Ppu *ppu = g_zenv.ppu;
  int room = dungeon_room_index;
  if (main_module_index != 7 || submodule_index != 0 || room >= kDungRooms) {
    g_dn_room = -1;
    return;
  }
  if (room != g_dn_room) {
    // Remember which rooms are really connected left/right (also across the 16-room row boundary).
    if (g_dn_last_room >= 0 && g_dn_last_room != room) {
      if (room == g_dn_last_room + 1)
        g_dn_link_right[g_dn_last_room] = g_dn_link_left[room] = true;
      else if (room == g_dn_last_room - 1)
        g_dn_link_left[g_dn_last_room] = g_dn_link_right[room] = true;
    }
    g_dn_last_room = room;
    g_dn_room = room;
    g_dn_stable = 0;
    return;
  }
  g_dn_stable++;
  if (g_dn_stable == 2)
    DungNeighbor_ScanDoors(room);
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
  for (int l = 0; l < 2; l++) {
    const BgLayer *bg = &ppu->bgLayer[l];
    uint16 *dst = g_dn_snap[room] + l * 4096;
    for (int ty = 0; ty < 64; ty++)
      for (int tx = 0; tx < 64; tx++)
        dst[ty * 64 + tx] = ppu->vram[DungTileAddr(bg, tx, ty)];
  }
}

static void DungNeighbor_PatchSide(Ppu *ppu, const uint16 *snap, bool is_left, int x_from, int x_to) {
  if (x_to <= x_from)
    return;
  for (int l = 0; l < 2; l++) {
    const BgLayer *bg = &ppu->bgLayer[l];
    int hs = bg->hScroll, vs = bg->vScroll;
    int tc_lo = (hs + x_from) >> 3, tc_hi = (hs + x_to - 1) >> 3;
    int tr_lo = vs >> 3, tr_hi = (vs + 239) >> 3;
    // Without a cached neighbour: repeat the two tile columns next to the room's outer edge.
    int edge = is_left ? tc_hi + 1 : tc_lo - 1;
    for (int tc = tc_lo; tc <= tc_hi; tc++) {
      for (int tr = tr_lo; tr <= tr_hi; tr++) {
        if (g_ow_nb_patch_count >= kOwNbMaxPatches)
          return;
        int tx = tc & 63, ty = tr & 63;
        int addr = DungTileAddr(bg, tx, ty);
        uint16 tile;
        if (snap) {
          tile = snap[l * 4096 + ty * 64 + tx];
        } else {
          int dist = is_left ? edge - tc : tc - edge;  // 1, 2, 3, ...
          int src = is_left ? edge + ((dist - 1) & 1) : edge - ((dist - 1) & 1);
          tile = ppu->vram[DungTileAddr(bg, src & 63, ty)];
        }
        g_ow_nb_patch_addr[g_ow_nb_patch_count] = addr;
        g_ow_nb_patch_old[g_ow_nb_patch_count] = ppu->vram[addr];
        g_ow_nb_patch_count++;
        ppu->vram[addr] = tile;
      }
    }
  }
}

// Whether a cached tile may be shown while scrolling from room 'old' to room 'now'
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

static void ConfigurePpuSideSpace() {
  // Let PPU impl know about the maximum allowed extra space on the sides and bottom
  int extra_right = 0, extra_left = 0, extra_bottom = 0;
//  printf("main %d, sub %d  (%d, %d, %d)\n", main_module_index, submodule_index, BG2HOFS_copy2, room_bounds_x.v[2 | (quadrant_fullsize_x >> 1)], quadrant_fullsize_x >> 1);
  int mod = main_module_index;
  if (mod == 14)
    mod = saved_module_for_menu;
  if (mod == 9) {
    if (main_module_index == 14 && submodule_index == 7 && overworld_map_state >= 4) {
      // World map
      extra_left = kPpuExtraLeftRight, extra_right = kPpuExtraLeftRight;
      extra_bottom = 16;
    } else {
      // outdoors
      extra_left = BG2HOFS_copy2 - ow_scroll_vars0.xstart;
      extra_right = ow_scroll_vars0.xend - BG2HOFS_copy2;
      extra_bottom = ow_scroll_vars0.yend - BG2VOFS_copy2;
      OwNeighbor_Apply(&extra_left, &extra_right);
    }
  } else if (mod == 7) {
    // indoors, except when the light cone is in use
    if (!(hdr_dungeon_dark_with_lantern && TS_copy != 0)) {
      int qm = quadrant_fullsize_x >> 1;
      extra_left = IntMax(BG2HOFS_copy2 - room_bounds_x.v[qm], 0);
      extra_right = IntMax(room_bounds_x.v[qm + 2] - BG2HOFS_copy2, 0);
      DungNeighbor_Apply(qm, &extra_left, &extra_right);
    }

    int qy = quadrant_fullsize_y >> 1;
    extra_bottom = IntMax(room_bounds_y.v[qy + 2] - BG2VOFS_copy2, 0);
  } else if (mod == 20 || mod == 0 || mod == 1) {
    extra_left = kPpuExtraLeftRight, extra_right = kPpuExtraLeftRight;
    extra_bottom = 16;
  }
  PpuSetExtraSideSpace(g_zenv.ppu, extra_left, extra_right, extra_bottom);
}

void ZeldaDrawPpuFrame(uint8 *pixel_buffer, size_t pitch, uint32 render_flags) {
  SimpleHdma hdma_chans[2];

  PpuBeginDrawing(g_zenv.ppu, pixel_buffer, pitch, render_flags);

  DungNeighbor_Snapshot();

  dma_startDma(g_zenv.dma, HDMAEN_copy, true);

  SimpleHdma_Init(&hdma_chans[0], &g_zenv.dma->channel[6]);
  SimpleHdma_Init(&hdma_chans[1], &g_zenv.dma->channel[7]);

  // Cheat: Let the PPU impl know about the hdma perspective correction so it can avoid guessing.
  if ((render_flags & kPpuRenderFlags_4x4Mode7) && g_zenv.ppu->mode == 7) {
    if (hdma_chans[0].table == kMapModeHdma0)
      PpuSetMode7PerspectiveCorrection(g_zenv.ppu, kMapMode_Zooms1[0], kMapMode_Zooms1[223]);
    else if (hdma_chans[0].table == kMapModeHdma1)
      PpuSetMode7PerspectiveCorrection(g_zenv.ppu, kMapMode_Zooms2[0], kMapMode_Zooms2[223]);
    else if (hdma_chans[0].table == kAttractIndirectHdmaTab)
      PpuSetMode7PerspectiveCorrection(g_zenv.ppu, hdma_table_dynamic[0], hdma_table_dynamic[223]);
    else
      PpuSetMode7PerspectiveCorrection(g_zenv.ppu, 0, 0);
  }

  if (g_zenv.ppu->extraLeftRight != 0 || render_flags & kPpuRenderFlags_Height240)
    ConfigurePpuSideSpace();

  int height = render_flags & kPpuRenderFlags_Height240 ? 240 : 224;
  // Make sure no stale patch state exists if the side space wasn't configured this frame.
  if (!(g_zenv.ppu->extraLeftRight != 0 || render_flags & kPpuRenderFlags_Height240))
    g_ow_nb_patch_count = 0;

  for (int i = 0; i <= height; i++) {
    if (i == 128 && irq_flag) {
      zelda_ppu_write(BG3HOFS, selectfile_var8);
      zelda_ppu_write(BG3HOFS, selectfile_var8 >> 8);
      zelda_ppu_write(BG3VOFS, 0);
      zelda_ppu_write(BG3VOFS, 0);
      if (irq_flag & 0x80) {
        irq_flag = 0;
        zelda_snes_dummy_write(NMITIMEN, 0x81);
      }
    }
    ppu_runLine(g_zenv.ppu, i);
    SimpleHdma_DoLine(&hdma_chans[0]);
    SimpleHdma_DoLine(&hdma_chans[1]);
  }
  OwNeighbor_Restore();
  Minimap_Draw(pixel_buffer, pitch, render_flags);
}

void HdmaSetup(uint32 addr6, uint32 addr7, uint8 transfer_unit, uint8 reg6, uint8 reg7, uint8 indirect_bank) {
  Dma *dma = g_zenv.dma;
  if (addr6) {
    dma_write(dma, DMAP6, transfer_unit);
    dma_write(dma, BBAD6, reg6);
    dma_write(dma, A1T6L, addr6);
    dma_write(dma, A1T6H, addr6 >> 8);
    dma_write(dma, A1B6, addr6 >> 16);
    dma_write(dma, DAS60, indirect_bank);
  }
  dma_write(dma, DMAP7, transfer_unit);
  dma_write(dma, BBAD7, reg7);
  dma_write(dma, A1T7L, addr7);
  dma_write(dma, A1T7H, addr7 >> 8);
  dma_write(dma, A1B7, addr7 >> 16);
  dma_write(dma, DAS70, indirect_bank);
}

static void ZeldaInitializationCode() {
  zelda_snes_dummy_write(NMITIMEN, 0);
  zelda_snes_dummy_write(HDMAEN, 0);
  zelda_snes_dummy_write(MDMAEN, 0);

  Sound_LoadIntroSongBank();

  Startup_InitializeMemory();

  animated_tile_data_src = 0xa680;
  dma_source_addr_9 = 0xb280;
  dma_source_addr_14 = 0xb280 + 0x60;
  zelda_snes_dummy_write(NMITIMEN, 0x81);
}

static void ClearOamBuffer() {  // 80841e
  for (int i = 0; i < 128; i++)
    oam_buf[i].y = 0xf0;
}

static void ZeldaRunGameLoop() {
  frame_counter++;
  ClearOamBuffer();
  Module_MainRouting();
  NMI_PrepareSprites();
  nmi_boolean = 0;
}

void ZeldaInitialize() {
  g_zenv.dma = dma_init(NULL);
  g_zenv.ppu = ppu_init(NULL);
  g_zenv.ram = g_ram;
  g_zenv.sram = (uint8*)calloc(8192, 1);
  g_zenv.vram = g_zenv.ppu->vram;
  g_zenv.player = SpcPlayer_Create();
  SpcPlayer_Initialize(g_zenv.player);
  dma_reset(g_zenv.dma);
  ppu_reset(g_zenv.ppu);
}

static void ZeldaRunPolyLoop() {
  if (intro_did_run_step && !nmi_flag_update_polyhedral) {
    Poly_RunFrame();
    intro_did_run_step = 0;
    nmi_flag_update_polyhedral = 0xff;
  }
}

void ZeldaRunFrameInternal(uint16 input, int run_what) {
  if (animated_tile_data_src == 0)
    ZeldaInitializationCode();

  if (run_what & 2)
    ZeldaRunPolyLoop();
  if (run_what & 1)
    ZeldaRunGameLoop();
  Interrupt_NMI(input);
}


static int IncrementCrystalCountdown(uint8 *a, int v) {
  int t = *a + v;
  *a = t;
  return t >> 8;
}

int frame_ctr_dbg;
static uint8 *g_emu_memory_ptr;
static ZeldaRunFrameFunc *g_emu_runframe;
static ZeldaSyncAllFunc *g_emu_syncall;

void ZeldaSetupEmuCallbacks(uint8 *emu_ram, ZeldaRunFrameFunc *func, ZeldaSyncAllFunc *sync_all) {
  g_emu_memory_ptr = emu_ram;
  g_emu_runframe = func;
  g_emu_syncall = sync_all;
}

static void EmuSynchronizeWholeState() {
  if (g_emu_syncall)
    g_emu_syncall();
}

// |ptr| must be a pointer into g_ram, will synchronize the RAM memory with the
// emulator.
static void EmuSyncMemoryRegion(void *ptr, size_t n) {
  uint8 *data = (uint8 *)ptr;
  assert(data >= g_ram && data < g_ram + 0x20000);
  if (g_emu_memory_ptr)
    memcpy(g_emu_memory_ptr + (data - g_ram), data, n);
}

static void Startup_InitializeMemory() {  // 8087c0
  memset(g_ram + 0x0, 0, 0x2000);
  main_palette_buffer[0] = 0;
  srm_var1 = 0;
  uint8 *sram = g_zenv.sram;
  if (WORD(sram[0x3e5]) != 0x55aa)
    WORD(sram[0x3e5]) = 0;
  if (WORD(sram[0x8e5]) != 0x55aa)
    WORD(sram[0x8e5]) = 0;
  if (WORD(sram[0xde5]) != 0x55aa)
    WORD(sram[0xde5]) = 0;
  INIDISP_copy = 0x80;
  flag_update_cgram_in_nmi++;
}

void ByteArray_AppendVl(ByteArray *arr, uint32 v) {
  for (; v >= 255; v -= 255)
    ByteArray_AppendByte(arr, 255);
  ByteArray_AppendByte(arr, v);
}

void saveFunc(void *ctx_in, void *data, size_t data_size) {
  ByteArray_AppendData((ByteArray *)ctx_in, data, data_size);
}

typedef struct LoadFuncState {
  uint8 *p, *pend;
} LoadFuncState;

void loadFunc(void *ctx, void *data, size_t data_size) {
  LoadFuncState *st = (LoadFuncState *)ctx;
  assert(st->pend - st->p >= data_size);
  memcpy(data, st->p, data_size);
  st->p += data_size;
}

static void InternalSaveLoad(SaveLoadFunc *func, void *ctx) {
  uint8 junk[58] = { 0 };
  func(ctx, junk, 27);
  func(ctx, g_zenv.player->ram, 0x10000);  // apu ram
  func(ctx, junk, 40); // junk
  dsp_saveload(g_zenv.player->dsp, func, ctx); // 3024 bytes of dsp
  func(ctx, junk, 15); // spc junk
  dma_saveload(g_zenv.dma, func, ctx); // 192 bytes of dma state
  ppu_saveload(g_zenv.ppu, func, ctx); // 66619 + 512 + 174
  func(ctx, g_zenv.sram, 0x2000);  // 8192 bytes of sram
  func(ctx, junk, 58); // snes junk
  func(ctx, g_zenv.ram, 0x20000);  // 0x20000 bytes of ram
  func(ctx, junk, 4); // snes junk
}

void ZeldaReset(bool preserve_sram) {
  frame_ctr_dbg = 0;
  dma_reset(g_zenv.dma);
  ppu_reset(g_zenv.ppu);
  memset(g_zenv.ram, 0, 0x20000);
  if (!preserve_sram)
    memset(g_zenv.sram, 0, 0x2000);
  ZeldaApuLock();
  ZeldaRestoreMusicAfterLoad_Locked(true);
  ZeldaApuUnlock();
  EmuSynchronizeWholeState();

}

static void LoadSnesState(SaveLoadFunc *func, void *ctx) {
  // Do the actual loading
  ZeldaApuLock();
  InternalSaveLoad(func, ctx);
  memcpy(g_zenv.ram + 0x1DBA0, g_zenv.ram + 0x1b00, 224 * 2); // hdma table was moved

  ZeldaRestoreMusicAfterLoad_Locked(false);
  ZeldaApuUnlock();
  EmuSynchronizeWholeState();
}

static void SaveSnesState(SaveLoadFunc *func, void *ctx) {
  memcpy(g_zenv.ram + 0x1b00, g_zenv.ram + 0x1DBA0, 224 * 2); // hdma table was moved
  ZeldaApuLock();
  ZeldaSaveMusicStateToRam_Locked();
  InternalSaveLoad(func, ctx);
  ZeldaApuUnlock();
}

typedef struct StateRecorder {
  uint16 last_inputs;
  uint32 frames_since_last;
  uint32 total_frames;

  // For replay
  uint32 replay_pos, replay_pos_last_complete;
  uint32 replay_frame_counter;
  uint32 replay_next_cmd_at;
  uint8 replay_cmd;
  bool replay_mode;

  ByteArray log;
  ByteArray base_snapshot;
} StateRecorder;

static StateRecorder state_recorder;

void StateRecorder_Init(StateRecorder *sr) {
  memset(sr, 0, sizeof(*sr));
}

void StateRecorder_RecordCmd(StateRecorder *sr, uint8 cmd) {
  int frames = sr->frames_since_last;
  sr->frames_since_last = 0;
  int x = (cmd < 0xc0) ? 0xf : 0x1;
  ByteArray_AppendByte(&sr->log, cmd | (frames < x ? frames : x));
  if (frames >= x)
    ByteArray_AppendVl(&sr->log, frames - x);
}

void StateRecorder_Record(StateRecorder *sr, uint16 inputs) {
  uint16 diff = inputs ^ sr->last_inputs;
  if (diff != 0) {
    sr->last_inputs = inputs;
    //    printf("0x%.4x %d: ", diff, sr->frames_since_last);
    //    size_t lb = sr->log.size;
    for (int i = 0; i < 12; i++) {
      if ((diff >> i) & 1)
        StateRecorder_RecordCmd(sr, i << 4);
    }
    //    while (lb < sr->log.size)
    //      printf("%.2x ", sr->log.data[lb++]);
    //    printf("\n");
  }
  sr->frames_since_last++;
  sr->total_frames++;
}

void StateRecorder_RecordPatchByte(StateRecorder *sr, uint32 addr, const uint8 *value, int num) {
  assert(addr < 0x20000);

  //  printf("%d: PatchByte(0x%x, 0x%x. %d): ", sr->frames_since_last, addr, *value, num);
  //  size_t lb = sr->log.size;
  int lq = (num - 1) <= 3 ? (num - 1) : 3;
  StateRecorder_RecordCmd(sr, 0xc0 | (addr & 0x10000 ? 2 : 0) | lq << 2);
  if (lq == 3)
    ByteArray_AppendVl(&sr->log, num - 1 - 3);
  ByteArray_AppendByte(&sr->log, addr >> 8);
  ByteArray_AppendByte(&sr->log, addr);
  for (int i = 0; i < num; i++)
    ByteArray_AppendByte(&sr->log, value[i]);
  //  while (lb < sr->log.size)
  //    printf("%.2x ", sr->log.data[lb++]);
  //  printf("\n");
}

/*void ReadFromFile(FILE *f, void *data, size_t n) {
  if (fread(data, 1, n, f) != n)
    Die("fread failed\n");
}*/

void ReadFromFile(SDL_RWops *stream, void *data, size_t n) {
  size_t bytesRead = SDL_RWread(stream, data, 1, n);
  if (bytesRead != n) {
    Die("SDL_RWread failed");
  }
}

void StateRecorder_Load(StateRecorder *sr, SDL_RWops *f, bool replay_mode) {
  // todo: fix robustness on invalid data.
  uint32 hdr[8] = { 0 };
  ReadFromFile(f, hdr, sizeof(hdr));

  assert(hdr[0] == 1);

  sr->total_frames = hdr[1];
  ByteArray_Resize(&sr->log, hdr[2]);
  ReadFromFile(f, sr->log.data, sr->log.size);
  sr->last_inputs = hdr[3];
  sr->frames_since_last = hdr[4];

  ByteArray_Resize(&sr->base_snapshot, (hdr[5] & 1) ? hdr[6] : 0);
  ReadFromFile(f, sr->base_snapshot.data, sr->base_snapshot.size);

  sr->replay_next_cmd_at = 0;

  sr->replay_mode = replay_mode;
  if (replay_mode) {
    sr->frames_since_last = 0;
    sr->last_inputs = 0;
    sr->replay_pos = sr->replay_pos_last_complete = 0;
    sr->replay_frame_counter = 0;
    // Load snapshot from |base_snapshot_|, or reset if empty.

    if (sr->base_snapshot.size) {
      LoadFuncState state = { sr->base_snapshot.data, sr->base_snapshot.data + sr->base_snapshot.size };
      LoadSnesState(&loadFunc, &state);
      assert(state.p == state.pend);
    } else {
      ZeldaReset(false);
    }
  } else {
    // Resume replay from the saved position?
    sr->replay_pos = sr->replay_pos_last_complete = hdr[5] >> 1;
    sr->replay_frame_counter = hdr[7];
    sr->replay_mode = (sr->replay_frame_counter != 0);

    ByteArray arr = { 0 };
    ByteArray_Resize(&arr, hdr[6]);
    ReadFromFile(f, arr.data, arr.size);
    LoadFuncState state = { arr.data, arr.data + arr.size };
    LoadSnesState(&loadFunc, &state);
    ByteArray_Destroy(&arr);
    assert(state.p == state.pend);
  }
}

/*void StateRecorder_Save(StateRecorder *sr, FILE *f) {
  uint32 hdr[8] = { 0 };
  ByteArray arr = { 0 };
  SaveSnesState(&saveFunc, &arr);
  assert(sr->base_snapshot.size == 0 || sr->base_snapshot.size == arr.size);

  hdr[0] = 1;
  hdr[1] = sr->total_frames;
  hdr[2] = (uint32)sr->log.size;
  hdr[3] = sr->last_inputs;
  hdr[4] = sr->frames_since_last;
  hdr[5] = sr->base_snapshot.size ? 1 : 0;
  hdr[6] = (uint32)arr.size;
  // If saving while in replay mode, also need to persist
  // sr->replay_pos_last_complete and sr->replay_frame_counter
  // so the replaying can be resumed.
  if (sr->replay_mode) {
    hdr[5] |= sr->replay_pos_last_complete << 1;
    hdr[7] = sr->replay_frame_counter;
  }
  fwrite(hdr, 1, sizeof(hdr), f);
  fwrite(sr->log.data, 1, hdr[2], f);
  fwrite(sr->base_snapshot.data, 1, sr->base_snapshot.size, f);
  fwrite(arr.data, 1, arr.size, f);

  ByteArray_Destroy(&arr);
}*/

void StateRecorder_Save(StateRecorder* sr, SDL_RWops* rwops) {
  uint32 hdr[8] = { 0 };
  ByteArray arr = { 0 };
  SaveSnesState(&saveFunc, &arr);
  assert(sr->base_snapshot.size == 0 || sr->base_snapshot.size == arr.size);

  hdr[0] = 1;
  hdr[1] = sr->total_frames;
  hdr[2] = (uint32)sr->log.size;
  hdr[3] = sr->last_inputs;
  hdr[4] = sr->frames_since_last;
  hdr[5] = sr->base_snapshot.size ? 1 : 0;
  hdr[6] = (uint32)arr.size;
  // If saving while in replay mode, also need to persist
  // sr->replay_pos_last_complete and sr->replay_frame_counter
  // so the replaying can be resumed.
  if (sr->replay_mode) {
    hdr[5] |= sr->replay_pos_last_complete << 1;
    hdr[7] = sr->replay_frame_counter;
  }
  SDL_RWwrite(rwops, hdr, sizeof(hdr), 1);
  SDL_RWwrite(rwops, sr->log.data, hdr[2], 1);
  SDL_RWwrite(rwops, sr->base_snapshot.data, sr->base_snapshot.size, 1);
  SDL_RWwrite(rwops, arr.data, arr.size, 1);

  ByteArray_Destroy(&arr);
}

void StateRecorder_ClearKeyLog(StateRecorder *sr) {
  printf("Clearing key log!\n");
  sr->base_snapshot.size = 0;
  SaveSnesState(&saveFunc, &sr->base_snapshot);
  ByteArray old_log = sr->log;
  int old_frames_since_last = sr->frames_since_last;
  memset(&sr->log, 0, sizeof(sr->log));
  // If there are currently any active inputs, record them initially at timestamp 0.
  sr->frames_since_last = 0;
  if (sr->last_inputs) {
    for (int i = 0; i < 12; i++) {
      if ((sr->last_inputs >> i) & 1)
        StateRecorder_RecordCmd(sr, i << 4);
    }
  }
  if (sr->replay_mode) {
    // When clearing the key log while in replay mode, we want to keep
    // replaying but discarding all key history up until this point.
    if (sr->replay_next_cmd_at != 0xffffffff) {
      sr->replay_next_cmd_at -= old_frames_since_last;
      sr->frames_since_last = sr->replay_next_cmd_at;
      sr->replay_pos_last_complete = (uint32)sr->log.size;
      StateRecorder_RecordCmd(sr, sr->replay_cmd);
      int old_replay_pos = sr->replay_pos;
      sr->replay_pos = (uint32)sr->log.size;
      ByteArray_AppendData(&sr->log, old_log.data + old_replay_pos, old_log.size - old_replay_pos);
    }
    sr->total_frames -= sr->replay_frame_counter;
    sr->replay_frame_counter = 0;
  } else {
    sr->total_frames = 0;
  }
  ByteArray_Destroy(&old_log);
  sr->frames_since_last = 0;
}

uint16 StateRecorder_ReadNextReplayState(StateRecorder *sr) {
  assert(sr->replay_mode);
  while (sr->frames_since_last >= sr->replay_next_cmd_at) {
    int replay_pos = sr->replay_pos;
    if (replay_pos != sr->replay_pos_last_complete) {
      // Apply next command
      sr->frames_since_last = 0;
      if (sr->replay_cmd < 0xc0) {
        sr->last_inputs ^= 1 << (sr->replay_cmd >> 4);
      } else if (sr->replay_cmd < 0xd0) {
        int nb = 1 + ((sr->replay_cmd >> 2) & 3);
        uint8 t;
        if (nb == 4) do {
          nb += t = sr->log.data[replay_pos++];
        } while (t == 255);
        uint32 addr = ((sr->replay_cmd >> 1) & 1) << 16;
        addr |= sr->log.data[replay_pos++] << 8;
        addr |= sr->log.data[replay_pos++];
        do {
          g_ram[addr & 0x1ffff] = sr->log.data[replay_pos++];
          EmuSyncMemoryRegion(&g_ram[addr & 0x1ffff], 1);
        } while (addr++, --nb);
      } else {
        assert(0);
      }
    }
    sr->replay_pos_last_complete = replay_pos;
    if (replay_pos >= sr->log.size) {
      sr->replay_pos = replay_pos;
      sr->replay_next_cmd_at = 0xffffffff;
      break;
    }
    // Read the next one
    uint8 cmd = sr->log.data[replay_pos++], t;
    int mask = (cmd < 0xc0) ? 0xf : 0x1;
    int frames = cmd & mask;
    if (frames == mask) do {
      frames += t = sr->log.data[replay_pos++];
    } while (t == 255);
    sr->replay_next_cmd_at = frames;
    sr->replay_cmd = cmd;
    sr->replay_pos = replay_pos;
  }
  sr->frames_since_last++;
  // Turn off replay mode after we reached the final frame position
  if (++sr->replay_frame_counter >= sr->total_frames) {
    sr->replay_mode = false;
  }
  return sr->last_inputs;
}

void StateRecorder_StopReplay(StateRecorder *sr) {
  if (!sr->replay_mode)
    return;
  sr->replay_mode = false;
  sr->total_frames = sr->replay_frame_counter;
  sr->log.size = sr->replay_pos_last_complete;
}

#ifdef _DEBUG
// This can be used to read inputs from a text file for easier debugging
int InputStateReadFromFile() {
  static FILE *f;
  static uint32 next_ts, next_keys, cur_keys;
  char buf[64];
  char keys[64];

  while (state_recorder.total_frames == next_ts) {
    cur_keys = next_keys;
    if (!f)
      f = fopen("boss_bug.txt", "r");
    if (fgets(buf, sizeof(buf), f)) {
      if (sscanf(buf, "%d: %s", &next_ts, keys) == 1) keys[0] = 0;
      int i = 0;
      for (const char *s = keys; *s; s++) {
        static const char kKeys[] = "AXsSUDLRBY";
        const char *t = strchr(kKeys, *s);
        assert(t);
        i |= 1 << (t - kKeys);
      }
      next_keys = i;
    } else {
      next_ts = 0xffffffff;
    }
  }

  return cur_keys;
}
#endif

bool ZeldaRunFrame(int inputs) {

  // Avoid up/down and left/right from being pressed at the same time
  if ((inputs & 0x30) == 0x30) inputs ^= 0x30;
  if ((inputs & 0xc0) == 0xc0) inputs ^= 0xc0;

  frame_ctr_dbg++;

  bool is_replay = state_recorder.replay_mode;

  // Either copy state or apply state
  if (is_replay) {
    inputs = StateRecorder_ReadNextReplayState(&state_recorder);
  } else {
    //    input_state = InputStateReadFromFile();
    StateRecorder_Record(&state_recorder, inputs);

    // This is whether APUI00 is true or false, this is used by the ancilla code.
    uint8 apui00 = ZeldaIsMusicPlaying();
    if (apui00 != g_ram[kRam_APUI00]) {
      g_ram[kRam_APUI00] = apui00;
      EmuSyncMemoryRegion(&g_ram[kRam_APUI00], 1);
      StateRecorder_RecordPatchByte(&state_recorder, 0x648, &apui00, 1);
    }

    if (animated_tile_data_src != 0) {
      // Whenever we're no longer replaying, we'll remember what bugs were fixed,
      // but only if game is initialized.
      if (g_ram[kRam_BugsFixed] < kBugFix_Latest) {
        g_ram[kRam_BugsFixed] = kBugFix_Latest;
        EmuSyncMemoryRegion(&g_ram[kRam_BugsFixed], 1);
        StateRecorder_RecordPatchByte(&state_recorder, kRam_BugsFixed, &g_ram[kRam_BugsFixed], 1);
      }

      if (enhanced_features0 != g_wanted_zelda_features) {
        enhanced_features0 = g_wanted_zelda_features;
        EmuSyncMemoryRegion(&enhanced_features0, sizeof(enhanced_features0));
        StateRecorder_RecordPatchByte(&state_recorder, kRam_Features0, (uint8 *)&enhanced_features0, 4);
      }
    }
  }

  int run_what;
  if (g_ram[kRam_BugsFixed] < kBugFix_PolyRenderer) {
    // A previous version of this code alternated the game loop with
    // the poly renderer.
    run_what = (is_nmi_thread_active && thread_other_stack != 0x1f31) ? 2 : 1;
  } else {
    // The snes seems to let poly rendering run for a little
    // while each fram until it eventually completes a frame.
    // Simulate this by rendering the poly every n:th frame.
    run_what = (is_nmi_thread_active && IncrementCrystalCountdown(&g_ram[kRam_CrystalRotateCounter], virq_trigger)) ? 3 : 1;
    EmuSyncMemoryRegion(&g_ram[kRam_CrystalRotateCounter], 1);
  }

  if (g_emu_runframe == NULL || enhanced_features0 != 0 || g_zenv.dialogue_flags) {
    // can't compare against real impl when running with extra features.
    ZeldaRunFrameInternal(inputs, run_what);
  } else {
    g_emu_runframe(inputs, run_what);
  }

  ZeldaPushApuState();

  return is_replay;
}

void ZeldaSetLanguage(const char *language) {
  static const uint8 kDefaultConf[3] = { 0, 0, 0 };
  MemBlk found = { kDefaultConf, 3 };
  if (language) {
    size_t n = strlen(language);
    for (int i = 0; ; i++) {
      MemBlk mb = kDialogueMap(i);
      if (mb.ptr == 0) {
        fprintf(stderr, "Unable to find language '%s'\n", language);
        break;
      }
      MemBlk name = FindIndexInMemblk(mb, 0);
      if (name.size == n && !memcmp(name.ptr, language, n)) {
        found = FindIndexInMemblk(mb, 1);
        break;
      }
    }
  }
  g_zenv.dialogue_blk = kDialogue(found.ptr[0]);
  g_zenv.dialogue_font_blk = kDialogueFont(found.ptr[1]);
  g_zenv.dialogue_flags = found.ptr[2];
}


static const char *const kReferenceSaves[] = {
  "Chapter 1 - Zelda's Rescue.sav",
  "Chapter 2 - After Eastern Palace.sav",
  "Chapter 3 - After Desert Palace.sav",
  "Chapter 4 - After Tower of Hera.sav",
  "Chapter 5 - After Hyrule Castle Tower.sav",
  "Chapter 6 - After Dark Palace.sav",
  "Chapter 7 - After Swamp Palace.sav",
  "Chapter 8 - After Skull Woods.sav",
  "Chapter 9 - After Gargoyle's Domain.sav",
  "Chapter 10 - After Ice Palace.sav",
  "Chapter 11 - After Misery Mire.sav",
  "Chapter 12 - After Turtle Rock.sav",
  "Chapter 13 - After Ganon's Tower.sav",
};

/*
void SaveLoadSlot(int cmd, int which) {
  char name[128];
  if (which & 256) {
    if (cmd == kSaveLoad_Save)
      return;
    sprintf(name, "saves/ref/%s", kReferenceSaves[which - 256]);
  } else {
    sprintf(name, "saves/save%d.sav", which);
  }
  FILE *f = fopen(name, cmd != kSaveLoad_Save ? "rb" : "wb");
  if (f) {
    printf("*** %s slot %d\n",
      cmd == kSaveLoad_Save ? "Saving" : cmd == kSaveLoad_Load ? "Loading" : "Replaying", which);

    if (cmd != kSaveLoad_Save)
      StateRecorder_Load(&state_recorder, f, cmd == kSaveLoad_Replay);
    else
      StateRecorder_Save(&state_recorder, f);

    fclose(f);
  }
}*/

void SaveLoadSlot(int cmd, int which) {
  char name[128];
  SDL_RWops* rwops;

  if (which & 256) {
    if (cmd == kSaveLoad_Save)
      return;
    snprintf(name, sizeof(name), "saves/ref/%s", kReferenceSaves[which - 256]);
  } else {
    snprintf(name, sizeof(name), "saves/save%d.sav", which);
  }

  rwops = SDL_RWFromFileInExternal(name, cmd != kSaveLoad_Save ? "rb" : "wb");
  if (rwops) {
    printf("*** %s slot %d\n",
           cmd == kSaveLoad_Save ? "Saving" : cmd == kSaveLoad_Load ? "Loading" : "Replaying", which);

    if (cmd != kSaveLoad_Save)
      StateRecorder_Load(&state_recorder, rwops, cmd == kSaveLoad_Replay);
    else
      StateRecorder_Save(&state_recorder, rwops);

    SDL_RWclose(rwops);
  }
}

typedef struct StateRecoderMultiPatch {
  uint32 count;
  uint32 addr;
  uint8 vals[256];
} StateRecoderMultiPatch;


void StateRecoderMultiPatch_Init(StateRecoderMultiPatch *mp) {
  mp->count = mp->addr = 0;
}

void StateRecoderMultiPatch_Commit(StateRecoderMultiPatch *mp) {
  if (mp->count)
    StateRecorder_RecordPatchByte(&state_recorder, mp->addr, mp->vals, mp->count);
}

void StateRecoderMultiPatch_Patch(StateRecoderMultiPatch *mp, uint32 addr, uint8 value) {
  if (mp->count >= 256 || addr != mp->addr + mp->count) {
    StateRecoderMultiPatch_Commit(mp);
    mp->addr = addr;
    mp->count = 0;
  }
  mp->vals[mp->count++] = value;
  g_ram[addr] = value;
  EmuSyncMemoryRegion(&g_ram[addr], 1);
}

void PatchCommand(char c) {
  StateRecoderMultiPatch mp;

  StateRecoderMultiPatch_Init(&mp);
  if (c == 'w') {
    StateRecoderMultiPatch_Patch(&mp, 0xf372, 80);  // health filler
    StateRecoderMultiPatch_Patch(&mp, 0xf373, 80);  // magic filler
    //    b.Patch(0x1FE01, 25);
  } else if (c == 'W') {
    StateRecoderMultiPatch_Patch(&mp, 0xf375, 10);  // link_bomb_filler
    StateRecoderMultiPatch_Patch(&mp, 0xf376, 10);  // link_arrow_filler
    uint16 rupees = link_rupees_goal + 100;
    StateRecoderMultiPatch_Patch(&mp, 0xf360, rupees);  // link_rupees_goal
    StateRecoderMultiPatch_Patch(&mp, 0xf361, rupees >> 8);  // link_rupees_goal
  } else if (c == 'k') {
    StateRecorder_ClearKeyLog(&state_recorder);
  } else if (c == 'o') {
    StateRecoderMultiPatch_Patch(&mp, 0xf36f, 1);
  } else if (c == 'l') {
    StateRecorder_StopReplay(&state_recorder);
  } else if (c == 'E') {
    StateRecoderMultiPatch_Patch(&mp, 0x37f, g_ram[0x37f] ^ 1);
  }
  StateRecoderMultiPatch_Commit(&mp);
}

/*
void ZeldaReadSram() {
  FILE *f = fopen("saves/sram.dat", "rb");
  if (f) {
    if (fread(g_zenv.sram, 1, 8192, f) != 8192)
      fprintf(stderr, "Error reading saves/sram.dat\n");
    fclose(f);
    EmuSynchronizeWholeState();
  }
}

void ZeldaWriteSram() {
  rename("saves/sram.dat", "saves/sram.bak");
  FILE *f = fopen("saves/sram.dat", "wb");
  if (f) {
    fwrite(g_zenv.sram, 1, 8192, f);
    fclose(f);
  } else {
    fprintf(stderr, "Unable to write saves/sram.dat\n");
  }
}*/

SDL_RWops* SDL_RWFromFileInExternal(const char *filename, const char *mode) {
  // Get the external storage path
  const char* externalDir = SDL_AndroidGetExternalStoragePath();

  if (externalDir) {
    // Create a file path for the config file in the external storage directory
    char ExternalFilePath[256];
    snprintf(ExternalFilePath, sizeof(ExternalFilePath), "%s/%s", externalDir, filename);

    SDL_RWops *stream = SDL_RWFromFile(ExternalFilePath, mode);
    if (stream == NULL) {
      fprintf(stderr, "Failed to open file: %s\n", SDL_GetError());
      return NULL;
    }
    return stream;
  }else {
    fprintf(stderr, "External storage path not available.\n");
    return 0;
  }
}

void ZeldaReadSram() {
  SDL_RWops *stream = SDL_RWFromFileInExternal("saves/sram.dat", "rb");
  if (stream) {
    size_t bytesRead = SDL_RWread(stream, g_zenv.sram, 1, 8192);
    if (bytesRead != 8192) {
      fprintf(stderr, "Error reading saves/sram.dat\n");
    }
    SDL_RWclose(stream);
    EmuSynchronizeWholeState();
  }
}

void ZeldaWriteSram() {
  // Rename the existing file
  const char* externalPath = SDL_AndroidGetExternalStoragePath();
  if (externalPath) {
    char oldFilePath[256];
    char newFilePath[256];
    snprintf(oldFilePath, sizeof(oldFilePath), "%s/saves/sram.dat", externalPath);
    snprintf(newFilePath, sizeof(newFilePath), "%s/saves/sram.bak", externalPath);

    if (rename(oldFilePath, newFilePath) == 0) {
      printf("File renamed successfully.\n");
    } else {
      fprintf(stderr, "Error renaming file.\n");
    }
  } else {
    fprintf(stderr, "External storage path not available.\n");
  }

  SDL_RWops *stream = SDL_RWFromFileInExternal("saves/sram.dat", "wb");
  if (stream) {
    // Fill 'sram' with the data you want to write
    size_t bytesWritten = SDL_RWwrite(stream, g_zenv.sram, 1, 8192);
    if (bytesWritten != 8192) {
      fprintf(stderr, "Error writing saves/sram.dat\n");
    }
    SDL_RWclose(stream);
  } else {
    fprintf(stderr, "Unable to write saves/sram.dat\n");
  }
}
