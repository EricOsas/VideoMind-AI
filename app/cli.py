from __future__ import annotations
import argparse,json,sys,time
from pathlib import Path
from . import pipeline
from .config import DATA

def main(argv:list[str]|None=None):
 p=argparse.ArgumentParser(prog='python -m app.cli',description='Ingest one or more videos (YouTube URLs or local files) and produce source reconstruction plus a goal-driven learning report.')
 p.add_argument('sources',nargs='+',help='YouTube URLs or local video paths')
 p.add_argument('--goal','-g',default='',help='What to learn or build from the video(s)')
 p.add_argument('--start',type=float,default=0.0,help='Start time in seconds')
 p.add_argument('--end',type=float,default=None,help='End time in seconds')
 p.add_argument('--out','-o',default=None,help='Output directory')
 p.add_argument('--model',default=None,help='Vision model override (must be in AI_MODELS)')
 p.add_argument('--json',action='store_true',help='Print result paths as JSON')
 args=p.parse_args(argv)
 out=Path(args.out) if args.out else DATA/'outputs'/('cli-'+time.strftime('%Y%m%d-%H%M%S'))
 sources=[]
 for s in args.sources:
  if s.startswith(('https://www.youtube.com/','https://youtube.com/','https://youtu.be/')):sources.append({'kind':'youtube','url':s,'name':s})
  else:sources.append({'kind':'file','path':str(Path(s).resolve()),'name':Path(s).name})
 def progress(stage,pct,extra):print(f'[{int(pct):3d}%] {stage}',file=sys.stderr,flush=True)
 summary=pipeline.run_pipeline(out/'work',out,sources,args.goal,args.start,args.end,on_progress=progress,model=args.model)
 result={'output_dir':str(out),'zip':str(out/'reconstructed-project.zip'),'report_md':str(out/'project'/'VIDEOMIND_ANALYSIS_REPORT.md'),'report_json':str(out/'project'/'VIDEOMIND_ANALYSIS_REPORT.json'),'files':summary['files'],'derived_artifacts':summary['derived_artifacts'],'learning_summary':summary['learning_summary']}
 if args.json:print(json.dumps(result,indent=2))
 else:
  print(f"Output: {out}\nReport: {result['report_md']}\nZIP: {result['zip']}\nLearning: {result['learning_summary']}")
if __name__=='__main__':main()
