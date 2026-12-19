# SceneSmith

SceneSmith turns footage you own or have permission to edit into vertical short-form videos.

## Current MVP
- Upload a video file
- Analyze sampled frames and draft narration with OpenAI
- Generate voice audio with ElevenLabs
- Render a 9:16 MP4 using FFmpeg

## Requirements
- Python 3.11+
- FFmpeg installed and available on PATH
- OpenAI API key
- ElevenLabs API key and voice ID

## Run locally
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Add your API keys to .env
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Open http://localhost:8000.

Only upload footage you own or are licensed to use. This starter does not download third-party videos or bypass access controls.

## Known MVP limitation
The model analyzes sampled frames, so scene timing and the crop may need refinement. Subtitles and a full timeline editor are planned for the next iteration.
