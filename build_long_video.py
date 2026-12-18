"""
TopSpaceTales — long-form (8-10 min) 16:9 SPACE deep-dive.

Picks one space subject, GPT writes an accurate ~1200-1400 word narration split into
an intro + 6 chapters + outro. Each chapter has 4-5 beats, each beat over its own
relevant Pexels clip (landscape). Chapter title cards give rhythm. Neural voice,
perfectly synced, uploaded to the same channel as a regular (non-Short) video.

Designed to drive subscribers: Shorts bring reach, but long videos build watch time
and make people subscribe. Series format ("What if Earth…") keeps them coming back.

Reuses the same free stack: GPT + Pexels + edge-tts + Pillow + FFmpeg.

Env (secrets): OPENAI_API_KEY, PEXELS_API_KEY,
  YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN,
  (optional) GH_TOKEN + GITHUB_REPOSITORY for no-repeats.
"""

import os
import re
import json
import time
import base64
import asyncio
import subprocess
from datetime import datetime

import requests
import edge_tts
import feedparser
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

import yt_extras as yx

# === CONFIG ===
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
PEXELS_API_KEY = os.environ.get("PEXELS_API_KEY")
YOUTUBE_CLIENT_ID = os.environ.get("YOUTUBE_CLIENT_ID")
YOUTUBE_CLIENT_SECRET = os.environ.get("YOUTUBE_CLIENT_SECRET")
YOUTUBE_REFRESH_TOKEN = os.environ.get("YOUTUBE_REFRESH_TOKEN")

GH_TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("APPROVAL_TOKEN")
GH_REPO = os.environ.get("GITHUB_REPOSITORY")
POSTED_FILE = "posted_longform.json"

BRAND = "TOP SPACE TALES"
LOGO_FILE = "logo.png"   # optional: commit your logo to the repo root

# Voice: ElevenLabs (dramatic) when free tier available, else edge-tts fallback.
ELEVENLABS_API_KEY = os.environ.get("ELEVENLABS_API_KEY")
ELEVENLABS_VOICE_ID = os.environ.get("ELEVENLABS_VOICE_ID", "pNInz6obpgDQGcFmaJgB")  # 'Adam' (deep)
ELEVENLABS_MODEL = "eleven_turbo_v2"
USAGE_FILE = "el_usage.json"
LONG_EL_CAP = 8000                     # monthly ElevenLabs char budget for long videos
IS_LONGFORM = True
_el_run_enabled = False
_el_chars = 0
VOICE = "en-GB-RyanNeural"   # free British documentary storyteller
SPEAKING_RATE = "+0%"        # natural pace for long-form (slower = more watch time)

SPACE_FEEDS = [
    "https://www.sciencedaily.com/rss/space_time.xml",
    "https://phys.org/rss-feed/space-news/",
]
NUM_CHAPTERS = 7

W, H = 1920, 1080              # 16:9 landscape
FPS = 30
GAP = 0.30
TAIL = 0.8

VOICE_OUT = "voice.mp3"
VIDEO_OUT = "long.mp4"
CARD_DIR = "cards"
CLIP_DIR = "clips"

WHITE = (255, 255, 255, 255)
YELLOW = (255, 235, 120, 255)
PALETTE = [
    ((104, 58, 183), (24, 12, 60)),
    ((33, 118, 214), (10, 30, 72)),
    ((0, 150, 136), (0, 42, 52)),
    ((214, 51, 132), (60, 10, 46)),
    ((233, 106, 20), (72, 24, 8)),
    ((46, 160, 90), (10, 46, 28)),
]

# Viral/trending "What If" + mystery subjects — these pull views
SUBJECTS = [
    # "What If" scenarios (highest CTR on YouTube)
    ("What If Earth Stopped Spinning", "earth rotation"),
    ("What If the Sun Disappeared", "sun explosion"),
    ("What If You Fell Into a Black Hole", "black hole"),
    ("What If Jupiter Exploded", "jupiter"),
    ("What If the Moon Vanished Tonight", "moon"),
    ("What If We Moved to Mars", "mars colony"),
    ("What If Andromeda Hit the Milky Way", "galaxy collision"),
    ("What If a Neutron Star Entered Our Solar System", "neutron star"),
    ("What If Earth Had Saturn's Rings", "saturn rings"),
    ("What If the Sun Was Twice as Big", "sun"),
    ("What If Humans Lived on Titan", "titan saturn"),
    ("What If a Supernova Exploded Near Earth", "supernova"),
    ("What If We Could Travel at Light Speed", "spacecraft"),
    ("What If Earth Was in a Binary Star System", "binary stars"),
    ("What If Venus Was Habitable Again", "venus planet"),
    # Space mysteries (high retention)
    ("The Strangest Things Found in Space", "nebula galaxy"),
    ("Why Is Space Silent", "deep space"),
    ("The Darkest Secrets of Black Holes", "black hole"),
    ("What NASA Won't Tell You About Mars", "mars surface"),
    ("The Most Terrifying Sounds Recorded in Space", "space station"),
    ("How the Universe Will End", "universe"),
    ("The Scariest Things About Deep Space", "deep space"),
    ("Stars That Should Not Exist", "star galaxy"),
    ("The Most Dangerous Places in the Universe", "asteroid"),
    ("Planets That Could Support Life Right Now", "exoplanet"),
    # Classic deep dives (evergreen)
    ("What the James Webb Telescope Saw First", "James Webb telescope"),
    ("Everything Wrong With Our Understanding of Dark Matter", "galaxy"),
    ("The Voyager Probes Are Still Sending Signals", "spacecraft"),
    ("Why We May Never Leave the Solar System", "rocket launch"),
    ("The Real Reason Pluto Lost Its Planet Status", "pluto"),
]


# ---------- Fonts / text ----------
def _font(size, bold=True):
    for p in ("oswald.ttf", "Oswald.ttf"):
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    base = "/usr/share/fonts/truetype/dejavu/"
    try:
        return ImageFont.truetype(base + ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"), size)
    except Exception:
        return ImageFont.load_default()


def _shadow(draw, xy, text, font, fill):
    x, y = xy
    draw.text((x + 3, y + 3), text, font=font, fill=(0, 0, 0, 190))
    draw.text((x, y), text, font=font, fill=fill)


_LOGO_CACHE = {}


def _load_logo():
    if "img" in _LOGO_CACHE:
        return _LOGO_CACHE["img"]
    img = None
    for p in (LOGO_FILE, "logo.png", "Logo.png"):
        if os.path.exists(p):
            try:
                img = Image.open(p).convert("RGBA")
                break
            except Exception:
                pass
    _LOGO_CACHE["img"] = img
    return img


def _brandmark(ov):
    logo = _load_logo()
    draw = ImageDraw.Draw(ov)
    if logo is not None:
        h = 84
        w = max(int(logo.width * h / logo.height), 1)
        lr = logo.resize((w, h), Image.LANCZOS)
        ov.paste(lr, (56, 44), lr)
        _shadow(draw, (56 + w + 20, 66), BRAND, _font(44), WHITE)
    else:
        _shadow(draw, (60, 54), BRAND, _font(44), WHITE)


FALLBACK_VOICES = [VOICE, "en-GB-SoniaNeural", "en-US-GuyNeural", "en-US-ChristopherNeural"]


def _edge_tts_with_retry(text, raw):
    """Try multiple edge-tts voices with retries. Returns True on success."""
    for voice in FALLBACK_VOICES:
        for attempt in range(3):
            try:
                asyncio.run(edge_tts.Communicate(text, voice, rate=SPEAKING_RATE).save(raw))
                if voice != VOICE:
                    print(f"   ℹ️ Used fallback voice {voice} (primary {VOICE} unavailable)")
                return True
            except Exception as e:
                print(f"   ⚠️ edge-tts {voice} attempt {attempt+1}/3 failed: {e}")
                time.sleep(2)
    return False


def synth_segment(text, path):
    """Synthesize one segment: ElevenLabs if available & budget allows, else
    free edge-tts with retry across multiple voices.
    Normalizes to 24kHz mono mp3 so all segments concat cleanly."""
    global _el_chars
    raw = path + ".raw.mp3"
    made = False
    if _el_run_enabled and ELEVENLABS_API_KEY:
        try:
            r = requests.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}",
                headers={"xi-api-key": ELEVENLABS_API_KEY, "Content-Type": "application/json"},
                json={"text": text, "model_id": ELEVENLABS_MODEL,
                      "voice_settings": {"stability": 0.4, "similarity_boost": 0.75, "style": 0.3}},
                timeout=60,
            )
            if r.status_code == 200 and r.content:
                with open(raw, "wb") as f:
                    f.write(r.content)
                _el_chars += len(text)
                made = True
            else:
                print(f"   ⚠️ ElevenLabs {r.status_code}: {r.text[:100]} — using free voice")
        except Exception as e:
            print(f"   ⚠️ ElevenLabs failed ({e}) — using free voice")
    if not made:
        if not _edge_tts_with_retry(text, raw):
            raise RuntimeError("All voices failed (ElevenLabs + all edge-tts fallbacks)")
    subprocess.run(["ffmpeg", "-y", "-i", raw, "-ar", "24000", "-ac", "1", "-b:a", "48k", path],
                   check=True, capture_output=True)
    try:
        os.remove(raw)
    except Exception:
        pass
    return path


def _subject_from_headline(headline):
    if OPENAI_API_KEY:
        try:
            r = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"},
                json={"model": "gpt-4o-mini", "messages": [
                    {"role": "system", "content": (
                        "From this space/science news headline, extract the core subject. "
                        'Respond ONLY as JSON: {"topic":"2-4 word subject","query":"1-2 word stock term"}. '
                        'If not space/science, return {"topic":"","query":""}.')},
                    {"role": "user", "content": headline},
                ]},
                timeout=30,
            )
            if r.status_code == 200:
                raw = r.json()["choices"][0]["message"]["content"].strip()
                raw = re.sub(r"^```(json)?|```$", "", raw, flags=re.MULTILINE).strip()
                d = json.loads(raw)
                if d.get("topic"):
                    return d["topic"].strip(), (d.get("query") or "space").strip()
        except Exception:
            pass
    words = [w for w in re.findall(r"[A-Za-z]+", headline) if len(w) > 3][:4]
    return (" ".join(words).title() if words else ""), "space"


def trending_subject(posted_keys):
    for url in SPACE_FEEDS:
        try:
            entries = feedparser.parse(url).entries[:12]
        except Exception:
            continue
        for e in entries:
            title = re.sub(r"\s+", " ", e.get("title", "")).strip()
            if not title:
                continue
            key = _subject_key(title)
            if key in posted_keys or not yx.is_broad_headline(title):
                continue
            topic, query = _subject_from_headline(title)
            if topic:
                print(f"📈 Trending subject: {topic}  (from: {title[:60]})")
                return {"topic": topic, "topic_query": query, "key": key}
    return None


def pick_topic(posted_keys):
    """Curated high-CTR subjects first; a broad-appeal news headline ~1 in 6 runs."""
    return yx.choose_topic(trending_subject, pick_subject, posted_keys, news_share=0.15)


def _wrap(draw, text, font, maxw):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= maxw:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _subject_key(name):
    return " ".join(re.findall(r"[a-z0-9]+", name.lower())[:4])


# ---------- History ----------
def _gh_headers():
    return {"Authorization": f"token {GH_TOKEN}", "Accept": "application/vnd.github+json"}


def load_posted():
    if not GH_TOKEN or not GH_REPO:
        return [], None
    try:
        owner, repo = GH_REPO.split("/")
        url = f"https://api.github.com/repos/{owner}/{repo}/contents/{POSTED_FILE}"
        r = requests.get(url, headers=_gh_headers())
        if r.status_code == 200:
            d = r.json()
            return json.loads(base64.b64decode(d["content"]).decode()), d["sha"]
    except Exception as e:
        print(f"⚠️ history load failed: {e}")
    return [], None


def save_posted(links, sha):
    if not GH_TOKEN or not GH_REPO:
        return
    try:
        owner, repo = GH_REPO.split("/")
        url = f"https://api.github.com/repos/{owner}/{repo}/contents/{POSTED_FILE}"
        content = base64.b64encode(json.dumps(links[-300:], indent=2).encode()).decode()
        payload = {"message": "Update posted longform", "content": content}
        if sha:
            payload["sha"] = sha
        requests.put(url, headers=_gh_headers(), json=payload)
    except Exception as e:
        print(f"⚠️ history save failed: {e}")


# ---------- Shared monthly ElevenLabs usage budget ----------
def load_usage():
    month = datetime.utcnow().strftime("%Y-%m")
    default = {"month": month, "long": 0, "short": 0, "_sha": None}
    if not GH_TOKEN or not GH_REPO:
        return default
    try:
        owner, repo = GH_REPO.split("/")
        url = f"https://api.github.com/repos/{owner}/{repo}/contents/{USAGE_FILE}"
        r = requests.get(url, headers=_gh_headers())
        if r.status_code == 200:
            d = r.json()
            data = json.loads(base64.b64decode(d["content"]).decode())
            data["_sha"] = d["sha"]
            if data.get("month") != month:
                data = {"month": month, "long": 0, "short": 0, "_sha": d["sha"]}
            data.setdefault("long", 0)
            data.setdefault("short", 0)
            return data
    except Exception as e:
        print(f"⚠️ usage load failed: {e}")
    return default


def save_usage(u):
    if not GH_TOKEN or not GH_REPO:
        return
    try:
        owner, repo = GH_REPO.split("/")
        url = f"https://api.github.com/repos/{owner}/{repo}/contents/{USAGE_FILE}"
        sha = u.get("_sha")
        body = {"month": u["month"], "long": u.get("long", 0), "short": u.get("short", 0)}
        content = base64.b64encode(json.dumps(body, indent=2).encode()).decode()
        payload = {"message": "Update ElevenLabs usage", "content": content}
        if sha:
            payload["sha"] = sha
        requests.put(url, headers=_gh_headers(), json=payload)
    except Exception as e:
        print(f"⚠️ usage save failed: {e}")


def pick_subject(posted_keys):
    import random
    remaining = [(n, q) for (n, q) in SUBJECTS if _subject_key(n) not in posted_keys]
    pool = remaining if remaining else SUBJECTS
    n, q = random.choice(pool)
    print(f"🪐 Subject: {n}")
    return {"topic": n, "topic_query": q, "key": _subject_key(n)}


# ---------- GPT: deep-dive script ----------
MIN_WORDS = 1100          # ~7.5+ minutes at a documentary pace; below this we don't publish
BEATS_PER_CHAPTER = 6
SCRIPT_RULES = (
    "CRITICAL: everything must be TRUE, well-established science — never invent, exaggerate, or "
    "state anything uncertain as fact. If unsure, use a safer well-known point. "
    "No greetings, no 'welcome back', no emojis/hashtags/URLs in narration. "
    "Never start a sentence with 'Imagine', 'Let's', 'Have you ever', 'In the vast'. "
)


def _gpt_json(system, user, attempts=3, max_tokens=3000):
    """Call GPT in JSON mode with retries. Returns a dict or None."""
    for i in range(attempts):
        try:
            r = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"},
                json={"model": "gpt-4o-mini", "temperature": 0.8, "max_tokens": max_tokens,
                      "response_format": {"type": "json_object"},
                      "messages": [{"role": "system", "content": system},
                                   {"role": "user", "content": user}]},
                timeout=90,
            )
            if r.status_code == 200:
                return json.loads(r.json()["choices"][0]["message"]["content"])
            print(f"   ⚠️ GPT HTTP {r.status_code} (attempt {i + 1}/{attempts})")
        except Exception as e:
            print(f"   ⚠️ GPT failed ({e}) (attempt {i + 1}/{attempts})")
        time.sleep(3)
    return None


def _words(text):
    return len(re.findall(r"\w+", text))


def generate_script(subject):
    """Outline first, then each chapter on its own, so the video really runs 8-10 minutes.
    Returns None if a full, accurate script could not be written — the caller must then
    NOT upload (no generic filler videos, ever)."""
    if not OPENAI_API_KEY:
        print("❌ No OPENAI_API_KEY — refusing to publish a script-less video.")
        return None
    topic, base_q = subject["topic"], subject["topic_query"]
    print("🤖 Writing outline...")
    outline = _gpt_json(
        "You plan gripping 8-10 minute YouTube space documentaries. " + SCRIPT_RULES +
        'Respond as JSON: {"title":"...","thumb_text":"...","intro":"...","chapters":'
        '[{"heading":"...","covers":"..."}],"outro":"..."}. '
        f"chapters: EXACTLY {NUM_CHAPTERS}, each a 2-4 word heading plus one sentence on what it covers; "
        "they must escalate, each ending on a question the next chapter answers. "
        "title: under 60 chars, curiosity-driven: a 'What If', a number, or a mystery. "
        "Never use 'The Complete Story of', 'Exploring', 'Understanding', 'Journey', 'Wonders'. "
        "thumb_text: 2-4 punchy words for the thumbnail that ADD to the title, not repeat it "
        "(e.g. 'EARTH IS DOOMED?', '-270°C', 'NO WAY BACK'). "
        "intro: 3-4 sentences opening with a shocking concrete fact or scenario. "
        "outro: 2 sentences: a final wow fact, then invite the viewer to subscribe for the next deep dive.",
        f"Subject: {topic}", max_tokens=1200)
    if not outline:
        return None
    heads = [c for c in outline.get("chapters", []) if c.get("heading")]
    if not (outline.get("title") and outline.get("intro") and outline.get("outro") and len(heads) >= 5):
        print("❌ Outline incomplete.")
        return None

    chapters, written = [], []
    for ci, ch in enumerate(heads[:NUM_CHAPTERS]):
        print(f"   ✍️ Chapter {ci + 1}: {ch['heading']}")
        d = _gpt_json(
            "You write narration for one chapter of a space documentary. " + SCRIPT_RULES +
            'Respond as JSON: {"beats":[{"say":"...","query":"..."}]}. '
            f"beats: {BEATS_PER_CHAPTER}-{BEATS_PER_CHAPTER + 1} items. say = 25-40 spoken words, vivid, concrete, "
            "with numbers, comparisons and things the viewer can picture; flow naturally from the "
            "previous beat; the last beat should hook into the next chapter. "
            "query = 1-3 word search term for a REAL space image of exactly what is being said "
            "(e.g. 'Jupiter Great Red Spot', 'Olympus Mons', 'Crab Nebula', 'astronaut spacewalk'). "
            "Never generic terms like 'nature', 'people', 'city', 'abstract'.",
            f"Documentary: {outline['title']} (subject: {topic}).\n"
            f"Chapter {ci + 1} of {len(heads[:NUM_CHAPTERS])}: {ch['heading']} — {ch.get('covers', '')}\n"
            f"Chapters already written: {', '.join(written) or 'none'}. Don't repeat their facts.",
            max_tokens=1600)
        beats = []
        for b in (d or {}).get("beats", []):
            say = str(b.get("say", "")).strip()
            if say:
                beats.append({"say": say, "query": yx.safe_query(str(b.get("query", "")), base_q)})
        if len(beats) < 4:
            print(f"❌ Chapter {ci + 1} failed.")
            return None
        chapters.append({"heading": str(ch["heading"]).strip(), "beats": beats})
        written.append(ch["heading"])

    script = {"title": outline["title"].strip(), "thumb_text": str(outline.get("thumb_text", "")).strip(),
              "intro": outline["intro"].strip(), "chapters": chapters, "outro": outline["outro"].strip()}
    total = _words(script["intro"] + " " + script["outro"] + " " +
                   " ".join(b["say"] for c in chapters for b in c["beats"]))
    print(f"✅ Script ready — {len(chapters)} chapters, {total} words (~{total / 150:.1f} min).")
    if total < MIN_WORDS:
        print(f"❌ Script too short ({total} < {MIN_WORDS} words) — not publishing.")
        return None
    return script


# ---------- Pexels (landscape) ----------
def pexels_clip(query, out_path):
    if not PEXELS_API_KEY or not query:
        return None
    try:
        r = requests.get("https://api.pexels.com/videos/search",
                         headers={"Authorization": PEXELS_API_KEY},
                         params={"query": query, "orientation": "landscape",
                                 "per_page": 6, "size": "medium"}, timeout=25)
        if r.status_code != 200:
            return None
        for v in r.json().get("videos", []):
            files = [f for f in v.get("video_files", [])
                     if f.get("file_type") == "video/mp4" and f.get("link")]
            if not files:
                continue
            files.sort(key=lambda f: abs((f.get("width") or 0) - 1920))
            data = requests.get(files[0]["link"], timeout=90)
            if data.status_code == 200 and data.content:
                with open(out_path, "wb") as fh:
                    fh.write(data.content)
                print(f"   🎬 clip for '{query}'")
                return out_path
    except Exception as e:
        print(f"   ⚠️ Pexels '{query}': {e}")
    return None


# ---------- Overlays ----------
def _scrim():
    base = Image.new("RGBA", (W, H), (0, 0, 0, 95))
    top = Image.new("RGBA", (1, H))
    for y in range(H):
        f = y / (H - 1)
        a = int(150 * f)  # darker at bottom
        top.putpixel((0, y), (0, 0, 0, a))
    return Image.alpha_composite(base, top.resize((W, H)))


def _vgrad_rgb(top, bottom):
    g = Image.new("RGB", (1, H))
    for y in range(H):
        f = y / (H - 1)
        g.putpixel((0, y), tuple(int(top[i] + (bottom[i] - top[i]) * f) for i in range(3)))
    return g.resize((W, H))


def make_intro_overlay(title, path):
    ov = _scrim()
    draw = ImageDraw.Draw(ov)
    kf = _font(56)
    tf = _font(130)
    lines = _wrap(draw, title.upper(), tf, W - 300)
    while len(lines) > 3 and tf.size > 70:
        tf = _font(tf.size - 10)
        lines = _wrap(draw, title.upper(), tf, W - 300)
    block = kf.size + 40 + (tf.size + 12) * len(lines)
    y = (H - block) // 2
    kicker = "TOP SPACE TALES"
    kw = draw.textlength(kicker, font=kf)
    _shadow(draw, ((W - kw) / 2, y), kicker, kf, YELLOW)
    y += kf.size + 40
    for ln in lines:
        lw = draw.textlength(ln, font=tf)
        _shadow(draw, ((W - lw) / 2, y), ln, tf, WHITE)
        y += tf.size + 12
    ov.save(path)
    return path


def make_chapter_overlay(n, heading, path):
    ov = _scrim()
    draw = ImageDraw.Draw(ov)
    cf = _font(56)
    hf = _font(120)
    lines = _wrap(draw, heading.upper(), hf, W - 240)
    block = cf.size + 30 + (hf.size + 10) * len(lines)
    y = (H - block) // 2
    label = f"CHAPTER {n}"
    lw = draw.textlength(label, font=cf)
    _shadow(draw, ((W - lw) / 2, y), label, cf, YELLOW)
    y += cf.size + 30
    for ln in lines:
        lww = draw.textlength(ln, font=hf)
        _shadow(draw, ((W - lww) / 2, y), ln, hf, WHITE)
        y += hf.size + 10
    ov.save(path)
    return path


def make_beat_overlay(text, path):
    """Lower-third caption for a narration beat."""
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    # bottom gradient band for legibility
    band = Image.new("RGBA", (1, H))
    for y in range(H):
        f = y / (H - 1)
        a = int(210 * max(0, (f - 0.55) / 0.45)) if f > 0.55 else 0
        band.putpixel((0, y), (0, 0, 0, a))
    ov = Image.alpha_composite(ov, band.resize((W, H)))
    draw = ImageDraw.Draw(ov)
    bf = _font(64)
    lines = _wrap(draw, text, bf, W - 260)[:3]
    line_h = bf.size + 14
    y = H - 150 - line_h * len(lines)
    draw.rounded_rectangle([130, y - 40, 130 + 110, y - 28], radius=6, fill=(214, 51, 132))
    for ln in lines:
        lw = draw.textlength(ln, font=bf)
        _shadow(draw, ((W - lw) / 2, y), ln, bf, WHITE)
        y += line_h
    ov.save(path)
    return path


def make_outro_overlay(path):
    ov = _scrim()
    draw = ImageDraw.Draw(ov)
    bf, sf = _font(130), _font(56)
    lines = _wrap(draw, "SUBSCRIBE FOR MORE", bf, W - 240)
    block = (bf.size + 10) * len(lines) + 40 + sf.size
    y = (H - block) // 2
    for ln in lines:
        lw = draw.textlength(ln, font=bf)
        _shadow(draw, ((W - lw) / 2, y), ln, bf, WHITE)
        y += bf.size + 10
    y += 24
    sub = "SPACE & SCIENCE DEEP DIVES"
    sw = draw.textlength(sub, font=sf)
    _shadow(draw, ((W - sw) / 2, y), sub, sf, YELLOW)
    ov.save(path)
    return path


# ---------- Voice (per segment, synced) ----------
async def _synth(text, path):
    await edge_tts.Communicate(text, VOICE, rate=SPEAKING_RATE).save(path)


def audio_duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "default=noprint_wrappers=1:nokey=1", path],
                         capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except Exception:
        return 4.0


def build_narration(segment_texts):
    print(f"🎙️ Synthesizing {len(segment_texts)} segments...")
    seg_files, durs = [], []
    for i, t in enumerate(segment_texts):
        p = f"seg_{i}.mp3"
        synth_segment(t, p)
        seg_files.append(p)
        durs.append(audio_duration(p))
    for name, dur in (("sil.mp3", GAP), ("tail.mp3", TAIL)):
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                        "-t", str(dur), "-ar", "24000", "-ac", "1", "-b:a", "48k", name],
                       check=True, capture_output=True)
    order = []
    for i, sf in enumerate(seg_files):
        order.append(sf)
        order.append("sil.mp3" if i < len(seg_files) - 1 else "tail.mp3")
    with open("audio_list.txt", "w") as f:
        for p in order:
            f.write(f"file '{p}'\n")
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "audio_list.txt",
                    "-c", "copy", VOICE_OUT], check=True, capture_output=True)
    card_durations = [d + (GAP if i < len(durs) - 1 else TAIL) for i, d in enumerate(durs)]
    print(f"✅ Narration {sum(card_durations):.0f}s total")
    return VOICE_OUT, card_durations


# ---------- Clip building ----------
def build_clip(bg_video, gradient_png, overlay_png, duration, out_path, zoom_in=True):
    if bg_video and os.path.exists(bg_video) and bg_video.lower().endswith((".jpg", ".jpeg", ".png")):
        cmd = yx.ken_burns_cmd(bg_video, overlay_png, duration, out_path, W, H, FPS, zoom_in)
    elif bg_video and os.path.exists(bg_video):
        vf = ("[0:v]scale=1920:1080:force_original_aspect_ratio=increase,"
              "crop=1920:1080,setsar=1,eq=brightness=-0.05[bg];"
              "[bg][1:v]overlay=0:0,format=yuv420p[v]")
        cmd = ["ffmpeg", "-y", "-stream_loop", "-1", "-i", bg_video, "-i", overlay_png,
               "-filter_complex", vf, "-map", "[v]", "-an", "-r", str(FPS),
               "-t", f"{duration:.3f}", "-preset", "veryfast", out_path]
    else:
        vf = "[0:v][1:v]overlay=0:0,format=yuv420p[v]"
        cmd = ["ffmpeg", "-y", "-loop", "1", "-t", f"{duration:.3f}", "-i", gradient_png,
               "-i", overlay_png, "-filter_complex", vf, "-map", "[v]", "-an",
               "-r", str(FPS), "-preset", "veryfast", out_path]
    subprocess.run(cmd, check=True, capture_output=True)
    return out_path


def assemble(clips, audio, out):
    with open("video_list.txt", "w") as f:
        for c in clips:
            f.write(f"file '{c}'\n")
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "video_list.txt",
                    "-c", "copy", "silent.mp4"], check=True, capture_output=True)
    subprocess.run(["ffmpeg", "-y", "-i", "silent.mp4", "-i", audio,
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
                    "-b:a", "192k", "-shortest", out], check=True, capture_output=True)
    print(f"✅ {out}")
    return out


# ---------- YouTube ----------
def upload_to_youtube(video_path, title, description, topic, thumb_path=None):
    """Upload the deep-dive. Returns the video id, or None on failure."""
    print("📤 Uploading to YouTube...")
    if not YOUTUBE_REFRESH_TOKEN or not YOUTUBE_CLIENT_ID:
        print("❌ YouTube credentials not configured!")
        return None
    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
        creds = Credentials(None, refresh_token=YOUTUBE_REFRESH_TOKEN,
                            token_uri="https://oauth2.googleapis.com/token",
                            client_id=YOUTUBE_CLIENT_ID, client_secret=YOUTUBE_CLIENT_SECRET)
        yt = build("youtube", "v3", credentials=creds)
        media = MediaFileUpload(video_path, chunksize=-1, resumable=True)
        req = yt.videos().insert(
            part="snippet,status",
            body={"snippet": {"title": title[:100], "description": description[:4900],
                              "categoryId": "27",  # Education
                              "tags": yx.build_tags(topic, [title])},
                  "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False}},
            media_body=media)
        resp = req.execute()
        vid = resp["id"]
        print(f"✅ Uploaded: https://youtu.be/{vid}")
        if thumb_path and os.path.exists(thumb_path):
            yx.set_thumbnail(yt, vid, thumb_path)
        yx.add_to_playlist(yt, vid, yx.playlist_for(f"{topic} {title}",
                                                    what_if=title.lower().startswith("what if")))
        return vid
    except Exception as e:
        print(f"❌ Upload failed: {e}")
        return None


# ---------- Main ----------
def main():
    print("🚀 TopSpaceTales — Long-form Space Deep-Dive")
    print(f"⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    os.makedirs(CARD_DIR, exist_ok=True)
    os.makedirs(CLIP_DIR, exist_ok=True)

    posted, sha = load_posted()

    # ElevenLabs budget: use the dramatic voice while free tier lasts,
    # then fall back to edge-tts.
    global _el_run_enabled
    usage = load_usage()
    if ELEVENLABS_API_KEY and usage.get("long", 0) < LONG_EL_CAP:
        _el_run_enabled = True
        print(f"🎙️ ElevenLabs ON for this video (Long used {usage['long']}/{LONG_EL_CAP} chars this month)")
    else:
        _el_run_enabled = False
        if ELEVENLABS_API_KEY:
            print(f"🎙️ Long ElevenLabs budget spent ({usage['long']}/{LONG_EL_CAP}) — using free voice")

    subject = pick_topic(set(posted))
    script = generate_script(subject)
    if not script:
        # Never upload generic filler: fail the run so it shows red in Actions.
        raise SystemExit("❌ No complete script — nothing uploaded.")
    topic = subject["topic"]

    # Build the ordered segment list (text) and a parallel plan for cards/footage.
    segments = [script["intro"]]
    plan = [("intro", None, subject["topic_query"])]  # (kind, data, query)
    for ci, ch in enumerate(script["chapters"]):
        segments.append(f"Chapter {ci + 1}. {ch['heading']}.")
        plan.append(("chapter", (ci + 1, ch["heading"]), ch["beats"][0]["query"]))
        for b in ch["beats"]:
            segments.append(b["say"])
            plan.append(("beat", b["say"], b["query"]))
    segments.append(script["outro"])
    plan.append(("outro", None, "galaxy stars"))

    voice, durations = build_narration(segments)

    clips = []
    used_nasa = set()
    hero_img = None
    for idx, (kind, dat, query) in enumerate(plan):
        ov = os.path.join(CARD_DIR, f"c{idx}.png")
        grad = os.path.join(CARD_DIR, f"c{idx}_grad.png")
        _vgrad_rgb(*PALETTE[idx % len(PALETTE)]).save(grad)
        if kind == "intro":
            make_intro_overlay(script["title"], ov)
        elif kind == "chapter":
            make_chapter_overlay(dat[0], dat[1], ov)
        elif kind == "outro":
            make_outro_overlay(ov)
        else:
            make_beat_overlay(dat, ov)
        # Real NASA imagery first (always on-topic), then Pexels footage as backup.
        bg = yx.nasa_image(query, os.path.join(CLIP_DIR, f"c{idx}.jpg"), used_nasa) \
            or pexels_clip(query, os.path.join(CLIP_DIR, f"c{idx}.mp4")) \
            or yx.nasa_image(subject["topic_query"], os.path.join(CLIP_DIR, f"c{idx}.jpg"), used_nasa) \
            or pexels_clip("galaxy", os.path.join(CLIP_DIR, f"c{idx}.mp4"))
        if hero_img is None and bg and bg.endswith(".jpg"):
            hero_img = bg
        clips.append(build_clip(bg, grad, ov, durations[idx], f"clip_{idx}.mp4", zoom_in=(idx % 2 == 0)))

    assemble(clips, voice, VIDEO_OUT)

    # YouTube chapters from the real segment timings (0:00 first, each >= 10s).
    stamps, t = [], 0.0
    for (kind, dat, _q), dur in zip(plan, durations):
        if kind == "intro":
            stamps.append((0.0, "Intro"))
        elif kind == "chapter":
            stamps.append((t, dat[1]))
        t += dur
    fmt_t = lambda x: f"{int(x // 60)}:{int(x % 60):02d}"
    chapter_lines = "\n".join(f"{fmt_t(a)} {h}" for a, h in stamps)

    thumb_path = "thumb.jpg"
    hero = hero_img or yx.nasa_image(subject["topic_query"], os.path.join(CLIP_DIR, "hero.jpg"), set())
    yx.make_thumbnail(script.get("thumb_text") or topic, thumb_path, hero)

    topic_tag = "#" + re.sub(r"[^A-Za-z0-9]", "", topic)
    description = (f"{script['intro']}\n\n"
                   f"In this deep dive: {', '.join(c['heading'] for c in script['chapters'])}.\n\n"
                   f"⏱️ Chapters\n{chapter_lines}\n\n"
                   f"🔔 Subscribe to @{yx.CHANNEL_NAME} for a new space deep dive every week.\n"
                   f"Images: NASA (public domain) / Pexels. Narration is AI-assisted.\n\n"
                   f"{topic_tag} #space #astronomy #universe #spacedocumentary")
    ok = upload_to_youtube(VIDEO_OUT, script["title"], description, topic, thumb_path)

    if ok:
        posted.append(subject["key"])
        save_posted(posted, sha)

    # Record any ElevenLabs characters spent this run.
    if _el_chars > 0:
        usage["long"] = usage.get("long", 0) + _el_chars
        save_usage(usage)
        print(f"🧾 ElevenLabs: +{_el_chars} chars (Long total {usage['long']}/{LONG_EL_CAP})")

    print("✅ Done!")


if __name__ == "__main__":
    main()
