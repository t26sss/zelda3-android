#!/usr/bin/env python3
# Draws neighbouring dungeon rooms in advance, following the doors of the room
import os, sys

Z = 'app/jni/src/src/zelda_rtl.c'
if not os.path.isfile(Z):
    sys.exit('รันสคริปต์นี้ในโฟลเดอร์ zelda3-android')

CODE = '''// Let the game's own room builder draw a room that has not been visited, then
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

'''

text = open(Z, 'rb').read().decode()
crlf = '\r\n' in text
text = text.replace('\r\n', '\n')
if 'DungNeighbor_Preload' in text:
    sys.exit('แก้ไว้แล้ว')
if 'g_dn_half_link' not in text:
    sys.exit('ต้องรัน fix_rooms.py ก่อน')

snapshot = 'static void DungNeighbor_Snapshot() {\n'
stable = '  g_dn_stable++;\n'
if text.count(snapshot) != 1 or text.count(stable) != 1:
    sys.exit('แก้ไม่ได้ (โค้ดไม่ตรง): ' + Z)
text = text.replace(snapshot, CODE + snapshot)
text = text.replace(stable, stable + '  if (g_dn_stable == 2)\n    DungNeighbor_ScanDoors(room);\n')
if '#include "dungeon.h"' not in text:
    text = text.replace('#include "overworld.h"\n', '#include "overworld.h"\n#include "dungeon.h"\n', 1)

if crlf:
    text = text.replace('\n', '\r\n')
open(Z, 'wb').write(text.encode())
print('ok:', Z)
print('เสร็จ')
