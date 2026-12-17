#!/usr/bin/env python3
# Keeps the dungeon side fill on during stairs, door animations and dialogue
import os, sys

Z = 'app/jni/src/src/zelda_rtl.c'
if not os.path.isfile(Z):
    sys.exit('รันสคริปต์นี้ในโฟลเดอร์ zelda3-android')

text = open(Z, 'rb').read().decode()
crlf = '\r\n' in text
text = text.replace('\r\n', '\n')

if 'bool settled' in text:
    sys.exit('แก้ไว้แล้ว')

old = '''  if (main_module_index != 7 || submodule_index != 0 || room >= kDungRooms)
    return;
  int max_extra = ppu->extraLeftRight;
'''
new = '''  // Submodule 2 scrolls into the next room, so that one is left to the game
  int sub = submodule_index;
  bool playing = main_module_index == 7 && sub != 2;
  bool menu = main_module_index == 14 && saved_module_for_menu == 7 && (sub == 1 || sub == 2);
  if (!(playing || menu) || room >= kDungRooms)
    return;
  // While changing floors the room number runs ahead of the picture, so cached
  // neighbours are only used when the room on screen is known to be this one
  bool settled = menu || sub == 0 || sub == 1 || sub == 3 || sub == 4 || sub == 5 ||
                 sub == 8 || sub == 9 || sub == 0x10 || sub == 0x16 || sub == 0x17;
  int max_extra = ppu->extraLeftRight;
'''
snap = 'const uint16 *snap = ('
if text.count(old) != 1 or text.count(snap) != 2:
    sys.exit('แก้ไม่ได้ (โค้ดไม่ตรง): ' + Z)
text = text.replace(old, new).replace(snap, 'const uint16 *snap = settled && (')

if crlf:
    text = text.replace('\n', '\r\n')
open(Z, 'wb').write(text.encode())
print('ok:', Z)
print('เสร็จ')
