#!/usr/bin/env python3
"""
Reusable 2D Animated History Shorts MP4 renderer.

Drives history_shorts_studio.html via headless Google Chrome (Playwright) to
render deterministic 9:16 cartoon animation frames (1080x1920 @ 30fps),
generates synced documentary narration with edge-tts, synthesizes a cinematic
ambient drone + boom/whoosh transition SFX, and encodes a YouTube-ready MP4.

Usage:
  python3 render_short.py --preset rome --out /path/to/fall_of_rome.mp4
  python3 render_short.py --json my_script.json --voice hi-IN-MadhurNeural --out my_short.mp4
"""

import argparse
import base64
import json
import math
import os
import random
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

DEFAULT_STUDIO_HTML = (
    "/home/antigravity/.gemini/jetski/brain/v1/default/"
    "jetski_remote_agents_3p_devbox/ab902c32-cdbb-4130-9b79-48d8ffed6a6f/"
    "history_shorts_studio.html"
)
SAMPLE_RATE = 44100


def ffprobe_duration(path: str) -> float:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            path,
        ],
        text=True,
    ).strip()
    return float(out)


def generate_scene_tts(scenes, voice: str, workdir: str, rate: str = "+4%"):
    """Generate TTS MP3 per scene via subprocess (avoids Playwright event-loop clash)."""
    results = []
    for i, sc in enumerate(scenes):
        text = (sc.get("caption") or "").strip()
        if not text:
            results.append((None, float(sc.get("duration", 3.0))))
            continue
        mp3_path = os.path.join(workdir, f"scene_{i:02d}.mp3")
        try:
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "edge_tts",
                    "--voice",
                    voice,
                    f"--rate={rate}",
                    "--text",
                    text,
                    "--write-media",
                    mp3_path,
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=30,
            )
            dur = ffprobe_duration(mp3_path)
            # Breathing room before/after narration so words never clip
            sc["duration"] = round(max(2.2, dur + 0.45), 2)
            results.append((mp3_path, dur))
            print(f"  [TTS] Scene {i+1}: {dur:.2f}s -> scene {sc['duration']:.2f}s | {text}")
        except Exception as e:
            print(f"  [TTS WARN] Scene {i+1} failed ({e}); keeping duration {sc.get('duration', 3.0)}s")
            results.append((None, 0.0))
    return results


def _clamp16(val: float) -> int:
    return max(-32767, min(32767, int(val * 32767.0)))


def synthesize_bed_and_sfx(scenes, total_dur: float, out_wav: str):
    """Pure-Python subtle cinematic drone + transition boom/whoosh hits."""
    n_samples = int(total_dur * SAMPLE_RATE) + SAMPLE_RATE // 4
    buf = [0.0] * n_samples
    rng = random.Random(42)

    # 1. Warm dark orchestral-style drone (A1 + E2 + subtle slow swell)
    two_pi = 2.0 * math.pi
    f1, f2, f3 = 55.0, 82.41, 110.0
    fade_out_start = max(0.0, total_dur - 1.2)
    for i in range(n_samples):
        t = i / SAMPLE_RATE
        swell = 0.72 + 0.28 * math.sin(two_pi * 0.14 * t)
        env = 1.0
        if t < 0.6:
            env = t / 0.6
        elif t > fade_out_start:
            env = max(0.0, (total_dur - t) / 1.2)
        val = (
            0.55 * math.sin(two_pi * f1 * t)
            + 0.30 * math.sin(two_pi * f2 * t)
            + 0.15 * math.sin(two_pi * f3 * t + 0.4)
        )
        buf[i] = val * 0.11 * swell * env

    # 2. Scene transition SFX cues
    cursor = 0.0
    for sc in scenes:
        cue = sc.get("sfx", "none")
        start_idx = int(cursor * SAMPLE_RATE)
        if cue == "boom":
            dur = 0.85
            phase = 0.0
            for k in range(int(dur * SAMPLE_RATE)):
                idx = start_idx + k
                if idx >= n_samples:
                    break
                lt = k / SAMPLE_RATE
                freq = 36.0 + 82.0 * math.exp(-lt * 6.5)
                phase += two_pi * freq / SAMPLE_RATE
                env = math.exp(-lt * 4.2)
                buf[idx] += math.sin(phase) * 0.50 * env
        elif cue == "whoosh":
            dur = 0.45
            prev = 0.0
            for k in range(int(dur * SAMPLE_RATE)):
                idx = start_idx + k
                if idx >= n_samples:
                    break
                lt = k / SAMPLE_RATE
                p = lt / dur
                env = math.sin(math.pi * p) ** 1.4
                # Simple 1-pole smoothed noise sweep
                alpha = 0.04 + 0.25 * math.sin(math.pi * p)
                noise = rng.uniform(-1.0, 1.0)
                prev = prev + alpha * (noise - prev)
                buf[idx] += prev * 0.35 * env
        cursor += max(1.5, float(sc.get("duration", 3.0)))

    with wave.open(out_wav, "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        packed = struct.pack(f"<{n_samples}h", *[_clamp16(v) for v in buf])
        wf.writeframes(packed)


def build_voice_track(scenes, tts_results, total_dur: float, workdir: str, out_wav: str):
    """Place each scene MP3 cleanly at its scene start + 0.15s offset."""
    inputs = ["-f", "lavfi", "-t", f"{total_dur:.3f}", "-i", f"anullsrc=r={SAMPLE_RATE}:cl=mono"]
    filter_parts = []
    mix_labels = ["[0:a]"]

    cursor = 0.0
    in_idx = 1
    for sc, (mp3_path, _) in zip(scenes, tts_results):
        if mp3_path and os.path.exists(mp3_path):
            delay_ms = int((cursor + 0.15) * 1000)
            inputs += ["-i", mp3_path]
            lbl = f"[v{in_idx}]"
            filter_parts.append(f"[{in_idx}:a]aresample={SAMPLE_RATE},adelay={delay_ms}|{delay_ms}{lbl}")
            mix_labels.append(lbl)
            in_idx += 1
        cursor += max(1.5, float(sc.get("duration", 3.0)))

    if in_idx == 1:
        # No TTS audio available
        return False

    fc = ";".join(filter_parts) + f";{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0[outa]"
    cmd = ["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", fc, "-map", "[outa]", "-c:a", "pcm_s16le", out_wav]
    subprocess.run(cmd, check=True)
    return True


def make_contact_sheet(images_paths, out_png: str, cols: int = 4):
    if not images_paths:
        return
    thumbs = []
    for p in images_paths:
        im = Image.open(p).convert("RGB")
        im.thumbnail((270, 480))
        thumbs.append(im)
    tw, th = thumbs[0].size
    rows = math.ceil(len(thumbs) / cols)
    pad = 12
    sheet = Image.new("RGB", (cols * tw + (cols + 1) * pad, rows * th + (rows + 1) * pad), (18, 20, 26))
    for i, im in enumerate(thumbs):
        r, c = divmod(i, cols)
        sheet.paste(im, (pad + c * (tw + pad), pad + r * (th + pad)))
    sheet.save(out_png)


def render_video(args):
    out_path = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    w, h = [int(x) for x in args.res.lower().split("x")]
    fps = args.fps

    with tempfile.TemporaryDirectory(prefix="hist_short_") as workdir:
        studio_url = "file://" + os.path.abspath(args.studio)
        chrome_path = "/usr/bin/google-chrome" if os.path.exists("/usr/bin/google-chrome") else None

        with sync_playwright() as p:
            launch_kwargs = {
                "headless": True,
                "args": ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu-sandbox"],
            }
            if chrome_path:
                launch_kwargs["executable_path"] = chrome_path
            browser = p.chromium.launch(**launch_kwargs)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.goto(studio_url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_function("() => !!window.__HISTORY_STUDIO__", timeout=15000)

            if args.json:
                with open(args.json, "r", encoding="utf-8") as f:
                    project = json.load(f)
            else:
                project = page.evaluate("(name) => window.__HISTORY_STUDIO__.getPreset(name)", args.preset)

            if args.watermark is not None:
                project["watermark"] = args.watermark
            if args.title:
                project["title"] = args.title

            # Generate TTS before rendering so scene durations match speech!
            tts_results = [(None, 0.0)] * len(project["scenes"])
            if not args.no_tts:
                print(f"Generating narration ({args.voice})...")
                tts_results = generate_scene_tts(project["scenes"], args.voice, workdir, rate=args.rate)

            page.evaluate("(proj) => window.__HISTORY_STUDIO__.setProject(proj)", project)
            page.evaluate("([w, h]) => window.__HISTORY_STUDIO__.setSize(w, h)", [w, h])
            total_dur = float(page.evaluate("() => window.__HISTORY_STUDIO__.getTotalDuration()"))
            total_frames = int(round(total_dur * fps))
            print(f"Project: {project.get('title')} | {len(project['scenes'])} scenes | {total_dur:.2f}s | {total_frames} frames @ {w}x{h} {fps}fps")

            # Prepare audio tracks
            bed_wav = os.path.join(workdir, "bed.wav")
            voice_wav = os.path.join(workdir, "voice.wav")
            final_audio_wav = os.path.join(workdir, "final_audio.wav")
            print("Synthesizing cinematic drone & SFX...")
            synthesize_bed_and_sfx(project["scenes"], total_dur, bed_wav)
            has_voice = build_voice_track(project["scenes"], tts_results, total_dur, workdir, voice_wav)

            if has_voice:
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-v", "error",
                        "-i", voice_wav, "-i", bed_wav,
                        "-filter_complex", "[0:a]volume=1.05[vo];[1:a]volume=0.85[bd];[vo][bd]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[outa]",
                        "-map", "[outa]", "-c:a", "pcm_s16le", final_audio_wav,
                    ],
                    check=True,
                )
            else:
                final_audio_wav = bed_wav

            # Compute scene midpoints for optional contact sheet inspection
            mid_frames = {}
            if args.contact_sheet:
                cur = 0.0
                for idx, sc in enumerate(project["scenes"]):
                    d = max(1.5, float(sc.get("duration", 3.0)))
                    mid_f = min(total_frames - 1, int((cur + d * 0.55) * fps))
                    mid_frames[mid_f] = idx
                    cur += d

            # Pipe JPEG frames directly to ffmpeg
            ff_cmd = [
                "ffmpeg", "-y", "-v", "error",
                "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(fps), "-i", "-",
                "-i", final_audio_wav,
                "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
                out_path,
            ]
            proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE)
            saved_mids = []
            for f_idx in range(total_frames):
                t = f_idx / fps
                data_url = page.evaluate("([t, q]) => window.__HISTORY_STUDIO__.renderFrameToDataUrl(t, q)", [t, 0.92])
                jpg_bytes = base64.b64decode(data_url.split(",", 1)[1])
                proc.stdin.write(jpg_bytes)
                if f_idx in mid_frames:
                    mp = os.path.join(workdir, f"mid_{mid_frames[f_idx]:02d}.jpg")
                    with open(mp, "wb") as mf:
                        mf.write(jpg_bytes)
                    saved_mids.append(mp)
                if f_idx % 90 == 0 or f_idx == total_frames - 1:
                    print(f"  [RENDER] {f_idx + 1}/{total_frames} frames ({(f_idx + 1) * 100 / total_frames:.0f}%)")

            proc.stdin.close()
            rc = proc.wait()
            browser.close()
            if rc != 0:
                sys.exit(f"ffmpeg failed with code {rc}")

        if args.contact_sheet and saved_mids:
            make_contact_sheet(saved_mids, args.contact_sheet, cols=min(4, len(saved_mids)))
            print(f"Contact sheet saved: {args.contact_sheet}")

    size_mb = os.path.getsize(out_path) / (1024 * 1024)
    print(f"DONE: {out_path} ({size_mb:.2f} MB)")


def main():
    ap = argparse.ArgumentParser(description="Render 2D Animated History Short to MP4")
    ap.add_argument("--preset", default="rome", choices=["rome", "mughal", "blank"])
    ap.add_argument("--json", help="Path to custom studio JSON project file")
    ap.add_argument("--out", required=True, help="Output MP4 path")
    ap.add_argument("--studio", default=DEFAULT_STUDIO_HTML)
    ap.add_argument("--voice", default="en-US-ChristopherNeural", help="edge-tts voice (e.g. hi-IN-MadhurNeural)")
    ap.add_argument("--rate", default="+4%", help="TTS speaking rate")
    ap.add_argument("--no-tts", action="store_true", help="Disable edge-tts narration")
    ap.add_argument("--res", default="1080x1920", help="Output resolution, e.g. 1080x1920 or 720x1280")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--watermark", help="Override watermark shield text")
    ap.add_argument("--title", help="Override project title")
    ap.add_argument("--contact-sheet", help="Optional path to save scene preview grid PNG")
    args = ap.parse_args()
    render_video(args)


if __name__ == "__main__":
    main()
