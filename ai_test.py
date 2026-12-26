"""AI image + 2-word caption test. 4 Jupiter pictures from Cloudflare FLUX.1 schnell, two caption fonts."""
import os, json, time, base64, subprocess, urllib.request, urllib.error

MODEL = "@cf/black-forest-labs/flux-1-schnell"
LOOK = ("photorealistic cinematic space documentary still, subject centered, natural colors, "
        "deep blacks, soft directional sunlight, fine detail, no text, no watermark, ")
# (name, spoken words, prompt): each picture must show exactly what the words say
SHOTS = [
    ("storm", "This storm is bigger than Earth",
     "close view from orbit of Jupiter's Great Red Spot, one giant oval orange red vortex "
     "surrounded by swirling cream and brown cloud bands, filling the middle of the frame"),
    ("noground", "Jupiter has no solid ground",
     "inside Jupiter's atmosphere looking down, endless layers of tan and white clouds "
     "descending into darkness, no land, no surface, no horizon ground"),
    ("falling", "So you just keep falling",
     "a tiny uncrewed space probe under a parachute falling between colossal towering "
     "brown and cream gas clouds, immense scale"),
    ("dark", "Down into crushing darkness",
     "deep inside a gas giant, dense dark amber haze fading to black, faint distant "
     "lightning glow inside thick clouds, oppressive depth"),
]
FONTS = {"montserrat": ("Montserrat Black", 104), "anton": ("Anton", 140)}
SECONDS = 2.6

def generate(name, prompt):
    path = "out/%s.jpg" % name
    url = "https://api.cloudflare.com/client/v4/accounts/%s/ai/run/%s" % (os.environ["CLOUDFLARE_ACCOUNT_ID"].strip(), MODEL)
    body = json.dumps({"prompt": LOOK + prompt, "steps": 8}).encode()
    head = {"Authorization": "Bearer " + os.environ["CLOUDFLARE_API_TOKEN"].strip(), "Content-Type": "application/json"}
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, body, head), timeout=180) as r:
                data = json.load(r)
            open(path, "wb").write(base64.b64decode(data["result"]["image"]))
            print("[IMG] ok", name, flush=True)
            return path
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:600]
            print("[IMG] HTTP", e.code, msg, flush=True)
            if e.code in (400, 401, 403, 404):
                raise SystemExit("Cloudflare refused the request: check the two secrets and the message above.")
        except Exception as e:
            print("[IMG] error", e, flush=True)
        time.sleep(10 * (attempt + 1))
    raise SystemExit("Could not generate " + name)

def stamp(s):
    return "0:%02d:%05.2f" % (s // 60, s % 60)

def captions(path, font, size):
    """Two words on screen at a time; the word being said is gold and pops."""
    events, t0 = [], 0.0
    for _, text, _ in SHOTS:
        words = text.upper().split()
        pairs = [words[i:i + 2] for i in range(0, len(words), 2)]
        step = SECONDS / len(words)          # placeholder timing until the real voice is used
        n = 0
        for pair in pairs:
            for i in range(len(pair)):
                line = " ".join(("{\\c&H1FC8FF&\\fscx90\\fscy90\\t(0,90,\\fscx108\\fscy108)}%s{\\r}" if j == i else "%s") % w
                                for j, w in enumerate(pair))
                events.append("Dialogue: 0,%s,%s,Cap,,0,0,0,,%s" % (stamp(t0 + n * step), stamp(t0 + (n + 1) * step), line))
                n += 1
        t0 += SECONDS
    events.append("Dialogue: 1,%s,%s,Note,,0,0,0,,AI ILLUSTRATION" % (stamp(0), stamp(t0)))
    open(path, "w").write("""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,%s,%d,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,1,0,1,8,4,2,80,80,560,1
Style: Note,%s,30,&H00CCCCCC,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,3,0,1,2,0,8,40,40,200,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" % (font, size, font) + "\n".join(events) + "\n")

def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)

def main():
    os.makedirs("out", exist_ok=True)
    images = [("out/%s.jpg" % n) if os.environ.get("MOCK") else generate(n, p) for n, _, p in SHOTS]
    frames = int(SECONDS * 30)
    clips = []
    for i, image in enumerate(images):
        clip = "out/clip%d.mp4" % i
        zoom = "1+0.12*on/%d" % frames if i % 2 == 0 else "1.12-0.12*on/%d" % frames
        ffmpeg("-i", image, "-vf",
               "scale=2160:2160:flags=lanczos,crop=1216:2160,zoompan=z='%s':x='iw/2-(iw/zoom/2)':"
               "y='ih/2-(ih/zoom/2)':d=%d:s=1080x1920:fps=30,format=yuv420p" % (zoom, frames),
               "-frames:v", str(frames), "-c:v", "libx264", "-crf", "17", clip)
        clips.append(clip)
    open("out/list.txt", "w").write("".join("file '%s'\n" % os.path.basename(c) for c in clips))
    ffmpeg("-f", "concat", "-safe", "0", "-i", "out/list.txt", "-c", "copy", "out/base.mp4")
    for key, (font, size) in FONTS.items():
        captions("out/%s.ass" % key, font, size)
        ffmpeg("-i", "out/base.mp4", "-vf", "ass=out/%s.ass:fontsdir=fonts" % key,
               "-c:v", "libx264", "-crf", "20", "-movflags", "+faststart", "out/captions_%s.mp4" % key)

main()
