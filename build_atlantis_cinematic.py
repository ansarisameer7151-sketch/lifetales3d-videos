#!/usr/bin/env python3
"""
Builds the Hollywood-style cinematic opening documentary video for
The Lost City of Atlantis (1920x1080 @ 24fps, WordBoundary captions,
minor-key atmospheric score, sub-bass trailer booms, crossfades).
"""

import asyncio
import base64
import json
import math
import multiprocessing as mp
import os
import random
import struct
import subprocess
import tempfile
import wave

from PIL import Image
from playwright.sync_api import sync_playwright

ART = "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/ab902c32-cdbb-4130-9b79-48d8ffed6a6f"
HTML = "/home/antigravity/atlantis_cinematic_renderer.html"
LOGO = "/home/antigravity/lifetales3d_logo.png"
OUT_MP4 = os.path.join(ART, "atlantis_cinematic_4k_style.mp4")
OUT_THUMB = os.path.join(ART, "thumbnail_atlantis_cinematic.png")
OUT_SHEET = os.path.join(ART, "scratch", "atlantis_cinematic_sheet.png")
SAMPLE_RATE = 44100

IMAGE_FILES = {
    "ocean": os.path.join(ART, "atlantis_cin_ocean_1798705243369.jpg"),
    "golden": os.path.join(ART, "atlantis_cin_golden_1798705246438.jpg"),
    "plato": os.path.join(ART, "atlantis_cin_plato_1798705245497.jpg"),
    "catastrophe": os.path.join(ART, "atlantis_cin_catastrophe_1798705243344.jpg"),
    "underwater": os.path.join(ART, "atlantis_cin_underwater_1798705243474.jpg"),
}

SHOTS = [
    {
        "imgKey": "ocean",
        "motion": "zoomIn",
        "fx": "mist",
        "sfx": "braam",
        "caption": "Deep beneath the mysterious ocean lies a story that has fascinated humanity for thousands of years.",
    },
    {
        "imgKey": "golden",
        "motion": "panRight",
        "fx": "godrays",
        "sfx": "swell",
        "caption": "A magnificent civilization, a powerful kingdom…",
    },
    {
        "imgKey": "plato",
        "motion": "zoomIn",
        "fx": "dust",
        "sfx": "whoosh",
        "caption": "First described by the Greek philosopher Plato over two thousand years ago.",
    },
    {
        "imgKey": "catastrophe",
        "motion": "storm",
        "fx": "storm",
        "sfx": "braam",
        "caption": "And a city that supposedly vanished beneath the waves.",
    },
    {
        "imgKey": "underwater",
        "motion": "zoomOut",
        "fx": "underwater",
        "sfx": "swell",
        "caption": "Its name was Atlantis. But did this incredible city really exist?",
    },
    {
        "imgKey": "underwater",
        "motion": "zoomIn",
        "fx": "underwater",
        "sfx": "braam",
        "isTitle": True,
        "duration": 5.2,
        "caption": "",
    },
]


def data_url(path: str, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(open(path, "rb").read()).decode("ascii")


def ffprobe_dur(path: str) -> float:
    return float(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", path],
            text=True,
        ).strip()
    )


async def gen_tts_all(shots, workdir):
    import edge_tts

    res = []
    for i, s in enumerate(shots):
        txt = s["caption"].strip()
        if not txt:
            res.append((None, []))
            continue
        mp3 = os.path.join(workdir, f"vo_{i}.mp3")
        comm = edge_tts.Communicate(text=txt, voice="en-US-ChristopherNeural", rate="-8%", boundary="WordBoundary")
        wb = []
        with open(mp3, "wb") as f:
            async for ch in comm.stream():
                if ch["type"] == "audio":
                    f.write(ch["data"])
                elif ch["type"] == "WordBoundary":
                    wb.append([round(ch["offset"] / 1e7, 3), round(ch["duration"] / 1e7, 3), ch["text"]])
        res.append((mp3, wb))
    return res


def synth_hollywood_score(shots, total_dur: float, out_wav: str):
    """Mysterious D-minor ambient orchestral pad + trailer BRAAAMs + ocean whooshes."""
    n = int(math.ceil(total_dur * SAMPLE_RATE))
    buf = [0.0] * n
    two_pi = 2.0 * math.pi
    rng = random.Random(777)

    # Mysterious D minor chord pad (D2, A2, F3, D3 + soft C4 tension shimmer)
    freqs = [(73.42, 0.36), (110.00, 0.24), (146.83, 0.16), (174.61, 0.14), (261.63, 0.05), (523.25, 0.025)]
    fade_out = max(0.0, total_dur - 2.2)

    for i in range(n):
        t = i / SAMPLE_RATE
        swell = 0.65 + 0.35 * math.sin(two_pi * 0.08 * t - 0.8)
        env = min(1.0, t / 1.4)
        if t > fade_out:
            env = max(0.0, (total_dur - t) / 2.2)
        val = 0.0
        for f, amp in freqs:
            # Tiny detune shimmer
            val += amp * (0.7 * math.sin(two_pi * f * t) + 0.3 * math.sin(two_pi * (f * 1.003) * t + 0.9))
        buf[i] = val * 0.15 * swell * env

    # Add cinematic SFX at each shot start
    cur = 0.0
    for s in shots:
        si = int(cur * SAMPLE_RATE)
        sfx = s.get("sfx", "none")
        if sfx == "braam":
            dur = 2.2
            ph = 0.0
            for k in range(int(dur * SAMPLE_RATE)):
                idx = si + k
                if idx >= n:
                    break
                lt = k / SAMPLE_RATE
                freq = 36.71 + 48.0 * math.exp(-lt * 3.8)
                ph += two_pi * freq / SAMPLE_RATE
                env = math.sin(min(1.0, lt / 0.08) * math.pi * 0.5) * math.exp(-lt * 1.65)
                # Rich brassy sub-bass harmonics
                buf[idx] += (0.65 * math.sin(ph) + 0.25 * math.sin(ph * 2) + 0.10 * math.sin(ph * 3)) * 0.52 * env
        elif sfx == "whoosh":
            dur = 0.95
            prev = 0.0
            for k in range(int(dur * SAMPLE_RATE)):
                idx = si + k
                if idx >= n:
                    break
                lt = k / SAMPLE_RATE
                p = lt / dur
                env = math.sin(math.pi * p) ** 1.3
                alpha = 0.03 + 0.20 * math.sin(math.pi * p)
                prev = prev + alpha * (rng.uniform(-1.0, 1.0) - prev)
                buf[idx] += prev * 0.34 * env
        elif sfx == "swell":
            dur = 1.8
            for k in range(int(dur * SAMPLE_RATE)):
                idx = si + k
                if idx >= n:
                    break
                lt = k / SAMPLE_RATE
                p = lt / dur
                env = math.sin(math.pi * p) ** 1.5
                buf[idx] += (0.5 * math.sin(two_pi * 293.66 * lt) + 0.5 * math.sin(two_pi * 440.0 * lt)) * 0.09 * env
        cur += s["duration"]

    with wave.open(out_wav, "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        vals = [max(-32767, min(32767, int(v * 32767.0))) for v in buf]
        wf.writeframes(struct.pack(f"<{n}h", *vals))


def build_voice_track(shots, tts_res, total_dur: float, workdir: str, out_wav: str):
    segs = []
    for i, (s, (mp3, _)) in enumerate(zip(shots, tts_res)):
        dur = float(s["duration"])
        seg = os.path.join(workdir, f"vseg_{i}.wav")
        if mp3:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error", "-i", mp3,
                    "-af", f"aresample={SAMPLE_RATE},adelay=250|250,apad=whole_dur={dur:.3f}",
                    "-t", f"{dur:.3f}", "-ac", "1", "-c:a", "pcm_s16le", seg,
                ],
                check=True,
            )
        else:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-f", "lavfi", "-t", f"{dur:.3f}", "-i", f"anullsrc=r={SAMPLE_RATE}:cl=mono",
                    "-c:a", "pcm_s16le", seg,
                ],
                check=True,
            )
        segs.append(seg)
    lst = os.path.join(workdir, "vlist.txt")
    with open(lst, "w") as f:
        for p in segs:
            f.write(f"file '{p}'\n")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out_wav], check=True)


def worker_render(args):
    wid, start_f, end_f, fps, w, h, shots_json, img_urls, logo_url, out_mp4 = args
    shots = json.load(open(shots_json))
    with sync_playwright() as p:
        br = p.chromium.launch(
            headless=True,
            executable_path="/usr/bin/google-chrome",
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu-sandbox"],
        )
        pg = br.new_page(viewport={"width": w, "height": h})
        pg.goto("file://" + HTML, wait_until="domcontentloaded", timeout=30000)
        pg.wait_for_function("() => !!window.__CINEMA__", timeout=15000)
        pg.evaluate("(s) => window.__CINEMA__.setShots(s)", shots)
        pg.evaluate("([w,h]) => window.__CINEMA__.setSize(w,h)", [w, h])
        for k, u in img_urls.items():
            pg.evaluate("([k,u]) => window.__CINEMA__.loadImage(k, u)", [k, u])
        pg.evaluate("(u) => window.__CINEMA__.loadLogo(u)", logo_url)

        proc = subprocess.Popen(
            [
                "ffmpeg", "-y", "-v", "error",
                "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(fps), "-i", "-",
                "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p",
                out_mp4,
            ],
            stdin=subprocess.PIPE,
        )
        nf = end_f - start_f
        for idx, fi in enumerate(range(start_f, end_f)):
            t = fi / fps
            url = pg.evaluate("([t,q]) => window.__CINEMA__.renderFrameToDataUrl(t,q)", [t, 0.92])
            proc.stdin.write(base64.b64decode(url.split(",", 1)[1]))
            if idx % 100 == 0 or idx == nf - 1:
                print(f"  [W{wid}] {idx+1}/{nf} ({(idx+1)*100/nf:.0f}%)", flush=True)
        proc.stdin.close()
        rc = proc.wait()
        br.close()
        if rc != 0:
            raise RuntimeError(f"Worker {wid} failed rc={rc}")
    return out_mp4


def main():
    fps = 24
    w, h = 1920, 1080
    img_urls = {k: data_url(p, "image/jpeg") for k, p in IMAGE_FILES.items()}
    logo_url = data_url(LOGO, "image/png")

    with tempfile.TemporaryDirectory(prefix="atl_cin_") as wd:
        print("Generating deep documentary narration...", flush=True)
        tts_res = asyncio.run(gen_tts_all(SHOTS, wd))
        for i, (mp3, wb) in enumerate(tts_res):
            if mp3:
                d = ffprobe_dur(mp3)
                SHOTS[i]["duration"] = round(d + 1.15, 3)
                SHOTS[i]["wordTimings"] = wb
                print(f"  Shot {i+1}: {d:.2f}s -> {SHOTS[i]['duration']:.2f}s ({len(wb)} words) | {SHOTS[i]['caption']}", flush=True)
            else:
                print(f"  Shot {i+1}: Title card {SHOTS[i]['duration']:.2f}s", flush=True)

        total_dur = sum(s["duration"] for s in SHOTS)
        total_frames = int(round(total_dur * fps))
        print(f"Total runtime: {total_dur:.2f}s | {total_frames} frames @ {w}x{h} {fps}fps", flush=True)

        shots_json = os.path.join(wd, "shots.json")
        json.dump(SHOTS, open(shots_json, "w"))

        # Thumbnail + Contact Sheet preview
        with sync_playwright() as p:
            br = p.chromium.launch(headless=True, executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--disable-dev-shm-usage"])
            pg = br.new_page(viewport={"width": 1280, "height": 720})
            pg.goto("file://" + HTML, wait_until="domcontentloaded")
            pg.wait_for_function("() => !!window.__CINEMA__")
            pg.evaluate("(s) => window.__CINEMA__.setShots(s)", SHOTS)
            for k, u in img_urls.items():
                pg.evaluate("([k,u]) => window.__CINEMA__.loadImage(k, u)", [k, u])
            pg.evaluate("(u) => window.__CINEMA__.loadLogo(u)", logo_url)

            pg.evaluate("() => window.__CINEMA__.setSize(1280, 720)")
            th = pg.evaluate("() => window.__CINEMA__.renderThumbnailDataUrl()")
            open(OUT_THUMB, "wb").write(base64.b64decode(th.split(",", 1)[1]))
            print(f"Thumbnail saved: {OUT_THUMB}", flush=True)

            cur = 0.0
            thumbs = []
            for i, s in enumerate(SHOTS):
                ts = cur + s["duration"] * 0.55
                du = pg.evaluate("([t,q]) => window.__CINEMA__.renderFrameToDataUrl(t,q)", [ts, 0.90])
                fp = os.path.join(wd, f"cs_{i}.jpg")
                open(fp, "wb").write(base64.b64decode(du.split(",", 1)[1]))
                im = Image.open(fp).convert("RGB")
                im.thumbnail((426, 240))
                thumbs.append(im)
                cur += s["duration"]
            cols = 3
            rows = math.ceil(len(thumbs) / cols)
            tw, th_h = thumbs[0].size
            sheet = Image.new("RGB", (cols * tw + 40, rows * th_h + 30), (10, 12, 18))
            for idx, im in enumerate(thumbs):
                r, c = divmod(idx, cols)
                sheet.paste(im, (10 + c * (tw + 10), 10 + r * (th_h + 10)))
            sheet.save(OUT_SHEET)
            br.close()
            print(f"Contact sheet saved: {OUT_SHEET}", flush=True)

        # Synthesize mysterious Hollywood score + voice track
        print("Synthesizing mysterious orchestral score & mixing narration...", flush=True)
        vo_wav = os.path.join(wd, "vo.wav")
        bed_wav = os.path.join(wd, "bed.wav")
        mix_wav = os.path.join(wd, "mix.wav")
        build_voice_track(SHOTS, tts_res, total_dur, wd, vo_wav)
        synth_hollywood_score(SHOTS, total_dur, bed_wav)
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error", "-i", vo_wav, "-i", bed_wav,
                "-filter_complex", "[0:a]volume=1.15[vo];[1:a]volume=0.88[bd];[vo][bd]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[outa]",
                "-map", "[outa]", "-c:a", "pcm_s16le", mix_wav,
            ],
            check=True,
        )

        # Parallel Full HD 1080p render
        nw = 3
        bounds = [int(round(total_frames * i / nw)) for i in range(nw + 1)]
        tasks = [
            (wi + 1, bounds[wi], bounds[wi + 1], fps, w, h, shots_json, img_urls, logo_url, os.path.join(wd, f"part_{wi}.mp4"))
            for wi in range(nw)
        ]
        print(f"Rendering {total_frames} frames @ 1920x1080 using {nw} Chrome workers...", flush=True)
        with mp.Pool(nw) as pool:
            parts = pool.map(worker_render, tasks)

        lst = os.path.join(wd, "parts.txt")
        with open(lst, "w") as f:
            for p in parts:
                f.write(f"file '{p}'\n")
        vid = os.path.join(wd, "video.mp4")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", vid], check=True)
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error", "-i", vid, "-i", mix_wav,
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-shortest", "-movflags", "+faststart", OUT_MP4,
            ],
            check=True,
        )

    subprocess.run(["cp", OUT_MP4, "/home/antigravity/atlantis_cinematic_4k_style.mp4"], check=True)
    subprocess.run(["cp", OUT_THUMB, "/home/antigravity/thumbnail_atlantis_cinematic.png"], check=True)
    print(f"DONE: {OUT_MP4} ({os.path.getsize(OUT_MP4)/(1024*1024):.2f} MB | {total_dur:.2f}s)", flush=True)


if __name__ == "__main__":
    main()
