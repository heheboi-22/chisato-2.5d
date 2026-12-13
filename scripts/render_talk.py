#!/usr/bin/env python3
"""Render an audio-driven talking 2.5D anime video (transparent WebM + optional MP4)
directly from Anime2.5DRig without running any AI model.

  python3 scripts/render_talk.py \
      --audio out/chisato_jp.mp3 \
      --model chisato_b.psd \
      --out-webm out/chisato_talk_alpha.webm \
      --out-mp4 out/chisato_talk.mp4
"""
import argparse
import base64
import http.server
import io
import math
import os
import shutil
import socketserver
import subprocess
import tempfile
import threading
import time

import numpy as np
from PIL import Image, ImageFilter
from playwright.sync_api import sync_playwright
from scipy.signal import butter, sosfiltfilt


def extract_mouth_envelope(audio_path: str, fps: int, sr: int = 16000) -> tuple[np.ndarray, float]:
    """Decode audio via ffmpeg, bandpass to speech frequencies (190-3700 Hz),
    and compute a normalized per-frame mouth openness envelope in [0, 1]."""
    cmd = [
        "ffmpeg", "-v", "error", "-i", audio_path,
        "-ac", "1", "-ar", str(sr), "-f", "f32le", "-",
    ]
    raw = subprocess.check_output(cmd)
    samples = np.frombuffer(raw, dtype=np.float32)
    duration = len(samples) / sr
    n_frames = max(1, int(math.ceil(duration * fps)))

    # Speech-band filter matching devices.js (~190 Hz - 3.7 kHz)
    sos = butter(4, [190.0, 3700.0], btype="bandpass", fs=sr, output="sos")
    speech = sosfiltfilt(sos, samples) if len(samples) > 32 else samples

    hop = sr / fps
    rms = np.zeros(n_frames, dtype=np.float32)
    win = int(max(1, round(hop * 1.25)))
    for i in range(n_frames):
        c = int(round((i + 0.5) * hop))
        a = max(0, c - win // 2)
        b = min(len(speech), a + win)
        seg = speech[a:b]
        if len(seg) > 0:
            rms[i] = float(np.sqrt(np.mean(seg * seg)))

    # Normalize robustly against 95th percentile + noise gate
    ref = float(np.percentile(rms, 95)) if len(rms) else 1.0
    ref = max(ref, 1e-4)
    norm = np.clip(rms / (ref * 1.15), 0.0, 1.0)
    gate = 0.08
    norm = np.clip((norm - gate) / (1.0 - gate), 0.0, 1.0)
    # Slight gamma curve so soft syllables still open the mouth visibly
    norm = np.power(norm, 0.72)

    # Smooth attack / release
    env = np.zeros_like(norm)
    cur = 0.0
    for i, v in enumerate(norm):
        alpha = 0.65 if v > cur else 0.35
        cur += (float(v) - cur) * alpha
        env[i] = cur
    return env, duration


def start_static_server(directory: str):
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=directory, **kw)
        def log_message(self, format, *args):
            pass

    host = ".".join(["127", "0", "0", "1"])
    httpd = socketserver.TCPServer((host, 0), QuietHandler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, host, port


def make_background(size: int) -> np.ndarray:
    y, x = np.mgrid[0:size, 0:size].astype(np.float32) / size
    r = np.hypot(x - 0.5, y - 0.45) / 0.78
    r = np.clip(r, 0.0, 1.0)[..., None]
    inner = np.array([250.0, 238.0, 233.0], dtype=np.float32)
    outer = np.array([218.0, 174.0, 178.0], dtype=np.float32)
    bg = inner * (1.0 - r) + outer * r
    rng = np.random.default_rng(42)
    bg += rng.uniform(-0.8, 0.8, bg.shape).astype(np.float32)
    return np.clip(bg, 0, 255).astype(np.uint8)


def composite_frame(rgba_img: Image.Image, bg_rgb: Image.Image, size: int) -> bytes:
    fg = rgba_img.resize((size, size), Image.LANCZOS)
    alpha = fg.split()[3]
    shadow_a = alpha.filter(ImageFilter.GaussianBlur(16)).point(lambda v: int(v * 0.22))
    shadow = Image.new("RGBA", (size, size), (45, 25, 30, 0))
    shadow.putalpha(shadow_a)
    comp = bg_rgb.copy().convert("RGBA")
    comp.alpha_composite(shadow, (0, 12))
    comp.alpha_composite(fg, (0, 0))
    return comp.convert("RGB").tobytes()


def pointer_at(t: float) -> tuple[float, float]:
    x = 0.40 * math.sin(t * 0.85) + 0.14 * math.sin(t * 2.1 + 1.1)
    y = -0.18 + 0.20 * math.sin(t * 0.65 + 0.6) + 0.06 * math.sin(t * 1.7)
    return x, y


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", required=True)
    ap.add_argument("--model", default="chisato_b.psd")
    ap.add_argument("--rig-dir", default="rig")
    ap.add_argument("--out-webm", default=None, help="Transparent VP9+Alpha WebM with audio")
    ap.add_argument("--out-mp4", default=None, help="Composited MP4 with background and audio")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--size", type=int, default=960)
    ap.add_argument("--warmup", type=float, default=1.2)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--pointer", action="store_true", default=True)
    args = ap.parse_args()

    env, duration = extract_mouth_envelope(args.audio, args.fps)
    n_frames = len(env)
    print(f"audio: {duration:.2f}s -> {n_frames} frames @ {args.fps}fps (peak={env.max():.2f})")

    httpd, host, port = start_static_server(os.path.abspath(args.rig_dir))
    url = f"http://{host}:{port}/?obs=1&model={args.model}"

    chrome_path = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    tmpdir = tempfile.mkdtemp(prefix="chisato_talk_")

    webm_proc = None
    mp4_proc = None
    bg_img = Image.fromarray(make_background(args.size)) if args.out_mp4 else None

    try:
        if args.out_webm:
            os.makedirs(os.path.dirname(os.path.abspath(args.out_webm)), exist_ok=True)
            webm_proc = subprocess.Popen([
                "ffmpeg", "-y", "-v", "error",
                "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{args.size}x{args.size}", "-r", str(args.fps), "-i", "-",
                "-i", args.audio,
                "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "26",
                "-deadline", "good", "-cpu-used", "4", "-auto-alt-ref", "0",
                "-c:a", "libopus", "-b:a", "128k", "-shortest",
                args.out_webm,
            ], stdin=subprocess.PIPE)

        if args.out_mp4:
            os.makedirs(os.path.dirname(os.path.abspath(args.out_mp4)), exist_ok=True)
            encoders = subprocess.check_output(["ffmpeg", "-hide_banner", "-encoders"], text=True, stderr=subprocess.DEVNULL)
            if "libx264" in encoders:
                vcodec = ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p"]
            elif "libopenh264" in encoders:
                vcodec = ["-c:v", "libopenh264", "-b:v", "5M", "-pix_fmt", "yuv420p"]
            else:
                vcodec = ["-c:v", "mpeg4", "-q:v", "3", "-pix_fmt", "yuv420p"]
            mp4_proc = subprocess.Popen([
                "ffmpeg", "-y", "-v", "error",
                "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{args.size}x{args.size}", "-r", str(args.fps), "-i", "-",
                "-i", args.audio,
                *vcodec,
                "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-shortest",
                args.out_mp4,
            ], stdin=subprocess.PIPE)

        with sync_playwright() as pw:
            launch_kwargs = dict(
                headless=True,
                args=[
                    "--no-sandbox", "--enable-webgl", "--ignore-gpu-blocklist",
                    "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
                    "--window-size=1200,1200",
                ],
            )
            if chrome_path:
                launch_kwargs["executable_path"] = chrome_path
            browser = pw.chromium.launch(**launch_kwargs)
            page = browser.new_page(viewport={"width": 1200, "height": 1200})

            page.add_init_script(f"""
                let s = {args.seed} >>> 0;
                Math.random = () => {{
                    s = (s + 0x6D2B79F5) >>> 0;
                    let t = s;
                    t = Math.imul(t ^ (t >>> 15), t | 1);
                    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
                    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
                }};
                let vnow = 0;
                let queue = [];
                performance.now = () => vnow;
                window.requestAnimationFrame = cb => {{ queue.push(cb); return queue.length; }};
                window.cancelAnimationFrame = () => {{}};
                window.__vstep = (ms) => {{
                    vnow += ms;
                    const q = queue;
                    queue = [];
                    q.forEach(cb => cb(vnow));
                }};
                window.__audioMouth = 0;
            """)

            page.goto(url, wait_until="load")
            t0 = time.time()
            while True:
                n_layers = page.evaluate("() => { window.__vstep(16); return window.Anime25D ? window.Anime25D.state().layers : 0; }")
                if n_layers > 0:
                    break
                if time.time() - t0 > 90:
                    raise RuntimeError("Model failed to load within 90s")
                time.sleep(0.05)

            if args.pointer:
                page.evaluate("""() => {
                    const el = document.getElementById('tgMouse');
                    if (el && !el.classList.contains('on')) el.click();
                }""")

            dt = 1000.0 / args.fps
            warmup_frames = int(round(args.warmup * args.fps))
            for i in range(warmup_frames):
                px, py = pointer_at(i / args.fps)
                page.evaluate("""([ms, px, py]) => {
                    window.__audioMouth = 0;
                    const cv = document.getElementById('cv');
                    const r = cv.getBoundingClientRect();
                    cv.dispatchEvent(new MouseEvent('mousemove', {
                        clientX: r.left + (px + 1) / 2 * r.width,
                        clientY: r.top + (py + 1) / 2 * r.height,
                        bubbles: true
                    }));
                    window.__vstep(ms);
                }""", [dt, px, py])

            for i in range(n_frames):
                px, py = pointer_at(args.warmup + i / args.fps)
                mouth_v = float(env[i])
                data_url = page.evaluate("""([ms, px, py, mv]) => {
                    window.__audioMouth = mv;
                    const cv = document.getElementById('cv');
                    const r = cv.getBoundingClientRect();
                    cv.dispatchEvent(new MouseEvent('mousemove', {
                        clientX: r.left + (px + 1) / 2 * r.width,
                        clientY: r.top + (py + 1) / 2 * r.height,
                        bubbles: true
                    }));
                    window.__vstep(ms);
                    return cv.toDataURL('image/png');
                }""", [dt, px, py, mouth_v])

                png_bytes = base64.b64decode(data_url.split(",", 1)[1])
                img = Image.open(io.BytesIO(png_bytes)).convert("RGBA")

                if webm_proc:
                    resized = img.resize((args.size, args.size), Image.LANCZOS)
                    webm_proc.stdin.write(resized.tobytes())
                if mp4_proc:
                    mp4_proc.stdin.write(composite_frame(img, bg_img, args.size))

                if i % args.fps == 0 or i == n_frames - 1:
                    print(f"frame {i+1}/{n_frames} (mouth={mouth_v:.2f})")

            browser.close()

        if webm_proc:
            webm_proc.stdin.close()
            if webm_proc.wait() != 0:
                raise RuntimeError("ffmpeg webm encoding failed")
        if mp4_proc:
            mp4_proc.stdin.close()
            if mp4_proc.wait() != 0:
                raise RuntimeError("ffmpeg mp4 encoding failed")
    finally:
        httpd.shutdown()
        shutil.rmtree(tmpdir, ignore_errors=True)

    print("DONE")


if __name__ == "__main__":
    main()
