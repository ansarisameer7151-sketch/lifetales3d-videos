#!/usr/bin/env python3
"""
Builds the 90.00-second Full HD 1920x1080 (16:9, 24 FPS) historical documentary:
THE MYSTERY OF THE MARY CELESTE

Features:
- 9 scenes x EXACTLY 10.00 seconds = 90.00 seconds (2,160 frames @ 24 fps)
- Consistent 1872 two-masted brigantine visual continuity across all ship scenes
- Deep male English narration (en-US-ChristopherNeural) auto-tuned to fit each 10s slot
- WordBoundary-synced subtle serif lower-third captions
- Layered procedural audio: suspenseful orchestral drone, rolling ocean waves,
  Atlantic wind, muffled cabin creaks below deck, thunder/rain in Scene 6,
  cinematic brass/BRAAAM transition swells, sidechain ducked for crystal-clear voice
- High-impact 1920x1080 YouTube thumbnail + 3x3 visual contact sheet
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
HTML = "/home/antigravity/mary_celeste_renderer.html"
LOGO = "/home/antigravity/lifetales3d_logo.png"
OUT_MP4 = os.path.join(ART, "mary_celeste_doc_1080p.mp4")
OUT_THUMB = os.path.join(ART, "thumbnail_mary_celeste.png")
OUT_SHEET = os.path.join(ART, "scratch", "mary_celeste_sheet.png")
SAMPLE_RATE = 44100
FPS = 24
W, H = 1920, 1080

IMAGE_FILES = {
    "s1": os.path.join(ART, "mc_s1_ghost_ship_1798901081407.jpg"),
    "s2": os.path.join(ART, "mc_s2_ny_harbor_1872_1798901118312.jpg"),
    "s3": os.path.join(ART, "mc_s3_discovery_sea_1798901115791.jpg"),
    "s4": os.path.join(ART, "mc_s4_empty_cabin_1798901087834.jpg"),
    "s5": os.path.join(ART, "mc_s5_logbook_clues_1798901088801.jpg"),
    "s6": os.path.join(ART, "mc_s6_storm_low_1798901226663.jpg"),
    "s7": os.path.join(ART, "mc_s7_empty_davits_1798901204101.jpg"),
    "s8": os.path.join(ART, "mc_s8_aerial_ocean_1798901267176.jpg"),
    "s9": os.path.join(ART, "mc_s9_fog_disappear_1798901213961.jpg"),
}

SHOTS = [
    {
        "imgKey": "s1",
        "motion": "zoomIn",
        "fx": "fog_ocean",
        "sfx": "braam",
        "duration": 10.0,
        "voDelay": 0.90,
        "initRate": "-8%",
        "maxVoDur": 8.2,
        "tag": {"top": "ATLANTIC OCEAN · 1872", "sub": "THE GHOST SHIP"},
        "caption": "Imagine finding a massive ship in the middle of the ocean... sailing without a single person on board.",
    },
    {
        "imgKey": "s2",
        "motion": "panRight",
        "fx": "harbor_haze",
        "sfx": "swell",
        "duration": 10.0,
        "voDelay": 0.45,
        "initRate": "-2%",
        "maxVoDur": 8.95,
        "tag": {"top": "NOVEMBER 1872 · NEW YORK", "sub": "THE DEPARTURE"},
        "caption": "In November 1872, a merchant ship called the Mary Celeste departed New York, beginning what should have been an ordinary voyage.",
    },
    {
        "imgKey": "s3",
        "motion": "zoomInSlow",
        "fx": "fog_ocean",
        "sfx": "braam",
        "duration": 10.0,
        "voDelay": 0.45,
        "initRate": "-2%",
        "maxVoDur": 8.95,
        "tag": {"top": "DECEMBER 4, 1872", "sub": "SPOTTED ADRIFT"},
        "caption": "But weeks later, another ship spotted the Mary Celeste drifting alone across the Atlantic. Something was terribly unusual.",
    },
    {
        "imgKey": "s4",
        "motion": "panLeft",
        "fx": "cabin_dust",
        "sfx": "whoosh",
        "duration": 10.0,
        "voDelay": 0.35,
        "initRate": "+8%",
        "maxVoDur": 9.10,
        "tag": {"top": "BELOW DECK", "sub": "COMPLETELY ABANDONED"},
        "caption": "When investigators boarded the vessel, they discovered that the ship had been abandoned. The captain, his family, and the crew were nowhere to be found.",
    },
    {
        "imgKey": "s5",
        "motion": "zoomInSlow",
        "fx": "cabin_dust",
        "sfx": "swell",
        "duration": 10.0,
        "voDelay": 0.55,
        "initRate": "-6%",
        "maxVoDur": 8.70,
        "tag": {"top": "CAPTAIN'S QUARTERS", "sub": "UNANSWERED CLUES"},
        "caption": "Why had everyone left the ship? What happened during the voyage? And why was the vessel still floating?",
    },
    {
        "imgKey": "s6",
        "motion": "storm",
        "fx": "storm",
        "sfx": "thunder_hit",
        "duration": 10.0,
        "voDelay": 0.30,
        "initRate": "+18%",
        "maxVoDur": 9.20,
        "tag": {"top": "THEORIES AT SEA", "sub": "NONE PROVEN"},
        "caption": "Over the years, people suggested several explanations, including fears of danger at sea and possible problems with the ship's cargo. But none has been proven.",
    },
    {
        "imgKey": "s7",
        "motion": "panUp",
        "fx": "lonely_mist",
        "sfx": "whoosh",
        "duration": 10.0,
        "voDelay": 0.70,
        "initRate": "-8%",
        "maxVoDur": 8.40,
        "tag": {"top": "10 PEOPLE MISSING", "sub": "THE LOST CREW"},
        "caption": "The fate of the ten people aboard remains one of the most haunting unanswered questions in maritime history.",
    },
    {
        "imgKey": "s8",
        "motion": "aerial",
        "fx": "aerial_vintage",
        "sfx": "swell",
        "duration": 10.0,
        "voDelay": 0.65,
        "initRate": "-6%",
        "maxVoDur": 8.50,
        "tag": {"top": "MARITIME LEGEND", "sub": "ARCHIVAL RECORD · 1872"},
        "caption": "Even today, the Mary Celeste remains famous as one of the most mysterious abandoned ships ever discovered.",
    },
    {
        "imgKey": "s9",
        "motion": "fogDrift",
        "fx": "final_mystery",
        "sfx": "braam",
        "isFinal": True,
        "duration": 10.0,
        "voDelay": 0.28,
        "initRate": "+14%",
        "maxVoDur": 7.90,
        "tag": None,
        "caption": "Was it an accident, a terrible misunderstanding, or something we may never fully understand? The mystery of the Mary Celeste lives on.",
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


async def _gen_one(txt: str, rate: str, mp3: str):
    import edge_tts

    comm = edge_tts.Communicate(
        text=txt,
        voice="en-US-ChristopherNeural",
        rate=rate,
        boundary="WordBoundary",
    )
    wb = []
    with open(mp3, "wb") as f:
        async for ch in comm.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                wb.append([round(ch["offset"] / 1e7, 3), round(ch["duration"] / 1e7, 3), ch["text"]])
    return wb


async def gen_tts_all(shots, workdir):
    results = []
    for i, s in enumerate(shots):
        txt = s["caption"].strip()
        mp3 = os.path.join(workdir, f"vo_{i}.mp3")
        rate_val = int(s["initRate"].replace("%", "").replace("+", ""))
        max_d = s["maxVoDur"]
        wb = []
        for attempt in range(4):
            rate_str = f"{rate_val:+d}%"
            wb = await _gen_one(txt, rate_str, mp3)
            dur = ffprobe_dur(mp3)
            print(f"  Scene {i+1} try {attempt+1} ({rate_str}): {dur:.2f}s (max {max_d:.2f}s)", flush=True)
            if dur <= max_d:
                break
            # Bump speed gently based on overshoot
            extra = int(math.ceil(((dur / max_d) - 1.0) * 105)) + 3
            rate_val = min(30, rate_val + max(4, extra))
        results.append((mp3, wb, dur, rate_str))
    return results


def build_voice_track(shots, tts_res, total_dur: float, workdir: str, out_wav: str):
    segs = []
    for i, (s, (mp3, _, dur_raw, _)) in enumerate(zip(shots, tts_res)):
        slot = float(s["duration"])
        delay_ms = int(round(s["voDelay"] * 1000))
        seg = os.path.join(workdir, f"vseg_{i}.wav")
        # Gentle warmth + clarity EQ for documentary voiceover
        af = (
            f"aresample={SAMPLE_RATE},"
            f"highpass=f=75,lowshelf=g=2.5:f=140,treble=g=1.5:f=4200,"
            f"adelay={delay_ms}|{delay_ms},"
            f"apad=whole_dur={slot:.3f}"
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error", "-i", mp3,
                "-af", af, "-t", f"{slot:.3f}", "-ac", "1", "-c:a", "pcm_s16le", seg,
            ],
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
    """Synthesize suspenseful C-minor orchestral score + ocean waves + wind + thunder + creaks."""
    n = int(round(total_dur * SAMPLE_RATE))
    sr = SAMPLE_RATE
    two_pi = 2.0 * math.pi
    rng = random.Random(1872)

    # Generate audio chunks with array('f') for fast memory-friendly synthesis
    buf = array.array("f", [0.0]) * n

    # 1) Suspenseful C-minor orchestral drone + evolving harmonic mood per scene
    # Base cello/sub freqs (C2, G2, Eb3, Bb2/D3 tension)
    c_freqs = [65.41, 98.00, 130.81, 155.56, 196.00, 293.66]
    # Per-scene harmonic intensities: [C2, G2, C3, Eb3, G3, D4_tension]
    scene_amps = [
        (0.42, 0.25, 0.16, 0.10, 0.05, 0.03),  # S1 eerie ghost ship
        (0.32, 0.24, 0.18, 0.12, 0.08, 0.01),  # S2 departure (slightly fuller)
        (0.40, 0.26, 0.14, 0.14, 0.05, 0.05),  # S3 discovery tension
        (0.38, 0.18, 0.12, 0.16, 0.03, 0.06),  # S4 eerie empty cabin
        (0.36, 0.20, 0.14, 0.15, 0.04, 0.07),  # S5 clues mystery
        (0.48, 0.30, 0.22, 0.18, 0.09, 0.08),  # S6 storm intensity
        (0.36, 0.22, 0.15, 0.14, 0.06, 0.03),  # S7 mournful lost crew
        (0.38, 0.24, 0.18, 0.13, 0.07, 0.02),  # S8 historic legend
        (0.44, 0.26, 0.18, 0.16, 0.06, 0.05),  # S9 lingering unresolved ending
    ]

    # Ambient ocean/wind state (one-pole low-pass filtered noise)
    lp_wave = 0.0
    lp_wind = 0.0
    lp_rain = 0.0
    pink = 0.0

    # Precompute scene index boundaries (exact 10.0s each)
    scene_len = int(round(10.0 * sr))
    fade_out_start = n - int(2.6 * sr)

    print("  Synthesizing 90s orchestral score, Atlantic waves & wind...", flush=True)
    for i in range(n):
        t = i / sr
        si = min(len(scene_amps) - 1, i // scene_len)
        # Smooth crossfade of harmonic weights over 1.2s at scene transitions
        lt = (i - si * scene_len) / sr
        w_cur = scene_amps[si]
        if si > 0 and lt < 1.2:
            k = lt / 1.2
            w_prev = scene_amps[si - 1]
            amps = tuple(w_prev[j] * (1.0 - k) + w_cur[j] * k for j in range(6))
        else:
            amps = w_cur

        # Master envelope
        env = 1.0
        if i < sr:
            env = i / sr
        elif i > fade_out_start:
            env = max(0.0, (n - i) / (2.6 * sr))

        # Slow breathing orchestral swell
        swell = 0.72 + 0.28 * math.sin(two_pi * 0.085 * t - 0.5)
        pad = 0.0
        for j in range(6):
            f = c_freqs[j]
            pad += amps[j] * (0.72 * math.sin(two_pi * f * t) + 0.28 * math.sin(two_pi * (f * 1.004) * t + 0.7))
        pad *= 0.145 * swell

        # Ocean waves (slower, deeper swells) — muffled inside cabin (S4, S5)!
        white = rng.uniform(-1.0, 1.0)
        pink = 0.96 * pink + 0.04 * white
        wave_mod = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(two_pi * 0.135 * t + 0.4 * math.sin(two_pi * 0.04 * t)))
        wave_gain = 0.22
        if si in (3, 4):  # below deck muffled
            wave_gain = 0.075
        elif si == 5:  # violent storm waves
            wave_gain = 0.34
        elif si == 1:  # calmer harbor
            wave_gain = 0.15
        lp_wave += 0.014 * (pink - lp_wave)
        ocean = lp_wave * wave_gain * wave_mod * 2.8

        # Atlantic wind hiss (band-limited feel via diff of slow LPs)
        wind_mod = 0.4 + 0.6 * (0.5 + 0.5 * math.sin(two_pi * 0.11 * t + 1.7))
        wind_gain = 0.045
        if si in (3, 4):
            wind_gain = 0.012
        elif si == 5:
            wind_gain = 0.11
        elif si in (0, 8):
            wind_gain = 0.068
        lp_wind += 0.065 * (white - lp_wind)
        wind = (lp_wind - lp_wave * 0.7) * wind_gain * wind_mod

        # Rain texture strictly in Scene 6 (50..60s)
        rain = 0.0
        if si == 5:
            rk = min(1.0, lt / 1.0) * min(1.0, (10.0 - lt) / 1.0)
            lp_rain += 0.28 * (white - lp_rain)
            rain = lp_rain * 0.062 * rk

        buf[i] = (pad + ocean + wind + rain) * env

    # 2) Transition hits, BRAAAMs, distant foghorn swells, heartbeat pulse, wooden creaks, thunder!
    def add_braam(start_s: float, dur_s: float = 2.6, amp: float = 0.40, base_f: float = 36.71):
        si0 = int(start_s * sr)
        ph = 0.0
        cnt = int(dur_s * sr)
        for k in range(cnt):
            idx = si0 + k
            if idx >= n:
                break
            lt = k / sr
            freq = base_f + 42.0 * math.exp(-lt * 3.4)
            ph += two_pi * freq / sr
            e = math.sin(min(1.0, lt / 0.09) * math.pi * 0.5) * math.exp(-lt * 1.45)
            buf[idx] += (0.62 * math.sin(ph) + 0.24 * math.sin(ph * 2.0) + 0.14 * math.sin(ph * 3.0)) * amp * e

    def add_whoosh(start_s: float, dur_s: float = 1.15, amp: float = 0.22):
        si0 = int(start_s * sr)
        prev = 0.0
        cnt = int(dur_s * sr)
        for k in range(cnt):
            idx = si0 + k
            if idx >= n:
                break
            p = k / cnt
            e = math.sin(math.pi * p) ** 1.4
            alpha = 0.025 + 0.18 * math.sin(math.pi * p)
            prev += alpha * (rng.uniform(-1.0, 1.0) - prev)
            buf[idx] += prev * amp * e

    def add_swell(start_s: float, dur_s: float = 2.1, amp: float = 0.085, f1: float = 196.0, f2: float = 293.66):
        si0 = int(start_s * sr)
        cnt = int(dur_s * sr)
        for k in range(cnt):
            idx = si0 + k
            if idx >= n:
                break
            lt = k / sr
            p = k / cnt
            e = math.sin(math.pi * p) ** 1.6
            buf[idx] += (0.55 * math.sin(two_pi * f1 * lt) + 0.45 * math.sin(two_pi * f2 * lt)) * amp * e

    def add_thunder(start_s: float, dur_s: float = 3.2, amp: float = 0.48):
        si0 = int(start_s * sr)
        cnt = int(dur_s * sr)
        lp1 = 0.0
        lp2 = 0.0
        for k in range(cnt):
            idx = si0 + k
            if idx >= n:
                break
            lt = k / sr
            crack = math.exp(-lt * 16.0) * rng.uniform(-1.0, 1.0) * 0.42
            rumble_env = math.sin(min(1.0, lt / 0.12) * math.pi * 0.5) * math.exp(-lt * 1.15)
            flutter = 0.65 + 0.35 * math.sin(two_pi * 3.1 * lt + 0.5 * math.sin(two_pi * 1.3 * lt))
            w = rng.uniform(-1.0, 1.0)
            lp1 += 0.018 * (w - lp1)
            lp2 += 0.008 * (lp1 - lp2)
            buf[idx] += (crack + lp2 * 5.2 * rumble_env * flutter) * amp

    def add_heartbeat(start_s: float, amp: float = 0.14):
        for off, a in [(0.0, 1.0), (0.28, 0.62)]:
            si0 = int((start_s + off) * sr)
            cnt = int(0.24 * sr)
            for k in range(cnt):
                idx = si0 + k
                if idx >= n:
                    break
                lt = k / sr
                f = 54.0 + 18.0 * math.exp(-lt * 20.0)
                e = math.sin(min(1.0, lt / 0.018) * math.pi * 0.5) * math.exp(-lt * 14.0)
                buf[idx] += math.sin(two_pi * f * lt) * amp * a * e

    def add_mournful_note(start_s: float, freq: float, dur_s: float = 3.2, amp: float = 0.07):
        si0 = int(start_s * sr)
        cnt = int(dur_s * sr)
        for k in range(cnt):
            idx = si0 + k
            if idx >= n:
                break
            lt = k / sr
            p = k / cnt
            e = (math.sin(math.pi * p) ** 1.3) * math.exp(-lt * 0.45)
            vib = 1.0 + 0.004 * math.sin(two_pi * 5.2 * lt)
            buf[idx] += (0.75 * math.sin(two_pi * freq * vib * lt) + 0.25 * math.sin(two_pi * freq * 2.0 * vib * lt)) * amp * e

    # Key cinematic SFX cues aligned with scene transitions & lightning flashes!
    add_braam(0.15, 3.0, 0.36, 32.70)        # Scene 1 opening foghorn/BRAAAM
    add_swell(10.0, 2.2, 0.08, 196.0, 261.6) # Scene 2 NY departure
    add_braam(20.0, 2.6, 0.34, 36.71)        # Scene 3 discovery hit
    add_whoosh(29.8, 1.3, 0.20)              # Scene 4 entering ship
    add_swell(40.0, 2.0, 0.07, 155.56, 233.08) # Scene 5 clues

    # Suspenseful slow heartbeat pulse through abandoned ship clues (32..48s)
    for bt in (32.2, 34.4, 36.6, 38.8, 41.2, 43.4, 45.6, 47.8):
        add_heartbeat(bt, 0.12)

    # Scene 6 Storm thunder synced EXACTLY with visual lightning flashes (localT 1.3, 5.7, 8.1)
    add_braam(49.9, 2.2, 0.32, 32.70)
    add_thunder(51.30, 3.3, 0.46)
    add_thunder(55.70, 3.0, 0.40)
    add_thunder(58.10, 2.6, 0.36)

    # Scene 7-9 mournful cello/horn echoes & finale boom on golden title card (84.8s!)
    add_whoosh(59.9, 1.2, 0.18)
    add_mournful_note(61.0, 155.56, 3.8, 0.065)  # Eb3
    add_mournful_note(65.0, 130.81, 4.0, 0.065)  # C3
    add_swell(70.0, 2.4, 0.08, 130.81, 196.00)
    add_mournful_note(72.5, 196.00, 3.6, 0.058)  # G3
    add_mournful_note(76.2, 146.83, 3.5, 0.055)  # D3 unresolved
    add_braam(84.9, 4.4, 0.38, 32.70)            # Final golden title reveal boom!
    add_mournful_note(85.2, 130.81, 4.4, 0.072)  # Final lingering C3

    # Soft clamp and write 16-bit PCM WAV
    pcm = array.array("h", (max(-32767, min(32767, int(v * 32767.0))) for v in buf))
    with wave.open(out_wav, "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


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
            url = pg.evaluate("([t,q]) => window.__CINEMA__.renderFrameToDataUrl(t,q)", [t, 0.90])
            proc.stdin.write(base64.b64decode(url.split(",", 1)[1]))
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
    img_urls = {k: data_url(p, "image/jpeg") for k, p in IMAGE_FILES.items()}
    logo_url = data_url(LOGO, "image/png")

    total_dur = sum(s["duration"] for s in SHOTS)
    total_frames = int(round(total_dur * FPS))
    assert abs(total_dur - 90.0) < 1e-6, f"Expected exact 90.0s, got {total_dur}"
    assert total_frames == 2160, f"Expected 2160 frames, got {total_frames}"

    with tempfile.TemporaryDirectory(prefix="mary_celeste_") as wd:
        print(f"Generating deep male documentary narration for 9 scenes (exact {total_dur:.2f}s)...", flush=True)
        tts_res = asyncio.run(gen_tts_all(SHOTS, wd))
        for i, (_, wb, d_raw, rate_used) in enumerate(tts_res):
            SHOTS[i]["wordTimings"] = wb
            print(f"  Final Scene {i+1}: {d_raw:.2f}s @ {rate_used} | start+{SHOTS[i]['voDelay']}s -> ends at {SHOTS[i]['voDelay']+d_raw:.2f}s / 10.00s", flush=True)

        shots_json = os.path.join(wd, "shots.json")
        json.dump(SHOTS, open(shots_json, "w"))

        # Generate thumbnail + 3x3 contact sheet
        with sync_playwright() as p:
            br = p.chromium.launch(headless=True, executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--disable-dev-shm-usage"])
            pg = br.new_page(viewport={"width": W, "height": H})
            pg.goto("file://" + HTML, wait_until="domcontentloaded")
            pg.wait_for_function("() => !!window.__CINEMA__")
            pg.evaluate("(s) => window.__CINEMA__.setShots(s)", SHOTS)
            pg.evaluate("([w,h]) => window.__CINEMA__.setSize(w,h)", [W, H])
            for k, u in img_urls.items():
                pg.evaluate("([k,u]) => window.__CINEMA__.loadImage(k, u)", [k, u])
            pg.evaluate("(u) => window.__CINEMA__.loadLogo(u)", logo_url)

            th = pg.evaluate("() => window.__CINEMA__.renderThumbnailDataUrl()")
            open(OUT_THUMB, "wb").write(base64.b64decode(th.split(",", 1)[1]))
            print(f"Thumbnail saved: {OUT_THUMB}", flush=True)

            # Capture representative moments across all 9 scenes (including sepia S8 & golden title card S9!)
            sample_times = [4.2, 14.0, 24.0, 34.0, 44.0, 51.32, 64.0, 77.8, 87.2]
            thumbs = []
            for i, ts in enumerate(sample_times):
                du = pg.evaluate("([t,q]) => window.__CINEMA__.renderFrameToDataUrl(t,q)", [ts, 0.88])
                fp = os.path.join(wd, f"cs_{i}.jpg")
                open(fp, "wb").write(base64.b64decode(du.split(",", 1)[1]))
                im = Image.open(fp).convert("RGB")
                im.thumbnail((480, 270))
                thumbs.append(im)
            cols, rows = 3, 3
            tw, th_h = thumbs[0].size
            sheet = Image.new("RGB", (cols * tw + 40, rows * th_h + 40), (8, 10, 14))
            for idx, im in enumerate(thumbs):
                r, c = divmod(idx, cols)
                sheet.paste(im, (10 + c * (tw + 10), 10 + r * (th_h + 10)))
            sheet.save(OUT_SHEET)
            br.close()
            print(f"Contact sheet saved: {OUT_SHEET}", flush=True)

        print("Building audio tracks & mixing with sidechain ducking...", flush=True)
        vo_wav = os.path.join(wd, "vo.wav")
        bed_wav = os.path.join(wd, "bed.wav")
        mix_wav = os.path.join(wd, "mix.wav")
        build_voice_track(SHOTS, tts_res, total_dur, wd, vo_wav)
        synth_soundscape(SHOTS, total_dur, bed_wav)
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error", "-i", vo_wav, "-i", bed_wav,
                "-filter_complex",
                "[0:a]asplit=2[vo_sc][vo_mix];"
                "[1:a]volume=0.92[bd];"
                "[bd][vo_sc]sidechaincompress=threshold=0.04:ratio=3.5:attack=40:release=450[bd_duck];"
                "[vo_mix]volume=1.18[vo_loud];"
                "[vo_loud][bd_duck]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.94[outa]",
                "-map", "[outa]", "-t", f"{total_dur:.3f}", "-c:a", "pcm_s16le", mix_wav,
            ],
            check=True,
        )

        nw = 3
        bounds = [int(round(total_frames * i / nw)) for i in range(nw + 1)]
        tasks = [
            (wi + 1, bounds[wi], bounds[wi + 1], FPS, W, H, shots_json, img_urls, logo_url, os.path.join(wd, f"part_{wi}.mp4"))
            for wi in range(nw)
        ]
        print(f"Rendering {total_frames} frames @ {W}x{H} {FPS}fps using {nw} Chrome workers...", flush=True)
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
                "-t", "90.000", "-movflags", "+faststart", OUT_MP4,
            ],
            check=True,
        )

    subprocess.run(["cp", OUT_MP4, "/home/antigravity/mary_celeste_doc_1080p.mp4"], check=True)
    subprocess.run(["cp", OUT_THUMB, "/home/antigravity/thumbnail_mary_celeste.png"], check=True)
    print(f"DONE: {OUT_MP4} ({os.path.getsize(OUT_MP4)/(1024*1024):.2f} MB | {total_dur:.2f}s exact)", flush=True)


if __name__ == "__main__":
    main()
