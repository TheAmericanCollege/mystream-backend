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
    "https://saavn.dev/api",
    "https://jiosaavn-api-privatecvc2.vercel.app",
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
            "id": str(s.get("id", "")),
            "title": s.get("name") or s.get("title") or "Unknown Track",
            "artist": artists,
            "duration": s.get("duration") or 0,
            "thumbnail": _pick_best_image(s),
            "stream_url": audio_url,
        })
    return out

@app.get("/search")
async def search_songs(q: str):
    async with httpx.AsyncClient(timeout=20.0) as client:
        for base in SAAVN_BASES:
            try:
                if "saavn.dev" in base:
                    r = await client.get(f"{base}/search/songs", params={"query": q, "limit": 15})
                else:
                    r = await client.get(f"{base}/search/songs", params={"query": q})
                if r.status_code != 200:
                    continue
                payload = r.json()
                data = payload.get("data") or {}
                results = data.get("results") if isinstance(data, dict) else payload.get("results")
                songs = _normalize_saavn_songs(results or [])
                if songs:
                    return {"songs": songs}
            except Exception:
                continue
    raise HTTPException(status_code=502, detail="JioSaavn search unavailable right now")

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

    matched = []
    async with httpx.AsyncClient(timeout=15.0) as client:
        for title in titles[:20]:
            clean_q = title.split("|")[0].split("(")[0].strip()
            for base in SAAVN_BASES:
                try:
                    r = await client.get(f"{base}/search/songs", params={"query": clean_q, "limit": 1})
                    if r.status_code == 200:
                        data = r.json().get("data") or {}
                        results = data.get("results") or []
                        songs = _normalize_saavn_songs(results)
                        if songs:
                            matched.append(songs[0])
                            break
                except Exception:
                    continue

    return {"title": info.get("title", "Imported Playlist"), "songs": matched}
