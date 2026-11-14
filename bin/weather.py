#!/usr/bin/env python3
"""Récupère la météo de chaque sortie de course (Open-Meteo, sans clé) et la met en cache.

Seules une position arrondie à ~1 km et une date partent vers l'API. Un échec réseau n'est jamais
bloquant : la sortie reste simplement sans météo et sera retentée à la prochaine exécution.
"""
import json
import statistics
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from common import WEATHER, load_activities, read_json, write_json

HOURLY = 'temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,wind_speed_10m,wind_gusts_10m,weather_code'
MAX_FETCH = 40


def position(a):
    f = a.get('flux') or {}
    for lat, lon in zip(f.get('lat') or [], f.get('lon') or []):
        if lat is not None and lon is not None:
            return lat, lon
    return None


def fetch(base, lat, lon, day0, day1):
    q = urllib.parse.urlencode({'latitude': round(lat, 2), 'longitude': round(lon, 2), 'start_date': day0, 'end_date': day1,
                                'hourly': HOURLY, 'timezone': 'UTC', 'wind_speed_unit': 'kmh'})
    req = urllib.request.Request(f'{base}?{q}', headers={'User-Agent': 'allure-running/1 (dashboard personnel)'})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode('utf-8'))['hourly']


def main():
    runs = [a for a in load_activities(enrich=False) if a.get('course') and a.get('date_debut') and a.get('duree_secondes')]
    known = [p for p in (position(a) for a in runs) if p]
    home = (statistics.median(p[0] for p in known), statistics.median(p[1] for p in known)) if known else None
    WEATHER.mkdir(parents=True, exist_ok=True)
    done = failed = 0; now = datetime.now(timezone.utc)
    for a in reversed(runs):
        cache = WEATHER / f"{a['id']}.json"
        if (read_json(cache, None) or {}).get('temperature_c') is not None or done + failed >= MAX_FETCH:
            continue
        pos = position(a) or home
        if not pos:
            continue
        start = datetime.fromisoformat(a['date_debut'].replace('Z', '+00:00'))
        end = start + timedelta(seconds=a['duree_secondes']); mid = start + (end - start) / 2
        recent = (now - start).days < 6
        sources = [('prevision', 'https://api.open-meteo.com/v1/forecast'), ('archive', 'https://archive-api.open-meteo.com/v1/archive')]
        h = None; src = None
        for src, base in (sources if recent else sources[::-1]):
            try:
                h = fetch(base, pos[0], pos[1], start.strftime('%Y-%m-%d'), end.strftime('%Y-%m-%d'))
                if h and any(v is not None for v in h.get('temperature_2m', [])):
                    break
                h = None
            except Exception:  # noqa: BLE001 - réseau, quota, JSON : on retentera plus tard
                h = None
        if not h:
            failed += 1; continue
        times = [datetime.fromisoformat(t).replace(tzinfo=timezone.utc) for t in h['time']]
        valid = [i for i, v in enumerate(h['temperature_2m']) if v is not None]
        i = min(valid, key=lambda k: abs((times[k] - mid).total_seconds()))
        during = [k for k in valid if times[k] + timedelta(hours=1) > start and times[k] < end]
        rain = sum(h['precipitation'][k] or 0 for k in during) if h.get('precipitation') else None
        get = lambda name: (h.get(name) or [None] * len(times))[i]  # noqa: E731
        write_json(cache, {'temperature_c': get('temperature_2m'), 'ressenti_c': get('apparent_temperature'),
                           'humidite_pct': get('relative_humidity_2m'), 'vent_kmh': get('wind_speed_10m'),
                           'rafales_kmh': get('wind_gusts_10m'), 'precipitations_mm': round(rain, 1) if rain is not None else None,
                           'code_wmo': get('weather_code'), 'heure_utc': h['time'][i], 'source': f'open-meteo ({src})',
                           'position_approx': not position(a)})
        done += 1
    print(json.dumps({'meteo_recuperee': done, 'echecs': failed, 'sorties': len(runs)}, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except Exception as e:  # noqa: BLE001 - la météo ne doit jamais faire échouer la mise à jour
        print(json.dumps({'meteo_erreur': f'{type(e).__name__}: {e}'}, ensure_ascii=False))
    sys.exit(0)
