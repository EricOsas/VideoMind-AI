# Running VideoMind AI

## Prerequisites
1. Python 3.11+: https://www.python.org/downloads/windows/
2. FFmpeg and FFprobe on PATH (`ffmpeg -version`, `ffprobe -version`).
3. Tesseract OCR: `winget install --id UB-Mannheim.TesseractOCR -e`; verify `tesseract --version`.
4. Node.js on PATH (helps yt-dlp solve YouTube JS challenges).
5. Coarena API key (or any OpenAI-compatible endpoint via `AI_BASE_URL`). Never commit keys.
6. Optional audio transcription: `.\.venv\Scripts\pip install faster-whisper` (used only when captions are missing).

## Install and configure
1. Open PowerShell in the repo root.
2. Run:
```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\run-windows.ps1
```
First run creates `.venv`, installs dependencies, creates `.env`, opens it in Notepad, then exits.

Key `.env` values:
```dotenv
AI_BASE_URL=https://coarena.ai/api/v1
AI_API_KEY=YOUR_COARENA_KEY
AI_MODELS=gemini-3-8-flash,claude-haiku-5-5,gemini-4-carbon
AI_MODEL=gemini-3-8-flash
DEFAULT_GOAL=Reconstruct all visible source code and explain what the video teaches.
FRAME_INTERVAL_SECONDS=1
FRAME_CHANGE_THRESHOLD=1.5
SCENE_CHANGE_THRESHOLD=0.25
MAX_VIDEO_MINUTES=120
MAX_SOURCES=10
LEARNING_ENABLED=true
MAX_SYNTHESIS_CHARS=60000
CLEANUP_WORKDIR=true
ALLOWED_ORIGINS=*
API_TOKEN=
```
`AI_API_KEYS` accepts extra comma-separated keys rotated on quota/rate limits. `WHISPER_MODEL` sets the optional local whisper model.

## Start the server
Run `.\run-windows.ps1` again. Open http://127.0.0.1:8000. Keep PowerShell open while processing.

## Analyze
1. Upload one or more videos or paste one or more YouTube URLs (one per line).
2. Write a **goal**: what the engine should learn or build (for example: "Learn the trading strategy and recreate it as a runnable Python strategy with all rules and parameters").
3. Optionally set a focused range in seconds and attach an SRT/VTT transcript.
4. Confirm the cloud data-retention notice (selected screenshots + OCR text go to Coarena; the original video stays local).
5. Download the project ZIP or the Markdown/JSON report.

## CLI
```powershell
.\.venv\Scripts\python.exe -m app.cli "https://youtu.be/VIDEO_ID" --goal "Recreate the strategy in Python"
.\.venv\Scripts\python.exe -m app.cli part1.mp4 part2.mp4 --goal "Build the full spec" --out out\project
```
Add `--json` for machine-readable paths, `--start`/`--end` for a range, `--model` to override the vision model.

## Pipeline
1. Download/read each source; probe duration.
2. Extract uniform frames, scene-change frames, changed frames; run local Tesseract OCR.
3. Parse captions/transcript; if none, optionally transcribe audio with faster-whisper.
4. Vision model returns exact code observations **and** scene notes (description, on-screen text, concepts, actions) per frame batch.
5. Reconstruct source files with per-line provenance, revisions and missing-line placeholders.
6. Synthesize a goal-driven learning report (summary, timeline, concepts, steps, rules/parameters, answers, open questions, derived artifacts). Long evidence is chunked into notes first.
7. Write project ZIP + Markdown/JSON report + manifest; clean per-job temp workdir.

## Outputs
`data/outputs/<job_id>/project/`:
- reconstructed source files
- `derived/...` artifacts from the learning synthesis (for example a Python strategy recreation)
- `VIDEOMIND_ANALYSIS_REPORT.md` / `.json`
- `VIDEOMIND_MANIFEST.json`
`data/outputs/<job_id>/reconstructed-project.zip` contains all of the above.

## Docker / online deployment
```bash
docker build -t videomind-ai .
docker run --env-file .env -p 8000:8000 videomind-ai
```
Set `ALLOWED_ORIGINS` to the website origin and `API_TOKEN` when exposing publicly. The website agent prompt is in [WEBSITE-AGENT-PROMPT.md](WEBSITE-AGENT-PROMPT.md).

## Maintenance
- Per-job temp files (`data/jobs/<id>/source_*`, vision/learning caches, downloaded video) are deleted automatically after each job when `CLEANUP_WORKDIR=true`.
- `data/jobs/<id>/result.json` and `data/jobs/<id>.json` remain for status/result endpoints.
- After downloading finished outputs, call `DELETE /api/jobs/{job_id}` to remove the job record, workdir and outputs.
- Keep only the finished product and engine files; remove stray temp files and old job folders.

## Troubleshooting
- FFmpeg missing: add its `bin` folder to PATH and reopen PowerShell.
- Tesseract missing: install with winget, reopen PowerShell, verify `tesseract --version`; set `TESSERACT_CMD` if needed.
- API error: check key, model access, `AI_MODELS` allowlist and base URL in `.env`.
- Poor capture: use higher-resolution video with visible line numbers; lowering sampling interval increases time and API usage.
- Too many scene checkpoints: increase `SCENE_CHANGE_THRESHOLD` slightly.
- Stop server: press Ctrl+C in PowerShell.
