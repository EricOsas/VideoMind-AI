from __future__ import annotations
import base64,hashlib,json,re,time
from pathlib import Path
from typing import Any
from .config import AI_API_KEY,AI_API_KEYS,AI_BASE_URL,AI_MODEL,AI_MODELS,MAX_SYNTHESIS_CHARS

PROMPT='''You are watching a video through timestamped screenshots. Extract BOTH exact source code and general learning notes from every image independently. Never invent unreadable code or unseen facts. Return JSON only:
{"observations":[{"image_index":0,"file_path":"src/main.py","visible_start_line":1,"visible_end_line":10,"code_lines":[{"line":1,"text":"exact code"}],"confidence":"high|medium|low","evidence":"visible tab and line-number cues"}],
 "scenes":[{"image_index":0,"description":"what happens on screen and what is being taught","on_screen_text":"important visible text, numbers, labels, chart values","concepts":["concept or rule taught"],"actions":["action taken, e.g. edited file, ran backtest"],"importance":"high|medium|low"}]}
Rules:
- observations: exact visible source code only. Preserve spelling, punctuation and indentation. Identify visible file/tab and numbered lines. Empty code_lines if unreadable.
- scenes: one entry per image, even when no code is visible. Describe UI, charts, terminals, slides, diagrams, settings, spoken context and actions. Use transcript context to interpret but verify against the image.
- OCR/transcript are supporting evidence only; verify against the image.'''

CHUNK_PROMPT='''Read this excerpt of a video's evidence (transcript + scene notes + reconstructed file inventory). Extract dense notes for later synthesis: what happens, every concept or claim, rules/parameters/numbers, code or files shown, and anything relevant to the goal. Never invent facts not present in the excerpt. Return plain text bullet notes.'''

SYNTHESIS_PROMPT='''You are the learning synthesizer for a video-learning engine. Using ONLY the evidence provided (transcript, scene notes, OCR, reconstructed file inventory), produce a structured learning report that achieves the user's goal. If the goal asks to recreate a system (for example a trading strategy in Python or another platform), put the complete runnable recreation in artifacts with a clear path and full content. Never invent results, trades, numbers or facts that are not in the evidence. Return JSON only:
{"summary":"concise overall summary",
 "what_happens":[{"start":0,"end":0,"title":"","detail":""}],
 "concepts":[{"name":"","explanation":"","evidence":["timestamp or quote"]}],
 "steps":["ordered steps shown or taught"],
 "rules_or_parameters":[{"name":"","value":"","context":""}],
 "artifacts":[{"path":"derived/example.py","purpose":"","language":"","content":"full file content"}],
 "answers_to_goal":["direct answers to the goal"],
 "open_questions":["gaps or unverified points"],
 "confidence":"high|medium|low"}'''

CODE_MARKERS={'build','debug','compile','metaeditor','gold','mq5','mqh','ln','col','void','double','int','string','bool','input','enum','property','include','define','oninit','ontick','ondeinit','return','if','else','for','while','struct','class','extern'}

def _url(p:Path):return 'data:image/jpeg;base64,'+base64.b64encode(p.read_bytes()).decode()

def _text(r:Any):
 c=r.choices[0].message.content
 return c if isinstance(c,str) else '\n'.join(x.get('text','') for x in c if isinstance(x,dict)) if isinstance(c,list) else str(c or '')

def _json(s:str):
 s=s.strip()
 if s.startswith('```'):s=s.split('\n',1)[-1].rsplit('```',1)[0].strip()
 try:return json.loads(s,strict=False)
 except json.JSONDecodeError:pass
 cleaned=re.sub(r',(\s*[\}\]])',r'\1',s)
 try:return json.loads(cleaned,strict=False)
 except json.JSONDecodeError:pass
 a,b=s.find('{'),s.rfind('}')
 if a>=0 and b>a:
  sub=s[a:b+1]
  try:return json.loads(sub,strict=False)
  except json.JSONDecodeError:
   cleaned_sub=re.sub(r',(\s*[\}\]])',r'\1',sub)
   try:return json.loads(cleaned_sub,strict=False)
   except json.JSONDecodeError:pass
 try:
  import json5
  return json5.loads(s)
 except Exception:pass
 raise ValueError('Vision response is not valid JSON; batch retained for retry')

def is_code_frame(text:str,is_scene:bool=False)->bool:
 if is_scene:return True
 words=set(re.findall(r'[a-zA-Z0-9_#]+',text.lower()))
 hits=words.intersection(CODE_MARKERS)
 return len(hits)>=2 or ('ln' in words and 'col' in words) or 'compile' in words or 'metaeditor' in words

def filter_frames_for_vision(frames:list[dict],ocr_map:dict[float,str])->list[dict]:
 """Keep every scene change and every meaningful visual/text change; drop near-duplicates."""
 ordered=sorted(frames,key=lambda f:float(f.get('timestamp',0)))
 selected=[];prev_words=set();prev_ts=-999.0
 for f in ordered:
  ts=round(float(f['timestamp']),3)
  txt=ocr_map.get(ts,'')
  words=set(re.findall(r'[a-zA-Z0-9_#]+',txt.lower()))
  is_scene=f.get('kind')=='scene_change'
  overlap=len(words & prev_words)/float(len(words | prev_words)) if (words and prev_words) else 0.0
  if is_scene or not selected or float(f['timestamp'])-prev_ts>=25.0 or overlap<0.85 or (not words)!=(not prev_words):
   selected.append(f);prev_words=words;prev_ts=float(f['timestamp'])
 return selected or ordered

def _captions_context(transcript:list[dict],start:float,end:float)->str:
 cues=[x for x in transcript if float(x.get('end',0))>=start-10 and float(x.get('start',0))<=end+10]
 if not cues:cues=transcript[:20]
 return '\n'.join(f"[{float(x['start']):.1f}s] {x['text']}" for x in cues)[:12000]

def _parse_vision(payload:str)->tuple[list,list]:
 parsed=_json(payload)
 if not isinstance(parsed,dict) or not isinstance(parsed.get('observations'),list):raise ValueError('Missing observations array')
 scenes=parsed.get('scenes') if isinstance(parsed.get('scenes'),list) else []
 return parsed['observations'],scenes

def _batch_request(client,model:str,content:list,max_tokens:int=12000)->str:
 last=None
 for attempt in range(4):
  try:
   response=client.chat.completions.create(model=model,messages=[{'role':'user','content':content}],temperature=0,max_tokens=max_tokens)
   return _text(response)
  except Exception as exc:
   message=str(exc);last=exc
   if any(t in message for t in ('insufficient_quota','Daily free limit','usage limits','invalid_api_key')):raise
   retryable=any(t in message for t in ('429','rate limit','insufficient_quota','concurrency','temporarily','overloaded','timeout','502','503','504')) or 'JSON' in message
   if not retryable:raise
   time.sleep(min(2**attempt*5,40))
 raise last

def _clients(keys:list[str]|None,client_factory=None):
 keys=[k for k in (keys or AI_API_KEYS) if k]
 if not keys:raise RuntimeError('AI_API_KEY missing in .env')
 from openai import OpenAI
 factory=client_factory or (lambda key:OpenAI(base_url=AI_BASE_URL,api_key=key,timeout=180))
 return [factory(k) for k in keys]

def _check_model(model:str)->str:
 if model not in AI_MODELS:raise ValueError(f'Model not permitted: {model}. Allowed: {", ".join(AI_MODELS)}')
 return model

def extract_code_observations(frames:list[dict],transcript:list[dict],ocr_results:list[dict]|None=None,keys:list[str]|None=None,cache_path:Path|None=None,model:str|None=None,client_factory=None):
 model=_check_model(model or AI_MODEL)
 clients=_clients(keys,client_factory);key_index=0
 ocr={round(x['timestamp'],3):x.get('text','') for x in (ocr_results or [])}
 selected_frames=filter_frames_for_vision(frames,ocr)
 cache={}
 if cache_path and Path(cache_path).exists():
  cache=json.loads(Path(cache_path).read_text(encoding='utf-8'))
 def save():
  if cache_path:Path(cache_path).write_text(json.dumps(cache),encoding='utf-8')
 for offset in range(0,len(selected_frames),6):
  batch=selected_frames[offset:offset+6]
  key_hash=hashlib.sha256((model+''.join(str(f['path'])+str(f['timestamp']) for f in batch)).encode()).hexdigest()[:16]
  if key_hash in cache:continue
  captions=_captions_context(transcript,min(float(f['timestamp']) for f in batch),max(float(f['timestamp']) for f in batch))
  content=[{'type':'text','text':PROMPT+'\nTranscript context only:\n'+(captions or 'None')}]
  def read_images(indices):
   nonlocal key_index
   part_hash=key_hash+':'+','.join(map(str,indices))
   if part_hash in cache:return cache[part_hash],cache.get(part_hash+':scenes',[])
   request_content=list(content)
   for i in indices:
    f=batch[i]
    request_content.append({'type':'text','text':f"IMAGE_INDEX={i}; VIDEO_TIMESTAMP_SECONDS={f['timestamp']:.3f}; LOCAL OCR (noisy; verify):\n{ocr.get(round(f['timestamp'],3),'')[:10000]}"});request_content.append({'type':'image_url','image_url':{'url':_url(Path(f['path']))}})
   exhausted=0
   while True:
    try:
     payload=_batch_request(clients[key_index],model,request_content);break
    except Exception as exc:
     message=str(exc)
     if any(t in message for t in ('429','insufficient_quota','rate limit','usage limits','concurrency')):
      exhausted+=1
      if exhausted>=len(clients):raise RuntimeError(f'All {len(clients)} API keys are out of quota') from exc
      key_index=(key_index+1)%len(clients);continue
     raise
   if cache_path:Path(str(cache_path)+'.last-response.txt').write_text(payload,encoding='utf-8')
   try:
    result_obs,result_scenes=_parse_vision(payload)
   except ValueError:
    if len(indices)==1:
     for retry in range(3):
      payload=_batch_request(clients[key_index],model,request_content)
      if cache_path:Path(str(cache_path)+'.last-response.txt').write_text(payload,encoding='utf-8')
      try:
       result_obs,result_scenes=_parse_vision(payload);break
      except ValueError:
       if retry==2:
        unresolved=Path(str(cache_path)+'.unresolved.json') if cache_path else None
        if unresolved:
         items=json.loads(unresolved.read_text()) if unresolved.exists() else {}
         items[part_hash]={'timestamp':batch[indices[0]]['timestamp'],'path':batch[indices[0]]['path'],'reason':'Invalid or truncated JSON after 4 single-image attempts'}
         unresolved.write_text(json.dumps(items,indent=2),encoding='utf-8')
        print(f'Unresolved image recorded: {batch[indices[0]]["label"]}; continuing',flush=True)
        return [],[]
     cache[part_hash]=result_obs;cache[part_hash+':scenes']=result_scenes;save()
     return result_obs,result_scenes
    mid=len(indices)//2
    print(f'Splitting malformed batch into {mid} + {len(indices)-mid} images',flush=True)
    left=read_images(indices[:mid]);right=read_images(indices[mid:])
    result_obs,result_scenes=left[0]+right[0],left[1]+right[1]
   cache[part_hash]=result_obs;cache[part_hash+':scenes']=result_scenes;save()
   time.sleep(2.1)
   return result_obs,result_scenes
  batch_obs,batch_scenes=read_images(list(range(len(batch))))
  cache[key_hash]=batch_obs;cache[key_hash+':scenes']=batch_scenes;save()
  print(f'Vision: {offset+len(batch)}/{len(selected_frames)} frames; key {key_index+1}/{len(clients)}',flush=True)
  time.sleep(2.1)
 observations=[];scenes=[];failures=[]
 for offset in range(0,len(selected_frames),6):
  batch=selected_frames[offset:offset+6]
  key_hash=hashlib.sha256((model+''.join(str(f['path'])+str(f['timestamp']) for f in batch)).encode()).hexdigest()[:16]
  if key_hash not in cache:failures.append(batch[0]['label']);continue
  for obs in cache[key_hash]:
   i=int(obs.get('image_index',-1))
   if 0<=i<len(batch):
    entry=dict(obs);entry['timestamp']=batch[i]['timestamp'];entry['evidence']=batch[i]['label']+' — '+str(obs.get('evidence',''));observations.append(entry)
  for scene in cache.get(key_hash+':scenes',[]):
   i=int(scene.get('image_index',-1))
   if 0<=i<len(batch):
    entry=dict(scene);entry['timestamp']=batch[i]['timestamp'];entry['label']=batch[i]['label'];scenes.append(entry)
 return observations,scenes,model

def _format_transcript(transcript:list[dict])->str:
 return '\n'.join(f"[{float(x.get('start',0)):.1f}-{float(x.get('end',0)):.1f}s] {x.get('text','')}" for x in transcript)

def _format_scenes(scenes:list[dict])->str:
 lines=[]
 for s in sorted(scenes,key=lambda x:float(x.get('timestamp',0))):
  parts=[f"[{float(s.get('timestamp',0)):.1f}s]"]
  if s.get('source'):parts.append(f"({s['source']})")
  if s.get('description'):parts.append(str(s['description']))
  if s.get('on_screen_text'):parts.append('ON-SCREEN: '+str(s['on_screen_text']))
  if s.get('concepts'):parts.append('CONCEPTS: '+'; '.join(map(str,s['concepts'])))
  if s.get('actions'):parts.append('ACTIONS: '+'; '.join(map(str,s['actions'])))
  lines.append(' | '.join(parts))
 return '\n'.join(lines)

def _format_inventory(observations:list[dict])->str:
 files={}
 for obs in observations:
  path=str(obs.get('file_path') or 'unknown')
  files.setdefault(path,set()).update(int(x['line']) for x in obs.get('code_lines',[]) if str(x.get('line','')).isdigit())
 return '\n'.join(f"- {path}: {len(lines)} observed lines" for path,lines in sorted(files.items())) or '- none'

def _chunk_lines(text:str,limit:int)->list[str]:
 chunks=[];current=[];size=0
 for line in text.splitlines():
  if size+len(line)+1>limit and current:
   chunks.append('\n'.join(current));current=[];size=0
  current.append(line);size+=len(line)+1
 if current:chunks.append('\n'.join(current))
 return chunks or ['']

def _ask(clients:list,key_index:int,model:str,content:list,max_tokens:int=12000)->tuple[str,int]:
 start=key_index;exhausted=0
 while True:
  try:return _batch_request(clients[key_index],model,content,max_tokens),key_index
  except Exception as exc:
   message=str(exc)
   if any(t in message for t in ('429','insufficient_quota','rate limit','usage limits','concurrency')):
    exhausted+=1
    if exhausted>=len(clients):raise RuntimeError(f'All {len(clients)} API keys are out of quota') from exc
    key_index=(key_index+1)%len(clients);continue
   raise

def synthesize_learning(goal:str,sources:list[dict],transcript:list[dict],scenes:list[dict],observations:list[dict],keys:list[str]|None=None,model:str|None=None,client_factory=None,cache_path:Path|None=None,max_chars:int|None=None)->dict:
 """Turn transcript + scene notes + OCR/code evidence into a goal-driven learning report."""
 model=_check_model(model or AI_MODEL)
 clients=_clients(keys,client_factory);key_index=0
 limit=max_chars or MAX_SYNTHESIS_CHARS
 source_lines='\n'.join(f"- {s.get('name') or s.get('url') or s.get('path')} ({s.get('kind')})" for s in sources) or '- unknown'
 inventory=_format_inventory(observations)
 material='\n\n'.join([
  f'GOAL: {goal}',
  f'SOURCES:\n{source_lines}',
  f'RECONSTRUCTED FILES:\n{inventory}',
  'TRANSCRIPT:\n'+(_format_transcript(transcript) or '(no transcript available)'),
  'SCENE NOTES:\n'+(_format_scenes(scenes) or '(no scene notes available)'),
 ])
 cache={}
 if cache_path and Path(cache_path).exists():
  try:cache=json.loads(Path(cache_path).read_text(encoding='utf-8'))
  except Exception:cache={}
 cache_key=hashlib.sha256((model+'\n'+material).encode()).hexdigest()[:16]
 if cache_key in cache:return cache[cache_key]
 if len(material)<=limit:
  content=[{'type':'text','text':SYNTHESIS_PROMPT+'\n\nEVIDENCE:\n'+material}]
  payload,key_index=_ask(clients,key_index,model,content)
 else:
  notes=[]
  for chunk in _chunk_lines(material,limit):
   content=[{'type':'text','text':CHUNK_PROMPT+'\n\nGOAL: '+goal+'\n\nEXCERPT:\n'+chunk}]
   note,key_index=_ask(clients,key_index,model,content,4000)
   notes.append(note.strip())
  content=[{'type':'text','text':SYNTHESIS_PROMPT+'\n\nGOAL: '+goal+'\n\nSOURCES:\n'+source_lines+'\n\nRECONSTRUCTED FILES:\n'+inventory+'\n\nEXCERPT NOTES:\n'+'\n\n'.join(notes)}]
  payload,key_index=_ask(clients,key_index,model,content)
 parsed=_json(payload)
 if not isinstance(parsed,dict):raise ValueError('Learning synthesis did not return a JSON object')
 learning={
  'goal':goal,'model':model,
  'summary':str(parsed.get('summary','')),
  'what_happens':parsed.get('what_happens') if isinstance(parsed.get('what_happens'),list) else [],
  'concepts':parsed.get('concepts') if isinstance(parsed.get('concepts'),list) else [],
  'steps':parsed.get('steps') if isinstance(parsed.get('steps'),list) else [],
  'rules_or_parameters':parsed.get('rules_or_parameters') if isinstance(parsed.get('rules_or_parameters'),list) else [],
  'artifacts':parsed.get('artifacts') if isinstance(parsed.get('artifacts'),list) else [],
  'answers_to_goal':parsed.get('answers_to_goal') if isinstance(parsed.get('answers_to_goal'),list) else [],
  'open_questions':parsed.get('open_questions') if isinstance(parsed.get('open_questions'),list) else [],
  'confidence':str(parsed.get('confidence','low')),
 }
 if cache_path:
  cache[cache_key]=learning;Path(cache_path).write_text(json.dumps(cache,indent=2),encoding='utf-8')
 return learning
