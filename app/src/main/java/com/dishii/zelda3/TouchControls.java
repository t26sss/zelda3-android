package com.dishii.zelda3;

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
