# Prompt for the website AI agent — plan how to use VideoMind AI on the website

You are the AI agent for my website (EdgeOS: static site on here.now + Cloudflare Worker `edgeos-ai.osamwonyi10.workers.dev`). Plan how to integrate and use the **VideoMind AI** video-learning engine on the website. Do not write code yet; produce a concrete plan with architecture, API flow, UI, hosting, security, cost and maintenance.

## What the engine is
- Repo: `https://github.com/EricOsas/VideoMind-AI` (local working copy: `C:\Users\Administrator\Videos\VideoMind-AI`).
- It is a portable Python FastAPI service (`app/main.py`) with a headless CLI (`python -m app.cli`) and a Dockerfile.
- It ingests one or more videos (YouTube URLs or uploads), extracts frames + scene changes + OCR + captions/audio/transcript, reconstructs visible source code, and produces a **goal-driven learning report** plus derived artifacts (for example a runnable Python recreation of a trading strategy taught in a video).
- It is not just a code copier: every vision batch returns code observations **and** scene notes (what happens, on-screen text, concepts, actions); a synthesis step combines transcript + scene notes + OCR/code inventory into summary, timeline, concepts, steps, rules/parameters, answers to the goal, open questions, and derived artifacts.
- Long videos are handled: evidence is chunked into notes before final synthesis. Multiple videos can be submitted in one job and are synthesized together.

## API contract
- `GET /api/health` → `{ok, version, ai_configured, learning_enabled}`
- `GET /api/capabilities` → models, limits, endpoints, feature flags
- `POST /api/analyze` (multipart/form-data):
  - `youtube_url`: one or more YouTube URLs separated by newlines/spaces **or** `videos`: one or more uploaded files
  - `goal`: what to learn/build from the video(s)
  - `cloud_consent=true` (required)
  - optional: `subtitles` (.vtt/.srt), `start_time_seconds`, `end_time_seconds`
  - returns `{job_id, status:"queued"}`
- `GET /api/jobs/{job_id}` → status, stage, progress, error
- `GET /jobs/{job_id}/result` → summary JSON (files, derived artifacts, learning summary)
- `GET /api/jobs/{job_id}/report?format=md|json` → full learning + reconstruction report
- `GET /api/jobs/{job_id}/download` → project ZIP (reconstructed files, `derived/` artifacts, reports, manifest)
- `DELETE /api/jobs/{job_id}` → delete job record, workdir and outputs after the user downloads what they need
- Auth: optional `API_TOKEN` (send `Authorization: Bearer <token>`); CORS via `ALLOWED_ORIGINS`.

## What to plan
1. **Hosting**: the engine needs Python + FFmpeg + Tesseract + Node (Docker image included). Static here.now cannot run it. Choose where the container runs (Render/Fly/Railway/VPS/other), how the Cloudflare Worker proxies to it, and how secrets (`COARENA_API_KEY`/`AI_API_KEY`, `API_TOKEN`) are stored.
2. **Website flow**: where the user enters a YouTube URL (or uploads video) and a goal; how the Worker starts a job, polls progress, shows the learning summary/timeline/concepts/artifacts, and offers report/ZIP downloads. Keep the existing EdgeOS visual style and honest availability states.
3. **Worker routes**: propose routes such as `POST /api/video/analyze`, `GET /api/video/jobs/:id`, `GET /api/video/jobs/:id/report`, `GET /api/video/jobs/:id/download`, `DELETE /api/video/jobs/:id`; note CORS/origin checks, token handling, request size limits for uploads, and timeouts.
4. **Cost and limits**: vision calls scale with frames/batches (1 fps sampling + scene changes); synthesis is text-only and chunked. Propose sensible caps (video length, number of sources, max upload size), caching/reuse, and a consent notice that screenshots/OCR go to the AI provider.
5. **Maintenance / cleanup**: engine auto-deletes per-job temp workdirs; plan when the site deletes job outputs (after download or TTL) so only finished products and engine files remain. No stray temp files or old job folders.
6. **Deliverables**: a step-by-step implementation plan (files to change in EdgeOS, env vars, deploy steps, test cases, rollback), plus open questions for me.

## Constraints
- Do not invent results or trades; the engine reports only evidence from the video.
- Keep the website static-first; the engine is an external service behind the Worker.
- Never expose API keys in the browser; all provider calls happen server-side.
- Reuse the existing EdgeOS AI proxy pattern and design tokens; do not add unnecessary dependencies.
