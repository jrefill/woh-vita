package net.perfectdreams.butterscotch.android;

/** The part of the engine's JNI interface (src/android/main.c) that this app uses. The C side fixes the class name. */
public final class ButterscotchNative {
    public static final int CONTINUE = 0, SHOULD_EXIT = 1, CONTINUE_NO_SWAP = 2;

    static { System.loadLibrary("butterscotch"); }

    // Everything except setActiveLogFile runs on the thread that owns the GL context.
    public static native void setActiveLogFile(String path);
    public static native boolean startRunner(String dataWin, String saves, int osType, int hostFramebuffer);
    public static native void stopRunner();
    public static native void beginFrame();
    public static native int stepAndDraw(int width, int height, float deltaSeconds);
    public static native int getTargetFrameHz();
    public static native void onKeyDown(int key);
    public static native void onKeyUp(int key);
    public static native void setNormalizedCursorPosition(float x, float y);
    public static native void setMouseButtonState(int button, boolean down);
    public static native void gamepadAxis(int device, int axis, float value);
    public static native void suspendAudio();
    public static native void resumeAudio();

    static void onTitleChanged(String title) {}
    static void onGameSizeChanged(int width, int height) {}
}
