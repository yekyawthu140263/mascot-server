"""Code-drawn ball-head character animation (no Blender, free-server friendly).

Per-frame PIL drawing with:
- spring head: damped oscillation after scene start + gentle idle bob
- blink: periodic eyelid close (deterministic per character phase)
- mouth: open amount driven by narration audio RMS volume envelope
- squash & stretch: body scales with bounce phase, head counter-scales
Frames are written as a transparent PNG sequence at ANIM_FPS and overlaid
by ffmpeg. 512MB-safe: one character canvas is 480x480, frames are small.
"""
import math, struct, subprocess, wave
from pathlib import Path

ANIM_FPS = 15
S = 480


def volume_envelope(audio: Path, dur: float, fps: int = ANIM_FPS):
    """RMS volume per animation frame, normalized 0..1 (mouth driver).

    Decodes narration to 16k mono wav with ffmpeg, reads with stdlib wave.
    Returns zeros on any failure (mouth stays at pose default, never crashes).
    """
    n = max(1, int(round(dur * fps)))
    wav = audio.with_suffix(".env.wav")
    try:
        r = subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(audio),
             "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)],
            capture_output=True, timeout=60)
        if r.returncode != 0 or not wav.exists():
            return [0.0] * n
        with wave.open(str(wav), "rb") as w:
            rate, total = w.getframerate(), w.getnframes()
            raw = w.readframes(total)
        samples = struct.unpack("<%dh" % (len(raw) // 2), raw[: len(raw) // 2 * 2])
        per = max(1, int(rate / fps))
        env = []
        for i in range(n):
            chunk = samples[i * per:(i + 1) * per]
            if not chunk:
                env.append(0.0)
                continue
            rms = math.sqrt(sum(s * s for s in chunk) / len(chunk)) / 32768.0
            env.append(rms)
        peak = max(env) if env else 0.0
        if peak > 0.01:
            # normalize + soft gate so silence closes the mouth
            env = [min(1.0, max(0.0, (v / peak - 0.12) / 0.88)) for v in env]
        # smooth (3-frame moving average) to avoid mouth jitter
        env = [sum(env[max(0, i - 1):i + 2]) / len(env[max(0, i - 1):i + 2])
               for i in range(len(env))]
        return env
    except Exception:
        return [0.0] * n
    finally:
        try:
            wav.unlink(missing_ok=True)
        except Exception:
            pass


def _blink(t: float, phase: float) -> float:
    """0 = eyes open, 1 = fully closed. Blink ~every 2.8s for 0.14s."""
    cyc = (t + phase) % 2.8
    if cyc < 0.14:
        return math.sin(math.pi * cyc / 0.14)
    return 0.0


def draw_frame(path: Path, pose: str, variant: int, t: float,
               mouth: float = 0.0, phase: float = 0.0):
    """Draw one animation frame. t = seconds into scene, mouth = 0..1."""
    from PIL import Image, ImageDraw
    # --- motion curves ---
    # spring head: damped bounce settling after scene start + idle bob
    spring = -14.0 * math.exp(-2.6 * t) * math.cos(2 * math.pi * 2.2 * t)
    idle = 4.0 * math.sin(2 * math.pi * t / 1.6 + phase)
    head_dy = spring + idle
    head_tilt = 2.5 * math.sin(2 * math.pi * t / 2.4 + phase) \
        + 4.0 * math.exp(-2.6 * t) * math.sin(2 * math.pi * 2.2 * t)
    # squash & stretch tied to bounce velocity feel
    squash = 1.0 + 0.045 * math.sin(2 * math.pi * t / 0.8 + phase) \
        - 0.05 * math.exp(-2.6 * t) * math.cos(2 * math.pi * 2.2 * t)
    blink = _blink(t, phase)

    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    # legs (anchor at ground, squash moves body top only)
    hip_y = 360 + (squash - 1.0) * 90
    if pose == "walking":
        sw = 26 * math.sin(2 * math.pi * t / 0.7)
        d.line([(215, hip_y), (195 + sw, 452)], fill=(20, 20, 20, 255), width=16)
        d.line([(265, hip_y), (285 - sw, 452)], fill=(20, 20, 20, 255), width=16)
    else:
        d.line([(215, hip_y), (205, 455)], fill=(20, 20, 20, 255), width=16)
        d.line([(265, hip_y), (280, 455)], fill=(20, 20, 20, 255), width=16)
    # body (squash: height scales, width counter-scales)
    bw = 65 / math.sqrt(squash)
    top_y = 375 - 125 * squash
    body_c = [(245, 130, 30, 255), (45, 70, 160, 255), (150, 60, 160, 255)][variant % 3]
    d.rounded_rectangle([240 - bw, top_y, 240 + bw, 375], 40,
                        fill=body_c, outline=(20, 20, 20, 255), width=8)
    # arms with gentle wave
    wave = 10 * math.sin(2 * math.pi * t / 1.1 + phase)
    if pose == "surprised":
        d.line([(240 - bw, top_y + 22), (120, 200 + wave)], fill=(20, 20, 20, 255), width=15)
        d.line([(240 + bw, top_y + 22), (360, 200 - wave)], fill=(20, 20, 20, 255), width=15)
    elif pose == "pointing":
        d.line([(240 - bw, top_y + 36), (125, 340)], fill=(20, 20, 20, 255), width=15)
        d.line([(240 + bw, top_y + 22), (385, 240 + wave * 0.5)], fill=(20, 20, 20, 255), width=15)
    elif pose == "happy":
        d.line([(240 - bw, top_y + 36), (120, 235 + wave)], fill=(20, 20, 20, 255), width=15)
        d.line([(240 + bw, top_y + 36), (365, 225 - wave)], fill=(20, 20, 20, 255), width=15)
    elif pose == "walking":
        sw = 18 * math.sin(2 * math.pi * t / 0.7)
        d.line([(240 - bw, top_y + 36), (130, 350 - sw)], fill=(20, 20, 20, 255), width=15)
        d.line([(240 + bw, top_y + 36), (350, 350 + sw)], fill=(20, 20, 20, 255), width=15)
    else:
        d.line([(240 - bw, top_y + 36), (130, 350 + wave * 0.4)], fill=(20, 20, 20, 255), width=15)
        d.line([(240 + bw, top_y + 36), (350, 350 - wave * 0.4)], fill=(20, 20, 20, 255), width=15)

    # --- head on its own layer so spring/tilt move it independently ---
    head = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    hd = ImageDraw.Draw(head)
    hd.ellipse([115, 25, 365, 275], fill=(255, 252, 245, 255),
               outline=(20, 20, 20, 255), width=10)
    hair = [(35, 35, 45, 255), (235, 120, 150, 255), (210, 210, 220, 255)][variant % 3]
    for hx in range(140, 345, 34):
        hd.polygon([(hx, 72), (hx + 18, 8), (hx + 38, 72)],
                   fill=hair, outline=(20, 20, 20, 255))
    # eyes with blink (eyelid = scale eye height toward a line)
    def eye(x, big=False):
        if pose == "sleepy" or blink > 0.75:
            hd.arc([x - 20, 140, x + 20, 170], 0, 180, fill=(20, 20, 20, 255), width=7)
            return
        h = (20 if big else 12) * (1.0 - 0.85 * blink)
        if big:
            hd.ellipse([x - 17, 152 - h, x + 17, 152 + h], fill=(255, 255, 255, 255),
                       outline=(20, 20, 20, 255), width=6)
            hd.ellipse([x - 6, 152 - h * 0.45, x + 6, 152 + h * 0.45],
                       fill=(20, 20, 20, 255))
        else:
            hd.ellipse([x - 9, 154 - h, x + 9, 154 + h], fill=(20, 20, 20, 255))
    if pose == "surprised":
        eye(205, big=True); eye(275, big=True)
    elif pose == "sleepy":
        eye(205); eye(275)
    else:
        eye(205); eye(275)
    if pose == "angry":
        hd.line([(175, 125), (228, 145)], fill=(20, 20, 20, 255), width=9)
        hd.line([(305, 125), (252, 145)], fill=(20, 20, 20, 255), width=9)
    # mouth: volume-driven open ellipse; pose smile/frown when quiet
    mo = max(0.0, min(1.0, mouth))
    if pose == "sleepy":
        hd.ellipse([228, 195, 255, 220], outline=(20, 20, 20, 255), width=6)
    elif mo > 0.06:
        mh = 6 + 30 * mo
        mw = 17 + 6 * mo
        hd.ellipse([240 - mw, 208 - mh / 2, 240 + mw, 208 + mh / 2],
                   fill=(120, 40, 40, 255), outline=(20, 20, 20, 255), width=5)
        if mo > 0.45:  # tongue hint on loud frames
            hd.ellipse([228, 208 + mh / 2 - 12, 252, 208 + mh / 2 - 1],
                       fill=(235, 120, 140, 255))
    elif pose in ("angry", "sad"):
        hd.arc([205, 205, 275, 255], 180, 340, fill=(20, 20, 20, 255), width=8)
    elif pose == "thinking":
        hd.line([(220, 215), (265, 215)], fill=(20, 20, 20, 255), width=8)
    elif pose == "surprised":
        hd.ellipse([228, 198, 252, 224], fill=(120, 40, 40, 255),
                   outline=(20, 20, 20, 255), width=5)
    else:
        hd.arc([205, 175, 275, 230], 15, 165, fill=(20, 20, 20, 255), width=8)
    hd.ellipse([165, 185, 200, 210], fill=(255, 170, 170, 160))
    hd.ellipse([285, 185, 320, 210], fill=(255, 170, 170, 160))
    if abs(head_tilt) > 0.2:
        head = head.rotate(head_tilt, resample=Image.BICUBIC, center=(240, 250))
    im.alpha_composite(head, (0, int(round(head_dy))))
    im.save(path)


def write_frames(outdir: Path, pose: str, variant: int, dur: float,
                 envelope=None, phase: float = 0.0) -> int:
    """Write PNG sequence f0000.png... at ANIM_FPS. Returns frame count."""
    outdir.mkdir(parents=True, exist_ok=True)
    n = max(1, int(round(dur * ANIM_FPS)))
    for i in range(n):
        mouth = envelope[i] if envelope and i < len(envelope) else 0.0
        draw_frame(outdir / f"f{i:04d}.png", pose, variant,
                   t=i / ANIM_FPS, mouth=mouth, phase=phase)
    return n
