# VideoMind AI

Goal-driven video learning engine. It ingests one or more videos (YouTube URLs or local uploads), reads frames, scene changes, OCR, captions/audio and transcript, reconstructs visible source code, and writes a structured learning report plus derived artifacts (for example a runnable Python recreation of a trading strategy taught in the video).

Portable by design: env-driven config, CLI + HTTP API, optional Docker image, no machine-specific paths.

## What it does
- **Ingest**: YouTube download (yt-dlp with captions) or local upload; uniform frames, scene-change frames, changed-frame selection, local Tesseract OCR.
- **Transcript/audio**: VTT/SRT captions or YouTube auto-captions; optional local audio transcription via `faster-whisper` when captions are missing.
- **Vision pass**: one model call per frame batch returns exact code observations **and** scene notes (what happens, on-screen text, concepts, actions).
- **Goal-driven synthesis**: combines transcript + scene notes + OCR/code inventory into a learning report: summary, timeline, concepts, steps, rules/parameters, answers to the goal, open questions, and derived artifacts.
- **Multi-video**: pass several URLs/files in one job; evidence is merged and synthesized together.
- **Outputs**: reconstructed source files, `VIDEOMIND_ANALYSIS_REPORT.md/json`, `VIDEOMIND_MANIFEST.json`, derived artifacts under `derived/`, and a ZIP archive.
- **Workspace hygiene**: per-job temp workdir (frames, OCR, caches, downloaded video) is deleted automatically after the job; `DELETE /api/jobs/{id}` removes job records and outputs when done.

## Requirements
- Python 3.11+
- FFmpeg and FFprobe on PATH
- Tesseract OCR on PATH
- Coarena API key (or any OpenAI-compatible endpoint via `AI_BASE_URL`)
- Optional: `faster-whisper` for audio transcription when captions are absent

## Quick start (Windows)
```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\run-windows.ps1
```
Set `AI_API_KEY` in the generated `.env`, rerun the launcher, then open http://127.0.0.1:8000.

## CLI (headless, no server)
```powershell
.\.venv\Scripts\python.exe -m app.cli "https://youtu.be/VIDEO_ID" --goal "Learn the trading strategy and recreate it as a runnable Python strategy with all rules and parameters"
```
Multiple sources and local files work too:
```powershell
.\.venv\Scripts\python.exe -m app.cli part1.mp4 part2.mp4 --goal "Build the complete strategy spec" --out out\project
```

## HTTP API
- `GET /api/health`, `GET /api/capabilities`
- `POST /api/analyze` (multipart): `youtube_url` (one or more URLs separated by newlines/spaces) **or** `videos` upload(s), `goal`, `cloud_consent=true`, optional `subtitles`, `start_time_seconds`, `end_time_seconds`
- `GET /api/jobs/{job_id}` — status/progress
- `GET /jobs/{job_id}/result` — summary JSON
- `GET /api/jobs/{job_id}/report?format=md|json` — learning + reconstruction report
- `GET /api/jobs/{job_id}/download` — project ZIP
- `DELETE /api/jobs/{job_id}` — delete job record, workdir and outputs

Set `ALLOWED_ORIGINS` for browser access and `API_TOKEN` to require `Authorization: Bearer <token>` on API routes.

## Docker / online
```bash
docker build -t videomind-ai .
docker run --env-file .env -p 8000:8000 videomind-ai
```
Deploy the container to any host (Render/Fly/Railway/VPS) and point the website agent at it. See [WEBSITE-AGENT-PROMPT.md](WEBSITE-AGENT-PROMPT.md).

## Maintenance
- Workdir temp files (`data/jobs/<id>/source_*`, caches) are removed automatically after each job (`CLEANUP_WORKDIR=true`).
- Finished outputs live in `data/outputs/<id>/`; delete a job with `DELETE /api/jobs/{id}` after downloading what you need.
- Keep only the finished product and engine files; do not leave stray temp files or old job folders around.

See [RUNNING.md](RUNNING.md) for full setup, env vars and troubleshooting.
