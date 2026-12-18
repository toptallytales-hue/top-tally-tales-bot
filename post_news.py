"""
TopSpaceTales — evergreen "Did you know?" SPACE & SCIENCE fact Shorts.

Rotates through a curated pool of real, stable subjects (planets, stars,
phenomena, missions) — NO news, NO real people, NO fabrication risk. GPT writes
only true, well-established facts + an honest curiosity title. Each fact plays
over a relevant Pexels clip, with a colorful gradient fallback. Energetic neural
voice, perfectly synced, uploaded to YouTube.

Free stack: GPT + Pexels (free API) + edge-tts + Pillow + FFmpeg.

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
from PIL import Image, ImageDraw, ImageFont

import yt_extras as yx

# === CONFIG ===
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
PEXELS_API_KEY = os.environ.get("PEXELS_API_KEY")
YOUTUBE_CLIENT_ID = os.environ.get("YOUTUBE_CLIENT_ID")
YOUTUBE_CLIENT_SECRET = os.environ.get("YOUTUBE_CLIENT_SECRET")
YOUTUBE_REFRESH_TOKEN = os.environ.get("YOUTUBE_REFRESH_TOKEN")

GH_TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("APPROVAL_TOKEN")
GH_REPO = os.environ.get("GITHUB_REPOSITORY")
POSTED_FILE = "posted_shorts.json"

BRAND = "TOP SPACE TALES"
LOGO_FILE = "logo.png"   # optional: commit your logo to the repo root to use it as the watermark

# Voice: ElevenLabs (dramatic) when a key is set, else a better free edge-tts voice.
ELEVENLABS_API_KEY = os.environ.get("ELEVENLABS_API_KEY")
ELEVENLABS_VOICE_ID = os.environ.get("ELEVENLABS_VOICE_ID", "pNInz6obpgDQGcFmaJgB")  # 'Adam' (deep)
ELEVENLABS_MODEL = "eleven_turbo_v2"   # cheaper on the free tier
USAGE_FILE = "el_usage.json"           # shared monthly ElevenLabs budget tracker
SHORTS_EL_CAP = 4000                   # monthly ElevenLabs char budget reserved for Shorts
IS_LONGFORM = False                    # this is the Shorts builder
_el_run_enabled = False                # set per run by the budget policy
_el_chars = 0                          # chars spent on ElevenLabs this run
VOICE = "en-US-GuyNeural"   # free fallback: deeper, storyteller-ish
SPEAKING_RATE = "+8%"

# Space/science trending sources (subject picking) — safe, on-niche only.
SPACE_FEEDS = [
    "https://www.sciencedaily.com/rss/space_time.xml",
    "https://phys.org/rss-feed/space-news/",
]
NUM_FACTS = 4

# Curated, evergreen space & science subjects — no news, no real people, no
# fabrication risk. The bot rotates through these and remembers what it posted.
# PROVEN WINNERS — remixes of concepts that hit 680+ views on this channel.
# These get 3x weight in the picker so they come up more often.
WINNER_SUBJECTS = [
    # Robots / machines doing something visual
    ("A Robot That Can Backflip in Zero Gravity", "robot space"),
    ("NASA's Helicopter Flying on Mars", "mars helicopter"),
    ("The Robot Exploring the Ocean Floor of Europa", "underwater robot"),
    ("Japan's Robot That Hops Across Asteroids", "asteroid rover"),
    # "What if you could catch/touch/experience" — sensory
    ("What If You Could Catch a Shooting Star", "meteor shower"),
    ("What If You Touched the Sun's Surface", "sun surface"),
    ("What If You Could Swim Through Saturn's Rings", "saturn rings"),
    ("What If You Fell Into Jupiter's Storm", "jupiter storm"),
    ("What If You Stood on the Edge of a Black Hole", "black hole"),
    # Isolation / extreme human experience
    ("Living 8 Months Inside a Mars Simulation", "mars habitat"),
    ("The Astronaut Stuck in Space for a Year", "astronaut floating"),
    ("What Happens to Your Body After 6 Months in Space", "astronaut space"),
    # Concrete visual phenomena
    ("A Star Exploding in Real Time", "supernova explosion"),
    ("The Moment Two Galaxies Collide", "galaxy collision"),
    ("Lightning Bolts on Jupiter 1000x Bigger Than Earth's", "jupiter lightning"),
    ("A Comet Crashing Into the Sun", "comet sun"),
]

SUBJECTS = [
    # Weird/specific/pictureable subjects — something you can PICTURE happening.
    ("A Storm on Jupiter Bigger Than Earth", "jupiter storm"),
    ("Saturn's Perfect Hexagon Storm", "saturn hexagon"),
    ("Walking on Neutron Star Surface", "neutron star"),
    ("The Diamond Rain on Neptune", "neptune planet"),
    ("The Sound of a Black Hole", "black hole"),
    ("Swimming in Titan's Methane Lakes", "titan moon"),
    ("Europa's Hidden Ocean Under Ice", "europa moon ice"),
    ("Falling Into a Black Hole", "black hole"),
    ("Mars's Volcano 3x Taller Than Everest", "olympus mons mars"),
    ("The Planet That Rains Glass Sideways", "exoplanet"),
    ("The Galaxy Heading Straight for Us", "andromeda galaxy"),
    ("The Exploding Star Brighter Than a Galaxy", "supernova"),
    ("The Lake of Lava on Jupiter's Moon", "io moon volcano"),
    ("The Asteroid That Killed the Dinosaurs", "asteroid impact"),
    ("Water Floating in Space", "astronaut water"),
    ("A Sunset on Mars (It's Blue)", "mars sunset"),
    ("Lightning on Other Planets", "jupiter lightning"),
    ("A Planet Made Entirely of Diamond", "diamond planet"),
    ("The Cannibal Galaxy Eating Its Neighbors", "galaxy collision"),
    ("Astronaut Bones After a Year in Space", "astronaut floating"),
    ("Moonquakes (Yes, the Moon Has Earthquakes)", "moon surface"),
    ("A Comet Bigger Than the Sun's Atmosphere", "comet space"),
    ("The Voyager Golden Record", "voyager spacecraft"),
    ("The Planet with Four Suns", "exoplanet star"),
    ("A Teaspoon of Neutron Star", "neutron star"),
    ("Pluto's Heart-Shaped Glacier", "pluto surface"),
    ("The Smell of Space", "astronaut spacesuit"),
    ("The Ocean on a Moon of Saturn", "enceladus moon"),
    ("What If the Moon Crashed Into Earth", "moon earth"),
    ("A Day on Venus Is Longer Than Its Year", "venus planet"),
    ("The Hottest Planet Isn't the Closest One", "venus surface"),
    ("What Happens If You Sneeze in a Spacesuit", "astronaut spacesuit"),
    ("Why Astronauts Grow Taller in Space", "astronaut space"),
    ("The Star So Big It Would Swallow Jupiter's Orbit", "red supergiant"),
    ("What If You Fell Into the Sun", "sun surface"),
    ("The Footprints on the Moon Will Last Millions of Years", "moon footprint"),
    ("Uranus Spins on Its Side", "uranus planet"),
    ("The Biggest Volcano in the Solar System", "olympus mons"),
    ("What If Earth Had Two Moons", "moon earth"),
    ("The Coldest Place in the Universe", "boomerang nebula"),
    ("A Black Hole 40 Billion Times the Sun", "black hole"),
    ("The Time Astronauts Heard Music Behind the Moon", "apollo moon"),
    ("What a Total Solar Eclipse Looks Like From Space", "solar eclipse"),
    ("Why Mars Is Red", "mars surface"),
    ("The Rogue Planets Drifting Without a Sun", "rogue planet"),
    ("How Fast Earth Is Really Moving", "earth orbit"),
]

W, H = 1080, 1920
FPS = 30
GAP = 0.28
TAIL = 0.6

VOICE_OUT = "voice.mp3"
VIDEO_OUT = "short.mp4"
CARD_DIR = "cards"
CLIP_DIR = "clips"

WHITE = (255, 255, 255, 255)
YELLOW = (255, 235, 120, 255)
PALETTE = [  # gradient fallback + number-badge accents
    ((104, 58, 183), (38, 16, 84)),
    ((33, 118, 214), (12, 40, 96)),
    ((0, 150, 136), (0, 55, 66)),
    ((233, 106, 20), (96, 30, 8)),
    ((214, 51, 132), (78, 12, 58)),
    ((46, 160, 90), (12, 58, 34)),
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
    """Watermark = logo image (if committed) + brand text, top-left."""
    logo = _load_logo()
    draw = ImageDraw.Draw(ov)
    if logo is not None:
        h = 76
        w = max(int(logo.width * h / logo.height), 1)
        lr = logo.resize((w, h), Image.LANCZOS)
        ov.paste(lr, (40, 44), lr)
        _shadow_text(draw, (40 + w + 18, 62), BRAND, _font(40), WHITE)
    else:
        _shadow_text(draw, (44, 70), BRAND, _font(42), WHITE)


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
    # Normalize format for clean concat
    subprocess.run(["ffmpeg", "-y", "-i", raw, "-ar", "24000", "-ac", "1", "-b:a", "48k", path],
                   check=True, capture_output=True)
    try:
        os.remove(raw)
    except Exception:
        pass
    return path


# ---------- Trending space subject (safe: space/science only) ----------
def _subject_from_headline(headline):
    if OPENAI_API_KEY:
        try:
            r = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"},
                json={"model": "gpt-4o-mini", "messages": [
                    {"role": "system", "content": (
                        "From this space/science news headline, extract the core subject. "
                        'Respond ONLY as JSON: {"topic":"2-3 word subject","query":"1-2 word stock-video term"}. '
                        "Must be a real space/science subject; if the headline is not about space/science, "
                        'return {"topic":"","query":""}.')},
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
    words = [w for w in re.findall(r"[A-Za-z]+", headline) if len(w) > 3][:3]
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
                print(f"📈 Trending topic: {topic}  (from: {title[:60]})")
                return {"topic": topic, "topic_query": query, "key": key}
    return None


def pick_topic(posted_keys):
    """Curated/proven subjects first; a broad-appeal news headline ~25% of the time."""
    return yx.choose_topic(trending_subject, pick_subject, posted_keys)


def _shadow_text(draw, xy, text, font, fill):
    x, y = xy
    draw.text((x + 3, y + 3), text, font=font, fill=(0, 0, 0, 180))
    draw.text((x, y), text, font=font, fill=fill)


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


def _center_shadow(draw, y, text, font, fill, maxw):
    for ln in _wrap(draw, text, font, maxw):
        lw = draw.textlength(ln, font=font)
        _shadow_text(draw, ((W - lw) / 2, y), ln, font, fill)
        y += font.size + 14
    return y


def _clean_html(t):
    return " ".join(re.sub(r"<[^>]+>", "", t or "").split())


def _clean_title(t):
    return re.sub(r"\s+-\s+[^-]+$", "", t or "").strip()


# ---------- Gradients / scrim ----------
def _vgrad_rgb(top, bottom):
    g = Image.new("RGB", (1, H))
    for y in range(H):
        f = y / (H - 1)
        g.putpixel((0, y), tuple(int(top[i] + (bottom[i] - top[i]) * f) for i in range(3)))
    return g.resize((W, H))


def _vgrad_rgba(top, bottom):
    g = Image.new("RGBA", (1, H))
    for y in range(H):
        f = y / (H - 1)
        g.putpixel((0, y), tuple(int(top[i] + (bottom[i] - top[i]) * f) for i in range(4)))
    return g.resize((W, H))


def _scrim():
    """Semi-dark overlay so white text stays readable over any footage."""
    base = Image.new("RGBA", (W, H), (0, 0, 0, 105))
    base = Image.alpha_composite(base, _vgrad_rgba((0, 0, 0, 40), (0, 0, 0, 170)))
    return base


# ---------- Pick next space subject (rotates, no repeats) ----------
def pick_subject(posted_keys):
    """Pick next subject — proven winners get 3x weight in the random draw."""
    import random
    # Build pool: winners (weight 3) + regular (weight 1), excluding already posted
    pool = []
    weights = []
    for name, q in WINNER_SUBJECTS:
        if _subject_key(name) not in posted_keys:
            pool.append((name, q))
            weights.append(3)
    for name, q in SUBJECTS:
        if _subject_key(name) not in posted_keys:
            pool.append((name, q))
            weights.append(1)
    if not pool:  # all used — reset
        pool = [(n, q) for n, q in WINNER_SUBJECTS + SUBJECTS]
        weights = [3] * len(WINNER_SUBJECTS) + [1] * len(SUBJECTS)
    name, base_query = random.choices(pool, weights=weights, k=1)[0]
    print(f"🪐 Subject: {name}")
    return {"topic": name, "topic_query": base_query, "key": _subject_key(name)}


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
        payload = {"message": "Update posted shorts", "content": content}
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
            if data.get("month") != month:      # new month -> reset counters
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
# Each format: how many beats, the card style, the hook kicker/subtitle, and the
# extra instruction that shapes the GPT script. Every format demands TRUE facts.
FORMATS = {
    "whatif": {
        "beats": 4, "style": "statement", "kicker": "WHAT IF?",
        "sub": "A SPACE THOUGHT EXPERIMENT", "beat_label": "",
        "instr": "Pose a vivid, pictureable 'what if' about the subject that makes someone stop "
                 "scrolling (e.g. 'What if you could swim in Titan's lakes?'). Answer in 4 short "
                 "beats grounded ENTIRELY in real, accepted physics. Make each beat visual and "
                 "sensory — something the viewer can picture. No fabrication.",
        "outro_line": "Follow for more space what-ifs.",
        "weight": 40,
    },
    "single": {
        "beats": 3, "style": "statement", "kicker": "DID YOU KNOW?",
        "sub": "ONE MIND-BLOWING FACT", "beat_label": "",
        "instr": "Pick ONE genuinely astonishing true fact about the subject — something with a "
                 "specific number or sensory detail. Explain it across 3 short escalating beats "
                 "(the fact, why it's true, the wild implication).",
        "outro_line": "Follow for more space facts.",
        "weight": 30,
    },
    "top5": {
        "beats": 5, "style": "numbered", "kicker": "TOP 5",
        "sub": "COUNTING DOWN", "beat_label": "",
        "instr": "Give a TOP 5 true list related to the subject (facts, records, features). "
                 "Each item one short punchy sentence with a specific number or comparison "
                 "that makes the viewer go 'wait, really?'. Most impressive last.",
        "outro_line": "Follow for more space countdowns.",
        "weight": 15,
    },
    "facts": {
        "beats": 4, "style": "numbered", "kicker": "DID YOU KNOW?",
        "sub": "4 FACTS THAT WILL SURPRISE YOU", "beat_label": "",
        "instr": "Give EXACTLY 4 genuinely surprising, well-established facts about the subject. "
                 "Each one a short punchy sentence with a concrete detail (a number, a comparison, "
                 "something you can picture). Avoid vague words like 'fascinating' or 'unique'.",
        "outro_line": "Follow for more space facts every day.",
        "weight": 10,
    },
    "versus": {
        "beats": 4, "style": "statement", "kicker": "SPACE SHOWDOWN",
        "sub": "WHO WINS?", "beat_label": "",
        "instr": "Compare the subject with its most natural space counterpart. In 'topic' return "
                 "the matchup as 'A vs B'. Give 4 short factual comparison beats with specific "
                 "numbers (size, power, temperature, speed).",
        "outro_line": "Follow for more space showdowns.",
        "weight": 5,
    },
}


def generate_content(subject, fmt_name):
    """Generate hook + beats (say/show/query) + title for a given format. TRUE facts only."""
    fmt = FORMATS[fmt_name]
    topic = subject["topic"]
    base_q = subject["topic_query"]
    nb = fmt["beats"]
    print(f"🤖 Generating '{fmt_name}' about {topic}...")

    # Queries that are NOT space-related and would produce irrelevant footage.
    BAD_QUERIES = {"forest", "nature", "water", "mountain", "city", "abstract", "ocean",
                   "river", "sunset", "landscape", "people", "office", "tree", "field",
                   "building", "road", "sky", "clouds", "rain", "snow", "fire", "animal"}

    def _safe_query(q, fallback):
        if q.lower().strip() in BAD_QUERIES:
            return fallback
        return q

    fb_beats = [{"say": f"Picture this — you're standing right next to {topic}, and what you see defies everything you know.",
                 "show": topic, "query": base_q}]
    fb = {"topic": topic, "topic_query": base_q,
          "hook": f"Picture this — you're face to face with {topic}.",
          "beats": fb_beats,
          "title": f"What If You Could See {topic}? #Shorts"}
    if not OPENAI_API_KEY:
        return fb, fmt
    try:
        r = requests.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"},
            json={"model": "gpt-4o-mini", "messages": [
                {"role": "system", "content": (
                    "You script accurate, engaging space & science YouTube Shorts. "
                    "CRITICAL: everything must be TRUE, well-established science — never invent or exaggerate. "
                    "\n\n=== HOOK (this is the #1 priority — 60% of viewers leave in the first 2 seconds) ===\n"
                    "The hook MUST start with SOMETHING HAPPENING — an action, a scenario, a thing "
                    "the viewer can SEE in their mind's eye in under 2 seconds.\n"
                    "WINNING hooks (things that got 900+ views on this channel):\n"
                    "  - 'A robot just backflipped off a wall — and it was designed for space.'\n"
                    "  - 'Right now, 4 people are locked in a fake Mars base and can't leave for 8 months.'\n"
                    "  - 'Picture this: you're falling into a black hole, and time stops.'\n"
                    "LOSING hooks (things that got under 50 views):\n"
                    "  - 'Let's explore the science behind unblockable messages.'\n"
                    "  - 'Have you ever wondered about the mysteries of dark matter?'\n"
                    "  - 'Today we're going to look at an interesting phenomenon.'\n"
                    "RULES: Start with a person DOING something, a thing HAPPENING, or 'Picture this:' + "
                    "a vivid scene. NEVER start with: 'Imagine', 'Let's', 'Have you ever', 'Today we', "
                    "'Did you know', 'In the vast', 'Space is full of', 'Scientists have'. "
                    "The hook must contain a SPECIFIC number, name, or sensory detail.\n"
                    "\n=== PACING ===\n"
                    "Total video should be 18-25 seconds. Every 3-4 seconds there must be a NEW fact, "
                    "comparison, or visual detail — never spend more than 4 seconds on setup or explanation. "
                    "Each 'say' line should be MAX 15 words. Keep it punchy: back-to-back concrete details "
                    "so the viewer never has time to get bored.\n"
                    "END on your strongest punchline — the most surprising or extreme detail goes LAST. "
                    "Do NOT add any sign-off, call to action, or 'follow for more' line. The video should "
                    "feel like it loops — the last sentence should connect back to the opening concept.\n"
                    "\n=== TITLE (what makes someone tap) ===\n"
                    "Must be SPECIFIC + STRANGE + a thing happening. Under 60 chars. End with #Shorts.\n"
                    "WINNING titles: 'This Robot Backflips Better Than You #Shorts', "
                    "'What If You Fell Into Jupiter's Storm? #Shorts'\n"
                    "LOSING titles (BANNED patterns): anything with 'Exploring', 'Understanding', "
                    "'Mysteries', 'Wonders', 'The Role of', 'Journey', 'The Science Behind', "
                    "'Amazing Facts About', 'The Complete Story of', 'Did You Know About'. "
                    "If you catch yourself writing a title that sounds like a textbook chapter, rewrite it "
                    "as a question or action.\n"
                    f"\n=== FORMAT ===\n{fmt['instr']}\n"
                    "\nRespond ONLY with valid JSON:\n"
                    '{"topic":"...","hook":"...","title":"...","beats":[{"say":"...","show":"...","query":"..."}]}.\n'
                    "topic: the on-screen subject (keep the given subject unless the format needs a matchup).\n"
                    f"beats: EXACTLY {nb} items.\n"
                    "say = the spoken sentence (max ~18 words, concrete, with a number or comparison).\n"
                    "show = SHORT on-screen text (max ~10 words).\n"
                    "query = 1-2 word CONCRETE stock-video term that a viewer would EXPECT to see for this "
                    "specific space fact. Must be visually relevant to the SUBJECT, not generic. "
                    "Good queries: 'black hole', 'jupiter storm', 'neutron star', 'mars surface', "
                    "'astronaut floating', 'supernova explosion', 'saturn rings'. "
                    "BAD queries (NEVER use): 'forest', 'nature', 'water', 'mountain', 'city', 'abstract'. "
                    "If the subject is about a planet, the query must reference that planet or its features. "
                    "If about a star type, reference that star type. ALWAYS space-related.\n"
                    "title: specific+strange+action, under 60 chars, ending with #Shorts. "
                    "No emojis/hashtags inside say/show/hook, no URLs."
                )},
                {"role": "user", "content": f"Subject: {topic}"},
            ]},
            timeout=45,
        )
        if r.status_code == 200:
            raw = r.json()["choices"][0]["message"]["content"].strip()
            raw = re.sub(r"^```(json)?|```$", "", raw, flags=re.MULTILINE).strip()
            d = json.loads(raw)
            beats = []
            for b in d.get("beats", []):
                say = str(b.get("say", "")).strip()
                if not say:
                    continue
                beats.append({"say": say,
                              "show": str(b.get("show", say)).strip() or say,
                              "query": _safe_query(str(b.get("query", base_q)).strip() or base_q, base_q)})
            beats = beats[:nb]
            if d.get("hook") and len(beats) >= max(3, nb - 1) and d.get("title"):
                return {"topic": str(d.get("topic", topic)).strip() or topic,
                        "topic_query": base_q, "hook": d["hook"].strip(),
                        "beats": beats, "title": d["title"].strip()}, fmt
        print(f"⚠️ Script JSON off ({r.status_code}); fallback.")
    except Exception as e:
        print(f"⚠️ Script failed ({e}); fallback.")
    return fb, fmt


# ---------- Pexels footage ----------
def pexels_clip(query, out_path):
    if not PEXELS_API_KEY or not query:
        return None
    try:
        r = requests.get("https://api.pexels.com/videos/search",
                         headers={"Authorization": PEXELS_API_KEY},
                         params={"query": query, "orientation": "portrait",
                                 "per_page": 5, "size": "medium"}, timeout=25)
        if r.status_code != 200:
            print(f"   ⚠️ Pexels {query}: HTTP {r.status_code}")
            return None
        for v in r.json().get("videos", []):
            files = [f for f in v.get("video_files", [])
                     if f.get("file_type") == "video/mp4" and f.get("link")]
            if not files:
                continue
            files.sort(key=lambda f: abs((f.get("height") or 0) - 1920))
            link = files[0]["link"]
            data = requests.get(link, timeout=90)
            if data.status_code == 200 and data.content:
                with open(out_path, "wb") as fh:
                    fh.write(data.content)
                print(f"   🎬 clip for '{query}'")
                return out_path
    except Exception as e:
        print(f"   ⚠️ Pexels {query}: {e}")
    return None


# ---------- Overlays (transparent text layers) ----------
def _fit_font(draw, text, maxw, start, min_size=44):
    """Largest font (from start size) that fits text on ONE line within maxw."""
    size = start
    while size > min_size:
        f = _font(size)
        if draw.textlength(text, font=f) <= maxw:
            return f
        size -= 4
    return _font(min_size)


def make_hook_overlay(topic, path, kicker="DID YOU KNOW?", subtitle=None):
    """Hook overlay: NO text card, NO brand — just a transparent layer.
    The opening frame is pure subject footage with motion; the voiceover
    carries the hook. This is the #1 retention fix: first frame = subject."""
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ov.save(path)
    return path


def make_caption_overlay(text, path):
    """Bottom-positioned subtitle caption — no brand, no number badge, no center card.
    Just clean white text at the bottom with a soft gradient scrim behind it.
    This looks like native YouTube captions, not an automated template."""
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    # Bottom scrim: gradient from transparent to semi-dark (lower 35%)
    scrim_start = int(H * 0.65)
    scrim_h = H - scrim_start
    scrim = Image.new("RGBA", (1, scrim_h))
    for sy in range(scrim_h):
        a = int(160 * (sy / scrim_h))
        scrim.putpixel((0, sy), (0, 0, 0, a))
    scrim = scrim.resize((W, scrim_h))
    ov.paste(scrim, (0, scrim_start), scrim)
    draw = ImageDraw.Draw(ov)
    maxw = W - 120
    tf = _font(72)
    lines = _wrap(draw, text, tf, maxw)
    if len(lines) > 4:
        tf = _font(58)
        lines = _wrap(draw, text, tf, maxw)
    # Position text above the very bottom (safe zone for YouTube controls)
    total_h = (tf.size + 14) * len(lines)
    y = H - 280 - total_h
    for ln in lines:
        lw = draw.textlength(ln, font=tf)
        _shadow_text(draw, ((W - lw) / 2, y), ln, tf, WHITE)
        y += tf.size + 14
    ov.save(path)
    return path


def make_fact_overlay(n, total, fact, path, accent):
    """Redirects to subtitle-style caption — no center card, no brand."""
    return make_caption_overlay(fact, path)


def make_statement_overlay(label, text, path, n=None, total=None):
    """Redirects to subtitle-style caption — no center card, no brand."""
    return make_caption_overlay(text, path)


def make_outro_overlay(path):
    """Clean outro — no brand watermark. Just 'Follow for more' centered."""
    ov = _scrim()
    draw = ImageDraw.Draw(ov)
    bf = _font(110)
    sf = _font(46)
    block = bf.size + 50 + sf.size
    y = (H - block) // 2
    y = _center_shadow(draw, y, "FOLLOW FOR MORE", bf, WHITE, W - 120)
    y += 34
    sub = "SPACE FACTS EVERY DAY"
    sw = draw.textlength(sub, font=sf)
    _shadow_text(draw, ((W - sw) / 2, y), sub, sf, YELLOW)
    ov.save(path)
    return path


# ---------- Voice ----------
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
    print(f"✅ Narration {sum(card_durations):.1f}s")
    return VOICE_OUT, card_durations


# ---------- Build one clip: footage (or gradient) + text overlay ----------
def build_clip(bg_video, gradient_png, overlay_png, duration, out_path, zoom_in=True):
    if bg_video and os.path.exists(bg_video) and bg_video.lower().endswith((".jpg", ".jpeg", ".png")):
        cmd = yx.ken_burns_cmd(bg_video, overlay_png, duration, out_path, W, H, FPS, zoom_in)
    elif bg_video and os.path.exists(bg_video):
        vf = ("[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
              "crop=1080:1920,setsar=1,eq=brightness=-0.06[bg];"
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
def upload_to_youtube(video_path, title, description, topic="Space", fmt_name=""):
    """Upload the Short. Returns the video id, or None on failure."""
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
        tags = yx.build_tags(topic, ["shorts", "space shorts", "did you know"])
        req = yt.videos().insert(
            part="snippet,status",
            body={"snippet": {"title": title[:100], "description": description[:4900],
                              "categoryId": "27",  # Education
                              "tags": tags},
                  "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False}},
            media_body=media)
        resp = req.execute()
        vid = resp["id"]
        print(f"✅ Uploaded: https://youtu.be/{vid}")
        yx.add_to_playlist(yt, vid, yx.playlist_for(f"{topic} {title}", what_if=(fmt_name == "whatif")))
        return vid
    except Exception as e:
        print(f"❌ Upload failed: {e}")
        return None


# ---------- Main ----------
def main():
    import random
    print("🚀 TopSpaceTales — Space & Science Shorts")
    print(f"⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    os.makedirs(CARD_DIR, exist_ok=True)
    os.makedirs(CLIP_DIR, exist_ok=True)

    posted, sha = load_posted()
    posted_keys = set(posted)

    # ElevenLabs budget: Shorts use the dramatic voice only until the monthly
    # Shorts cap is reached; then they fall back to the free voice.
    global _el_run_enabled
    usage = load_usage()
    if ELEVENLABS_API_KEY and usage.get("short", 0) < SHORTS_EL_CAP:
        _el_run_enabled = True
        print(f"🎙️ ElevenLabs ON for this Short (Shorts used {usage['short']}/{SHORTS_EL_CAP} chars this month)")
    else:
        _el_run_enabled = False
        if ELEVENLABS_API_KEY:
            print(f"🎙️ Shorts ElevenLabs budget spent ({usage['short']}/{SHORTS_EL_CAP}) — using free voice")

    subject = pick_topic(posted_keys)
    fmt_name = random.choices(
        list(FORMATS.keys()),
        weights=[FORMATS[f]["weight"] for f in FORMATS],
        k=1,
    )[0]
    print(f"🎞️ Format: {fmt_name}")

    data, fmt = generate_content(subject, fmt_name)
    topic = data["topic"]
    hook = data["hook"]
    beats = data["beats"]

    # No outro — video ends on the last beat's punchline (kills retention drop)
    segments = [hook] + [b["say"] for b in beats]
    voice, durations = build_narration(segments)

    # Build clips: hook + beat cards (numbered or statement) + outro
    clips = []
    total = len(beats)
    used_nasa = set()

    # hook
    hook_ov = os.path.join(CARD_DIR, "hook.png")
    make_hook_overlay(topic, hook_ov, kicker=fmt["kicker"], subtitle=fmt["sub"])
    hook_grad = os.path.join(CARD_DIR, "hook_grad.png")
    _vgrad_rgb(*PALETTE[0]).save(hook_grad)
    # Hook keeps motion footage (first frame must move), real NASA still as backup.
    hook_bg = pexels_clip(yx.safe_query(data.get("topic_query"), "galaxy"), os.path.join(CLIP_DIR, "hook.mp4")) \
        or yx.nasa_image(data.get("topic_query", "space"), os.path.join(CLIP_DIR, "hook.jpg"), used_nasa) \
        or pexels_clip("space", os.path.join(CLIP_DIR, "hook.mp4"))
    clips.append(build_clip(hook_bg, hook_grad, hook_ov, durations[0], "clip_0.mp4"))

    # beats
    for i, b in enumerate(beats):
        color = PALETTE[(i + 1) % len(PALETTE)]
        ov = os.path.join(CARD_DIR, f"beat_{i}.png")
        if fmt["style"] == "numbered":
            make_fact_overlay(i + 1, total, b["show"], ov, color[0])
        else:
            make_statement_overlay(fmt["beat_label"], b["show"], ov, n=i + 1, total=total)
        grad = os.path.join(CARD_DIR, f"beat_{i}_grad.png")
        _vgrad_rgb(color[0], color[1]).save(grad)
        # Real NASA imagery first (always on-topic), then Pexels motion footage.
        bg = yx.nasa_image(b["query"], os.path.join(CLIP_DIR, f"beat_{i}.jpg"), used_nasa) \
            or pexels_clip(b["query"], os.path.join(CLIP_DIR, f"beat_{i}.mp4")) \
            or yx.nasa_image(data.get("topic_query", "space"), os.path.join(CLIP_DIR, f"beat_{i}.jpg"), used_nasa) \
            or pexels_clip("space", os.path.join(CLIP_DIR, f"beat_{i}.mp4"))
        clips.append(build_clip(bg, grad, ov, durations[1 + i], f"clip_{1 + i}.mp4", zoom_in=(i % 2 == 0)))

    # No outro clip — video ends on the last beat for clean looping

    assemble(clips, voice, VIDEO_OUT)

    topic_tag = "#" + re.sub(r"[^A-Za-z0-9]", "", topic)
    facts = "\n".join(f"• {b['say']}" for b in beats)
    description = (f"{hook}\n\n{facts}\n\n"
                   f"Subscribe to @{yx.CHANNEL_NAME} for a new space story every day.\n"
                   f"Images: NASA (public domain) / Pexels.\n\n"
                   f"#Shorts {topic_tag} #space #astronomy #spacefacts")
    ok = upload_to_youtube(VIDEO_OUT, data["title"], description, topic, fmt_name)

    if ok:
        posted.append(subject["key"])
        save_posted(posted, sha)

    # Record any ElevenLabs characters spent this run.
    if _el_chars > 0:
        usage["short"] = usage.get("short", 0) + _el_chars
        save_usage(usage)
        print(f"🧾 ElevenLabs: +{_el_chars} chars (Shorts total {usage['short']}/{SHORTS_EL_CAP})")


if __name__ == "__main__":
    main()
