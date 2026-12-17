#!/usr/bin/env python3
# Adds touch controls + GitHub Actions APK build to zelda3-android
import os, sys

if not os.path.isfile('app/src/main/AndroidManifest.xml'):
    sys.exit('รันสคริปต์นี้ในโฟลเดอร์ zelda3-android')

NEW = {
'app/src/main/java/com/dishii/zelda3/TouchControls.java': r'''package com.dishii.zelda3;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.view.MotionEvent;
import android.view.View;

/** Translucent on-screen SNES pad drawn over the game surface. */
public class TouchControls extends View {
    // Bit positions expected by the game (see kKbdRemap in main.c)
    private static final int B = 1, Y = 1 << 1, SELECT = 1 << 2, START = 1 << 3,
            UP = 1 << 4, DOWN = 1 << 5, LEFT = 1 << 6, RIGHT = 1 << 7,
            A = 1 << 8, X = 1 << 9, L = 1 << 10, R = 1 << 11;

    private static native void nativeSetButtons(int mask);

    private static class Button {
        final int bit;
        final String label;
        float x, y, r;
        Button(int bit, String label) { this.bit = bit; this.label = label; }
    }

    private final Button[] buttons = {
        new Button(A, "A"), new Button(B, "B"), new Button(X, "X"), new Button(Y, "Y"),
        new Button(L, "L"), new Button(R, "R"),
        new Button(SELECT, "SELECT"), new Button(START, "START"),
    };

    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private float padX, padY, padR;        // d-pad
    private float hideX, hideY, hideR;     // "hide controls" button
    private int padPointer = -1;           // finger currently holding the d-pad
    private int mask;
    private boolean shown = true;

    public TouchControls(Context context) {
        super(context);
    }

    @Override
    protected void onSizeChanged(int w, int h, int oldW, int oldH) {
        // Scale with screen height, capped so buttons stay thumb-sized on tablets
        float s = Math.min(h / 360f, getResources().getDisplayMetrics().density * 1.4f);
        float edge = 32 * s;
        padR = 70 * s;
        padX = edge + padR;
        padY = h - 30 * s - padR;

        float cx = w - edge - 80 * s, cy = h - 30 * s - 80 * s, d = 52 * s, r = 28 * s;
        place(0, cx + d, cy, r);
        place(1, cx, cy + d, r);
        place(2, cx, cy - d, r);
        place(3, cx - d, cy, r);
        place(4, edge + 40 * s, 45 * s, 30 * s);
        place(5, w - edge - 40 * s, 45 * s, 30 * s);
        place(6, w / 2f - 45 * s, h - 28 * s, 20 * s);
        place(7, w / 2f + 45 * s, h - 28 * s, 20 * s);

        hideX = w / 2f;
        hideY = 24 * s;
        hideR = 16 * s;
    }

    private void place(int i, float x, float y, float r) {
        buttons[i].x = x;
        buttons[i].y = y;
        buttons[i].r = r;
    }

    public void setShown(boolean value) {
        if (shown == value) return;
        shown = value;
        release();
    }

    public void release() {
        padPointer = -1;
        send(0);
        invalidate();
    }

    private void send(int value) {
        if (value == mask) return;
        mask = value;
        nativeSetButtons(value);
        invalidate();
    }

    private static boolean inside(float x, float y, float cx, float cy, float r) {
        return (x - cx) * (x - cx) + (y - cy) * (y - cy) <= r * r;
    }

    @Override
    public boolean onTouchEvent(MotionEvent e) {
        int action = e.getActionMasked();
        int index = e.getActionIndex();
        boolean down = action == MotionEvent.ACTION_DOWN || action == MotionEvent.ACTION_POINTER_DOWN;
        boolean up = action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_POINTER_UP;

        if (action == MotionEvent.ACTION_CANCEL) {
            release();
            return true;
        }
        if (!shown) {
            if (action == MotionEvent.ACTION_UP) setShown(true);
            return true;
        }
        if (down) {
            float x = e.getX(index), y = e.getY(index);
            if (inside(x, y, hideX, hideY, hideR * 1.5f)) {
                setShown(false);
                return true;
            }
            if (padPointer < 0 && inside(x, y, padX, padY, padR * 1.3f))
                padPointer = e.getPointerId(index);
        }

        // Rebuild the state from every finger still on the screen
        int value = 0;
        for (int i = 0; i < e.getPointerCount(); i++) {
            if (up && i == index) continue;
            float x = e.getX(i), y = e.getY(i);
            if (e.getPointerId(i) == padPointer) {
                value |= direction(x - padX, y - padY);
                continue;
            }
            Button best = null;
            float bestDist = Float.MAX_VALUE;
            for (Button b : buttons) {
                float dist = (x - b.x) * (x - b.x) + (y - b.y) * (y - b.y);
                if (inside(x, y, b.x, b.y, b.r * 1.3f) && dist < bestDist) {
                    best = b;
                    bestDist = dist;
                }
            }
            if (best != null) value |= best.bit;
        }
        if (up && e.getPointerId(index) == padPointer) padPointer = -1;
        send(value);
        return true;
    }

    /** 8-way direction with a small dead zone in the middle. */
    private int direction(float dx, float dy) {
        float len = (float) Math.sqrt(dx * dx + dy * dy);
        if (len < padR * 0.2f) return 0;
        int value = 0;
        // 0.38 = sin(22.5 deg), giving eight equal sectors
        if (dx / len > 0.38f) value |= RIGHT;
        if (dx / len < -0.38f) value |= LEFT;
        if (dy / len > 0.38f) value |= DOWN;
        if (dy / len < -0.38f) value |= UP;
        return value;
    }

    @Override
    protected void onDraw(Canvas c) {
        if (!shown) return;

        paint.setColor(0x30FFFFFF);
        c.drawCircle(padX, padY, padR, paint);
        arm(c, 0, -1, UP);
        arm(c, 0, 1, DOWN);
        arm(c, -1, 0, LEFT);
        arm(c, 1, 0, RIGHT);

        for (Button b : buttons)
            circle(c, b.x, b.y, b.r, b.label, (mask & b.bit) != 0);
        circle(c, hideX, hideY, hideR, "\u00D7", false);
    }

    private void arm(Canvas c, int dx, int dy, int bit) {
        paint.setColor((mask & bit) != 0 ? 0xB0FFFFFF : 0x60FFFFFF);
        c.drawCircle(padX + dx * padR * 0.62f, padY + dy * padR * 0.62f, padR * 0.26f, paint);
    }

    private void circle(Canvas c, float x, float y, float r, String label, boolean pressed) {
        paint.setColor(pressed ? 0xB0FFFFFF : 0x50FFFFFF);
        c.drawCircle(x, y, r, paint);
        paint.setColor(0xE0000000);
        paint.setTextAlign(Paint.Align.CENTER);
        paint.setTextSize(label.length() > 1 ? r * 0.5f : r);
        c.drawText(label, x, y - (paint.ascent() + paint.descent()) / 2, paint);
    }
}
''',
'.github/workflows/build.yml': r'''name: Build APK

on:
  push:
  workflow_dispatch:

jobs:
  build:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v7

      # Runs before setup-java: sdkmanager needs the runner's newer default JDK
      - name: Install Android SDK and NDK
        run: |
          SDKMANAGER="$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager"
          yes | "$SDKMANAGER" --licenses > /dev/null || true
          "$SDKMANAGER" "platforms;android-31" "build-tools;30.0.2" "ndk;21.4.7075529"

      # Android Gradle Plugin 7.0.3 needs JDK 11
      - uses: actions/setup-java@v6
        with:
          distribution: temurin
          java-version: '11'

      - name: Build debug APK
        run: bash gradlew assembleDebug --no-daemon --stacktrace

      - uses: actions/upload-artifact@v7
        with:
          name: zelda3-apk
          path: app/build/outputs/apk/debug/*.apk
          if-no-files-found: error
''',
}

EDITS = {
'app/jni/src/src/main.c': [('\nstatic bool g_run_without_emu = 0;\n\n// Forwards\n', '\nstatic bool g_run_without_emu = 0;\n\n#ifdef __ANDROID__\n#include <jni.h>\n// Written by the Java UI thread, read by the game loop.\nstatic SDL_atomic_t g_touch_held, g_touch_tapped;\n\nJNIEXPORT void JNICALL Java_com_dishii_zelda3_TouchControls_nativeSetButtons(JNIEnv *env, jclass cls, jint mask) {\n  SDL_AtomicSet(&g_touch_held, mask);\n  // Latch presses so that a tap shorter than one frame is not lost\n  int old;\n  do {\n    old = SDL_AtomicGet(&g_touch_tapped);\n  } while (!SDL_AtomicCAS(&g_touch_tapped, old, old | mask));\n}\n#endif\n\n// Forwards\n'), ('      g_gamepad_buttons = 0;\n    inputs |= g_gamepad_buttons;\n\n    SDL_LockMutex(g_audio_mutex);\n', '      g_gamepad_buttons = 0;\n    inputs |= g_gamepad_buttons;\n#ifdef __ANDROID__\n    inputs |= SDL_AtomicGet(&g_touch_held) | SDL_AtomicSet(&g_touch_tapped, 0);\n#endif\n\n    SDL_LockMutex(g_audio_mutex);\n')],
'app/src/main/java/com/dishii/zelda3/MainActivity.java': [('import java.io.FileOutputStream;\nimport android.util.Log;\n\n//This class is the main SDLActivity and just sets up a bunch of default files\n', 'import java.io.FileOutputStream;\nimport android.util.Log;\nimport android.view.InputDevice;\nimport android.view.KeyEvent;\nimport android.view.MotionEvent;\nimport android.view.ViewGroup;\n\n//This class is the main SDLActivity and just sets up a bunch of default files\n'), ('    protected void onCreate(Bundle savedInstanceState) {\n        super.onCreate(savedInstanceState);\n\n        // Check if external storage is available\n', '    protected void onCreate(Bundle savedInstanceState) {\n        super.onCreate(savedInstanceState);\n\n        if (!mBrokenLibraries && mLayout != null) {\n            touchControls = new TouchControls(this);\n            mLayout.addView(touchControls, new ViewGroup.LayoutParams(\n                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));\n        }\n\n        // Check if external storage is available\n'), ('    }\n\n    private void writeDataToFile(File file,InputStream inputStream) {\n        try {\n', '    }\n\n    private TouchControls touchControls;\n\n    // Hide the on-screen pad while a physical controller is in use; tap the screen to restore it\n    @Override\n    public boolean dispatchKeyEvent(KeyEvent event) {\n        if (touchControls != null && KeyEvent.isGamepadButton(event.getKeyCode())) {\n            touchControls.setShown(false);\n        }\n        return super.dispatchKeyEvent(event);\n    }\n\n    @Override\n    public boolean dispatchGenericMotionEvent(MotionEvent event) {\n        if (touchControls != null && (event.getSource() & InputDevice.SOURCE_JOYSTICK) == InputDevice.SOURCE_JOYSTICK\n                && (Math.abs(event.getAxisValue(MotionEvent.AXIS_X)) > 0.5f\n                || Math.abs(event.getAxisValue(MotionEvent.AXIS_Y)) > 0.5f\n                || Math.abs(event.getAxisValue(MotionEvent.AXIS_HAT_X)) > 0.5f\n                || Math.abs(event.getAxisValue(MotionEvent.AXIS_HAT_Y)) > 0.5f)) {\n            touchControls.setShown(false);\n        }\n        return super.dispatchGenericMotionEvent(event);\n    }\n\n    // Never leave a button stuck down when the app loses focus\n    @Override\n    public void onWindowFocusChanged(boolean hasFocus) {\n        super.onWindowFocusChanged(hasFocus);\n        if (touchControls != null && !hasFocus) {\n            touchControls.release();\n        }\n    }\n\n    private void writeDataToFile(File file,InputStream inputStream) {\n        try {\n')],
'README.md': [('Android 13 users: check the releases tab for the Android 13 version of the app. \n\nNOTE: Controller only. No touch controls yet. <br>\n\nHow to Change Settings: <br>\n', 'Android 13 users: check the releases tab for the Android 13 version of the app. \n\nOn-screen touch controls are included. Tap × to hide them, tap anywhere to show them again. <br>\n\nHow to Change Settings: <br>\n')],
}

# Check everything first so a mismatch never leaves a half-patched tree
result = {}
for path, edits in EDITS.items():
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
result.update(NEW)

for path, text in result.items():
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    open(path, 'wb').write(text.encode())
    print('ok:', path)
print('เสร็จ')
