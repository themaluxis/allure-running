#!/usr/bin/env python3
import json,sys,subprocess,os
from pathlib import Path
from datetime import datetime,timezone,timedelta
ROOT=Path(__file__).resolve().parent.parent;STATE=Path(os.environ.get('STATE_DIR') or ROOT/'state');RAW=Path(os.environ.get('RAW_DIR') or ROOT/'data/raw')
def main():
 out=[]
 try:r=subprocess.run(['rclone','lsd',f"{os.environ.get('RCLONE_REMOTE','gdrive')}:{os.environ.get('DRIVE_FOLDER','Health Sync')}"],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True,timeout=40)
 except Exception as e:r=None;err=str(e)
 else:err=r.stderr.strip()
 if r is None or r.returncode:
  out.append('Accès Google Drive en échec (rclone/token) : '+(err or 'erreur inconnue'))
 try:s=json.load(open(STATE/'sync-state.json'))
 except Exception:s={}
 if s.get('last_sync_ok') is False:out.append('Dernière synchronisation en échec : '+str(s.get('last_sync_error')))
 files=[p for p in RAW.rglob('*') if p.is_file()]
 if files:
  try:
   st=json.load(open(STATE/'sync-state.json')); ever=st.get('last_sync')
   if ever:
    t=datetime.fromisoformat(ever); newest=max(datetime.fromtimestamp(p.stat().st_mtime,tz=t.tzinfo) for p in files)
    if (datetime.now(t.tzinfo)-newest).days>7:out.append('Aucun nouveau fichier reçu depuis plus de 7 jours (des fichiers ont déjà été reçus).')
  except Exception:pass
 try: errs=json.load(open(STATE/'errors.json'))
 except Exception:errs=[]
 for e in errs:
  out.append('Erreur de traitement/synchronisation : '+str(e.get('erreur','inconnue')))
 for line in dict.fromkeys(out):print(line)
if __name__=='__main__':main()
