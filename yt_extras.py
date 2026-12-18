"""
Shared growth helpers for the TopSpaceTales Shorts + long-form builders.

- Topic picking: curated/proven subjects first, only a small share of news
  headlines, and only headlines about subjects with broad appeal.
- Real space footage: NASA Image Library (free, no key) with a slow Ken Burns
  zoom, so visuals always match the subject. Pexels stays as the fallback.
- Thumbnails: bold 1280x720 thumbnail from a real NASA image + 2-4 big words.
- YouTube extras: custom thumbnail upload and auto-adding to topic playlists.
  Both are best-effort: a failure is logged and never blocks the upload.
"""

import os
import re
import random
import subprocess

import requests
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

CHANNEL_NAME = "TopSpaceTales"

# Share of runs allowed to use a news headline instead of the curated pool.
NEWS_SHARE = 0.25

# A headline is only used when it is about something a general audience
# already cares about. Niche lab physics ("magnetism inside atoms") is skipped.
BROAD_TERMS = [
    "black hole", "mars", "moon", "jupiter", "saturn", "venus", "mercury", "neptune",
    "uranus", "pluto", "sun", "solar", "asteroid", "comet", "meteor", "galaxy",
    "milky way", "supernova", "nasa", "astronaut", "alien", "life", "planet", "webb",
    "hubble", "spacex", "starship", "artemis", "eclipse", "aurora", "europa", "titan",
    "enceladus", "neutron star", "universe", "big bang", "earth", "rocket", "iss",
    "space station", "telescope", "exoplanet", "voyager", "dark matter",
]

# Stock-search terms that always produce off-topic footage.
BAD_QUERIES = {"forest", "nature", "water", "mountain", "city", "abstract", "ocean",
               "river", "sunset", "landscape", "people", "office", "tree", "field",
               "building", "road", "sky", "clouds", "rain", "snow", "fire", "animal",
               "farm", "farming", "food", "potato", "man", "woman", "person", "business"}

# NASA library photos that are not space visuals (press events, portraits...).
_NASA_SKIP = ("briefing", "conference", "portrait", "meeting", "ceremony", "visit",
              "award", "headquarters", "interview", "panel", "speaks", "talks", "event",
              "reception", "town hall", "testimony", "employee")

# Playlist title -> words that put a video in it. First match wins.
PLAYLISTS = [
    ("Black Holes & Dead Stars", ["black hole", "neutron", "pulsar", "magnetar", "white dwarf"]),
    ("Mars", ["mars", "martian", "perseverance", "curiosity", "olympus"]),
    ("The Moon", ["moon", "lunar", "artemis", "apollo"]),
    ("Stars & Supernovas", ["star", "supernova", "sun", "solar", "nebula"]),
    ("Planets & Moons", ["jupiter", "saturn", "neptune", "uranus", "venus", "mercury",
                         "pluto", "titan", "europa", "enceladus", "io ", "planet"]),
    ("Galaxies & the Universe", ["galaxy", "andromeda", "milky way", "universe",
                                 "big bang", "dark matter", "cosmic"]),
    ("Astronauts & Missions", ["astronaut", "iss", "space station", "rocket", "nasa",
                               "spacex", "voyager", "webb", "hubble", "mission", "robot"]),
]
WHAT_IF_PLAYLIST = "What If...? Space Scenarios"


# ---------- Topic picking ----------
def is_broad_headline(headline):
    t = " " + headline.lower() + " "
    return any(term in t for term in BROAD_TERMS)


def choose_topic(trending_fn, curated_fn, posted_keys, news_share=NEWS_SHARE):
    """Curated/proven subjects by default; a news headline only some of the time."""
    if random.random() < news_share:
        t = trending_fn(posted_keys)
        if t:
            return t
    return curated_fn(posted_keys)


def safe_query(q, fallback):
    q = (q or "").strip()
    if not q or q.lower() in BAD_QUERIES:
        return fallback
    return q


# ---------- Fonts ----------
def font(size):
    for p in ("oswald.ttf", "Oswald.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "impact.ttf", "arialbd.ttf"):
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            continue
    return ImageFont.load_default()


# ---------- NASA Image Library ----------
def _query_words(query):
    return [w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) > 2]


def nasa_image(query, out_path, used=None, min_width=1200):
    """Download a real NASA image that matches `query`. Returns the path or None.
    `used` is a set of NASA ids already used in this video (to avoid repeats)."""
    used = used if used is not None else set()
    words = _query_words(query)
    if not words:
        return None
    try:
        r = requests.get("https://images-api.nasa.gov/search",
                         params={"q": query, "media_type": "image"}, timeout=25)
        if r.status_code != 200:
            return None
        items = r.json().get("collection", {}).get("items", [])[:40]
    except Exception as e:
        print(f"   ⚠️ NASA '{query}': {e}")
        return None

    picks = []
    for it in items:
        d = (it.get("data") or [{}])[0]
        nid = d.get("nasa_id", "")
        title = (d.get("title") or "").lower()
        kws = " ".join(d.get("keywords") or []).lower()
        text = title + " " + kws + " " + (d.get("description") or "")[:300].lower()
        if not nid or nid in used:
            continue
        if any(s in title for s in _NASA_SKIP):
            continue
        # every query word must appear in the title/keywords/description
        if not all(w in text for w in words):
            continue
        picks.append((nid, it.get("href")))
    head = picks[:10]
    random.shuffle(head)  # some variety, but stay with the most relevant
    for nid, manifest in head:
        try:
            files = requests.get(manifest, timeout=25).json()
            jpgs = [f for f in files if f.lower().endswith((".jpg", ".jpeg", ".png"))]
            pref = [f for f in jpgs if "~large" in f] + [f for f in jpgs if "~orig" in f]
            for url in pref:
                url = url.replace("http://", "https://")
                img = requests.get(url, timeout=60)
                if img.status_code != 200:
                    continue
                with open(out_path, "wb") as fh:
                    fh.write(img.content)
                with Image.open(out_path) as im:
                    if im.width < min_width:
                        continue
                used.add(nid)
                print(f"   🛰️ NASA image for '{query}': {nid}")
                return out_path
        except Exception:
            continue
    return None


def ken_burns_cmd(image_path, overlay_png, duration, out_path, w, h, fps=30, zoom_in=True):
    """FFmpeg command: slow zoom over a still image + transparent text overlay."""
    frames = max(int(round(duration * fps)), 1)
    step = 0.15 / frames  # zoom 1.00 -> 1.15 over the clip
    z = f"1+{step:.6f}*on" if zoom_in else f"1.15-{step:.6f}*on"
    sw, sh = int(w * 1.5), int(h * 1.5)
    vf = (f"[0:v]format=rgb24,scale={sw}:{sh}:force_original_aspect_ratio=increase,crop={sw}:{sh},setsar=1,"
          f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps={fps},"
          f"eq=brightness=-0.05[bg];[bg][1:v]overlay=0:0,scale=out_range=tv,format=yuv420p[v]")
    return ["ffmpeg", "-y", "-i", image_path, "-i", overlay_png, "-filter_complex", vf,
            "-map", "[v]", "-an", "-r", str(fps), "-frames:v", str(frames), "-pix_fmt", "yuv420p",
            "-preset", "veryfast", out_path]


# ---------- Thumbnails ----------
def _outlined(draw, xy, text, fnt, fill, stroke=10):
    draw.text(xy, text, font=fnt, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0))


def make_thumbnail(text, out_path, bg_image=None, w=1280, h=720):
    """Bold YouTube thumbnail: real space image, darkened left side, 2-4 huge words."""
    if bg_image and os.path.exists(bg_image):
        bg = Image.open(bg_image).convert("RGB")
        scale = max(w / bg.width, h / bg.height)
        bg = bg.resize((int(bg.width * scale) + 1, int(bg.height * scale) + 1), Image.LANCZOS)
        left, top = (bg.width - w) // 2, (bg.height - h) // 2
        bg = bg.crop((left, top, left + w, top + h))
        bg = ImageEnhance.Contrast(bg).enhance(1.25)
        bg = ImageEnhance.Color(bg).enhance(1.3)
    else:
        bg = Image.new("RGB", (w, h), (12, 10, 40))
    # dark gradient on the left so the words pop
    shade = Image.new("L", (w, 1))
    for x in range(w):
        shade.putpixel((x, 0), int(200 * max(0.0, 1 - x / (w * 0.75))))
    black = Image.new("RGB", (w, h), (0, 0, 0))
    bg = Image.composite(black, bg, shade.resize((w, h)))

    draw = ImageDraw.Draw(bg)
    words = (text or "").upper().split()[:5]
    # split into at most 3 lines, balanced
    lines, n = [], len(words)
    if n <= 2:
        lines = words if n == 2 else [" ".join(words)]
    else:
        k = (n + 1) // 2 if n <= 4 else 2
        lines = [" ".join(words[:k]), " ".join(words[k:])]
    maxw = int(w * 0.62)
    size = 190
    while size > 60:
        f = font(size)
        if all(draw.textlength(ln, font=f) <= maxw for ln in lines) and \
                (size + 10) * len(lines) <= h * 0.8:
            break
        size -= 6
    f = font(size)
    y = (h - (size + 10) * len(lines)) // 2
    colors = [(255, 255, 255), (255, 214, 0)]
    for i, ln in enumerate(lines):
        _outlined(draw, (60, y), ln, f, colors[i % 2])
        y += size + 10
    bg.save(out_path, "JPEG", quality=90)
    return out_path


# ---------- YouTube ----------
def build_tags(topic, extra=()):
    base = [topic, f"{topic} explained", "space", "astronomy", "space facts", "universe",
            "science", "nasa", "space documentary", CHANNEL_NAME]
    out, seen, total = [], set(), 0
    for t in list(extra) + base:
        t = re.sub(r"[<>\"]", "", str(t)).strip()
        if not t or t.lower() in seen or total + len(t) > 450:
            continue
        seen.add(t.lower())
        out.append(t)
        total += len(t) + 1
    return out


def set_thumbnail(yt, video_id, path):
    try:
        from googleapiclient.http import MediaFileUpload
        yt.thumbnails().set(videoId=video_id,
                            media_body=MediaFileUpload(path, mimetype="image/jpeg")).execute()
        print("🖼️ Custom thumbnail set")
    except Exception as e:
        print(f"⚠️ Thumbnail not set ({str(e)[:160]}). The channel must be phone-verified "
              f"at youtube.com/verify for custom thumbnails.")


def playlist_for(text, what_if=False):
    if what_if:
        return WHAT_IF_PLAYLIST
    t = " " + text.lower() + " "
    for title, words in PLAYLISTS:
        if any(w in t for w in words):
            return title
    return None


def add_to_playlist(yt, video_id, playlist_title):
    """Find (or create) the playlist by title and add the video. Needs the
    'youtube' OAuth scope; with an upload-only token it just logs a hint."""
    if not playlist_title:
        return
    try:
        pid, token = None, None
        while True:
            resp = yt.playlists().list(part="snippet", mine=True, maxResults=50,
                                       pageToken=token).execute()
            for p in resp.get("items", []):
                if p["snippet"]["title"].strip().lower() == playlist_title.lower():
                    pid = p["id"]
                    break
            token = resp.get("nextPageToken")
            if pid or not token:
                break
        if not pid:
            pid = yt.playlists().insert(part="snippet,status", body={
                "snippet": {"title": playlist_title,
                            "description": f"{playlist_title} — space stories from {CHANNEL_NAME}."},
                "status": {"privacyStatus": "public"}}).execute()["id"]
            print(f"📂 Created playlist: {playlist_title}")
        yt.playlistItems().insert(part="snippet", body={"snippet": {
            "playlistId": pid, "resourceId": {"kind": "youtube#video", "videoId": video_id}}}).execute()
        print(f"📂 Added to playlist: {playlist_title}")
    except Exception as e:
        print(f"⚠️ Playlist skipped ({str(e)[:160]}). Re-run get_token.py to grant the "
              f"'youtube' scope and update YOUTUBE_REFRESH_TOKEN.")
