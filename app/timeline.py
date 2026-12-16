from __future__ import annotations
from collections import defaultdict
from pathlib import Path
from typing import Any
import json,re,zipfile
def clean_path(value:str|None)->str:
 raw=re.sub(r'^[A-Za-z]:','',(value or '').replace('\\','/')).lstrip('/');parts=[x for x in raw.split('/') if x not in {'','.','..'}];return '/'.join(parts) or 'unknown_file.txt'
def placeholder(path:str,n:int)->str:
 ext=Path(path).suffix.lower();prefix='//' if ext in {'.js','.jsx','.ts','.tsx','.java','.c','.h','.cpp','.cs','.go','.rs','.php','.mq5','.mqh'} else '#';return f'{prefix} MISSING LINE {n}: not legible in source video'
def reconstruct(observations:list[dict[str,Any]])->dict:
 tracks=defaultdict(dict);provenance=defaultdict(dict);history=defaultdict(lambda:defaultdict(list));valid=[]
 for obs in sorted(observations,key=lambda x:float(x.get('timestamp',0))):
  try:start=int(obs['visible_start_line'])
  except (KeyError,TypeError,ValueError):continue
  path=clean_path(obs.get('file_path'));lines={}
  for entry in obs.get('code_lines',[]):
   try:n=int(entry['line']);value=entry['text']
   except (KeyError,TypeError,ValueError):continue
   if n>0 and isinstance(value,str):lines[n]=value.rstrip('\r\n')
  if not lines:continue
  valid.append(obs)
  for n,value in lines.items():
   old=tracks[path].get(n);tracks[path][n]=value;provenance[path][n]={'timestamp':float(obs.get('timestamp',0)),'confidence':obs.get('confidence','low'),'changed_from_previous':old is not None and old!=value}
   seen=history[path][n]
   if not seen or seen[-1]['text']!=value:seen.append({'timestamp':float(obs.get('timestamp',0)),'confidence':obs.get('confidence','low'),'text':value})
 files={}
 for path,lines in tracks.items():
  maximum=max(lines);missing=[n for n in range(1,maximum+1) if n not in lines];content='\n'.join(lines.get(n,placeholder(path,n)) for n in range(1,maximum+1))+'\n';files[path]={'content':content,'observed_lines':sorted(lines),'missing_lines':missing,'line_evidence':{str(k):v for k,v in provenance[path].items()},'revised_lines':{str(n):[x['timestamp'] for x in history[path][n]] for n in sorted(lines) if len(history[path][n])>1},'single_observation_lines':[n for n in sorted(lines) if len(history[path][n])==1]}
 return {'files':files,'observation_count':len(valid)}
def _artifact_path(path:str|None)->str:
 p=clean_path(path)
 return p if p.startswith('derived/') else 'derived/'+p
def build_analysis_report(reconstructed:dict,metadata:dict)->dict:
 files={}
 for path,item in reconstructed['files'].items():
  evidence=list(item.get('line_evidence',{}).values())
  revised=item.get('revised_lines',{})
  files[path]={'observed_line_count':len(item['observed_lines']),'missing_line_count':len(item['missing_lines']),'observed_lines':item['observed_lines'],'missing_lines':item['missing_lines'],'confidence_counts':{level:sum(1 for x in evidence if str(x.get('confidence','low')).lower()==level) for level in ('high','medium','low')},'revised_line_count':len(revised),'revised_lines':{k:v for k,v in revised.items()},'single_observation_line_count':len(item.get('single_observation_lines',[])),'single_observation_lines':item.get('single_observation_lines',[])[:200],'content':item.get('content','')}
 warnings=['Missing lines are placeholders, not inferred code.','Review OCR and model-derived code before running or deploying.']
 unresolved=metadata.get('unresolved_vision_frames',[])
 if unresolved:warnings.append(f'{len(unresolved)} image(s) could not be analyzed after bounded retries: '+', '.join(str(x['timestamp'])+'s' for x in unresolved)+'. Reconstruction is incomplete; these images require review.')
 total_revised=sum(x['revised_line_count'] for x in files.values()); total_single=sum(x['single_observation_line_count'] for x in files.values())
 if total_revised:warnings.append(f'{total_revised} line(s) changed text between observations. Later observations were kept; confirm each one is a real edit and not an OCR or file-attribution error.')
 if total_single:warnings.append(f'{total_single} line(s) were seen only once, so they are unverified against a second observation.')
 learning=metadata.get('learning') or {}
 if metadata.get('learning_error'):warnings.append('Learning synthesis failed: '+str(metadata['learning_error']))
 if not metadata.get('transcript_available',True):warnings.append('No transcript or captions were available; learning used visual evidence only.')
 derived=[_artifact_path(a.get('path')) for a in learning.get('artifacts',[]) if isinstance(a,dict) and a.get('content')]
 return {'report_version':2,'generator':'VideoMind AI','created_for':'Goal-driven video learning and source reconstruction','goal':metadata.get('goal') or learning.get('goal') or '','source':metadata.get('source'),'sources':metadata.get('sources',[]),'video_duration_seconds':metadata.get('duration_seconds'),'analysis_range_seconds':metadata.get('analysis_range_seconds'),'analysis_range':metadata.get('analysis_range'),'model':metadata.get('model'),'frame_interval_seconds':metadata.get('frame_interval_seconds'),'scene_change_threshold':metadata.get('scene_change_threshold'),'uniform_frames':metadata.get('uniform_frames',0),'scene_change_frames':metadata.get('scene_change_frames',0),'selected_frames':metadata.get('selected_frames',0),'observations':metadata.get('observations',0),'scene_notes':metadata.get('scene_notes',0),'detected_scene_timestamps':metadata.get('detected_scene_timestamps',[]),'reconstructed_file_count':len(files),'revised_line_count':total_revised,'single_observation_line_count':total_single,'derived_artifacts':derived,'learning':learning,'files':files,'warnings':warnings}
def render_report_markdown(report:dict)->str:
 lines=['# VideoMind AI — Analysis Report','',f"- Goal: {report.get('goal') or 'not specified'}",f"- Source: {report.get('source') or 'unknown'}",f"- Video duration: {report.get('video_duration_seconds')} seconds",f"- Analysis range: {report.get('analysis_range') or 'Full video'}",f"- Model: {report.get('model') or 'unknown'}",f"- Uniform frames: {report.get('uniform_frames',0)}",f"- Scene-change frames: {report.get('scene_change_frames',0)}",f"- Frames sent for analysis: {report.get('selected_frames',0)}",f"- Valid code observations: {report.get('observations',0)}",f"- Scene notes: {report.get('scene_notes',0)}",f"- Reconstructed files: {report.get('reconstructed_file_count',0)}",'','## Sources']
 for s in report.get('sources',[]) or []:
  lines.append(f"- {s.get('name') or s.get('url') or s.get('path')} ({s.get('kind')})")
 if not report.get('sources'):lines.append('- unknown')
 lines += ['','## Detected scene changes']
 lines += [f"- {x}" for x in report.get('detected_scene_timestamps',[])] or ['- No scene changes detected above threshold']
 learning=report.get('learning') or {}
 if learning:
  lines += ['','## Learning report',f"- Confidence: {learning.get('confidence','unknown')}",'','### Summary',learning.get('summary') or '(none)']
  if learning.get('what_happens'):
   lines += ['','### What happens']
   for item in learning['what_happens']:
    if isinstance(item,dict):
     span=f"{item.get('start','?')}s–{item.get('end','?')}s" if item.get('start') is not None or item.get('end') is not None else ''
     lines.append(f"- {span} **{item.get('title','')}**: {item.get('detail','')}".strip())
    else:lines.append(f"- {item}")
  if learning.get('concepts'):
   lines += ['','### Concepts']
   for item in learning['concepts']:
    if isinstance(item,dict):
     ev='; '.join(map(str,item.get('evidence',[]))) if isinstance(item.get('evidence'),list) else str(item.get('evidence',''))
     lines.append(f"- **{item.get('name','')}**: {item.get('explanation','')}"+(f" (evidence: {ev})" if ev else ''))
    else:lines.append(f"- {item}")
  if learning.get('steps'):
   lines += ['','### Steps']+[f"{i}. {x}" for i,x in enumerate(learning['steps'],1)]
  if learning.get('rules_or_parameters'):
   lines += ['','### Rules and parameters']
   for item in learning['rules_or_parameters']:
    if isinstance(item,dict):lines.append(f"- **{item.get('name','')}** = {item.get('value','')}"+(f" — {item.get('context')}" if item.get('context') else ''))
    else:lines.append(f"- {item}")
  if learning.get('answers_to_goal'):
   lines += ['','### Answers to goal']+[f"- {x}" for x in learning['answers_to_goal']]
  if learning.get('open_questions'):
   lines += ['','### Open questions']+[f"- {x}" for x in learning['open_questions']]
  if learning.get('artifacts'):
   lines += ['','### Derived artifacts']
   for item in learning['artifacts']:
    if isinstance(item,dict):lines.append(f"- `{_artifact_path(item.get('path'))}` — {item.get('purpose','')}")
  lines += ['','### Reconstructed files']
 else:
  lines += ['','## Reconstructed files']
 for path,item in report.get('files',{}).items():
  ext=Path(path).suffix.lstrip('.') or 'txt'
  lines += [f"### {path}",f"- Observed lines: {item['observed_line_count']}",f"- Missing lines: {item['missing_line_count']}",f"- Confidence labels: {item['confidence_counts']}",f"- Lines revised between observations: {item.get('revised_line_count',0)}",f"- Lines observed only once (unverified): {item.get('single_observation_line_count',0)}"]
  if item['missing_lines']:lines.append(f"- Missing line numbers: {', '.join(map(str,item['missing_lines'][:100]))}")
  if item.get('revised_lines'):lines += ['',"| Line | Observation timestamps (s) |",'| --- | --- |']+[f"| {n} | {', '.join(f'{t:.0f}' for t in ts)} |" for n,ts in list(item['revised_lines'].items())[:200]]+['']
  if item.get('content'):lines += ['','#### Reconstructed Code',f'```{ext}',item['content'].rstrip(),'```','']
 lines += ['','## Warnings']+[f"- {x}" for x in report.get('warnings',[])]
 return '\n'.join(lines)+'\n'
def write_project(output:Path,reconstructed:dict,metadata:dict|None=None,learning:dict|None=None)->Path:
 root=output/'project';root.mkdir(parents=True,exist_ok=True)
 for relative,item in reconstructed['files'].items():
  target=root/relative;target.parent.mkdir(parents=True,exist_ok=True);target.write_text(item['content'],encoding='utf-8')
 metadata=dict(metadata or {})
 if learning is not None:metadata['learning']=learning
 derived=[]
 for artifact in (metadata.get('learning') or {}).get('artifacts',[]):
  if not isinstance(artifact,dict) or not artifact.get('content'):continue
  rel=_artifact_path(artifact.get('path'));target=root/rel;target.parent.mkdir(parents=True,exist_ok=True);target.write_text(str(artifact['content']),encoding='utf-8');derived.append(rel)
 report=build_analysis_report(reconstructed,metadata)
 (root/'VIDEOMIND_ANALYSIS_REPORT.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
 (root/'VIDEOMIND_ANALYSIS_REPORT.md').write_text(render_report_markdown(report),encoding='utf-8')
 manifest={'generator':'VideoMind AI','note':'Missing lines are placeholders. Review reconstructed code before running.','metadata':{k:v for k,v in metadata.items() if k!='learning'},'goal':metadata.get('goal',''),'analysis_report':'VIDEOMIND_ANALYSIS_REPORT.json','derived_artifacts':derived,'files':{p:{'observed_lines':x['observed_lines'],'missing_lines':x['missing_lines']} for p,x in reconstructed['files'].items()}}
 (root/'VIDEOMIND_MANIFEST.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8');archive=output/'reconstructed-project.zip'
 with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
  for p in root.rglob('*'):
   if p.is_file():z.write(p,p.relative_to(root))
 return archive
