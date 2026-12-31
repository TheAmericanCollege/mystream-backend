import subprocess
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
import yt_dlp

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/search")
def search_songs(q: str):
    ydl_opts = {"quiet": True, "extract_flat": True}
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(f"ytsearch10:{q}", download=False)
        songs = [
            {
                "id": e.get("id"),
                "title": e.get("title"),
                "duration": e.get("duration"),
                "thumbnail": f"https://img.youtube.com/vi/{e.get('id')}/hqdefault.jpg",
            }
            for e in info.get("entries", [])
            if e.get("id")
        ]
        return {"songs": songs}

@app.get("/playlist")
def get_playlist(url: str):
    ydl_opts = {"quiet": True, "extract_flat": True}
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            songs = [
                {
                    "id": e.get("id"),
                    "title": e.get("title"),
                    "duration": e.get("duration"),
                    "thumbnail": f"https://img.youtube.com/vi/{e.get('id')}/hqdefault.jpg",
                }
                for e in info.get("entries", [])
                if e.get("id")
            ]
            return {"title": info.get("title", "My Playlist"), "songs": songs}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.get("/stream")
def stream_audio(video_id: str):
    url = f"https://www.youtube.com/watch?v={video_id}"
    cmd = [
        "yt-dlp",
        "-f", "bestaudio[ext=m4a]/bestaudio/best",
        "--no-playlist",
        "--no-warnings",
        "-o", "-",
        url,
    ]
    process = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    first_chunk = process.stdout.read(4096)
    if not first_chunk:
        err_text = process.stderr.read().decode("utf-8", errors="ignore")[-400:]
        process.terminate()
        raise HTTPException(status_code=502, detail=f"Stream failed: {err_text}")

    def audio_generator():
        try:
            yield first_chunk
            while True:
                chunk = process.stdout.read(65536)
                if not chunk:
                    break
                yield chunk
        finally:
            process.stdout.close()
            if process.stderr:
                process.stderr.close()
            process.terminate()

    return StreamingResponse(
        audio_generator(),
        media_type="application/octet-stream",
        headers={"Cache-Control": "no-store"},
    )
