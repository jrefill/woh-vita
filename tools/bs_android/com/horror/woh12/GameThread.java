package com.horror.woh12;

import android.content.Context;
import android.opengl.EGL14;
import android.opengl.EGLConfig;
import android.opengl.EGLContext;
import android.opengl.EGLDisplay;
import android.opengl.EGLExt;
import android.opengl.EGLSurface;
import android.opengl.GLES30;
import android.util.Log;
import android.view.Surface;
import java.io.BufferedOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;
import net.perfectdreams.butterscotch.android.ButterscotchNative;

/** Owns the GL context and runs the engine. Lives as long as the process, so leaving the app and returning keeps the game. */
final class GameThread extends Thread {
    static final int WIDTH = 1920, HEIGHT = 1088; // the game's own frame size
    private static final String TAG = "WOH12";
    private static final int OS_WINDOWS = 0;
    private static GameThread instance;

    final InputQueue input = new InputQueue();
    volatile Runnable onExit;
    private final Context context;
    private Surface surface;          // guarded by this
    private boolean paused = true;    // guarded by this
    private boolean drawing = false;  // guarded by this: the window surface is in use
    private EGLDisplay display;
    private EGLConfig config;
    private EGLContext gl;
    private EGLSurface idle, window;

    static synchronized GameThread get(Context context) {
        if (instance == null) { instance = new GameThread(context); instance.start(); }
        return instance;
    }

    private GameThread(Context context) { super(null, null, "game", 16 << 20); this.context = context; }

    synchronized void setPaused(boolean value) { paused = value; notifyAll(); }

    /** With null, returns once the old surface is no longer used. */
    synchronized void setSurface(Surface value) {
        surface = value;
        notifyAll();
        try { while (value == null && drawing) wait(); } catch (InterruptedException e) { currentThread().interrupt(); }
    }

    @Override public void run() {
        try {
            File files = context.getFilesDir(), outside = context.getExternalFilesDir(null);
            if (outside == null) outside = files;
            ButterscotchNative.setActiveLogFile(new File(outside, "log.txt").getPath());
            File game = unpack(new File(files, "game"));
            startGl();
            boolean started = false;
            long last = 0, next = 0, statSince = 0, work = 0, longest = 0;
            int frames = 0;
            while (true) {
                if (waitForWindow()) {
                    if (!started) {
                        long t = System.nanoTime();
                        if (!ButterscotchNative.startRunner(new File(game, "data.win").getPath(), new File(outside, "save").getPath(), OS_WINDOWS, 0))
                            throw new IllegalStateException("the engine could not start the game");
                        Log.i(TAG, "started in " + (System.nanoTime() - t) / 1000000 + " ms on " + GLES30.glGetString(GLES30.GL_RENDERER));
                        started = true;
                    }
                    ButterscotchNative.resumeAudio();
                    last = next = statSince = System.nanoTime();
                    frames = 0; work = longest = 0;
                }
                long begin = System.nanoTime();
                float delta = (begin - last) / 1e9f;
                last = begin;
                ButterscotchNative.beginFrame();
                input.applyFrame();
                int result = ButterscotchNative.stepAndDraw(WIDTH, HEIGHT, delta);
                if (result == ButterscotchNative.SHOULD_EXIT) break;
                long took = System.nanoTime() - begin;
                work += took; longest = Math.max(longest, took); frames++;
                int hz = ButterscotchNative.getTargetFrameHz();
                next += 1000000000L / (hz > 0 ? hz : 30);
                long left = next - System.nanoTime();
                if (left > 0) sleep(left / 1000000, (int) (left % 1000000));
                else if (left < -100000000L) next = System.nanoTime(); // far behind: do not race to catch up
                if (result == ButterscotchNative.CONTINUE) EGL14.eglSwapBuffers(display, window);
                if (begin - statSince >= 5000000000L) {
                    Log.i(TAG, String.format("STAT fps %.1f work %.1f ms longest %.1f ms", frames * 1e9 / (begin - statSince), work / 1e6 / frames, longest / 1e6));
                    statSince = begin; frames = 0; work = longest = 0;
                }
            }
            ButterscotchNative.stopRunner();
        } catch (Exception e) {
            throw new RuntimeException(e); // shows the system's crash message instead of a black screen
        }
        Runnable exit = onExit;
        if (exit != null) exit.run();
        try { sleep(500); } catch (InterruptedException e) { /* ending anyway */ }
        System.exit(0); // a later start begins with a fresh engine
    }

    /** Returns true when drawing starts (again), false when it simply goes on. */
    private synchronized boolean waitForWindow() throws InterruptedException {
        if (drawing && !paused && surface != null) return false;
        if (drawing) {
            ButterscotchNative.suspendAudio();
            EGL14.eglMakeCurrent(display, idle, idle, gl);
            EGL14.eglDestroySurface(display, window);
            drawing = false;
            notifyAll();
        }
        while (true) {
            while (paused || surface == null) wait();
            window = EGL14.eglCreateWindowSurface(display, config, surface, new int[] {EGL14.EGL_NONE}, 0);
            if (window != EGL14.EGL_NO_SURFACE && EGL14.eglMakeCurrent(display, window, window, gl)) break;
            Log.w(TAG, "no window surface: " + EGL14.eglGetError());
            wait(100);
        }
        drawing = true;
        return true;
    }

    private void startGl() {
        display = EGL14.eglGetDisplay(EGL14.EGL_DEFAULT_DISPLAY);
        int[] version = new int[2], count = new int[1];
        EGLConfig[] configs = new EGLConfig[1];
        EGL14.eglInitialize(display, version, 0, version, 1);
        EGL14.eglChooseConfig(display, new int[] {EGL14.EGL_RENDERABLE_TYPE, EGLExt.EGL_OPENGL_ES3_BIT_KHR,
            EGL14.EGL_SURFACE_TYPE, EGL14.EGL_WINDOW_BIT | EGL14.EGL_PBUFFER_BIT,
            EGL14.EGL_RED_SIZE, 8, EGL14.EGL_GREEN_SIZE, 8, EGL14.EGL_BLUE_SIZE, 8, EGL14.EGL_NONE}, 0, configs, 0, 1, count, 0);
        if (count[0] == 0) throw new IllegalStateException("no OpenGL ES 3 support");
        config = configs[0];
        gl = EGL14.eglCreateContext(display, config, EGL14.EGL_NO_CONTEXT, new int[] {EGL14.EGL_CONTEXT_CLIENT_VERSION, 3, EGL14.EGL_NONE}, 0);
        idle = EGL14.eglCreatePbufferSurface(display, config, new int[] {EGL14.EGL_WIDTH, 1, EGL14.EGL_HEIGHT, 1, EGL14.EGL_NONE}, 0);
        if (gl == EGL14.EGL_NO_CONTEXT || !EGL14.eglMakeCurrent(display, idle, idle, gl))
            throw new IllegalStateException("OpenGL ES 3 failed: " + EGL14.eglGetError());
    }

    /** The engine reads plain files, so the game is unpacked once after each installation. Saves are elsewhere. */
    private File unpack(File target) throws Exception {
        long version = context.getPackageManager().getPackageInfo(context.getPackageName(), 0).lastUpdateTime;
        File done = new File(target, ".done-" + version);
        if (done.exists()) return target;
        delete(target);
        long t = System.nanoTime();
        byte[] buffer = new byte[1 << 16];
        String root = target.getCanonicalPath() + "/";
        try (InputStream raw = context.getAssets().open("game.zip"); ZipInputStream zip = new ZipInputStream(raw)) {
            for (ZipEntry e = zip.getNextEntry(); e != null; e = zip.getNextEntry()) {
                File file = new File(target, e.getName());
                if (!file.getCanonicalPath().startsWith(root)) throw new IOException("bad name " + e.getName());
                if (e.isDirectory()) { file.mkdirs(); continue; }
                file.getParentFile().mkdirs();
                try (OutputStream out = new BufferedOutputStream(new FileOutputStream(file))) {
                    for (int n = zip.read(buffer); n > 0; n = zip.read(buffer)) out.write(buffer, 0, n);
                }
            }
        }
        if (!done.createNewFile()) throw new IOException("cannot write " + done);
        Log.i(TAG, "unpacked in " + (System.nanoTime() - t) / 1000000 + " ms");
        return target;
    }

    private static void delete(File file) {
        File[] children = file.listFiles();
        if (children != null) for (File child : children) delete(child);
        file.delete();
    }
}
