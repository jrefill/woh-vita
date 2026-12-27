package com.horror.woh12;

import java.util.ArrayDeque;
import net.perfectdreams.butterscotch.android.ButterscotchNative;

/** Input from the UI thread, applied by the game thread. A frame ends at a press or release, so quick taps are never lost. */
final class InputQueue {
    private interface Event { boolean apply(); } // true: the rest waits for the next frame

    private final ArrayDeque<Event> events = new ArrayDeque<>();

    private synchronized void add(Event e) { events.add(e); }
    private synchronized Event poll() { return events.poll(); }

    void move(float x, float y) { add(() -> { ButterscotchNative.setNormalizedCursorPosition(x, y); return false; }); }
    void nextFrame() { add(() -> true); }
    void mouse(int button, boolean down) { add(() -> { ButterscotchNative.setMouseButtonState(button, down); return true; }); }
    void axis(int axis, float value) { add(() -> { ButterscotchNative.gamepadAxis(0, axis, value); return false; }); }
    void key(int key, boolean down) {
        add(() -> { if (down) ButterscotchNative.onKeyDown(key); else ButterscotchNative.onKeyUp(key); return true; });
    }

    void applyFrame() {
        for (Event e = poll(); e != null; e = poll()) if (e.apply()) return;
    }
}
