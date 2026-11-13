#!/usr/bin/env python3
import json,sys
from pathlib import Path
from datetime import datetime,timedelta,timezone
ROOT=Path(__file__).resolve().parent.parent; OUT=ROOT/'data/activities'; STATE=ROOT/'state'
def load():
 a=[]
 for p in OUT.glob('*.json'):
  try:a.append(json.load(open(p)))
  except Exception:pass
 return sorted(a,key=lambda x:x.get('date_debut') or '')
def running(a):
 t=(a.get('type') or '').lower().replace('-','_').replace(' ','_')
 return t in {'running','run','trail','trail_running','treadmill','treadmill_running','virtual_run','jogging','course','course_à_pied','course_sur_tapis'} or 'trail' in t or 'treadmill' in t

def main():
 verb=sys.argv[1]; acts=load(); ra=[a for a in acts if running(a)]
 try: sync=json.load(open(STATE/'sync-state.json'))
 except Exception:sync={}
 try: errors=json.load(open(STATE/'errors.json'))
 except Exception:errors=[]
 if verb=='status':
  recent=max((x.get('date_debut') for x in acts if x.get('date_debut')),default=None)
  print(json.dumps({'nombre_activites':len(acts),'date_derniere_activite':recent,'date_dernier_sync':sync.get('last_sync'),'erreurs':errors},ensure_ascii=False,indent=2));return
 if verb=='last':
  if not ra:print(json.dumps({'activite':None,'date_dernier_fichier_recu':latest_file()},ensure_ascii=False,indent=2));return
  print(json.dumps({'activite':ra[-1]},ensure_ascii=False,indent=2));return
 now=datetime.now().astimezone();
 if verb=='today': start=now.replace(hour=0,minute=0,second=0,microsecond=0)
 elif verb=='week':start=(now-timedelta(days=now.weekday())).replace(hour=0,minute=0,second=0,microsecond=0)
 else:start=now.replace(day=1,hour=0,minute=0,second=0,microsecond=0)
 selected=[]
 for a in ra:
  if not a.get('date_debut'):continue
  d=datetime.fromisoformat(a['date_debut'].replace('Z','+00:00')).astimezone(now.tzinfo)
  if start<=d<=now:selected.append(a)
 total_d=sum(x.get('distance_metres') or 0 for x in selected);total_t=sum(x.get('duree_secondes') or 0 for x in selected)
 print(json.dumps({'periode':verb,'debut_periode':start.isoformat(),'fin_periode':now.isoformat(),'nombre_activites':len(selected),'totaux':{'distance_metres':round(total_d,1),'duree_secondes':round(total_t,1),'denivele_positif_metres':round(sum(x.get('denivele_positif_metres') or 0 for x in selected),1),'denivele_negatif_metres':round(sum(x.get('denivele_negatif_metres') or 0 for x in selected),1)},'activites':selected,'date_dernier_fichier_recu':latest_file()},ensure_ascii=False,indent=2))
def latest_file():
 files=[p for p in (ROOT/'data/raw').rglob('*') if p.is_file()]
 if not files:return None
 return datetime.fromtimestamp(max(p.stat().st_mtime for p in files)).astimezone().isoformat()
if __name__=='__main__':main()
