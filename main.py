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
    cmd = ["yt-dlp", "-f", "bestaudio/best", "-o", "-", "--quiet", url]
    process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def audio_generator():
        try:
            while True:
                chunk = process.stdout.read(65536)
                if not chunk:
                    break
                yield chunk
        finally:
            process.stdout.close()
            process.terminate()

    return StreamingResponse(audio_generator(), media_type="audio/webm")
