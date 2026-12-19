from __future__ import annotations

import base64
import json
import os
import subprocess
import uuid
from pathlib import Path

import requests
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from openai import OpenAI

load_dotenv()
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
UPLOADS, OUTPUTS, WEB = DATA / "uploads", DATA / "outputs", ROOT / "web"
for folder in (UPLOADS, OUTPUTS):
    folder.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="SceneSmith")
app.mount("/static", StaticFiles(directory=str(WEB)), name="static")


@app.get("/", response_class=HTMLResponse)
def home():
    return (WEB / "index.html").read_text(encoding="utf-8")


@app.get("/health")
def health():
    return {"ok": True, "service": "SceneSmith"}


def env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise HTTPException(500, f"Missing {name}. Add it to .env.")
    return value


def make_plan(source: Path, direction: str) -> dict:
    client = OpenAI(api_key=env("OPENAI_API_KEY"))
    frames_dir = source.parent / f"{source.stem}_frames"
    frames_dir.mkdir(exist_ok=True)
    subprocess.run([
        "ffmpeg", "-y", "-i", str(source), "-vf", "fps=1/8,scale=768:-1",
        "-frames:v", "12", str(frames_dir / "frame-%02d.jpg")
    ], check=True, capture_output=True)
    content = [{
        "type": "input_text",
        "text": (
            "Analyze these sampled video frames in order. Return JSON only with keys "
            "title, narration, scenes. scenes is an array of objects with start, end, "
            "visual_note. Use approximate seconds and only describe visible content. "
            "Write concise narration for a vertical short. Direction: " + direction
        )
    }]
    for frame in sorted(frames_dir.glob("*.jpg")):
        encoded = base64.b64encode(frame.read_bytes()).decode("ascii")
        content.append({"type": "input_image", "image_url": f"data:image/jpeg;base64,{encoded}"})
    response = client.responses.create(
        model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
        input=[{"role": "user", "content": content}],
    )
    try:
        return json.loads(response.output_text)
    except json.JSONDecodeError:
        raise HTTPException(502, "AI returned an invalid edit plan.")


def make_voice(text: str, output: Path):
    response = requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{env('ELEVENLABS_VOICE_ID')}",
        headers={"xi-api-key": env("ELEVENLABS_API_KEY"), "Content-Type": "application/json"},
        json={"text": text, "model_id": "eleven_multilingual_v2"},
        timeout=180,
    )
    if not response.ok:
        raise HTTPException(502, "ElevenLabs error: " + response.text[:400])
    output.write_bytes(response.content)


def render(source: Path, voice: Path, output: Path):
    command = [
        "ffmpeg", "-y", "-i", str(source), "-i", str(voice),
        "-filter_complex",
        "[0:v]split=2[bg][fg];[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=28:2[blur];[fg]scale=1080:1500:force_original_aspect_ratio=decrease[front];[blur][front]overlay=(W-w)/2:(H-h)/2,setsar=1[v]",
        "-map", "[v]", "-map", "1:a:0", "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "23", "-c:a", "aac", "-shortest", "-movflags", "+faststart", str(output)
    ]
    subprocess.run(command, check=True, capture_output=True)


@app.post("/create")
async def create(video: UploadFile = File(...), direction: str = Form("Create an engaging vertical short.")):
    if not video.filename:
        raise HTTPException(400, "Choose a video first.")
    job = uuid.uuid4().hex[:10]
    source = UPLOADS / f"{job}{Path(video.filename).suffix.lower() or '.mp4'}"
    source.write_bytes(await video.read())
    voice, output = OUTPUTS / f"{job}.mp3", OUTPUTS / f"{job}.mp4"
    try:
        plan = make_plan(source, direction)
        narration = str(plan.get("narration", "")).strip()
        if not narration:
            raise HTTPException(502, "AI plan did not include narration.")
        make_voice(narration, voice)
        render(source, voice, output)
        return {"job_id": job, "title": plan.get("title", "Your short"),
                "plan": plan, "video_url": f"/download/{job}"}
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or b"").decode("utf-8", "ignore")[-1000:]
        raise HTTPException(500, "FFmpeg failed: " + detail)
    finally:
        source.unlink(missing_ok=True)


@app.get("/download/{job}")
def download(job: str):
    if len(job) != 10 or not job.isalnum():
        raise HTTPException(400, "Invalid job ID.")
    path = OUTPUTS / f"{job}.mp4"
    if not path.exists():
        raise HTTPException(404, "Video not found.")
    return FileResponse(path, media_type="video/mp4", filename="scenesmith-short.mp4")
