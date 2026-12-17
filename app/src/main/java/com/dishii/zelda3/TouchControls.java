package com.dishii.zelda3;

import android.app.AlertDialog;
import android.content.Context;
import android.content.DialogInterface;
import android.content.SharedPreferences;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.Window;
import android.view.WindowManager;
import android.widget.LinearLayout;
import android.widget.SeekBar;
import android.widget.TextView;

/**
 * Translucent on-screen SNES pad drawn over the game surface.
 *
 * Left side uses an analog stick (converted to the game's 8-way digital d-pad).
 * Opacity, size and position of every control can be changed from the in-game
 * settings dialog (gear button) and are persisted in SharedPreferences.
 */
public class TouchControls extends View {
    // Bit positions expected by the game (see kKbdRemap in main.c)
    private static final int B = 1, Y = 1 << 1, SELECT = 1 << 2, START = 1 << 3,
            UP = 1 << 4, DOWN = 1 << 5, LEFT = 1 << 6, RIGHT = 1 << 7,
            A = 1 << 8, X = 1 << 9, L = 1 << 10, R = 1 << 11;

    private static native void nativeSetButtons(int mask);
    private static native void nativeSetMinimap(float fx, float fy, float size, float aspect);

    private static final String PREFS = "touch_controls";
    private static final float MIN_CTRL_SCALE = 0.5f, MAX_CTRL_SCALE = 2.5f;

    /** One movable / resizable on-screen control. */
    private static class Control {
        final String key;
        final String label;
        final int bit;          // 0 for stick / hide / settings
        final float baseR;      // radius in "s" units at 100% size
        final float defFx, defFy;
        float fx, fy;           // centre as a fraction of the view size
        float scale = 1f;       // per-control size multiplier
        float x, y, r;          // resolved pixel geometry
        boolean isButton;

        Control(String key, String label, int bit, float baseR, float defFx, float defFy) {
            this.key = key;
            this.label = label;
            this.bit = bit;
            this.baseR = baseR;
            this.defFx = defFx;
            this.defFy = defFy;
            this.fx = defFx;
            this.fy = defFy;
        }
    }

    private final Control stick = new Control("stick", "", 0, 70, 0.131f, 0.722f);
    private final Control hide = new Control("hide", "×", 0, 16, 0.455f, 0.067f);
    private final Control gear = new Control("gear", "⚙", 0, 16, 0.545f, 0.067f);
    private final Control[] buttons = {
        new Control("A", "A", A, 28, 0.923f, 0.694f),
        new Control("B", "B", B, 28, 0.856f, 0.839f),
        new Control("X", "X", X, 28, 0.856f, 0.550f),
        new Control("Y", "Y", Y, 28, 0.790f, 0.694f),
        new Control("L", "L", L, 30, 0.092f, 0.125f),
        new Control("R", "R", R, 30, 0.908f, 0.125f),
        new Control("SELECT", "SELECT", SELECT, 20, 0.442f, 0.922f),
        new Control("START", "START", START, 20, 0.558f, 0.922f),
    };
    // Drawn by the game itself; listed here so that the editor can move and resize it
    private final Control map = new Control("map", "MAP", 0, 43, 0.896f, 0.339f);
    private final Control[] all;

    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF rect = new RectF();
    private final SharedPreferences prefs;

    // user settings
    private float opacity = 0.8f;       // 0.2 .. 1.0
    private float buttonSize = 1f;      // 0.5 .. 2.0 (all buttons)
    private float stickSize = 1f;       // 0.5 .. 2.0

    private float unit = 1f;            // pixels per radius unit
    private int viewW, viewH;

    private int stickPointer = -1;      // finger currently on the stick
    private float knobDx, knobDy;       // knob offset in px
    private int mask;
    private boolean shown = true;

    // layout edit mode
    private boolean editing;
    private Control selected;
    private Control dragging;
    private int dragPointer = -1;
    private float dragOffX, dragOffY;
    private final RectF[] tool = {new RectF(), new RectF(), new RectF(), new RectF()};
    private final RectF panel = new RectF();
    private static final int TOOL_MINUS = 0, TOOL_PLUS = 1, TOOL_RESET = 2, TOOL_DONE = 3;

    private AlertDialog dialog;

    public TouchControls(Context context) {
        super(context);
        prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        all = new Control[buttons.length + 4];
        all[buttons.length + 3] = map;
        all[0] = stick;
        all[1] = hide;
        all[2] = gear;
        System.arraycopy(buttons, 0, all, 3, buttons.length);
        for (Control c : buttons) c.isButton = true;
        hide.isButton = true;
        gear.isButton = true;
        load();
    }

    // ------------------------------------------------------------------ persistence

    private void load() {
        opacity = clamp(prefs.getFloat("opacity", 0.8f), 0.2f, 1f);
        buttonSize = clamp(prefs.getFloat("buttonSize", 1f), 0.5f, 2f);
        stickSize = clamp(prefs.getFloat("stickSize", 1f), 0.5f, 2f);
        for (Control c : all) {
            c.fx = clamp(prefs.getFloat(c.key + ".fx", c.defFx), 0f, 1f);
            c.fy = clamp(prefs.getFloat(c.key + ".fy", c.defFy), 0f, 1f);
            c.scale = clamp(prefs.getFloat(c.key + ".scale", 1f), MIN_CTRL_SCALE, MAX_CTRL_SCALE);
        }
    }

    private void save() {
        SharedPreferences.Editor ed = prefs.edit();
        ed.putFloat("opacity", opacity);
        ed.putFloat("buttonSize", buttonSize);
        ed.putFloat("stickSize", stickSize);
        for (Control c : all) {
            ed.putFloat(c.key + ".fx", c.fx);
            ed.putFloat(c.key + ".fy", c.fy);
            ed.putFloat(c.key + ".scale", c.scale);
        }
        ed.apply();
    }

    private void resetAll() {
        opacity = 0.8f;
        buttonSize = 1f;
        stickSize = 1f;
        resetLayout();
    }

    private void resetLayout() {
        for (Control c : all) {
            c.fx = c.defFx;
            c.fy = c.defFy;
            c.scale = 1f;
        }
        selected = null;
        layout();
        save();
        invalidate();
    }

    private static float clamp(float v, float lo, float hi) {
        return Math.max(lo, Math.min(hi, v));
    }

    // ------------------------------------------------------------------ layout

    @Override
    protected void onSizeChanged(int w, int h, int oldW, int oldH) {
        viewW = w;
        viewH = h;
        // Scale with screen height, capped so buttons stay thumb-sized on tablets
        unit = Math.min(h / 360f, getResources().getDisplayMetrics().density * 1.4f);
        layout();
    }

    private void layout() {
        for (Control c : all) {
            float size = c == stick ? stickSize : (c == hide || c == gear || c == map ? 1f : buttonSize);
            c.r = c.baseR * unit * size * c.scale;
            c.x = clamp(c.fx * viewW, c.r * 0.5f, viewW - c.r * 0.5f);
            c.y = clamp(c.fy * viewH, c.r * 0.5f, viewH - c.r * 0.5f);
        }
        if (viewH > 0)
            nativeSetMinimap(map.x / viewW, map.y / viewH, 2 * map.r / viewH, (float) viewW / viewH);
        float s = unit;
        float pw = 300 * s, ph = 70 * s, bw = 56 * s, bh = 34 * s;
        panel.set(viewW / 2f - pw / 2f, viewH / 2f - ph / 2f, viewW / 2f + pw / 2f, viewH / 2f + ph / 2f);
        float top = panel.bottom - bh - 8 * s;
        float gap = 8 * s;
        float total = bw * 2 + 64 * s * 2 + gap * 3;
        float left = panel.centerX() - total / 2f;
        tool[TOOL_MINUS].set(left, top, left + bw, top + bh);
        left += bw + gap;
        tool[TOOL_PLUS].set(left, top, left + bw, top + bh);
        left += bw + gap;
        tool[TOOL_RESET].set(left, top, left + 64 * s, top + bh);
        left += 64 * s + gap;
        tool[TOOL_DONE].set(left, top, left + 64 * s, top + bh);
    }

    // ------------------------------------------------------------------ public api

    public void setShown(boolean value) {
        if (shown == value) return;
        shown = value;
        release();
    }

    public void release() {
        stickPointer = -1;
        knobDx = knobDy = 0;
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

    // ------------------------------------------------------------------ touch

    @Override
    public boolean onTouchEvent(MotionEvent e) {
        if (editing) return onEditTouch(e);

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
            if (inside(x, y, hide.x, hide.y, hide.r * 1.5f)) {
                setShown(false);
                return true;
            }
            if (inside(x, y, gear.x, gear.y, gear.r * 1.5f)) {
                release();
                showSettings();
                return true;
            }
            if (stickPointer < 0 && inside(x, y, stick.x, stick.y, stick.r * 1.3f))
                stickPointer = e.getPointerId(index);
        }

        // Rebuild the state from every finger still on the screen
        int value = 0;
        boolean stickHeld = false;
        for (int i = 0; i < e.getPointerCount(); i++) {
            if (up && i == index) continue;
            float x = e.getX(i), y = e.getY(i);
            if (e.getPointerId(i) == stickPointer) {
                stickHeld = true;
                value |= updateStick(x - stick.x, y - stick.y);
                continue;
            }
            Control best = null;
            float bestDist = Float.MAX_VALUE;
            for (Control b : buttons) {
                float dist = (x - b.x) * (x - b.x) + (y - b.y) * (y - b.y);
                if (inside(x, y, b.x, b.y, b.r * 1.3f) && dist < bestDist) {
                    best = b;
                    bestDist = dist;
                }
            }
            if (best != null) value |= best.bit;
        }
        if (!stickHeld) {
            stickPointer = -1;
            knobDx = knobDy = 0;
        }
        send(value);
        invalidate();
        return true;
    }

    /** Moves the knob and converts the analog position into the 8-way d-pad bits. */
    private int updateStick(float dx, float dy) {
        float len = (float) Math.sqrt(dx * dx + dy * dy);
        float travel = stick.r * 0.55f;
        float shownLen = Math.min(len, stick.r) / stick.r * travel;
        if (len > 0) {
            knobDx = dx / len * shownLen;
            knobDy = dy / len * shownLen;
        } else {
            knobDx = knobDy = 0;
        }
        if (len < stick.r * 0.25f) return 0;
        // eight 45 degree sectors centred on the compass directions (0 = right, clockwise)
        double deg = Math.toDegrees(Math.atan2(dy, dx));
        if (deg < 0) deg += 360;
        int sector = (int) ((deg + 22.5) / 45) % 8;
        switch (sector) {
            case 0: return RIGHT;
            case 1: return RIGHT | DOWN;
            case 2: return DOWN;
            case 3: return DOWN | LEFT;
            case 4: return LEFT;
            case 5: return LEFT | UP;
            case 6: return UP;
            default: return UP | RIGHT;
        }
    }

    // ------------------------------------------------------------------ edit mode

    private boolean onEditTouch(MotionEvent e) {
        int action = e.getActionMasked();
        float x = e.getX(), y = e.getY();
        switch (action) {
            case MotionEvent.ACTION_DOWN: {
                for (int i = 0; i < tool.length; i++) {
                    if (tool[i].contains(x, y)) {
                        onTool(i);
                        return true;
                    }
                }
                if (panel.contains(x, y)) return true;
                Control hit = null;
                float bestDist = Float.MAX_VALUE;
                for (Control c : all) {
                    float dist = (x - c.x) * (x - c.x) + (y - c.y) * (y - c.y);
                    float reach = Math.max(c.r * 1.2f, 18 * unit);
                    if (dist <= reach * reach && dist < bestDist) {
                        hit = c;
                        bestDist = dist;
                    }
                }
                selected = hit;
                dragging = hit;
                if (hit != null) {
                    dragPointer = e.getPointerId(0);
                    dragOffX = hit.x - x;
                    dragOffY = hit.y - y;
                }
                invalidate();
                return true;
            }
            case MotionEvent.ACTION_MOVE:
                if (dragging != null) {
                    int idx = e.findPointerIndex(dragPointer);
                    if (idx < 0) return true;
                    float nx = e.getX(idx) + dragOffX, ny = e.getY(idx) + dragOffY;
                    dragging.fx = clamp(nx / viewW, 0f, 1f);
                    dragging.fy = clamp(ny / viewH, 0f, 1f);
                    layout();
                    invalidate();
                }
                return true;
            case MotionEvent.ACTION_UP:
            case MotionEvent.ACTION_CANCEL:
                if (dragging != null) save();
                dragging = null;
                dragPointer = -1;
                return true;
            default:
                return true;
        }
    }

    private void onTool(int tool) {
        switch (tool) {
            case TOOL_MINUS:
                if (selected != null) {
                    selected.scale = clamp(selected.scale - 0.1f, MIN_CTRL_SCALE, MAX_CTRL_SCALE);
                    layout();
                    save();
                }
                break;
            case TOOL_PLUS:
                if (selected != null) {
                    selected.scale = clamp(selected.scale + 0.1f, MIN_CTRL_SCALE, MAX_CTRL_SCALE);
                    layout();
                    save();
                }
                break;
            case TOOL_RESET:
                resetLayout();
                break;
            case TOOL_DONE:
                editing = false;
                selected = null;
                dragging = null;
                save();
                break;
        }
        invalidate();
    }

    // ------------------------------------------------------------------ settings dialog

    private void showSettings() {
        if (dialog != null && dialog.isShowing()) return;
        Context ctx = getContext();
        float d = getResources().getDisplayMetrics().density;
        int pad = (int) (16 * d);

        LinearLayout root = new LinearLayout(ctx);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(pad, pad / 2, pad, 0);

        addSlider(root, ctx.getString(com.dishii.zelda3.R.string.tc_opacity), 20, 100, Math.round(opacity * 100),
                new SliderListener() {
                    public void onValue(int v) { opacity = v / 100f; }
                });
        addSlider(root, ctx.getString(com.dishii.zelda3.R.string.tc_button_size), 50, 200, Math.round(buttonSize * 100),
                new SliderListener() {
                    public void onValue(int v) { buttonSize = v / 100f; layout(); }
                });
        addSlider(root, ctx.getString(com.dishii.zelda3.R.string.tc_stick_size), 50, 200, Math.round(stickSize * 100),
                new SliderListener() {
                    public void onValue(int v) { stickSize = v / 100f; layout(); }
                });

        AlertDialog.Builder b = new AlertDialog.Builder(ctx, AlertDialog.THEME_DEVICE_DEFAULT_DARK);
        b.setTitle(com.dishii.zelda3.R.string.tc_title);
        b.setView(root);
        b.setPositiveButton(com.dishii.zelda3.R.string.tc_close, null);
        b.setNeutralButton(com.dishii.zelda3.R.string.tc_move, new DialogInterface.OnClickListener() {
            @Override
            public void onClick(DialogInterface di, int which) {
                editing = true;
                selected = null;
                layout();
                invalidate();
            }
        });
        b.setNegativeButton(com.dishii.zelda3.R.string.tc_reset, new DialogInterface.OnClickListener() {
            @Override
            public void onClick(DialogInterface di, int which) {
                resetAll();
            }
        });
        b.setOnDismissListener(new DialogInterface.OnDismissListener() {
            @Override
            public void onDismiss(DialogInterface di) {
                save();
            }
        });
        dialog = b.create();
        Window w = dialog.getWindow();
        if (w != null) {
            // keep the game and the pad visible so changes can be previewed live
            w.setDimAmount(0.1f);
            w.addFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
            WindowManager.LayoutParams lp = w.getAttributes();
            lp.gravity = Gravity.CENTER;
            w.setAttributes(lp);
        }
        dialog.show();
    }

    private interface SliderListener {
        void onValue(int value);
    }

    private void addSlider(LinearLayout root, String title, final int min, int max, int value,
                           final SliderListener listener) {
        Context ctx = getContext();
        final TextView label = new TextView(ctx);
        label.setTextColor(0xFFFFFFFF);
        label.setText(title + ": " + value + "%");
        root.addView(label);

        SeekBar bar = new SeekBar(ctx);
        bar.setMax(max - min);
        bar.setProgress(value - min);
        final String t = title;
        bar.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override
            public void onProgressChanged(SeekBar sb, int progress, boolean fromUser) {
                int v = progress + min;
                label.setText(t + ": " + v + "%");
                listener.onValue(v);
                invalidate();
            }
            @Override public void onStartTrackingTouch(SeekBar sb) { }
            @Override public void onStopTrackingTouch(SeekBar sb) { save(); }
        });
        root.addView(bar);
    }

    // ------------------------------------------------------------------ drawing

    private int white(int alpha) {
        int a = Math.min(255, Math.round(alpha * opacity));
        return (a << 24) | 0x00FFFFFF;
    }

    @Override
    protected void onDraw(Canvas c) {
        if (!shown && !editing) return;

        // analog stick: base ring + knob
        paint.setStyle(Paint.Style.FILL);
        paint.setColor(white(0x30));
        c.drawCircle(stick.x, stick.y, stick.r, paint);
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(Math.max(2f, unit * 1.5f));
        paint.setColor(white(0x70));
        c.drawCircle(stick.x, stick.y, stick.r, paint);
        paint.setStyle(Paint.Style.FILL);
        paint.setColor(white(mask != 0 && stickPointer >= 0 ? 0xC0 : 0x80));
        c.drawCircle(stick.x + knobDx, stick.y + knobDy, stick.r * 0.38f, paint);

        for (Control b : buttons)
            circle(c, b, (mask & b.bit) != 0);
        circle(c, hide, false);
        circle(c, gear, false);

        if (editing) drawEditOverlay(c);
    }

    private void circle(Canvas c, Control b, boolean pressed) {
        paint.setStyle(Paint.Style.FILL);
        paint.setColor(white(pressed ? 0xB0 : 0x50));
        c.drawCircle(b.x, b.y, b.r, paint);
        if (b.label.isEmpty()) return;
        // Text keeps a minimum contrast even at low opacity
        paint.setColor(0xE0000000);
        paint.setTextAlign(Paint.Align.CENTER);
        paint.setTextSize(b.label.length() > 1 ? b.r * 0.5f : b.r);
        c.drawText(b.label, b.x, b.y - (paint.ascent() + paint.descent()) / 2, paint);
    }

    private void drawEditOverlay(Canvas c) {
        // outline every control, highlight the selected one
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(Math.max(2f, unit * 1.5f));
        for (Control k : all) {
            paint.setColor(k == selected ? 0xFFFFD54F : 0xA0FFFFFF);
            c.drawCircle(k.x, k.y, k.r + 3 * unit, paint);
        }

        // control panel in the middle of the screen
        paint.setStyle(Paint.Style.FILL);
        paint.setColor(0xD0202020);
        c.drawRoundRect(panel, 10 * unit, 10 * unit, paint);
        paint.setColor(0xFFFFFFFF);
        paint.setTextAlign(Paint.Align.CENTER);
        paint.setTextSize(13 * unit);
        String hint = getContext().getString(selected == null ? com.dishii.zelda3.R.string.tc_edit_hint : com.dishii.zelda3.R.string.tc_edit_selected);
        c.drawText(hint, panel.centerX(), panel.top + 22 * unit, paint);
        if (selected != null) {
            paint.setTextSize(11 * unit);
            c.drawText(Math.round(selected.scale * 100) + "%", panel.centerX(), panel.top + 38 * unit, paint);
        }

        String[] names = {"−", "+",
                getContext().getString(com.dishii.zelda3.R.string.tc_reset), getContext().getString(com.dishii.zelda3.R.string.tc_done)};
        for (int i = 0; i < tool.length; i++) {
            boolean enabled = (i >= TOOL_RESET) || selected != null;
            paint.setColor(i == TOOL_DONE ? 0xFF2E7D32 : (enabled ? 0xFF505050 : 0xFF303030));
            c.drawRoundRect(tool[i], 8 * unit, 8 * unit, paint);
            paint.setColor(enabled ? 0xFFFFFFFF : 0xFF777777);
            paint.setTextSize(15 * unit);
            c.drawText(names[i], tool[i].centerX(),
                    tool[i].centerY() - (paint.ascent() + paint.descent()) / 2, paint);
        }
    }
}
