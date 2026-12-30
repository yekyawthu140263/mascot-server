#!/usr/bin/env python3
"""Y&S Mascot Story Tool — separate from Recap Tool.
Topic/story -> scenes -> AI background (free Pollinations, drawn fallback)
-> mascot overlay -> Thiha/Nilar voice -> yellow Burmese captions -> 9:16 MP4.
Free only, phone-first UI, no API key required. Gemini manual prompt optional.
"""
import asyncio, hashlib, json, math, os, re, subprocess, threading, time, urllib.parse, urllib.request, uuid
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

VERSION = "v2026-12-30-0100"
ROOT = Path(__file__).parent
JOBS = ROOT / "jobs"; JOBS.mkdir(exist_ok=True)
W, H, FPS = 540, 960, 30
VOICES = {"thiha": "my-MM-ThihaNeural", "nilar": "my-MM-NilarNeural",
          "english": "en-US-AriaNeural"}
app = FastAPI(title="Y&S Mascot Story")
jobs = {}
lock = threading.Lock()
_last_ai = [0.0]

SAMPLE = {
 "title": "ရေခဲသေတ္တာထဲက ပင်ဂွင်း",
 "scenes": [
  {"narration":"ညသန်းခေါင်မှာ ရေခဲသေတ္တာထဲက အသံတစ်သံ ကြားလိုက်ရတယ်။","bg":"cute 3D cartoon kitchen at night, moonlight, closed fridge glowing, vertical, empty lower center, no people, no text","pose":"sleepy"},
  {"narration":"ကောင်လေးက တံခါးကို ဖြည်းဖြည်းချင်း ဖွင့်လိုက်တော့...","bg":"cute 3D cartoon kitchen at night, fridge door half open bright light, vertical, empty lower center, no people, no text","pose":"surprised"},
  {"narration":"အထဲမှာ ပင်ဂွင်းလေးတစ်ကောင် ထိုင်နေတာပေါ့။","bg":"cute 3D cartoon inside fridge, baby penguin sitting on shelf among food, vertical, no text","pose":"surprised"},
  {"narration":"ပင်ဂွင်းလေးက ရေခဲမုန့်ကို လက်ညှိုးထိုးပြတယ်။","bg":"cute 3D cartoon baby penguin inside fridge pointing at ice cream, vertical, no text","pose":"pointing"},
  {"narration":"ကောင်လေးက ရေခဲမုန့် တစ်ချောင်း ပေးလိုက်တယ်။","bg":"cute 3D cartoon kitchen night open fridge, ice cream held out, vertical, empty lower center, no people, no text","pose":"happy"},
  {"narration":"ဒါပေမဲ့ ပင်ဂွင်းလေးက ခေါင်းခါပြီး နောက်တစ်ချောင်း တောင်းပြန်တယ်။","bg":"cute 3D cartoon baby penguin in fridge shaking head, empty ice cream wrapper, vertical, no text","pose":"surprised"},
  {"narration":"နောက်ဆုံး ရေခဲမုန့် အကုန်ကုန်သွားတော့ ပင်ဂွင်းလေးက ပြုံးပြီး...","bg":"cute 3D cartoon baby penguin smiling in fridge warm light, vertical, no text","pose":"happy"},
  {"narration":"သူ့အိတ်ထဲက ငါးတစ်ကောင် ထုတ်ပေးလိုက်တယ်။","bg":"cute 3D cartoon baby penguin holding small fish as gift inside fridge, vertical, no text","pose":"happy"},
  {"narration":"အဲ့ဒီညကစပြီး ရေခဲသေတ္တာထဲမှာ မိတ်ဆွေအသစ် တစ်ယောက် ရသွားတာပေါ့။","bg":"cute 3D cartoon kitchen sunrise, closed fridge heart magnet, cozy, vertical, empty lower center, no people, no text","pose":"happy"},
 ]}

def story_from_topic(topic: str):
    t = topic.strip() or "ထူးဆန်းတဲ့ ညတစ်ည"
    # If user pasted a full story, split sentences into scenes.
    sents = [s.strip() for s in re.split(r"(?<=[။.!?])\s+", t) if len(s.strip()) > 3]
    if len(sents) >= 4:
        scenes = [{"narration": s[:220],
                   "bg": f"cute 3D cartoon scene about {t[:80]}, bright colors, vertical, empty lower center, no people, no text",
                   "pose": ["surprised","walking","pointing","happy"][i % 4]}
                  for i, s in enumerate(sents[:12])]
        return {"title": sents[0][:40], "scenes": scenes}
    lines = [
        f"တစ်နေ့မှာ {t} ဆိုတဲ့ ထူးဆန်းတဲ့ အဖြစ်တစ်ခု စဖြစ်လာတယ်။",
        "ကောင်လေးက အသံကြားရာဘက်ကို ဖြည်းဖြည်းချင်း လျှောက်သွားတယ်။",
        "ဒါပေမဲ့ မြင်လိုက်ရတာက သူထင်ထားတာနဲ့ လုံးဝ မတူဘူး။",
        "အဲ့ဒီအရာလေးက သူ့ကို လက်ညှိုးထိုးပြီး အကူအညီ တောင်းနေတာပေါ့။",
        "ကောင်လေးက ကြောက်ပေမဲ့ ရဲရဲဝံ့ဝံ့ ကူညီပေးလိုက်တယ်။",
        "ဒါပေမဲ့ ပြဿနာက အဲ့ဒီမှာတင် မပြီးသေးဘူး။",
        "နောက်ဆုံးမှာတော့ အရာအားလုံး အဆင်ပြေသွားပြီး...",
        "ကောင်လေးက မိတ်ဆွေအသစ်တစ်ယောက် ရသွားတာပေါ့။",
    ]
    poses = ["surprised","walking","surprised","pointing","happy","surprised","happy","happy"]
    scenes = [{"narration": ln,
               "bg": f"cute 3D cartoon scene, {t}, scene {i+1}, bright, vertical, empty lower center, no people, no text",
               "pose": poses[i]} for i, ln in enumerate(lines)]
    return {"title": t[:40], "scenes": scenes}

def gemini_prompt(topic: str):
    return f"""Write a short original Burmese mascot story video script about: {topic}
Return STRICT JSON only, no markdown:
{{"title":"Burmese title","scenes":[{{"narration":"one short spoken Burmese line, colloquial storytelling, not bookish","bg":"English image prompt, cute 3D cartoon, vertical 9:16, empty lower center, no people, no text","pose":"surprised|happy|walking|pointing|sleepy"}}]}}
Rules: 8-10 scenes, hook in scene 1 (surprising/question), clear ending/payoff in last scene, each narration 8-20 Burmese words, connectors ဒါပေမဲ့/ဒါကြောင့် where natural, role labels not names."""

# ---------- mascot drawing (consistent character, poses) ----------
def draw_mascot(path: Path, pose: str):
    from PIL import Image, ImageDraw
    S = 480
    im = Image.new("RGBA", (S, S), (0,0,0,0)); d = ImageDraw.Draw(im)
    # legs
    if pose == "walking":
        d.line([(215,360),(170,450)], fill=(20,20,20,255), width=16)
        d.line([(265,360),(320,445)], fill=(20,20,20,255), width=16)
    else:
        d.line([(215,360),(205,455)], fill=(20,20,20,255), width=16)
        d.line([(265,360),(280,455)], fill=(20,20,20,255), width=16)
    # body orange hoodie
    d.rounded_rectangle([165,235,315,375], 45, fill=(245,130,30,255), outline=(20,20,20,255), width=8)
    # arms
    if pose == "surprised":
        d.line([(175,270),(120,200)], fill=(20,20,20,255), width=15)
        d.line([(305,270),(360,200)], fill=(20,20,20,255), width=15)
    elif pose == "pointing":
        d.line([(175,285),(125,340)], fill=(20,20,20,255), width=15)
        d.line([(305,270),(385,240)], fill=(20,20,20,255), width=15)
    elif pose == "happy":
        d.line([(175,285),(120,235)], fill=(20,20,20,255), width=15)
        d.line([(305,285),(365,225)], fill=(20,20,20,255), width=15)
    else:
        d.line([(175,285),(130,350)], fill=(20,20,20,255), width=15)
        d.line([(305,285),(350,350)], fill=(20,20,20,255), width=15)
    # head
    d.ellipse([140,55,340,255], fill=(255,255,255,255), outline=(20,20,20,255), width=9)
    # green cap
    d.pieslice([140,40,340,190], 180, 360, fill=(30,170,80,255), outline=(20,20,20,255), width=7)
    d.rounded_rectangle([285,105,385,135], 14, fill=(30,170,80,255), outline=(20,20,20,255), width=7)
    # eyes / mouth by pose
    if pose == "sleepy":
        d.arc([185,140,225,170], 0, 180, fill=(20,20,20,255), width=7)
        d.arc([255,140,295,170], 0, 180, fill=(20,20,20,255), width=7)
        d.ellipse([228,195,255,220], outline=(20,20,20,255), width=6)
    elif pose == "surprised":
        for x in (205,275):
            d.ellipse([x-17,132,x+17,172], fill=(255,255,255,255), outline=(20,20,20,255), width=6)
            d.ellipse([x-6,145,x+6,162], fill=(20,20,20,255))
        d.ellipse([225,195,258,232], fill=(120,40,40,255), outline=(20,20,20,255), width=6)
    else:
        for x in (205,275):
            d.ellipse([x-9,142,x+9,166], fill=(20,20,20,255))
        d.arc([205,175,275,230], 15, 165, fill=(20,20,20,255), width=8)
    # cheeks
    d.ellipse([165,185,200,210], fill=(255,170,170,160))
    d.ellipse([285,185,320,210], fill=(255,170,170,160))
    im.save(path)

def drawn_bg(path: Path, prompt: str, idx: int):
    """Free fallback background if AI image service unavailable."""
    from PIL import Image, ImageDraw
    palettes = [((25,45,110),(90,160,230)),((20,90,60),(150,220,160)),
                ((120,60,160),(255,170,200)),((10,60,110),(120,220,240)),
                ((150,80,20),(255,205,120))]
    top, bot = palettes[idx % len(palettes)]
    im = Image.new("RGB", (W,H)); d = ImageDraw.Draw(im)
    for y in range(H):
        r = int(top[0]+(bot[0]-top[0])*y/H); g = int(top[1]+(bot[1]-top[1])*y/H); b = int(top[2]+(bot[2]-top[2])*y/H)
        d.line([(0,y),(W,y)], fill=(r,g,b))
    # sun/moon + hills + ground
    d.ellipse([380,70,480,170], fill=(255,240,180))
    d.ellipse([-160,560,320,900], fill=(40,150,80))
    d.ellipse([220,600,700,940], fill=(30,130,70))
    d.rectangle([0,820,W,H], fill=(235,205,150))
    # simple house/fridge-like prop center
    d.rounded_rectangle([190,360,350,640], 24, fill=(240,245,250), outline=(40,40,60), width=8)
    d.line([(190,450),(350,450)], fill=(40,40,60), width=6)
    d.ellipse([315,480,335,500], fill=(40,40,60))
    for i in range(14):
        x = (i*97+idx*53) % W; y = (i*61+idx*37) % 380
        d.ellipse([x,y,x+7,y+7], fill=(255,255,255))
    low=prompt.lower()
    if 'penguin' in low:  # baby penguin prop beside fridge
        d.ellipse([355,520,455,680], fill=(35,45,70), outline=(20,20,30), width=6)
        d.ellipse([380,565,430,665], fill=(255,255,255))
        d.ellipse([385,540,405,562], fill=(255,255,255)); d.ellipse([410,540,430,562], fill=(255,255,255))
        d.polygon([(398,562),(418,562),(408,578)], fill=(255,160,40))
        d.ellipse([372,672,402,688], fill=(255,160,40)); d.ellipse([412,672,442,688], fill=(255,160,40))
    if 'ice cream' in low:
        d.polygon([(95,560),(145,560),(120,650)], fill=(230,180,110), outline=(120,80,40))
        d.ellipse([88,500,152,575], fill=(255,150,190), outline=(180,80,120), width=5)
    if 'fish' in low:
        d.ellipse([70,580,190,640], fill=(90,180,240), outline=(30,90,150), width=5)
        d.polygon([(185,610),(235,575),(235,645)], fill=(90,180,240), outline=(30,90,150))
        d.ellipse([95,600,112,617], fill=(20,20,30))
    if 'island' in low or 'sea' in low or 'beach' in low:
        d.rectangle([0,650,W,830], fill=(60,170,230))
        for i in range(8): d.arc([i*75,690+(i%3)*35,i*75+70,730+(i%3)*35],0,180,fill=(255,255,255),width=5)
        d.line([(90,660),(120,500)], fill=(140,90,50), width=18)
        for a in range(6):
            import math; x=120+int(95*math.cos(a)); y=500+int(45*math.sin(a))-25
            d.line([(120,500),(x,y)], fill=(30,160,70), width=13)
    if 'forest' in low or 'tree' in low:
        for x in (55,440,120,380):
            d.rectangle([x,520,x+24,700], fill=(120,80,45))
            d.polygon([(x-55,560),(x+80,560),(x+12,390)], fill=(25,140,70))
    if 'kitchen' in low or 'fridge' in low:
        d.rounded_rectangle([45,150,185,320],16,fill=(200,225,255),outline=(70,90,130),width=7)
        d.line([(115,150),(115,320)],fill=(70,90,130),width=6); d.line([(45,235),(185,235)],fill=(70,90,130),width=6)
        for x,c in [(215,(255,90,90)),(260,(255,205,60)),(305,(90,200,120))]:
            d.ellipse([x,392,x+34,426],fill=c)
    if 'heart' in low:
        d.ellipse([245,390,285,430],fill=(240,70,100)); d.ellipse([280,390,320,430],fill=(240,70,100))
        d.polygon([(248,415),(317,415),(282,470)],fill=(240,70,100))
    im.save(path, quality=90)

def fetch_bg(path: Path, prompt: str, idx: int, mode: str = "fast") -> str:
    if mode != "ai":
        drawn_bg(path, prompt, idx); return "drawn"
    wait = 46 - (time.time() - _last_ai[0])
    if _last_ai[0] and wait > 0: time.sleep(wait)
    _last_ai[0] = time.time()
    seed = int(hashlib.md5(prompt.encode()).hexdigest()[:6], 16) % 100000
    url = ("https://image.pollinations.ai/prompt/" +
           urllib.parse.quote(prompt + ", cute 3D cartoon, vertical portrait") +
           f"?width=576&height=1024&seed={seed}&nologo=true&model=flux")
    try:
        req = urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=35) as r:
            data = r.read()
        if len(data) < 8000: raise ValueError("small")
        from PIL import Image
        import io
        im = Image.open(io.BytesIO(data)).convert("RGB")
        im = im.resize((W,H))
        im.save(path, quality=90)
        return "ai"
    except Exception:
        drawn_bg(path, prompt, idx)
        return "drawn"

async def _edge(text, voice, out):
    import edge_tts
    await edge_tts.Communicate(text, voice, rate="+8%").save(str(out))

def tts(text: str, voice_key: str, out: Path):
    try:
        asyncio.run(_edge(text, VOICES.get(voice_key, VOICES["thiha"]), out))
        if out.exists() and out.stat().st_size > 1000: return "edge"
    except Exception:
        pass
    from gtts import gTTS
    lang = "en" if voice_key == "english" else "my"
    gTTS(text=text, lang=lang).save(str(out))
    return "gtts"

def probe_dur(p: Path) -> float:
    r = subprocess.run(["ffprobe","-v","error","-show_entries","format=duration",
                        "-of","csv=p=0",str(p)], capture_output=True, text=True)
    try: return float(r.stdout.strip())
    except Exception: return 3.0

def ass_escape(s): return s.replace("\\","").replace("{","").replace("}","").replace("\n"," ")
def ts(sec):
    h=int(sec//3600); m=int(sec%3600//60); s=sec%60
    return f"{h}:{m:02d}:{s:05.2f}"

def render_job(jid, payload):
    job = jobs[jid]; d = JOBS/jid; d.mkdir(parents=True, exist_ok=True)
    try:
        scenes = payload["scenes"][:12]; voice = payload.get("voice","thiha")
        title = payload.get("title","")
        pieces, captions, tcur, sources = [], [], 0.0, []
        for i, sc in enumerate(scenes):
            job.update(status="running", percent=int(i/max(1,len(scenes))*85),
                       step=f"အခန်း {i+1}/{len(scenes)} လုပ်နေဆဲ…")
            bg = d/f"bg{i}.jpg"; sources.append(fetch_bg(bg, sc.get("bg","cute cartoon scene"), i, payload.get("bg_mode","fast")))
            mascot = d/f"mascot{i}.png"; draw_mascot(mascot, sc.get("pose","happy"))
            audio = d/f"voice{i}.mp3"; tts(sc["narration"], voice, audio)
            dur = max(2.6, probe_dur(audio) + 0.45)
            captions.append((tcur, tcur+dur, sc["narration"])); tcur += dur
            piece = d/f"piece{i}.mp4"; frames = int(dur*FPS)
            # zoompan bg + bobbing mascot overlay + audio padded to dur
            vf = (f"[0:v]scale=648:1152,zoompan=z='min(1+0.0012*on,1.12)':d={frames}:"
                  f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={W}x{H}:fps={FPS}[bg];"
                  f"[1:v]scale=300:300[mc];"
                  f"[bg][mc]overlay=x=(W-w)/2:y=H-h-190+18*sin(2*PI*t/1.1)[v]")
            cmd = ["ffmpeg","-y","-loop","1","-i",str(bg),"-loop","1","-i",str(mascot),
                   "-i",str(audio),"-filter_complex",vf,"-map","[v]","-map","2:a",
                   "-t",f"{dur:.2f}","-r",str(FPS),"-c:v","libx264","-preset","veryfast",
                   "-crf","26","-pix_fmt","yuv420p","-c:a","aac","-ar","48000","-ac","2",
                   "-af","apad","-shortest",str(piece)]
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            if r.returncode != 0 or not piece.exists():
                raise RuntimeError("render fail: " + r.stderr[-400:])
            pieces.append(piece)
        job.update(percent=90, step="စာတန်းထည့်ပြီး တွဲနေဆဲ…")
        lst = d/"list.txt"; lst.write_text("".join(f"file '{p.name}'\n" for p in pieces))
        joined = d/"joined.mp4"
        r = subprocess.run(["ffmpeg","-y","-f","concat","-safe","0","-i",str(lst),
                            "-c","copy",str(joined)], capture_output=True, text=True)
        if r.returncode != 0: raise RuntimeError(r.stderr[-400:])
        # captions + title ASS
        lines = ["[Script Info]","ScriptType: v4.00+",f"PlayResX: {W}",f"PlayResY: {H}","",
                 "[V4+ Styles]",
                 "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
                 "Style: Cap,Myanmar Black,34,&H0000FFFF,&H0000FFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,4,1,2,24,24,64,1",
                 "Style: Title,Myanmar Black,40,&H0000FFFF,&H0000FFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,5,1,8,20,20,36,1",
                 "","[Events]","Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
        if title:
            lines.append(f"Dialogue: 1,{ts(0)},{ts(min(4,tcur))},Title,,0,0,0,,{ass_escape(title)}")
        for a,b,txt in captions:
            lines.append(f"Dialogue: 0,{ts(a)},{ts(b)},Cap,,0,0,0,,{ass_escape(txt)}")
        ass = d/"caps.ass"; ass.write_text("\n".join(lines), encoding="utf-8")
        out = d/"mascot-story.mp4"
        fonts = ROOT/"fonts"
        r = subprocess.run(["ffmpeg","-y","-i",str(joined),"-vf",
                            f"ass={ass}:fontsdir={fonts}","-c:v","libx264","-preset","veryfast",
                            "-crf","24","-pix_fmt","yuv420p","-c:a","copy",str(out)],
                           capture_output=True, text=True, timeout=300)
        if r.returncode != 0 or not out.exists() or out.stat().st_size < 10000:
            raise RuntimeError("caption fail: " + r.stderr[-400:])
        job.update(status="done", percent=100, step="ပြီးပြီ ✅",
                   duration=round(probe_dur(out),1), bg_sources=sources,
                   download=f"/api/jobs/{jid}/download")
    except Exception as e:
        job.update(status="error", step="မအောင်မြင်ပါ", error=str(e)[:500])

@app.get("/api/health")
def health(): return {"ok": True, "version": VERSION, "tool": "mascot-story"}

@app.post("/api/story")
async def story(req: Request):
    b = await req.json(); topic = str(b.get("topic","")).strip()
    if b.get("sample"): return {**SAMPLE, "gemini_prompt": gemini_prompt("ရေခဲသေတ္တာထဲက ပင်ဂွင်း")}
    out = story_from_topic(topic)
    out["gemini_prompt"] = gemini_prompt(topic or out["title"])
    return out

@app.post("/api/render")
async def render(req: Request):
    b = await req.json()
    scenes = [s for s in b.get("scenes",[]) if str(s.get("narration","")).strip()]
    if not scenes: raise HTTPException(400, "အခန်း မရှိပါ")
    jid = uuid.uuid4().hex[:12]
    with lock: jobs[jid] = {"status":"queued","percent":0,"step":"စတင်နေဆဲ…"}
    threading.Thread(target=render_job, args=(jid, {**b,"scenes":scenes}), daemon=True).start()
    return {"job_id": jid}

@app.get("/api/jobs/{jid}")
def job_status(jid: str):
    if jid not in jobs: raise HTTPException(404, "job မတွေ့ပါ")
    return jobs[jid]

@app.get("/api/jobs/{jid}/download")
def download(jid: str):
    p = JOBS/jid/"mascot-story.mp4"
    if not p.exists(): raise HTTPException(404, "video မရှိသေးပါ")
    return FileResponse(p, media_type="video/mp4", filename="mascot-story.mp4")

@app.get("/", response_class=HTMLResponse)
def index():
    return (ROOT/"static"/"index.html").read_text(encoding="utf-8")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT","7861")))
