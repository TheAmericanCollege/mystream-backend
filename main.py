import asyncio
import html
import re

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import httpx
import yt_dlp

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SAAVN_BASES = [
    "https://jiosaavn-api-6nhf.onrender.com/api",
]

def _pick_best_audio_url(song: dict) -> str:
    urls = song.get("downloadUrl") or []
    if isinstance(urls, list) and urls:
        for item in reversed(urls):
            url = item.get("url") or item.get("link")
            if url:
                return url
    return ""

def _pick_best_image(song: dict) -> str:
    imgs = song.get("image") or []
    if isinstance(imgs, list) and imgs:
        last = imgs[-1]
        return last.get("url") or last.get("link") or ""
    return ""

def _normalize_saavn_songs(raw_songs: list) -> list:
    out = []
    for s in raw_songs:
        audio_url = _pick_best_audio_url(s)
        if not audio_url:
            continue
        artists = ""
        a_obj = s.get("artists") or {}
        if isinstance(a_obj, dict):
            primary = a_obj.get("primary") or []
            artists = ", ".join(a.get("name", "") for a in primary if a.get("name"))
        if not artists:
            artists = s.get("primaryArtists") or "JioSaavn"

        out.append({
            "album": (s.get("album") or {}).get("name") or "",
            "id": str(s.get("id", "")),
            "title": s.get("name") or s.get("title") or "Unknown Track",
            "artist": artists,
            "duration": s.get("duration") or 0,
            "thumbnail": _pick_best_image(s),
            "stream_url": audio_url,
        })
    return out

def _clean_query(q: str):
    page = 0
    m = re.search(r"\s+part (\d+)$", q)
    if m:
        page, q = int(m.group(1)) - 1, q[:m.start()]
    words = [w for w in q.split() if w.lower() not in ("movie", "film", "song", "songs", "hit", "hits")]
    rest = [w for w in words if w.lower() != "tamil"]
    if rest and [w.lower() for w in rest] != ["latest"]:
        words = rest
    return " ".join(words) or q, page


def _simple(text: str) -> str:
    text = re.split(r"[(\[]| - ", html.unescape(text or ""))[0]
    return re.sub(r"[^a-z0-9]", "", text.lower())


async def _get_data(client, url, params):
    for _ in range(2):  # free server thoongi irundha innoru thadava
        try:
            r = await client.get(url, params=params)
            if r.status_code == 200:
                return r.json().get("data") or {}
        except httpx.HTTPError:
            pass
    return None


async def _movie_songs(client, base, name):
    found = await _get_data(client, f"{base}/search/albums", {"query": name, "limit": 20})
    for album in (found or {}).get("results") or []:
        if album.get("language") == "tamil" and _simple(album.get("name")) == _simple(name):
            full = await _get_data(client, f"{base}/albums", {"id": album.get("id")})
            return (full or {}).get("songs") or []
    return []


@app.get("/search")
async def search_songs(q: str):
    name, page = _clean_query(q)
    async with httpx.AsyncClient(timeout=30.0) as client:
        for base in SAAVN_BASES:
            # Movie per-na andha album songs mudhalla
            album = await _movie_songs(client, base, name) if page == 0 and _simple(name) else []
            data = await _get_data(client, f"{base}/search/songs", {"query": name, "limit": 30, "page": page})
            found = (data or {}).get("results") or []
            tamil = [x for x in found if x.get("language") == "tamil"]
            raw = album if len(album) >= 3 else album + (tamil or found)
            songs = list({x["id"]: x for x in _normalize_saavn_songs(raw)}.values())
            if songs:
                return {"songs": songs}
            if data is not None:
                return {"songs": []}
    raise HTTPException(status_code=502, detail="JioSaavn search unavailable right now")


def _title_queries(title: str):
    # YouTube title-la irukkura extra words-a eduthutu 2 vidhama thedum
    first = re.split(r"\|", title)[0]
    first = re.sub(r"[(\[].*?[)\]]", " ", first)
    first = re.sub(r"(?i)\b(official|music|video|lyrics?|lyrical|full|songs?|audio|hd|4k|tamil)\b", " ", first)
    parts = [" ".join(p.split()) for p in re.split(r" [-–:] |: ", first)]
    parts = [p for p in parts if p]
    queries = [" ".join(parts[:2])] + ([max(parts, key=len)] if parts else [])
    return list(dict.fromkeys(q for q in queries if q))


@app.get("/playlist")
async def import_yt_playlist_and_match(url: str):
    ydl_opts = {"quiet": True, "extract_flat": True, "skip_download": True}
    titles = []
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            for e in info.get("entries", []) or []:
                t = e.get("title")
                if t and t.lower() not in ("[private video]", "[deleted video]"):
                    titles.append(t)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"YT playlist read failed: {e}")

    sem = asyncio.Semaphore(4)  # free server-ku orey neram 4 thaan

    async def match(client, title):
        async with sem:
            for query in _title_queries(title):
                data = await _get_data(client, f"{SAAVN_BASES[0]}/search/songs", {"query": query, "limit": 1})
                songs = _normalize_saavn_songs((data or {}).get("results") or [])
                if songs:
                    return songs[0]

    async with httpx.AsyncClient(timeout=30.0) as client:
        found = await asyncio.gather(*(match(client, t) for t in titles[:50]))
    matched = list({x["id"]: x for x in found if x}.values())

    return {"title": info.get("title", "Imported Playlist"), "songs": matched}
