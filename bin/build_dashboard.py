#!/usr/bin/env python3
import json
from pathlib import Path
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parent.parent
ACT=ROOT/'data/activities'; TEMPLATE=ROOT/'dashboard.template.html'; OUT=ROOT/'dashboard.html'
def main():
 activities=[]
 for p in sorted(ACT.glob('*.json')):
  with p.open() as f: activities.append(json.load(f))
 payload={'generated_at':datetime.now(timezone.utc).isoformat(),'activities':activities}
 html=TEMPLATE.read_text(encoding='utf-8').replace('__RUNNING_DATA__',json.dumps(payload,ensure_ascii=False,separators=(',',':')).replace('</','<\\/'))
 OUT.write_text(html,encoding='utf-8')
 print(json.dumps({'dashboard':str(OUT),'activites_incluses':len(activities),'genere_le':payload['generated_at']},ensure_ascii=False))
if __name__=='__main__': main()
