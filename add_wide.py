#!/usr/bin/env python3
# Adds 19.5:9 / 20:9 widescreen and draws into the display cutout
import sys

S = 'app/jni/src/src/'
JAVA = 'app/src/main/java/com/dishii/zelda3/MainActivity.java'
EDITS = [
    (S + 'types.h',
     'kPpuExtraLeftRight = kEnableLargeScreen ? 96 : 0,',
     'kPpuExtraLeftRight = kEnableLargeScreen ? 120 : 0,'),
    (S + 'config.c',
     '        else if (strcmp(s, "4:3") == 0)\n',
     '        else if (strcmp(s, "19.5:9") == 0)\n'
     '          g_config.extended_aspect_ratio = (h * 13 / 6 - 256) / 2;\n'
     '        else if (strcmp(s, "20:9") == 0)\n'
     '          g_config.extended_aspect_ratio = (h * 20 / 9 - 256) / 2;\n'
     '        else if (strcmp(s, "4:3") == 0)\n'),
    (JAVA,
     '        super.onCreate(savedInstanceState);\n',
     '        super.onCreate(savedInstanceState);\n'
     '\n'
     '        // Draw beside the camera cutout instead of leaving a black bar\n'
     '        if (Build.VERSION.SDK_INT >= 28) {\n'
     '            android.view.WindowManager.LayoutParams lp = getWindow().getAttributes();\n'
     '            lp.layoutInDisplayCutoutMode =\n'
     '                    android.view.WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;\n'
     '            getWindow().setAttributes(lp);\n'
     '        }\n'),
    (JAVA.split('java/')[0] + 'AndroidManifest.xml',
     '    </application>',
     '        <!-- Huawei notch screens -->\n'
     '        <meta-data android:name="android.notch_support" android:value="true" />\n'
     '    </application>'),
    ('app/src/main/assets/zelda3.ini',
     'ExtendedAspectRatio = 18:9', 'ExtendedAspectRatio = 19.5:9'),
]

# Check every file before writing any of them
result = {}
for path, old, new in EDITS:
    try:
        text = result.get(path) or open(path, 'rb').read().decode()
    except OSError:
        sys.exit('ไม่พบไฟล์ (รันในโฟลเดอร์ zelda3-android): ' + path)
    nl = '\r\n' if '\r\n' in text else '\n'
    old, new = old.replace('\n', nl), new.replace('\n', nl)
    if new not in text:
        if text.count(old) != 1:
            sys.exit('แก้ไม่ได้ (โค้ดไม่ตรง): ' + path)
        text = text.replace(old, new)
    result[path] = text

for path, text in result.items():
    open(path, 'wb').write(text.encode())
    print('ok:', path)
print('เสร็จ')
