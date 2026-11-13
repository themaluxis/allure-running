#!/usr/bin/env python3
"""Génère des exports synthétiques façon Health Sync (FIT/TCX/GPX) pour tester le pipeline sans données réelles.

Usage : pip install fit-tool ; python tools/gen_synthetic.py <dossier_sortie>
Profil simulé : débutant, juin → novembre 2026, ~3 sorties/semaine, doublons FIT+TCX+GPX, un tapis, un trail, une marche.
"""
import math, random, sys, datetime as dt
from pathlib import Path
from fit_tool.fit_file_builder import FitFileBuilder
from fit_tool.profile.messages.record_message import RecordMessage
from fit_tool.profile.messages.session_message import SessionMessage
from fit_tool.profile.messages.lap_message import LapMessage
from fit_tool.profile.messages.file_id_message import FileIdMessage
from fit_tool.profile.messages.activity_message import ActivityMessage
from fit_tool.profile.messages.event_message import EventMessage
from fit_tool.profile.profile_type import FileType, Manufacturer, Sport, SubSport, Event, EventType, LapTrigger

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
random.seed(42)
LAT0, LON0 = 50.6760, 3.1670  # park loop

def loop_point(frac, radius_m=420, wobble=1.0):
    """Point on a rounded-rectangle-ish loop, frac in [0,1)."""
    a = frac * 2 * math.pi
    r = radius_m * (1 + 0.18 * math.cos(3 * a) + 0.05 * math.sin(5 * a)) * wobble
    dx = r * math.cos(a) * 1.35; dy = r * math.sin(a)
    lat = LAT0 + dy / 111320.0
    lon = LON0 + dx / (111320.0 * math.cos(math.radians(LAT0)))
    ele = 42 + 9 * math.sin(a * 2 + 0.6) + 4 * math.sin(a * 5)
    return lat, lon, ele

def simulate(start, dist_m, base_pace, hr_base, cad_base, kind='road', treadmill=False, intervals=False, hill=1.0):
    """Returns 1 Hz records: (t, lat, lon, ele, dist, speed, hr, cad)."""
    recs = []; d = 0.0; t = 0; hr = 95.0; prev_ll = None
    loop_len = 2 * math.pi * 420 * 1.2 * hill
    while d < dist_m:
        km = d / 1000
        # pace profile: warm-up slower first 800m, slight fatigue after 5k, end sprint last 300m
        pace = base_pace
        if d < 800: pace += 35 * (1 - d / 800)
        if km > 5: pace += (km - 5) * 4
        if dist_m - d < 300: pace -= 25
        if intervals:
            phase = (t // 60) % 4
            pace = base_pace - 55 if phase in (0, 1) else base_pace + 50
        pace += random.gauss(0, 6)
        speed = 1000 / max(pace, 150)
        d += speed; t += 1
        target_hr = hr_base + (base_pace - pace) * 0.35 + (km * 1.1)
        hr += (target_hr - hr) * 0.03 + random.gauss(0, 0.6)
        cad = cad_base + (base_pace - pace) * 0.12 + random.gauss(0, 1.5)
        if treadmill:
            lat = lon = None; ele = 40.0
        else:
            frac = (d / loop_len) % 1.0
            lat, lon, ele = loop_point(frac, wobble=hill)
            ele = ele * hill + random.gauss(0, 0.35)
            lat += random.gauss(0, 0.6) / 111320.0; lon += random.gauss(0, 0.6) / 111320.0
        recs.append((t, lat, lon, ele, d, speed, max(80, hr), max(140, cad)))
    return recs

def write_fit(path, start, recs, sport, sub_sport, calories):
    b = FitFileBuilder(auto_define=True, min_string_size=50)
    fid = FileIdMessage(); fid.type = FileType.ACTIVITY; fid.manufacturer = Manufacturer.SAMSUNG.value if hasattr(Manufacturer, 'SAMSUNG') else 1; fid.product = 1; fid.time_created = int(start.timestamp() * 1000); fid.serial_number = 12345
    b.add(fid)
    ev = EventMessage(); ev.event = Event.TIMER; ev.event_type = EventType.START; ev.timestamp = int(start.timestamp() * 1000); b.add(ev)
    laps = []; lap_start = 0; lap_d0 = 0.0
    for i, (t, lat, lon, ele, d, spd, hr, cad) in enumerate(recs):
        r = RecordMessage(); ts = int((start + dt.timedelta(seconds=t)).timestamp() * 1000); r.timestamp = ts
        if lat is not None: r.position_lat = lat; r.position_long = lon
        r.distance = d; r.altitude = ele; r.enhanced_altitude = ele; r.speed = spd; r.enhanced_speed = spd
        r.heart_rate = int(round(hr)); r.cadence = int(round(cad / 2)); r.fractional_cadence = (cad / 2) % 1
        b.add(r)
        if d - lap_d0 >= 1000 or i == len(recs) - 1:
            seg = recs[lap_start:i + 1]
            lap = LapMessage(); lap.timestamp = ts; lap.start_time = int((start + dt.timedelta(seconds=seg[0][0])).timestamp() * 1000)
            lap.total_elapsed_time = float(seg[-1][0] - seg[0][0] + 1); lap.total_timer_time = lap.total_elapsed_time
            lap.total_distance = d - lap_d0; lap.avg_heart_rate = int(sum(x[6] for x in seg) / len(seg)); lap.max_heart_rate = int(max(x[6] for x in seg))
            lap.avg_speed = (d - lap_d0) / lap.total_elapsed_time; lap.avg_cadence = int(sum(x[7] for x in seg) / len(seg) / 2); lap.lap_trigger = LapTrigger.DISTANCE
            lap.sport = sport; laps.append(lap); lap_start = i + 1; lap_d0 = d
    for lap in laps: b.add(lap)
    s = SessionMessage(); end_ts = int((start + dt.timedelta(seconds=recs[-1][0])).timestamp() * 1000)
    s.timestamp = end_ts; s.start_time = int(start.timestamp() * 1000); s.sport = sport; s.sub_sport = sub_sport
    s.total_elapsed_time = float(recs[-1][0]); s.total_timer_time = float(recs[-1][0]); s.total_distance = recs[-1][4]
    s.avg_speed = recs[-1][4] / recs[-1][0]; s.max_speed = max(x[5] for x in recs)
    s.avg_heart_rate = int(sum(x[6] for x in recs) / len(recs)); s.max_heart_rate = int(max(x[6] for x in recs))
    s.avg_cadence = int(sum(x[7] for x in recs) / len(recs) / 2); s.max_cadence = int(max(x[7] for x in recs) / 2)
    s.total_calories = calories; s.num_laps = len(laps); s.first_lap_index = 0
    eles = [x[3] for x in recs]; up = sum(max(0, b2 - a2) for a2, b2 in zip(eles, eles[1:]))
    s.total_ascent = int(up * 0.55); s.total_descent = int(up * 0.55)
    b.add(s)
    a = ActivityMessage(); a.timestamp = end_ts; a.total_timer_time = float(recs[-1][0]); a.num_sessions = 1
    b.add(a)
    b.build().to_file(str(path))

def iso(x): return x.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')

def write_tcx(path, start, recs, sport, calories):
    L = ['<?xml version="1.0" encoding="UTF-8"?>', '<TrainingCenterDatabase xmlns="http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2" xmlns:ns3="http://www.garmin.com/xmlschemas/ActivityExtension/v2">', '<Activities>', f'<Activity Sport="{sport}">', f'<Id>{iso(start)}</Id>']
    # laps per km
    lap_start = 0; lap_d0 = 0
    chunks = []
    for i, r in enumerate(recs):
        if r[4] - lap_d0 >= 1000 or i == len(recs) - 1:
            chunks.append(recs[lap_start:i + 1]); lap_start = i + 1; lap_d0 = r[4]
    for seg in chunks:
        st = start + dt.timedelta(seconds=seg[0][0])
        L.append(f'<Lap StartTime="{iso(st)}"><TotalTimeSeconds>{seg[-1][0]-seg[0][0]+1}</TotalTimeSeconds><DistanceMeters>{seg[-1][4]-seg[0][4]:.1f}</DistanceMeters><Calories>{int(calories/len(chunks))}</Calories><AverageHeartRateBpm><Value>{int(sum(x[6] for x in seg)/len(seg))}</Value></AverageHeartRateBpm><MaximumHeartRateBpm><Value>{int(max(x[6] for x in seg))}</Value></MaximumHeartRateBpm><Intensity>Active</Intensity><TriggerMethod>Distance</TriggerMethod><Track>')
        for (t, lat, lon, ele, d, spd, hr, cad) in seg:
            pos = f'<Position><LatitudeDegrees>{lat:.7f}</LatitudeDegrees><LongitudeDegrees>{lon:.7f}</LongitudeDegrees></Position>' if lat is not None else ''
            L.append(f'<Trackpoint><Time>{iso(start+dt.timedelta(seconds=t))}</Time>{pos}<AltitudeMeters>{ele:.1f}</AltitudeMeters><DistanceMeters>{d:.1f}</DistanceMeters><HeartRateBpm><Value>{int(hr)}</Value></HeartRateBpm><Extensions><ns3:TPX><ns3:Speed>{spd:.3f}</ns3:Speed><ns3:RunCadence>{int(cad/2)}</ns3:RunCadence></ns3:TPX></Extensions></Trackpoint>')
        L.append('</Track></Lap>')
    L += ['<Creator xsi:type="Device_t" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><Name>Galaxy Watch</Name></Creator>', '</Activity></Activities></TrainingCenterDatabase>']
    path.write_text('\n'.join(L), encoding='utf-8')

def write_gpx(path, start, recs, name):
    L = ['<?xml version="1.0" encoding="UTF-8"?>', '<gpx version="1.1" creator="Health Sync" xmlns="http://www.topografix.com/GPX/1/1" xmlns:gpxtpx="http://www.garmin.com/xmlschemas/TrackPointExtension/v1">', f'<trk><name>{name}</name><type>running</type><trkseg>']
    for (t, lat, lon, ele, d, spd, hr, cad) in recs:
        L.append(f'<trkpt lat="{lat:.7f}" lon="{lon:.7f}"><ele>{ele:.1f}</ele><time>{iso(start+dt.timedelta(seconds=t))}</time><extensions><gpxtpx:TrackPointExtension><gpxtpx:hr>{int(hr)}</gpxtpx:hr><gpxtpx:cad>{int(cad/2)}</gpxtpx:cad></gpxtpx:TrackPointExtension></extensions></trkpt>')
    L.append('</trkseg></trk></gpx>')
    path.write_text('\n'.join(L), encoding='utf-8')

# ---- schedule: June 15 → Nov 13 2026, beginner progression
tz = dt.timezone(dt.timedelta(hours=1))
day0 = dt.datetime(2026, 6, 15, 18, 30, tzinfo=tz)
plan = []
week = 0
while True:
    wstart = day0 + dt.timedelta(weeks=week)
    if wstart > dt.datetime(2026, 11, 13, tzinfo=tz): break
    prog = week / 21
    if week in (7, 8):  # holidays: fewer runs
        days = [(2, 'easy')]
    elif week < 3:
        days = [(0, 'easy'), (3, 'easy')]
    elif week < 10:
        days = [(0, 'easy'), (2, 'easy'), (5, 'long')]
    else:
        days = [(0, 'easy'), (2, 'intervals' if week % 2 else 'tempo'), (5, 'long')]
    if week == 15: days = [(0, 'easy'), (2, 'easy'), (4, 'easy'), (5, 'long')]  # a big week
    if week == 18: days = [(5, 'long')]  # sick week
    for dow, typ in days:
        start = wstart + dt.timedelta(days=dow, hours=random.choice([-11, -10, -1, 0, 0.5, 1]))
        if typ == 'easy': dist = 3000 + prog * 4000 + random.gauss(0, 300); pace = 410 - prog * 45; hr = 158 - prog * 10
        elif typ == 'long': dist = 5000 + prog * 7000 + random.gauss(0, 500); pace = 425 - prog * 40; hr = 156 - prog * 8
        elif typ == 'tempo': dist = 5000 + prog * 2000; pace = 360 - prog * 30; hr = 168 - prog * 4
        else: dist = 5500 + prog * 1500; pace = 390 - prog * 30; hr = 160
        cad = 160 + prog * 12
        plan.append((start, max(2500, dist), pace, hr, cad, typ))
    week += 1
# special sessions
plan.append((dt.datetime(2026, 9, 6, 9, 15, tzinfo=tz), 9200, 395, 150, 166, 'trail'))
plan.append((dt.datetime(2026, 10, 21, 19, 0, tzinfo=tz), 4500, 380, 152, 170, 'treadmill'))
plan.append((dt.datetime(2026, 11, 8, 10, 0, tzinfo=tz), 10300, 352, 165, 174, 'race'))  # 10 km race
plan.append((dt.datetime(2026, 8, 2, 16, 0, tzinfo=tz), 6000, 820, 110, 110, 'walk'))

manifest = []
for i, (start, dist, pace, hr, cad, typ) in enumerate(sorted(plan)):
    treadmill = typ == 'treadmill'
    recs = simulate(start, dist, pace, hr, cad, treadmill=treadmill, intervals=(typ == 'intervals'), hill=1.9 if typ == 'trail' else 1.0)
    cal = int(dist / 1000 * 68)
    stamp = start.strftime('%Y-%m-%d %H.%M')
    if typ == 'walk':
        write_fit(OUT / f'{stamp} Walking.fit', start, recs, Sport.WALKING, SubSport.GENERIC, cal)
        write_tcx(OUT / f'{stamp} Walking.tcx', start, recs, 'Other', cal)
    elif typ == 'trail':
        write_fit(OUT / f'{stamp} Running.fit', start, recs, Sport.RUNNING, SubSport.TRAIL, cal)
        write_gpx(OUT / f'{stamp} Running.gpx', start, recs, 'Trail du dimanche')
    elif treadmill:
        write_fit(OUT / f'{stamp} Running.fit', start, recs, Sport.RUNNING, SubSport.TREADMILL, cal)
    else:
        write_fit(OUT / f'{stamp} Running.fit', start, recs, Sport.RUNNING, SubSport.GENERIC, cal)
        if i % 3 == 0: write_tcx(OUT / f'{stamp} Running.tcx', start, recs, 'Running', cal)
        if i % 5 == 0: write_gpx(OUT / f'{stamp} Running.gpx', start, recs, 'Course')
    manifest.append(f'{stamp} {typ:10s} {dist/1000:5.1f} km  pace {pace/60:.2f}')
print('\n'.join(manifest)); print(len(plan), 'activities')
