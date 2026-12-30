#!/usr/bin/env python3
"""
Parallelized 16:9 2D Animated Documentary MP4 renderer with millisecond-exact
edge-tts WordBoundary captions, cinematic ambient drone, transition SFX,
chapter cards, channel logo watermark, and YouTube thumbnail export.
"""

import argparse
import asyncio
import base64
import json
import math
import multiprocessing as mp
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

SAMPLE_RATE = 44100


def ffprobe_duration(path: str) -> float:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            path,
        ],
        text=True,
    ).strip()
    return float(out)


async def _gen_one_tts(idx: int, text: str, voice: str, rate: str, out_mp3: str, sem: asyncio.Semaphore):
    import edge_tts

    async with sem:
        for attempt in range(3):
            try:
                comm = edge_tts.Communicate(text=text, voice=voice, rate=rate, boundary="WordBoundary")
                words = []
                with open(out_mp3, "wb") as f:
                    async for ch in comm.stream():
                        if ch["type"] == "audio":
                            f.write(ch["data"])
                        elif ch["type"] == "WordBoundary":
                            words.append([round(ch["offset"] / 1e7, 3), round(ch["duration"] / 1e7, 3), ch["text"]])
                if os.path.getsize(out_mp3) > 500:
                    return idx, out_mp3, words
            except Exception as e:
                if attempt == 2:
                    raise RuntimeError(f"Scene {idx+1} TTS failed: {e}") from e
                await asyncio.sleep(1.5 * (attempt + 1))
        raise RuntimeError(f"Scene {idx+1} TTS returned empty audio")


async def generate_all_tts(scenes, voice: str, rate: str, workdir: str):
    sem = asyncio.Semaphore(4)
    tasks = []
    for i, sc in enumerate(scenes):
        mp3_path = os.path.join(workdir, f"tts_{i:02d}.mp3")
        tasks.append(_gen_one_tts(i, sc["caption"].strip(), voice, rate, mp3_path, sem))
    results = await asyncio.gather(*tasks)
    results.sort(key=lambda x: x[0])
    return results


def _write_audio_bed(scenes, total_dur: float, out_wav: str):
    """Stream-synthesize cinematic low ambient drone + transition booms/whooshes."""
    total_samples = int(math.ceil(total_dur * SAMPLE_RATE))
    # Pre-index transition SFX events by sample offset
    events = []
    cursor = 0.0
    for sc in scenes:
        cue = sc.get("sfx", "none")
        dur = max(2.0, float(sc.get("duration", 5.0)))
        if cue in ("boom", "whoosh"):
            events.append((int(cursor * SAMPLE_RATE), cue))
        cursor += dur

    two_pi = 2.0 * math.pi
    f1, f2, f3 = 55.0, 82.41, 110.0
    fade_out_start = max(0.0, total_dur - 2.0)
    rng = random.Random(1776)

    chunk_sz = 44100  # 1s chunks keeps memory flat
    ev_ptr = 0
    active_sfx = []  # [start_sample, cue, phase, prev]

    with wave.open(out_wav, "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)

        for base in range(0, total_samples, chunk_sz):
            n = min(chunk_sz, total_samples - base)
            while ev_ptr < len(events) and events[ev_ptr][0] < base + n:
                s_idx, cue = events[ev_ptr]
                active_sfx.append([s_idx, cue, 0.0, 0.0])
                ev_ptr += 1

            vals = [0] * n
            for k in range(n):
                si = base + k
                t = si / SAMPLE_RATE
                swell = 0.70 + 0.30 * math.sin(two_pi * 0.09 * t)
                env = 1.0
                if t < 1.2:
                    env = t / 1.2
                elif t > fade_out_start:
                    env = max(0.0, (total_dur - t) / 2.0)
                sample = (
                    0.56 * math.sin(two_pi * f1 * t)
                    + 0.28 * math.sin(two_pi * f2 * t)
                    + 0.16 * math.sin(two_pi * f3 * t + 0.4)
                ) * 0.085 * swell * env

                # Active SFX
                still = []
                for ef in active_sfx:
                    s_off = si - ef[0]
                    if s_off < 0:
                        still.append(ef)
                        continue
                    lt = s_off / SAMPLE_RATE
                    if ef[1] == "boom":
                        if lt < 0.9:
                            freq = 34.0 + 86.0 * math.exp(-lt * 6.0)
                            ef[2] += two_pi * freq / SAMPLE_RATE
                            sample += math.sin(ef[2]) * 0.42 * math.exp(-lt * 4.0)
                            still.append(ef)
                    else:  # whoosh
                        if lt < 0.5:
                            p = lt / 0.5
                            e = math.sin(math.pi * p) ** 1.4
                            alpha = 0.04 + 0.24 * math.sin(math.pi * p)
                            ef[3] = ef[3] + alpha * (rng.uniform(-1.0, 1.0) - ef[3])
                            sample += ef[3] * 0.28 * e
                            still.append(ef)
                active_sfx = still

                v = int(sample * 32767.0)
                if v > 32767:
                    v = 32767
                elif v < -32767:
                    v = -32767
                vals[k] = v
            wf.writeframes(struct.pack(f"<{n}h", *vals))


def _build_voice_track(scenes, tts_paths, total_dur: float, workdir: str, out_wav: str):
    """Build exact scene-synced narration WAV without hitting ffmpeg huge filter graphs."""
    # Convert each scene TTS to exact-length raw PCM WAV (0.15s lead pad + speech + trailing pad)
    list_path = os.path.join(workdir, "voice_concat.txt")
    seg_wavs = []
    for i, (sc, mp3_p) in enumerate(zip(scenes, tts_paths)):
        dur = float(sc["duration"])
        seg_wav = os.path.join(workdir, f"vseg_{i:02d}.wav")
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-i", mp3_p,
                "-af", f"aresample={SAMPLE_RATE},adelay=150|150,apad=whole_dur={dur:.3f}",
                "-t", f"{dur:.3f}",
                "-ac", "1", "-c:a", "pcm_s16le",
                seg_wav,
            ],
            check=True,
        )
        seg_wavs.append(seg_wav)
    with open(list_path, "w") as f:
        for p in seg_wavs:
            f.write(f"file '{p}'\n")
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", list_path, "-c", "copy", out_wav],
        check=True,
    )


def _load_logo_data_url(logo_path: str):
    if not logo_path or not os.path.exists(logo_path):
        return None
    raw = open(logo_path, "rb").read()
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


def _render_chunk_worker(worker_args):
    worker_id, start_f, end_f, fps, w, h, html_path, proj_path, logo_url, out_mp4 = worker_args
    proj = json.load(open(proj_path, encoding="utf-8"))
    chrome_path = "/usr/bin/google-chrome" if os.path.exists("/usr/bin/google-chrome") else None
    n_frames = end_f - start_f

    with sync_playwright() as p:
        kw = {"headless": True, "args": ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu-sandbox"]}
        if chrome_path:
            kw["executable_path"] = chrome_path
        browser = p.chromium.launch(**kw)
        page = browser.new_page(viewport={"width": w, "height": h})
        page.goto("file://" + os.path.abspath(html_path), wait_until="domcontentloaded", timeout=30000)
        page.wait_for_function("() => !!window.__DOC_STUDIO__", timeout=15000)
        page.evaluate("(proj) => window.__DOC_STUDIO__.setProject(proj)", proj)
        page.evaluate("([w, h]) => window.__DOC_STUDIO__.setSize(w, h)", [w, h])
        if logo_url:
            page.evaluate("(u) => window.__DOC_STUDIO__.setLogoDataUrl(u)", logo_url)

        ff_cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(fps), "-i", "-",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
            out_mp4,
        ]
        proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE)
        for idx, f_i in enumerate(range(start_f, end_f)):
            t = f_i / fps
            data_url = page.evaluate("([t, q]) => window.__DOC_STUDIO__.renderFrameToDataUrl(t, q)", [t, 0.88])
            proc.stdin.write(base64.b64decode(data_url.split(",", 1)[1]))
            if idx % 300 == 0 or idx == n_frames - 1:
                print(f"  [W{worker_id}] {idx + 1}/{n_frames} ({(idx + 1) * 100 / n_frames:.0f}%)", flush=True)
        proc.stdin.close()
        rc = proc.wait()
        browser.close()
        if rc != 0:
            raise RuntimeError(f"Worker {worker_id} ffmpeg failed with rc={rc}")
    return out_mp4


def render_previews_and_thumbnail(html_path: str, proj: dict, logo_url: str, w: int, h: int, thumb_out: str, sheet_out: str):
    chrome_path = "/usr/bin/google-chrome" if os.path.exists("/usr/bin/google-chrome") else None
    with sync_playwright() as p:
        kw = {"headless": True, "args": ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu-sandbox"]}
        if chrome_path:
            kw["executable_path"] = chrome_path
        browser = p.chromium.launch(**kw)
        page = browser.new_page(viewport={"width": w, "height": h})
        page.goto("file://" + os.path.abspath(html_path), wait_until="domcontentloaded", timeout=30000)
        page.wait_for_function("() => !!window.__DOC_STUDIO__", timeout=15000)
        page.evaluate("(proj) => window.__DOC_STUDIO__.setProject(proj)", proj)
        page.evaluate("([w, h]) => window.__DOC_STUDIO__.setSize(w, h)", [w, h])
        if logo_url:
            page.evaluate("(u) => window.__DOC_STUDIO__.setLogoDataUrl(u)", logo_url)

        if thumb_out:
            url = page.evaluate("() => window.__DOC_STUDIO__.renderThumbnailDataUrl()")
            with open(thumb_out, "wb") as f:
                f.write(base64.b64decode(url.split(",", 1)[1]))
            print(f"Thumbnail saved: {thumb_out}", flush=True)

        if sheet_out:
            # Capture one representative frame for each distinct scene bg/moment
            pick = []
            seen = set()
            cur = 0.0
            for i, sc in enumerate(proj["scenes"]):
                d = max(2.0, float(sc.get("duration", 5.0)))
                key = f"{sc.get('bg')}_{sc.get('mapMode', '')}"
                if key not in seen:
                    seen.add(key)
                    # Show chapter card on intro scene
                    offset = 1.6 if sc.get("chapter") else d * 0.45
                    pick.append((i, cur + offset))
                cur += d
                if len(pick) >= 16:
                    break

            imgs = []
            with tempfile.TemporaryDirectory() as td:
                for i, ts in pick:
                    data_url = page.evaluate("([t, q]) => window.__DOC_STUDIO__.renderFrameToDataUrl(t, q)", [ts, 0.90])
                    fp = os.path.join(td, f"p_{i:02d}.jpg")
                    with open(fp, "wb") as f:
                        f.write(base64.b64decode(data_url.split(",", 1)[1]))
                    im = Image.open(fp).convert("RGB")
                    im.thumbnail((426, 240))
                    imgs.append(im)
            cols = 4
            rows = math.ceil(len(imgs) / cols)
            tw, th = imgs[0].size
            pad = 10
            sheet = Image.new("RGB", (cols * tw + (cols + 1) * pad, rows * th + (rows + 1) * pad), (15, 18, 24))
            for k, im in enumerate(imgs):
                r, c = divmod(k, cols)
                sheet.paste(im, (pad + c * (tw + pad), pad + r * (th + pad)))
            sheet.save(sheet_out)
            print(f"Contact sheet saved: {sheet_out}", flush=True)
        browser.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", required=True)
    ap.add_argument("--html", default="/home/antigravity/washington_doc_renderer.html")
    ap.add_argument("--logo", default="/home/antigravity/lifetales3d_logo.png")
    ap.add_argument("--out", required=True)
    ap.add_argument("--thumbnail")
    ap.add_argument("--contact-sheet")
    ap.add_argument("--res", default="1280x720")
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--preview-only", action="store_true")
    args = ap.parse_args()

    w, h = [int(x) for x in args.res.lower().split("x")]
    proj = json.load(open(args.json, encoding="utf-8"))
    logo_url = _load_logo_data_url(args.logo)

    if args.preview_only:
        render_previews_and_thumbnail(args.html, proj, logo_url, w, h, args.thumbnail, args.contact_sheet)
        return

    out_path = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="wash_doc_") as workdir:
        voice = proj.get("voice", "en-US-ChristopherNeural")
        rate = proj.get("rate", "-2%")
        print(f"Generating TTS + WordBoundary timestamps for {len(proj['scenes'])} scenes ({voice}, {rate})...", flush=True)
        tts_res = asyncio.run(generate_all_tts(proj["scenes"], voice, rate, workdir))
        tts_paths = []
        for idx, mp3_p, words in tts_res:
            dur = ffprobe_duration(mp3_p)
            proj["scenes"][idx]["duration"] = round(max(2.5, dur + 0.55), 3)
            proj["scenes"][idx]["wordTimings"] = words
            tts_paths.append(mp3_p)
            print(f"  [TTS] Scene {idx+1:02d}/{len(proj['scenes'])}: {dur:.2f}s ({len(words)} words)", flush=True)

        total_dur = sum(float(s["duration"]) for s in proj["scenes"])
        total_frames = int(round(total_dur * args.fps))
        print(f"Total documentary runtime: {total_dur:.2f}s ({total_dur/60:.2f} min) | {total_frames} frames @ {w}x{h} {args.fps}fps", flush=True)

        # Save synced project JSON for reuse!
        synced_json = os.path.join(workdir, "synced_project.json")
        with open(synced_json, "w", encoding="utf-8") as f:
            json.dump(proj, f)

        # Export thumbnail & contact sheet BEFORE full render
        render_previews_and_thumbnail(args.html, proj, logo_url, w, h, args.thumbnail, args.contact_sheet)

        # Synthesize audio bed + build synced narration track + mix
        print("Building narration track & cinematic drone/SFX bed...", flush=True)
        voice_wav = os.path.join(workdir, "voice.wav")
        bed_wav = os.path.join(workdir, "bed.wav")
        final_wav = os.path.join(workdir, "final_audio.wav")
        _build_voice_track(proj["scenes"], tts_paths, total_dur, workdir, voice_wav)
        _write_audio_bed(proj["scenes"], total_dur, bed_wav)
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-i", voice_wav, "-i", bed_wav,
                "-filter_complex", "[0:a]volume=1.08[vo];[1:a]volume=0.80[bd];[vo][bd]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[outa]",
                "-map", "[outa]", "-c:a", "pcm_s16le", final_wav,
            ],
            check=True,
        )

        # Parallel Chrome rendering across chunks
        n_workers = max(1, min(args.workers, 4))
        print(f"Rendering {total_frames} frames using {n_workers} parallel Chrome workers...", flush=True)
        bounds = [int(round(total_frames * i / n_workers)) for i in range(n_workers + 1)]
        tasks = []
        for wi in range(n_workers):
            part_mp4 = os.path.join(workdir, f"part_{wi}.mp4")
            tasks.append((wi + 1, bounds[wi], bounds[wi + 1], args.fps, w, h, args.html, synced_json, logo_url, part_mp4))

        with mp.Pool(n_workers) as pool:
            part_paths = pool.map(_render_chunk_worker, tasks)

        # Lossless concat video parts + mux master audio
        concat_txt = os.path.join(workdir, "parts.txt")
        with open(concat_txt, "w") as f:
            for p in part_paths:
                f.write(f"file '{p}'\n")
        silent_mp4 = os.path.join(workdir, "video_only.mp4")
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", concat_txt, "-c", "copy", silent_mp4],
            check=True,
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-i", silent_mp4, "-i", final_wav,
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-shortest", "-movflags", "+faststart",
                out_path,
            ],
            check=True,
        )

    size_mb = os.path.getsize(out_path) / (1024 * 1024)
    print(f"DONE: {out_path} ({size_mb:.2f} MB | {total_dur/60:.2f} min)", flush=True)


if __name__ == "__main__":
    main()
