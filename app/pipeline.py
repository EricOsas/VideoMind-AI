from __future__ import annotations
import json,shutil
from pathlib import Path
from typing import Any, Callable
from . import analyzer, media
from .config import CLEANUP_WORKDIR, DEFAULT_GOAL, FRAME_CHANGE_THRESHOLD, FRAME_INTERVAL_SECONDS, LEARNING_ENABLED, MAX_VIDEO_MINUTES, SCENE_CHANGE_THRESHOLD, WHISPER_MODEL
from .timeline import reconstruct, write_project

def cleanup_workdir(work_dir:Path)->None:
 """Delete per-job temp artifacts (frames, OCR, caches, downloaded videos); keep result.json."""
 work_dir=Path(work_dir)
 for pattern in ('source_*','vision_cache_*.json*','learning_cache.json'):
  for p in work_dir.glob(pattern):
   if p.is_dir():shutil.rmtree(p,ignore_errors=True)
   elif p.exists():p.unlink()

def _emit(on_progress, stage:str, progress:int, **extra):
 if on_progress:on_progress(stage,progress,extra)

def _source_name(src:dict)->str:
 return str(src.get('name') or src.get('url') or Path(str(src.get('path',''))).name or 'source')

def run_pipeline(work_dir:Path,output_dir:Path,sources:list[dict],goal:str='',start_time:float=0.0,end_time:float|None=None,on_progress:Callable|None=None,model:str|None=None,keys:list[str]|None=None,client_factory=None)->dict:
 """Ingest one or more videos, reconstruct code and synthesize a goal-driven learning report."""
 work_dir=Path(work_dir);output_dir=Path(output_dir);work_dir.mkdir(parents=True,exist_ok=True);output_dir.mkdir(parents=True,exist_ok=True)
 if not sources:raise RuntimeError('No video sources provided')
 goal=(goal or '').strip() or DEFAULT_GOAL
 media.require_ffmpeg()
 observations=[];scenes=[];transcripts=[];source_metas=[];scene_labels=[];unresolved=[];used_model=model or ''
 total_duration=0.0;max_end=float(start_time);multi=len(sources)>1
 for idx,src in enumerate(sources):
  name=_source_name(src);kind=str(src.get('kind') or 'file');folder=work_dir/f'source_{idx}';folder.mkdir(parents=True,exist_ok=True)
  base=10+int(70*idx/max(1,len(sources)))
  _emit(on_progress,f'Ingesting source {idx+1}/{len(sources)}: {name}',base,source=name)
  captions=[]
  if kind=='youtube':
   if src.get('path') and Path(str(src['path'])).exists():
    video=Path(str(src['path']));captions=sorted(Path(str(src.get('folder') or video.parent)).glob('source*.vtt'))
   else:
    video=media.download_youtube(str(src['url']),folder);captions=sorted(folder.glob('source*.vtt'))
  else:
   video=Path(str(src['path']))
   if not video.exists():raise RuntimeError(f'Video file not found: {video}')
  meta=media.probe(video);duration=float(meta.get('duration') or 0)
  if duration<=0:raise RuntimeError(f'Could not read video duration: {name}')
  if duration>MAX_VIDEO_MINUTES*60:raise RuntimeError(f'Video exceeds {MAX_VIDEO_MINUTES} minute limit: {name}')
  actual_end=min(float(end_time),duration) if end_time is not None else duration
  if start_time<0 or start_time>=duration:raise RuntimeError(f'Start time must be inside the video duration: {name}')
  if actual_end<=start_time:raise RuntimeError(f'End time must be after start time: {name}')
  total_duration+=duration;max_end=max(max_end,actual_end)
  _emit(on_progress,f'Extracting frames and scenes: {name}',base+5,source=name)
  frames_all=media.extract_frames(video,folder/'frames',FRAME_INTERVAL_SECONDS,start_time,actual_end)
  scene_frames=media.extract_scene_frames(video,folder/'scene_frames',SCENE_CHANGE_THRESHOLD,start_time,actual_end)
  changed=media.select_changed_frames(frames_all+scene_frames,FRAME_CHANGE_THRESHOLD)
  frames_by_path={f['path']:f for f in changed+scene_frames};frames=sorted(frames_by_path.values(),key=lambda f:float(f['timestamp']))
  if not frames:raise RuntimeError(f'No frames could be extracted from the selected time range: {name}')
  _emit(on_progress,f'Running local OCR: {name}',base+12,source=name)
  ocr=media.run_local_ocr(frames)
  subtitle_path=Path(str(src['subtitle'])) if src.get('subtitle') else (captions[0] if captions else None)
  transcript=media.filter_transcript_range(media.parse_vtt(subtitle_path),start_time,actual_end) if subtitle_path and subtitle_path.exists() else []
  audio_transcribed=False
  if not transcript:
   wav=media.extract_audio(video,folder/'audio.wav',start_time,actual_end)
   transcript=media.transcribe_audio(wav,WHISPER_MODEL);audio_transcribed=bool(transcript)
  transcript=[{**cue,'source':name} for cue in transcript]
  _emit(on_progress,f'Analyzing {len(frames)} visual checkpoints: {name}',base+20,source=name,frame_count=len(frames))
  obs,sc,used_model=analyzer.extract_code_observations(frames,transcript,ocr,keys=keys,cache_path=work_dir/f'vision_cache_{idx}.json',model=model,client_factory=client_factory)
  for item in obs:item['source']=name
  for item in sc:item['source']=name
  observations.extend(obs);scenes.extend(sc);transcripts.extend(transcript)
  labels=[f['label'] for f in scene_frames]
  scene_labels.extend([f'{name} {x}' for x in labels] if multi else labels)
  unresolved_path=work_dir/f'vision_cache_{idx}.json.unresolved.json'
  if unresolved_path.exists():
   try:
    for key,item in json.loads(unresolved_path.read_text(encoding='utf-8')).items():unresolved.append({**item,'source':name})
   except Exception:pass
  source_metas.append({'name':name,'kind':kind,'url':src.get('url'),'duration_seconds':duration,'analysis_range_seconds':{'start':start_time,'end':actual_end},'analysis_range':f'{media.format_time(start_time)} – {media.format_time(actual_end)}','uniform_frames':len(frames_all),'scene_change_frames':len(scene_frames),'selected_frames':len(frames),'local_ocr_frames':len(ocr),'observations':len(obs),'scene_notes':len(sc),'transcript_cues':len(transcript),'audio_transcribed':audio_transcribed})
  _emit(on_progress,f'Source {idx+1}/{len(sources)} analyzed',base+25,source=name)
 _emit(on_progress,'Reconstructing source files',85)
 result=reconstruct(observations)
 learning={};learning_error=''
 if LEARNING_ENABLED:
  _emit(on_progress,'Synthesizing learning report',90)
  try:
   learning=analyzer.synthesize_learning(goal,source_metas,transcripts,scenes,observations,keys=keys,model=model or used_model,client_factory=client_factory,cache_path=work_dir/'learning_cache.json')
  except Exception as exc:
   learning_error=str(exc)
 metadata={'goal':goal,'duration_seconds':total_duration,'source':source_metas[0]['kind'] if len({s['kind'] for s in source_metas})==1 else 'mixed','sources':source_metas,'model':used_model,'analysis_range_seconds':{'start':start_time,'end':max_end},'analysis_range':f'{media.format_time(start_time)} – {media.format_time(max_end)}','frame_interval_seconds':FRAME_INTERVAL_SECONDS,'scene_change_threshold':SCENE_CHANGE_THRESHOLD,'uniform_frames':sum(s['uniform_frames'] for s in source_metas),'scene_change_frames':sum(s['scene_change_frames'] for s in source_metas),'selected_frames':sum(s['selected_frames'] for s in source_metas),'local_ocr_frames':sum(s['local_ocr_frames'] for s in source_metas),'observations':len(observations),'scene_notes':len(scenes),'detected_scene_timestamps':scene_labels,'transcript_available':bool(transcripts),'unresolved_vision_frames':unresolved,'learning':learning,'learning_error':learning_error}
 _emit(on_progress,'Writing reports and project archive',96)
 write_project(output_dir,result,metadata,learning)
 derived=[a.get('path') for a in learning.get('artifacts',[]) if isinstance(a,dict) and a.get('content')]
 summary={'model':used_model,'goal':goal,'metadata':metadata,'analysis_range':metadata['analysis_range'],'scene_change_count':len(scene_labels),'scene_change_timestamps':scene_labels,'file_count':len(result['files']),'files':{p:{'observed_line_count':len(x['observed_lines']),'missing_line_count':len(x['missing_lines'])} for p,x in result['files'].items()},'derived_artifacts':derived,'learning_summary':learning.get('summary',''),'download_url':f'/api/jobs/{work_dir.name}/download','report_markdown_url':f'/api/jobs/{work_dir.name}/report?format=md','report_json_url':f'/api/jobs/{work_dir.name}/report?format=json','warning':'Review all reconstructed files and derived artifacts. Missing lines are placeholders; generated code may not compile.'}
 (work_dir/'result.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
 if CLEANUP_WORKDIR:cleanup_workdir(work_dir)
 return summary
