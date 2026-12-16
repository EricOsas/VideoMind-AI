from pathlib import Path
import os
from dotenv import load_dotenv
ROOT=Path(__file__).resolve().parents[1]
load_dotenv(ROOT/'.env')
DATA=ROOT/'data'; JOBS=DATA/'jobs'; OUTPUTS=DATA/'outputs'; STATIC=ROOT/'static'
for p in (JOBS,OUTPUTS): p.mkdir(parents=True,exist_ok=True)
AI_BASE_URL=os.getenv('AI_BASE_URL','https://coarena.ai/api/v1').rstrip('/')
AI_API_KEY=os.getenv('AI_API_KEY','').strip()
AI_API_KEYS=[x.strip() for x in os.getenv('AI_API_KEYS','').split(',') if x.strip()] or ([AI_API_KEY] if AI_API_KEY else [])
AI_MODEL=os.getenv('AI_MODEL','gemini-3-8-flash')
AI_MODELS=[x.strip() for x in os.getenv('AI_MODELS','gemini-3-8-flash,claude-haiku-5-5,gemini-4-carbon').split(',') if x.strip()]
DEFAULT_GOAL=os.getenv('DEFAULT_GOAL','Reconstruct all visible source code and explain what the video teaches.')
MAX_UPLOAD_MB=int(os.getenv('MAX_UPLOAD_MB','1024'))
FRAME_INTERVAL_SECONDS=max(1,int(os.getenv('FRAME_INTERVAL_SECONDS','1')))
FRAME_CHANGE_THRESHOLD=float(os.getenv('FRAME_CHANGE_THRESHOLD','1.5'))
SCENE_CHANGE_THRESHOLD=min(1.0,max(0.01,float(os.getenv('SCENE_CHANGE_THRESHOLD','0.25'))))
MAX_VIDEO_MINUTES=int(os.getenv('MAX_VIDEO_MINUTES','120'))
MAX_SOURCES=int(os.getenv('MAX_SOURCES','10'))
LEARNING_ENABLED=os.getenv('LEARNING_ENABLED','true').lower() not in ('0','false','no','off')
MAX_SYNTHESIS_CHARS=max(4000,int(os.getenv('MAX_SYNTHESIS_CHARS','60000')))
WHISPER_MODEL=os.getenv('WHISPER_MODEL','base')
ALLOWED_ORIGINS=[x.strip() for x in os.getenv('ALLOWED_ORIGINS','*').split(',') if x.strip()]
API_TOKEN=os.getenv('API_TOKEN','').strip()
CLEANUP_WORKDIR=os.getenv('CLEANUP_WORKDIR','true').lower() not in ('0','false','no','off')
