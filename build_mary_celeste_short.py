#!/usr/bin/env python3
"""
Builds the vertical 9:16 PURE 2D ANIMATED YouTube Short:
THE MYSTERY OF THE MARY CELESTE (1080x1920 @ 24 FPS)

Zero static photos! Every frame is rendered procedurally in HTML5 Canvas:
- Live rolling Atlantic waves & foam crests driving real ship buoyancy/pitch
- Animated Mary Celeste brigantine with billowing sails, pennant, spray & wake
- Animated 1872 harbor departure, sailors hauling ropes, flying seagulls
- Rocking Dei Gratia deck with animated sailors & spyglass
- Empty cabin with swinging brass lantern, sloshing porthole waves, floating dust
- Desk clues with fluttering logbook & live wandering compass needle + investigators
- Storm scene with violent pitching, rain & lightning synced to thunder SFX
- Empty swinging lifeboat davit hooks & frayed ropes over rolling waves
- Ship receding into swirling fog -> golden serif ending card
"""

import array
import asyncio
import base64
import json
import math
import multiprocessing as mp
import os
import random
import subprocess
import tempfile
import wave

from PIL import Image
from playwright.sync_api import sync_playwright

ART = "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/ab902c32-cdbb-4130-9b79-48d8ffed6a6f"
HTML = "/home/antigravity/mary_celeste_short_renderer.html"
LOGO = "/home/antigravity/lifetales3d_logo.png"
OUT_MP4 = os.path.join(ART, "mary_celeste_animated_short.mp4")
OUT_THUMB = os.path.join(ART, "thumbnail_mary_celeste_short.png")
OUT_SHEET = os.path.join(ART, "scratch", "mary_celeste_short_sheet.png")
SAMPLE_RATE = 44100
FPS = 24
W, H = 1080, 1920

SHOTS = [
    {
        "scene": "ghost",
        "tag": "ATLANTIC OCEAN · 1872",
        "voDelay": 0.35,
        "caption": "Imagine finding a massive wooden ship in the middle of the Atlantic Ocean... sailing through the fog without a single soul on board.",
    },
    {
        "scene": "ny",
        "tag": "NOVEMBER 1872 · NEW YORK",
        "voDelay": 0.25,
        "caption": "In November 1872, the merchant ship Mary Celeste left New York Harbor, carrying cargo and ten people on an ordinary Atlantic voyage.",
    },
    {
        "scene": "discovery",
        "tag": "DECEMBER 4, 1872",
        "voDelay": 0.25,
        "caption": "Weeks later, another ship spotted the Mary Celeste drifting wildly across the ocean. They watched the deck in silence... nobody appeared.",
    },
    {
        "scene": "cabin",
        "tag": "BELOW DECK · ABANDONED",
        "voDelay": 0.25,
        "caption": "When investigators stepped aboard, the ship was completely empty. Personal belongings remained, yet the captain, his family, and the crew had vanished.",
    },
    {
        "scene": "clues",
        "tag": "CAPTAIN'S QUARTERS",
        "voDelay": 0.25,
        "caption": "The ship's logbook and supplies were still inside. Why had everyone abandoned a seaworthy ship in the middle of the ocean?",
    },
    {
        "scene": "storm",
        "tag": "THEORIES AT SEA",
        "voDelay": 0.25,
        "caption": "For over a century, people wondered—was it a terrifying storm, sudden fears of danger, or a problem with the cargo? Yet no theory was ever proven.",
    },
    {
        "scene": "davits",
        "tag": "10 PEOPLE MISSING",
        "voDelay": 0.25,
        "caption": "The lifeboat was gone... and the fate of all ten people aboard remains one of the most haunting mysteries in maritime history.",
    },
    {
        "scene": "finale",
        "tag": None,
        "voDelay": 0.22,
        "extraPad": 5.4,  # Space for ship vanishing into fog + golden ending card!
        "caption": "Was it a tragic accident, or something we may never understand? The mystery of the Mary Celeste lives on.",
    },
]


def data_url(path: str, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(open(path, "rb").read()).decode("ascii")


def ffprobe_dur(path: str) -> float:
    return float(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", path],
            text=True,
        ).strip()
    )


async def gen_tts_all(shots, workdir):
    import edge_tts

    res = []
    for i, s in enumerate(shots):
        txt = s["caption"].strip()
        mp3 = os.path.join(workdir, f"vo_{i}.mp3")
        comm = edge_tts.Communicate(
            text=txt,
            voice="en-US-ChristopherNeural",
            rate="+2%",
            boundary="WordBoundary",
        )
        wb = []
        with open(mp3, "wb") as f:
            async for ch in comm.stream():
                if ch["type"] == "audio":
                    f.write(ch["data"])
                elif ch["type"] == "WordBoundary":
                    wb.append([round(ch["offset"] / 1e7, 3), round(ch["duration"] / 1e7, 3), ch["text"]])
        res.append((mp3, wb))
    return res


def build_voice_track(shots, tts_res, total_dur: float, workdir: str, out_wav: str):
    segs = []
    for i, (s, (mp3, _)) in enumerate(zip(shots, tts_res)):
        slot = float(s["duration"])
        delay_ms = int(round(s["voDelay"] * 1000))
        seg = os.path.join(workdir, f"vseg_{i}.wav")
        af = (
            f"aresample={SAMPLE_RATE},"
            f"highpass=f=75,lowshelf=g=2.5:f=145,treble=g=1.5:f=4300,"
            f"adelay={delay_ms}|{delay_ms},"
            f"apad=whole_dur={slot:.3f}"
        )
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", mp3,
             "-af", af, "-t", f"{slot:.3f}", "-ac", "1", "-c:a", "pcm_s16le", seg],
            check=True,
        )
        segs.append(seg)
    lst = os.path.join(workdir, "vlist.txt")
    with open(lst, "w") as f:
        for p in segs:
            f.write(f"file '{p}'\n")
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst,
         "-t", f"{total_dur:.3f}", "-c", "copy", out_wav],
        check=True,
    )


def synth_soundscape(shots, total_dur: float, out_wav: str):
    sr = SAMPLE_RATE
    n = int(round(total_dur * sr))
    two_pi = 2.0 * math.pi
    rng = random.Random(187209)
    buf = array.array("f", [0.0]) * n

    starts = []
    cur = 0.0
    for s in shots:
        starts.append((cur, cur + s["duration"], s["scene"]))
        cur += s["duration"]

    c_freqs = [65.41, 98.00, 130.81, 155.56, 196.00, 293.66]
    mood = {
        "ghost": (0.42, 0.25, 0.16, 0.10, 0.05, 0.03),
        "ny": (0.30, 0.24, 0.18, 0.10, 0.09, 0.01),
        "discovery": (0.40, 0.26, 0.14, 0.15, 0.05, 0.05),
        "cabin": (0.36, 0.18, 0.12, 0.16, 0.03, 0.06),
        "clues": (0.36, 0.20, 0.14, 0.16, 0.04, 0.07),
        "storm": (0.48, 0.30, 0.22, 0.18, 0.10, 0.08),
        "davits": (0.38, 0.22, 0.16, 0.14, 0.06, 0.03),
        "finale": (0.44, 0.26, 0.18, 0.15, 0.06, 0.04),
    }

    pink = lp_wave = lp_wind = lp_rain = 0.0
    fade_out_s = n - int(2.4 * sr)
    si = 0

    for i in range(n):
        t = i / sr
        while si < len(starts) - 1 and t >= starts[si][1]:
            si += 1
        sc_start, sc_end, sc_name = starts[si]
        amps = mood[sc_name]
        lt = t - sc_start
        if si > 0 and lt < 0.9:
            prev_amps = mood[starts[si - 1][2]]
            k = lt / 0.9
            amps = tuple(prev_amps[j] * (1.0 - k) + amps[j] * k for j in range(6))

        env = 1.0
        if i < int(0.8 * sr):
            env = i / (0.8 * sr)
        elif i > fade_out_s:
            env = max(0.0, (n - i) / (2.4 * sr))

        swell = 0.72 + 0.28 * math.sin(two_pi * 0.09 * t - 0.4)
        pad = 0.0
        for j in range(6):
            f = c_freqs[j]
            pad += amps[j] * (0.72 * math.sin(two_pi * f * t) + 0.28 * math.sin(two_pi * (f * 1.004) * t + 0.7))
        pad *= 0.14 * swell

        w = rng.uniform(-1.0, 1.0)
        pink = 0.96 * pink + 0.04 * w
        wave_mod = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(two_pi * 0.15 * t + 0.35 * math.sin(two_pi * 0.05 * t)))
        wg = 0.22
        if sc_name in ("cabin", "clues"):
            wg = 0.075
        elif sc_name == "storm":
            wg = 0.36
        elif sc_name == "ny":
            wg = 0.15
        lp_wave += 0.015 * (pink - lp_wave)
        ocean = lp_wave * wg * wave_mod * 2.8

        lp_wind += 0.068 * (w - lp_wind)
        wind_g = 0.11 if sc_name == "storm" else (0.014 if sc_name in ("cabin", "clues") else 0.05)
        wind = (lp_wind - lp_wave * 0.65) * wind_g

        rain = 0.0
        if sc_name == "storm":
            lp_rain += 0.28 * (w - lp_rain)
            rk = min(1.0, lt / 0.7) * min(1.0, (sc_end - t) / 0.7)
            rain = lp_rain * 0.06 * max(0.0, rk)

        buf[i] = (pad + ocean + wind + rain) * env

    def add_braam(s0, dur=2.6, amp=0.38, bf=32.7):
        idx0 = int(s0 * sr)
        ph = 0.0
        for k in range(int(dur * sr)):
            idx = idx0 + k
            if idx >= n:
                break
            lt = k / sr
            ph += two_pi * (bf + 42.0 * math.exp(-lt * 3.5)) / sr
            e = math.sin(min(1.0, lt / 0.08) * math.pi * 0.5) * math.exp(-lt * 1.45)
            buf[idx] += (0.64 * math.sin(ph) + 0.22 * math.sin(ph * 2) + 0.14 * math.sin(ph * 3)) * amp * e

    def add_thunder(s0, dur=2.9, amp=0.45):
        idx0 = int(s0 * sr)
        lp1 = lp2 = 0.0
        for k in range(int(dur * sr)):
            idx = idx0 + k
            if idx >= n:
                break
            lt = k / sr
            crack = math.exp(-lt * 16.0) * rng.uniform(-1.0, 1.0) * 0.4
            e = math.sin(min(1.0, lt / 0.12) * math.pi * 0.5) * math.exp(-lt * 1.15)
            fl = 0.65 + 0.35 * math.sin(two_pi * 3.1 * lt)
            lp1 += 0.018 * (rng.uniform(-1.0, 1.0) - lp1)
            lp2 += 0.008 * (lp1 - lp2)
            buf[idx] += (crack + lp2 * 5.2 * e * fl) * amp

    def add_heartbeat(s0, amp=0.13):
        for off, a in [(0.0, 1.0), (0.28, 0.62)]:
            idx0 = int((s0 + off) * sr)
            for k in range(int(0.22 * sr)):
                idx = idx0 + k
                if idx >= n:
                    break
                lt = k / sr
                e = math.sin(min(1.0, lt / 0.018) * math.pi * 0.5) * math.exp(-lt * 14.0)
                buf[idx] += math.sin(two_pi * (55 + 16 * math.exp(-lt * 20)) * lt) * amp * a * e

    def add_mourn(s0, freq, dur=3.5, amp=0.068):
        idx0 = int(s0 * sr)
        for k in range(int(dur * sr)):
            idx = idx0 + k
            if idx >= n:
                break
            lt = k / sr
            p = k / (dur * sr)
            e = (math.sin(math.pi * p) ** 1.3) * math.exp(-lt * 0.4)
            vib = 1.0 + 0.004 * math.sin(two_pi * 5.2 * lt)
            buf[idx] += (0.76 * math.sin(two_pi * freq * vib * lt) + 0.24 * math.sin(two_pi * freq * 2 * vib * lt)) * amp * e

    add_braam(0.10, 2.8, 0.36, 32.7)
    for st, en, nm in starts:
        if nm == "discovery":
            add_braam(st, 2.3, 0.32, 36.7)
        elif nm in ("cabin", "clues"):
            bt = st + 1.0
            while bt < en - 0.8:
                add_heartbeat(bt, 0.12)
                bt += 2.1
        elif nm == "storm":
            add_braam(st, 2.0, 0.30, 32.7)
            for lt in (1.3, 4.8, 7.6):
                if st + lt < en:
                    add_thunder(st + lt, 2.8, 0.46)
        elif nm == "davits":
            add_mourn(st + 0.8, 155.56, 3.6, 0.068)
            add_mourn(st + 4.4, 130.81, 3.8, 0.068)
        elif nm == "finale":
            add_braam(st + (en - st) * 0.44, 4.2, 0.38, 32.7)
            add_mourn(st + (en - st) * 0.47, 130.81, 4.2, 0.072)

    pcm = array.array("h", (max(-32767, min(32767, int(v * 32767.0))) for v in buf))
    with wave.open(out_wav, "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def worker_render(args):
    wid, start_f, end_f, fps, w, h, shots_json, logo_url, out_mp4 = args
    shots = json.load(open(shots_json))
    with sync_playwright() as p:
        br = p.chromium.launch(
            headless=True,
            executable_path="/usr/bin/google-chrome",
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu-sandbox"],
        )
        pg = br.new_page(viewport={"width": w, "height": h})
        pg.goto("file://" + HTML, wait_until="domcontentloaded", timeout=30000)
        pg.wait_for_function("() => !!window.__ANIM__", timeout=15000)
        pg.evaluate("(s) => window.__ANIM__.setShots(s)", shots)
        pg.evaluate("([w,h]) => window.__ANIM__.setSize(w,h)", [w, h])
        pg.evaluate("(u) => window.__ANIM__.loadLogo(u)", logo_url)

        proc = subprocess.Popen(
            ["ffmpeg", "-y", "-v", "error",
             "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(fps), "-i", "-",
             "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p", out_mp4],
            stdin=subprocess.PIPE,
        )
        nf = end_f - start_f
        for idx, fi in enumerate(range(start_f, end_f)):
            t = fi / fps
            du = pg.evaluate("([t,q]) => window.__ANIM__.renderFrameToDataUrl(t,q)", [t, 0.91])
            proc.stdin.write(base64.b64decode(du.split(",", 1)[1]))
            if idx % 120 == 0 or idx == nf - 1:
                print(f"  [W{wid}] {idx+1}/{nf} ({(idx+1)*100/nf:.0f}%)", flush=True)
        proc.stdin.close()
        rc = proc.wait()
        br.close()
        if rc != 0:
            raise RuntimeError(f"Worker {wid} failed rc={rc}")
    return out_mp4


def main():
    os.makedirs(os.path.dirname(OUT_SHEET), exist_ok=True)
    logo_url = data_url(LOGO, "image/png")

    with tempfile.TemporaryDirectory(prefix="mc_anim_short_") as wd:
        print("Generating deep male Shorts narration (WordBoundary)...", flush=True)
        tts_res = asyncio.run(gen_tts_all(SHOTS, wd))
        for i, (mp3, wb) in enumerate(tts_res):
            d = ffprobe_dur(mp3)
            pad = SHOTS[i].get("extraPad", 0.95)
            SHOTS[i]["duration"] = round(d + SHOTS[i]["voDelay"] + pad, 3)
            SHOTS[i]["wordTimings"] = wb
            print(f"  Scene {i+1} ({SHOTS[i]['scene']}): vo={d:.2f}s -> slot={SHOTS[i]['duration']:.2f}s ({len(wb)} words)", flush=True)

        total_dur = sum(s["duration"] for s in SHOTS)
        total_frames = int(round(total_dur * FPS))
        print(f"Total runtime: {total_dur:.2f}s | {total_frames} frames @ {W}x{H} {FPS}fps", flush=True)

        shots_json = os.path.join(wd, "shots.json")
        json.dump(SHOTS, open(shots_json, "w"))

        # Thumbnail + 4x2 visual contact sheet
        with sync_playwright() as p:
            br = p.chromium.launch(headless=True, executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--disable-dev-shm-usage"])
            pg = br.new_page(viewport={"width": W, "height": H})
            pg.goto("file://" + HTML, wait_until="domcontentloaded")
            pg.wait_for_function("() => !!window.__ANIM__")
            pg.evaluate("(s) => window.__ANIM__.setShots(s)", SHOTS)
            pg.evaluate("([w,h]) => window.__ANIM__.setSize(w,h)", [W, H])
            pg.evaluate("(u) => window.__ANIM__.loadLogo(u)", logo_url)

            th = pg.evaluate("() => window.__ANIM__.renderThumbnailDataUrl()")
            open(OUT_THUMB, "wb").write(base64.b64decode(th.split(",", 1)[1]))
            print(f"Thumbnail saved: {OUT_THUMB}", flush=True)

            cur = 0.0
            thumbs = []
            for i, s in enumerate(SHOTS):
                frac = 0.72 if s["scene"] == "finale" else (0.14 if s["scene"] == "storm" else 0.48)
                ts = cur + s["duration"] * frac
                if s["scene"] == "storm":
                    ts = cur + 1.32  # Capture lightning bolt + rain + pitching ship!
                du = pg.evaluate("([t,q]) => window.__ANIM__.renderFrameToDataUrl(t,q)", [ts, 0.90])
                fp = os.path.join(wd, f"cs_{i}.jpg")
                open(fp, "wb").write(base64.b64decode(du.split(",", 1)[1]))
                im = Image.open(fp).convert("RGB")
                im.thumbnail((270, 480))
                thumbs.append(im)
                cur += s["duration"]
            cols, rows = 4, 2
            tw, th_h = thumbs[0].size
            sheet = Image.new("RGB", (cols * tw + 50, rows * th_h + 30), (8, 12, 18))
            for idx, im in enumerate(thumbs):
                r, c = divmod(idx, cols)
                sheet.paste(im, (10 + c * (tw + 10), 10 + r * (th_h + 10)))
            sheet.save(OUT_SHEET)
            br.close()
            print(f"Contact sheet saved: {OUT_SHEET}", flush=True)

        print("Synthesizing orchestral score, moving ocean waves & storm thunder...", flush=True)
        vo_wav = os.path.join(wd, "vo.wav")
        bed_wav = os.path.join(wd, "bed.wav")
        mix_wav = os.path.join(wd, "mix.wav")
        build_voice_track(SHOTS, tts_res, total_dur, wd, vo_wav)
        synth_soundscape(SHOTS, total_dur, bed_wav)
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", vo_wav, "-i", bed_wav,
             "-filter_complex",
             "[0:a]asplit=2[vo_sc][vo_mix];"
             "[1:a]volume=0.90[bd];"
             "[bd][vo_sc]sidechaincompress=threshold=0.04:ratio=3.5:attack=40:release=420[bd_duck];"
             "[vo_mix]volume=1.18[vo_loud];"
             "[vo_loud][bd_duck]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.94[outa]",
             "-map", "[outa]", "-t", f"{total_dur:.3f}", "-c:a", "pcm_s16le", mix_wav],
            check=True,
        )

        nw = 3
        bounds = [int(round(total_frames * i / nw)) for i in range(nw + 1)]
        tasks = [
            (wi + 1, bounds[wi], bounds[wi + 1], FPS, W, H, shots_json, logo_url, os.path.join(wd, f"part_{wi}.mp4"))
            for wi in range(nw)
        ]
        print(f"Rendering {total_frames} pure-2D animated frames @ {W}x{H} {FPS}fps using {nw} Chrome workers...", flush=True)
        with mp.Pool(nw) as pool:
            parts = pool.map(worker_render, tasks)

        lst = os.path.join(wd, "parts.txt")
        with open(lst, "w") as f:
            for p in parts:
                f.write(f"file '{p}'\n")
        vid = os.path.join(wd, "video.mp4")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", vid], check=True)
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", vid, "-i", mix_wav,
             "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
             "-shortest", "-movflags", "+faststart", OUT_MP4],
            check=True,
        )

    subprocess.run(["cp", OUT_MP4, "/home/antigravity/mary_celeste_animated_short.mp4"], check=True)
    subprocess.run(["cp", OUT_THUMB, "/home/antigravity/thumbnail_mary_celeste_short.png"], check=True)
    print(f"DONE: {OUT_MP4} ({os.path.getsize(OUT_MP4)/(1024*1024):.2f} MB | {total_dur:.2f}s)", flush=True)


if __name__ == "__main__":
    main()
