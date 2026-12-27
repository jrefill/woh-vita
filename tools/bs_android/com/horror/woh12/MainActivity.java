package com.horror.woh12;

import android.app.Activity;
import android.content.Context;
import android.os.Build;
import android.os.Bundle;
import android.view.Gravity;
import android.view.InputDevice;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.View;
import android.view.WindowManager;
import android.widget.FrameLayout;

/** One full-screen game view. Touch: the cursor jumps to the finger and presses. Gamepad: same controls as on the Vita. */
public final class MainActivity extends Activity implements SurfaceHolder.Callback {
    private static final int LEFT = 1, RIGHT = 2; // GML mouse buttons
    private GameThread game;
    private int hatX, hatY, finger = -1;

    /** As large as fits with the shape of the game's frame. Android scales the frame to it. */
    private static final class GameView extends SurfaceView {
        GameView(Context context) { super(context); }

        @Override protected void onMeasure(int widthSpec, int heightSpec) {
            int w = MeasureSpec.getSize(widthSpec), h = MeasureSpec.getSize(heightSpec);
            if (w * GameThread.HEIGHT > h * GameThread.WIDTH) w = h * GameThread.WIDTH / GameThread.HEIGHT;
            else h = w * GameThread.HEIGHT / GameThread.WIDTH;
            setMeasuredDimension(w, h);
        }
    }

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        if (Build.VERSION.SDK_INT >= 28)
            getWindow().getAttributes().layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
        game = GameThread.get(getApplicationContext());
        game.onExit = () -> runOnUiThread(this::finishAndRemoveTask);
        GameView view = new GameView(this);
        view.getHolder().setFixedSize(GameThread.WIDTH, GameThread.HEIGHT);
        view.getHolder().addCallback(this);
        view.setOnTouchListener(this::onTouch);
        FrameLayout frame = new FrameLayout(this);
        frame.setBackgroundColor(0xFF000000);
        frame.addView(view, new FrameLayout.LayoutParams(-1, -1, Gravity.CENTER));
        setContentView(frame);
    }

    @SuppressWarnings("deprecation")
    @Override public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        if (focused) getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_FULLSCREEN
            | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
    }

    @Override protected void onResume() { super.onResume(); game.setPaused(false); }
    @Override protected void onPause() { game.setPaused(true); super.onPause(); }
    @SuppressWarnings("deprecation")
    @Override public void onBackPressed() { moveTaskToBack(true); } // the game keeps its state

    @Override public void surfaceCreated(SurfaceHolder holder) {}
    @Override public void surfaceChanged(SurfaceHolder holder, int format, int w, int h) { game.setSurface(holder.getSurface()); }
    @Override public void surfaceDestroyed(SurfaceHolder holder) { game.setSurface(null); }

    private boolean onTouch(View view, MotionEvent e) {
        int action = e.getActionMasked();
        if (action == MotionEvent.ACTION_DOWN) finger = e.getPointerId(0);
        if (action == MotionEvent.ACTION_POINTER_DOWN && finger >= 0) { // second finger: right click, and the first one lets go
            game.input.mouse(LEFT, false);
            game.input.mouse(RIGHT, true);
            game.input.mouse(RIGHT, false);
            finger = -1;
            return true;
        }
        int index = e.findPointerIndex(finger);
        if (index < 0) return true;
        float x = Math.max(0, Math.min(0.999f, e.getX(index) / view.getWidth()));
        float y = Math.max(0, Math.min(0.999f, e.getY(index) / view.getHeight()));
        boolean up = action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL
            || (action == MotionEvent.ACTION_POINTER_UP && e.getActionIndex() == index);
        game.input.move(x, y);
        if (action == MotionEvent.ACTION_DOWN) {
            game.input.nextFrame(); // buttons see the cursor on them before the press
            game.input.mouse(LEFT, true);
        } else if (up) {
            game.input.mouse(LEFT, false);
            finger = -1;
        }
        return true;
    }

    private boolean onPad(int code, boolean down) {
        switch (code) {
            case KeyEvent.KEYCODE_BUTTON_A: game.input.mouse(LEFT, down); return true;
            case KeyEvent.KEYCODE_BUTTON_B: game.input.mouse(RIGHT, down); return true;
            case KeyEvent.KEYCODE_BUTTON_L1: game.input.key('Q', down); return true;
            case KeyEvent.KEYCODE_BUTTON_R1: game.input.key('E', down); return true;
            case KeyEvent.KEYCODE_DPAD_UP: game.input.key(117, down); return true;
            case KeyEvent.KEYCODE_DPAD_DOWN: game.input.key(118, down); return true;
            case KeyEvent.KEYCODE_DPAD_LEFT: game.input.key(119, down); return true;
            case KeyEvent.KEYCODE_DPAD_RIGHT: game.input.key(120, down); return true;
            default: return false;
        }
    }

    @Override public boolean onKeyDown(int code, KeyEvent e) {
        return (e.getRepeatCount() > 0 && KeyEvent.isGamepadButton(code)) || onPad(code, true) || super.onKeyDown(code, e);
    }
    @Override public boolean onKeyUp(int code, KeyEvent e) { return onPad(code, false) || super.onKeyUp(code, e); }

    @Override public boolean onGenericMotionEvent(MotionEvent e) {
        if (!e.isFromSource(InputDevice.SOURCE_JOYSTICK) || e.getAction() != MotionEvent.ACTION_MOVE) return super.onGenericMotionEvent(e);
        game.input.axis(0, e.getAxisValue(MotionEvent.AXIS_X));
        game.input.axis(1, e.getAxisValue(MotionEvent.AXIS_Y));
        int x = Math.round(e.getAxisValue(MotionEvent.AXIS_HAT_X)), y = Math.round(e.getAxisValue(MotionEvent.AXIS_HAT_Y));
        if (x != hatX) {
            if (hatX != 0) game.input.key(hatX < 0 ? 119 : 120, false);
            if (x != 0) game.input.key(x < 0 ? 119 : 120, true);
            hatX = x;
        }
        if (y != hatY) {
            if (hatY != 0) game.input.key(hatY < 0 ? 117 : 118, false);
            if (y != 0) game.input.key(y < 0 ? 117 : 118, true);
            hatY = y;
        }
        return true;
    }
}
