from __future__ import annotations
import json,re,shutil,uuid
from pathlib import Path
from fastapi import FastAPI,File,Form,HTTPException,UploadFile,BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse,JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from .config import JOBS,OUTPUTS,STATIC,MAX_UPLOAD_MB,MAX_SOURCES,ALLOWED_ORIGINS,API_TOKEN,AI_API_KEY,AI_MODEL,AI_MODELS,LEARNING_ENABLED,MAX_VIDEO_MINUTES,FRAME_INTERVAL_SECONDS,SCENE_CHANGE_THRESHOLD
from . import media,pipeline
from .timeline import reconstruct,write_project
VERSION='0.5.0'
app=FastAPI(title='VideoMind AI',version=VERSION);app.mount('/static',StaticFiles(directory=STATIC),name='static')
app.add_middleware(CORSMiddleware,allow_origins=ALLOWED_ORIGINS or ['*'],allow_methods=['GET','POST','OPTIONS'],allow_headers=['*'])
@app.middleware('http')
async def api_token_guard(request,call_next):
 if API_TOKEN and request.url.path.startswith(('/api/','/jobs/')) and request.url.path!='/api/health':
  token=request.headers.get('authorization','')
  if token.lower().startswith('bearer '):token=token[7:]
  token=token or request.headers.get('x-api-token','')
  if token!=API_TOKEN:return JSONResponse({'detail':'Unauthorized'},status_code=401)
 return await call_next(request)
def write_job(job_id,data): (JOBS/f'{job_id}.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
def read_job(job_id):
 p=JOBS/f'{job_id}.json'
 if not p.exists():raise HTTPException(404,'Job not found')
 return json.loads(p.read_text(encoding='utf-8'))
def process_job(job_id,sources,goal,start_time,end_time):
 job_dir=JOBS/job_id
 def on_progress(stage,progress,extra):
  data=read_job(job_id);data.update(stage=stage,progress=progress)
  for k in ('source','frame_count'):
   if k in extra:data[k]=extra[k]
  write_job(job_id,data)
 try:
  summary=pipeline.run_pipeline(job_dir,OUTPUTS/job_id,sources,goal,start_time,end_time,on_progress=on_progress)
  data=read_job(job_id);data.update(status='completed',stage='Project reconstructed',progress=100,file_count=summary['file_count'],download_url=summary['download_url'],derived_artifacts=summary['derived_artifacts'],learning_summary=summary['learning_summary']);write_job(job_id,data)
 except Exception as exc:
  data=read_job(job_id);data.update(status='failed',stage='Failed',error=str(exc),progress=100);write_job(job_id,data)
@app.get('/')
def home():return FileResponse(STATIC/'index.html')
@app.get('/api/health')
def health():return {'ok':True,'version':VERSION,'ai_configured':bool(AI_API_KEY),'learning_enabled':LEARNING_ENABLED}
@app.get('/api/capabilities')
def capabilities():
 return {'name':'VideoMind AI','version':VERSION,'goal_driven':True,'learning_enabled':LEARNING_ENABLED,'multi_video':True,'max_sources':MAX_SOURCES,'audio_transcription':'optional local faster-whisper when captions are absent','models':AI_MODELS,'default_model':AI_MODEL,'max_video_minutes':MAX_VIDEO_MINUTES,'frame_interval_seconds':FRAME_INTERVAL_SECONDS,'scene_change_threshold':SCENE_CHANGE_THRESHOLD,'max_upload_mb':MAX_UPLOAD_MB,'endpoints':{'analyze':'POST /api/analyze','status':'GET /api/jobs/{job_id}','result':'GET /jobs/{job_id}/result','report':'GET /api/jobs/{job_id}/report?format=md|json','download':'GET /api/jobs/{job_id}/download'}}
@app.post('/api/analyze')
async def analyze(background:BackgroundTasks,video:UploadFile|None=File(default=None),videos:list[UploadFile]|None=File(default=None),youtube_url:str=Form(default=''),subtitles:UploadFile|None=File(default=None),goal:str=Form(default=''),cloud_consent:bool=Form(default=False),start_time_seconds:float=Form(default=0),end_time_seconds:float|None=Form(default=None)):
 if not cloud_consent:raise HTTPException(400,'Confirm the Coarena data-retention notice first')
 urls=[u.strip() for u in re.split(r'[\s,]+',youtube_url.strip()) if u.strip()]
 uploads=[v for v in ([video] if video and video.filename else [])+list(videos or []) if v and v.filename]
 if bool(urls)==bool(uploads):raise HTTPException(400,'Provide either video upload(s) or YouTube URL(s)')
 if len(urls)+len(uploads)>MAX_SOURCES:raise HTTPException(400,f'Too many videos; maximum is {MAX_SOURCES}')
 for url in urls:
  if not url.startswith(('https://www.youtube.com/','https://youtube.com/','https://youtu.be/')):raise HTTPException(400,'Enter a standard YouTube URL')
 if start_time_seconds<0 or (end_time_seconds is not None and end_time_seconds<=start_time_seconds):raise HTTPException(400,'Invalid focused time range')
 job_id=uuid.uuid4().hex[:12];folder=JOBS/job_id;folder.mkdir(parents=True,exist_ok=True)
 try:
  sources=[]
  if urls:
   write_job(job_id,{'id':job_id,'status':'queued','stage':'Downloading video from YouTube','progress':2,'source':'youtube','sources':[{'kind':'youtube','url':u} for u in urls],'goal':goal,'start_time_seconds':start_time_seconds,'end_time_seconds':end_time_seconds})
   for i,url in enumerate(urls):
    target=folder/f'source_{i}';target.mkdir(parents=True,exist_ok=True)
    source=await run_in_threadpool(media.download_youtube,url,target)
    sources.append({'kind':'youtube','url':url,'path':str(source),'folder':str(target),'name':url})
  else:
   for i,upload in enumerate(uploads):
    suffix=Path(upload.filename).suffix.lower()
    if suffix not in media.VIDEO_EXTS:raise HTTPException(400,'Unsupported video type')
    target=folder/f'source_{i}{suffix}';size=0
    with target.open('wb') as out:
     while chunk:=await upload.read(1024*1024):
      size+=len(chunk)
      if size>MAX_UPLOAD_MB*1024*1024:raise HTTPException(413,f'Video exceeds {MAX_UPLOAD_MB} MB')
      out.write(chunk)
    sources.append({'kind':'upload','path':str(target),'name':upload.filename})
  if subtitles and subtitles.filename:
   if Path(subtitles.filename).suffix.lower() not in {'.vtt','.srt'}:raise HTTPException(400,'Subtitle must be VTT or SRT')
   subtitle=folder/f'captions{Path(subtitles.filename).suffix.lower()}';subtitle.write_bytes(await subtitles.read())
   if subtitle.suffix=='.srt':
    converted=folder/'captions.vtt';media.run(['ffmpeg','-y','-i',str(subtitle),str(converted)]);subtitle=converted
   sources[0]['subtitle']=str(subtitle)
  write_job(job_id,{'id':job_id,'status':'queued','stage':'Queued','progress':0,'source':'youtube' if urls else 'upload','sources':sources,'goal':goal,'start_time_seconds':start_time_seconds,'end_time_seconds':end_time_seconds});background.add_task(process_job,job_id,sources,goal,start_time_seconds,end_time_seconds);return {'job_id':job_id,'status':'queued'}
 except HTTPException:shutil.rmtree(folder,ignore_errors=True);raise
 except Exception as exc:shutil.rmtree(folder,ignore_errors=True);raise HTTPException(400,str(exc))
@app.get('/api/jobs/{job_id}')
def status(job_id:str):return read_job(job_id)
@app.get('/api/jobs/{job_id}/download')
def download(job_id:str):
 if read_job(job_id).get('status')!='completed':raise HTTPException(409,'Project not ready')
 p=OUTPUTS/job_id/'reconstructed-project.zip'
 if not p.exists():raise HTTPException(404,'Archive not found')
 return FileResponse(p,media_type='application/zip',filename='VideoMind-Reconstructed-Project.zip')
@app.get('/api/jobs/{job_id}/report')
def download_report(job_id:str,format:str='md'):
 if read_job(job_id).get('status')!='completed':raise HTTPException(409,'Report not ready')
 choices={'md':('VIDEOMIND_ANALYSIS_REPORT.md','text/markdown'),'json':('VIDEOMIND_ANALYSIS_REPORT.json','application/json')}
 if format not in choices:raise HTTPException(400,'Format must be md or json')
 name,mime=choices[format];p=OUTPUTS/job_id/'project'/name
 if not p.exists():raise HTTPException(404,'Report not found')
 return FileResponse(p,media_type=mime,filename=name)
@app.get('/jobs/{job_id}/result')
def result(job_id:str):
 data=read_job(job_id)
 if data.get('status')!='completed':raise HTTPException(409,'Project not ready')
 p=JOBS/job_id/'result.json'
 if not p.exists():raise HTTPException(404,'Result missing')
 return json.loads(p.read_text(encoding='utf-8'))
@app.delete('/api/jobs/{job_id}')
def delete_job(job_id:str):
 read_job(job_id)
 shutil.rmtree(JOBS/job_id,ignore_errors=True);shutil.rmtree(OUTPUTS/job_id,ignore_errors=True)
 (JOBS/f'{job_id}.json').unlink(missing_ok=True)
 return {'job_id':job_id,'deleted':True}
