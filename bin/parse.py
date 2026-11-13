#!/usr/bin/env python3
import os, sys, json, hashlib, math, re, traceback
from datetime import datetime, timezone
from pathlib import Path
from collections import defaultdict
from fitparse import FitFile
import gpxpy
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parent.parent
RAW=ROOT/'data/raw'; OUT=ROOT/'data/activities'; STATE=ROOT/'state'
SUPPORTED={'.fit':0,'.tcx':1,'.gpx':2,'.kml':3,'.csv':4}
RUN_TYPES={'running','run','trail','trail_running','treadmill','treadmill_running','virtual_run','jogging','course à pied','course','course_sur_tapis','trail running'}
def iso(x):
    if not x: return None
    if isinstance(x,str):
        try: x=datetime.fromisoformat(x.replace('Z','+00:00'))
        except Exception:return None
    if x.tzinfo is None: x=x.replace(tzinfo=timezone.utc)
    return x.astimezone(timezone.utc).isoformat().replace('+00:00','Z')
def num(x):
    try:
        if x is None:return None
        f=float(x)
        return f if math.isfinite(f) else None
    except (TypeError,ValueError): return None
def norm_type(x): return str(x or 'unknown').strip().lower().replace(' ','_').replace('-','_')
def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def fit_parse(p):
    f=FitFile(str(p)); f.parse()
    sess=next((m for m in f.get_messages('session')),None)
    if not sess: raise ValueError('FIT sans session')
    sv={x.name:x.value for x in sess}
    kind=norm_type(sv.get('sport') or sv.get('sub_sport') or 'unknown')
    start=iso(sv.get('start_time')); distance=num(sv.get('total_distance')); duration=num(sv.get('total_timer_time') or sv.get('total_elapsed_time'))
    records=[]
    for m in f.get_messages('record'):
        d={x.name:x.value for x in m}
        records.append({'t':iso(d.get('timestamp')),'d':num(d.get('distance')),'e':num(d.get('altitude')),'hr':num(d.get('heart_rate')),'cad':num(d.get('cadence'))})
    hravg=num(sv.get('avg_heart_rate')); hrmax=num(sv.get('max_heart_rate'))
    cadence=num(sv.get('avg_running_cadence'))
    out=build(p,'fit',kind,start,distance,duration,records,hravg,hrmax,cadence)
    speed=num(sv.get('avg_speed'))
    if speed is not None and distance and duration:
        out['_speed_consistency']=abs(distance-speed*duration)/distance
    return out
def tcx_parse(p):
    root=ET.parse(p).getroot(); ns={'t':'http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2'}
    acts=root.findall('.//t:Activity',ns)
    if not acts: raise ValueError('TCX sans activité')
    a=acts[0]; kind=norm_type(a.get('Sport','unknown')); pts=[]
    lap=a.find('t:Lap',ns); duration=distance=None
    if lap is not None:
        duration=num(lap.findtext('t:TotalTimeSeconds',namespaces=ns)); distance=num(lap.findtext('t:DistanceMeters',namespaces=ns))
    for tp in a.findall('.//t:Trackpoint',ns):
        hr=tp.findtext('t:HeartRateBpm/t:Value',namespaces=ns)
        pts.append({'t':iso(tp.findtext('t:Time',namespaces=ns)),'d':None,'e':num(tp.findtext('t:AltitudeMeters',namespaces=ns)),'hr':num(hr),'cad':num(tp.findtext('t:Cadence',namespaces=ns))})
    # Derive cumulative distance from geo positions when TCX lacks per-point distance.
    prev=None; total=0
    for tp,r in zip(a.findall('.//t:Trackpoint',ns),pts):
        pos=tp.find('t:Position',ns)
        if pos is not None:
            lat=num(pos.findtext('t:LatitudeDegrees',namespaces=ns)); lon=num(pos.findtext('t:LongitudeDegrees',namespaces=ns))
            if lat is not None and lon is not None:
                if prev:
                    from math import radians,sin,cos,atan2,sqrt
                    la1,lo1=map(radians,prev); la2,lo2=map(radians,(lat,lon)); z=sin((la2-la1)/2)**2+cos(la1)*cos(la2)*sin((lo2-lo1)/2)**2
                    total+=6371000*2*atan2(sqrt(z),sqrt(1-z))
                prev=(lat,lon); r['d']=total
    if distance is None and total>0: distance=total
    vals=[r['hr'] for r in pts if r['hr'] is not None]
    avg=num(lap.findtext('t:AverageHeartRateBpm/t:Value',namespaces=ns)) if lap is not None else None
    mx=num(lap.findtext('t:MaximumHeartRateBpm/t:Value',namespaces=ns)) if lap is not None else None
    cad=num(lap.findtext('t:Cadence',namespaces=ns)) if lap is not None else None
    return build(p,'tcx',kind,iso(a.findtext('t:Id',namespaces=ns)),distance,duration,pts,avg or (sum(vals)/len(vals) if vals else None),mx or (max(vals) if vals else None),cad)
def gpx_parse(p):
    g=gpxpy.parse(p.open(encoding='utf-8',errors='replace')); pts=[]
    for tr in g.tracks:
      for seg in tr.segments:
       for x in seg.points: pts.append({'t':iso(x.time),'d':None,'e':num(x.elevation),'hr':None,'cad':None,'lat':x.latitude,'lon':x.longitude})
    for rte in g.routes:
      for x in rte.points: pts.append({'t':iso(x.time),'d':None,'e':num(x.elevation),'hr':None,'cad':None,'lat':x.latitude,'lon':x.longitude})
    prev=None; dist=0
    from math import radians,sin,cos,atan2,sqrt
    for x in pts:
      if prev:
       la1,lo1=map(radians,(prev['lat'],prev['lon'])); la2,lo2=map(radians,(x['lat'],x['lon'])); z=sin((la2-la1)/2)**2+cos(la1)*cos(la2)*sin((lo2-lo1)/2)**2; dist+=6371000*2*atan2(sqrt(z),sqrt(1-z))
      x['d']=dist; prev=x
    start=next((x['t'] for x in pts if x.get('t')),None)
    secs=None
    ts=[datetime.fromisoformat(x['t'].replace('Z','+00:00')) for x in pts if x.get('t')]
    if len(ts)>1: secs=(ts[-1]-ts[0]).total_seconds()
    return build(p,'gpx','unknown',start,dist or None,secs,pts,None,None,None)
def parse_csv(p):
    import csv
    with p.open(encoding='utf-8-sig',newline='') as f: rows=list(csv.DictReader(f))
    if not rows: raise ValueError('CSV vide/non reconnu')
    def get(d,*ks):
      low={str(k).lower().replace(' ','_'):v for k,v in d.items()}
      return next((low[k] for k in ks if k in low),None)
    r=rows[0]; start=iso(get(r,'start_time','start_date','date','timestamp')); kind=norm_type(get(r,'activity_type','type','sport') or 'unknown')
    distance=num(get(r,'distance_m','distance_meters','distance'))
    if distance and distance<300: distance*=1000
    duration=num(get(r,'duration_seconds','moving_time_seconds','duration'))
    if duration and duration>36000: duration/=1000
    hrs=[num(get(x,'heart_rate','hr','heartrate')) for x in rows]; hrs=[x for x in hrs if x is not None]
    cad=[num(get(x,'cadence','running_cadence')) for x in rows]; cad=[x for x in cad if x is not None]
    return build(p,'csv',kind,start,distance,duration,[],sum(hrs)/len(hrs) if hrs else None,max(hrs) if hrs else None,sum(cad)/len(cad) if cad else None)
def build(p,fmt,kind,start,distance,duration,pts,hravg,hrmax,cadavg):
    start=iso(start)
    if distance is None:
      ds=[x['d'] for x in pts if x.get('d') is not None]
      distance=max(ds) if ds else None
    if duration is None:
      ts=[datetime.fromisoformat(x['t'].replace('Z','+00:00')) for x in pts if x.get('t')]
      if len(ts)>1:duration=(ts[-1]-ts[0]).total_seconds()
    if duration and distance and duration>0: pace=duration/(distance/1000)
    else: pace=None
    elev=[x.get('e') for x in pts if x.get('e') is not None]; up=down=0.0
    for a,b in zip(elev,elev[1:]):
      delta=b-a
      if delta>0:up+=delta
      else:down-=delta
    hrs=[x['hr'] for x in pts if x.get('hr') is not None]
    if hravg is None and hrs:hravg=sum(hrs)/len(hrs)
    if hrmax is None and hrs:hrmax=max(hrs)
    cads=[x['cad'] for x in pts if x.get('cad') is not None]
    if cadavg is None and cads:cadavg=sum(cads)/len(cads)
    splits=[]
    valid=[x for x in pts if x.get('d') is not None and x.get('t')]
    if valid:
      t0=datetime.fromisoformat(valid[0]['t'].replace('Z','+00:00')); next_km=1000.0; last_elapsed=0.0
      prev=valid[0]
      for cur in valid[1:]:
       pd,cd=prev['d'],cur['d']
       if cd>pd:
        while cd>=next_km:
         fraction=(next_km-pd)/(cd-pd)
         pt=datetime.fromisoformat(prev['t'].replace('Z','+00:00')); ct=datetime.fromisoformat(cur['t'].replace('Z','+00:00'))
         crossing=pt+(ct-pt)*fraction; elapsed=(crossing-t0).total_seconds(); segment=elapsed-last_elapsed
         if segment>0:splits.append({'km':len(splits)+1,'duree_secondes':round(segment,1),'allure_min_km':round(segment/60,2)})
         last_elapsed=elapsed; next_km+=1000.0
       prev=cur
    # Standard five-zone estimate scaled to observed max is avoided; zone values remain explicitly unavailable unless source provides zones.
    return {'id':hashlib.sha256((start or p.name).encode()).hexdigest()[:16],'date_debut':start,'type':kind,'format_source':fmt,'duree_secondes':round(duration,1) if duration is not None else None,'distance_metres':round(distance,1) if distance is not None else None,'allure_moyenne_sec_km':round(pace,1) if pace is not None else None,'splits_km':splits,'denivele_positif_metres':round(up,1) if elev else None,'denivele_negatif_metres':round(down,1) if elev else None,'fc_moyenne_bpm':round(hravg,1) if hravg is not None else None,'fc_max_bpm':hrmax,'temps_zones_fc_secondes':None,'cadence_moyenne_pas_min':round(cadavg,1) if cadavg is not None else None,'_source':str(p)}
def main():
 OUT.mkdir(parents=True,exist_ok=True); STATE.mkdir(parents=True,exist_ok=True)
 files=sorted(p for p in RAW.rglob('*') if p.is_file() and p.suffix.lower() in SUPPORTED)
 errors=[]; parsed=[]; hashes={}
 for p in files:
  try:
   h=digest(p); hashes[str(p.relative_to(RAW))]=h
   ext=p.suffix.lower()
   if ext=='.fit':a=fit_parse(p)
   elif ext=='.tcx':a=tcx_parse(p)
   elif ext=='.gpx':a=gpx_parse(p)
   elif ext=='.kml':
    root=ET.parse(p).getroot(); ns={'k':'http://www.opengis.net/kml/2.2'}; coords=[]
    for c in root.findall('.//k:coordinates',ns):
     for v in (c.text or '').split():
      bits=v.split(',');
      if len(bits)>=2:coords.append((float(bits[1]),float(bits[0]),float(bits[2]) if len(bits)>2 else None))
    class P: pass
    fake=[]
    from math import radians,sin,cos,atan2,sqrt
    dist=0; prev=None
    for lat,lon,ele in coords:
     if prev:
      la1,lo1=map(radians,prev);la2,lo2=map(radians,(lat,lon));z=sin((la2-la1)/2)**2+cos(la1)*cos(la2)*sin((lo2-lo1)/2)**2;dist+=6371000*2*atan2(sqrt(z),sqrt(1-z))
     fake.append({'t':None,'d':dist,'e':ele,'hr':None,'cad':None});prev=(lat,lon)
    a=build(p,'kml','unknown',None,dist or None,None,fake,None,None,None)
   else:a=parse_csv(p)
   a['_source_hash']=h; parsed.append(a)
  except Exception as e: errors.append({'fichier':str(p.relative_to(RAW)),'erreur':str(e)})
 # Choose canonical file format per activity; group close start timestamps and distance to deduplicate exports.
 groups=[]
 for a in sorted(parsed,key=lambda x:(x['date_debut'] or '',SUPPORTED.get('.'+x['format_source'],9))):
  found=None
  for g in groups:
   x=g[0];
   if a['date_debut'] and x['date_debut']:
    ta=datetime.fromisoformat(a['date_debut'].replace('Z','+00:00'));tb=datetime.fromisoformat(x['date_debut'].replace('Z','+00:00')); dt=abs((ta-tb).total_seconds())
   else:dt=999999
   exact_same=(dt<=2 and a.get('type')==x.get('type'))
   da=a.get('distance_metres');db=x.get('distance_metres')
   close=(da is None or db is None or abs(da-db)<=max(150,0.05*max(da,db)))
   if dt<=600 and a.get('type')==x.get('type') and (exact_same or close):found=g;break
  if found is None:groups.append([a])
  else:found.append(a)
 canonical=[]
 priority={'fit':0,'tcx':1,'gpx':2,'kml':3,'csv':4}
 for g in groups:
  a=sorted(g,key=lambda x:(priority.get(x['format_source'],9),x.get('_speed_consistency',0) if x['format_source']=='fit' else 0))[0]
  identity='|'.join([a.get('date_debut') or 'no-date',a.get('type') or 'unknown',str(round(a['distance_metres'])) if a.get('distance_metres') is not None else 'no-distance'])
  a['id']=hashlib.sha256(identity.encode()).hexdigest()[:16]
  a['formats_associes']=sorted(set(x['format_source'] for x in g)); a.pop('_source',None);a.pop('_source_hash',None);a.pop('_speed_consistency',None)
  canonical.append(a)
 canonical.sort(key=lambda x:(x['date_debut'] or '',x['id']))
 keep=set(); key_counts=defaultdict(int)
 for a in canonical:
  dt=a['date_debut'][:10] if a['date_debut'] else 'date-inconnue'; base=f"{dt}_{a['id']}.json"; key_counts[base]+=1
  key=base if key_counts[base]==1 else f"{dt}_{a['id']}_{key_counts[base]}.json"
  if key_counts[base]>1:a['id']=f"{a['id']}-{key_counts[base]}"
  keep.add(key)
  with (OUT/key).open('w') as f:json.dump(a,f,ensure_ascii=False,indent=2)
 for p in OUT.glob('*.json'):
  if p.name not in keep:p.unlink()
 json.dump({'files':hashes,'processed_at':datetime.now(timezone.utc).isoformat(),'activities':len(canonical)},open(STATE/'processed.json','w'),ensure_ascii=False,indent=2)
 json.dump(errors,open(STATE/'errors.json','w'),ensure_ascii=False,indent=2)
 print(json.dumps({'fichiers_trouves':len(files),'activites_normalisees':len(canonical),'erreurs':errors},ensure_ascii=False))
 if errors:sys.exit(1)
if __name__=='__main__':main()
