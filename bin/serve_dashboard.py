#!/usr/bin/python3
"""Serveur du dashboard ALLURE : une page par profil, réglages par profil, bouton de mise à jour.

L'authentification est faite par le reverse proxy HTTPS ; seul le proxy peut joindre ce serveur.
Le profil affiché vient de `?p=<profil>` (mémorisé dans un cookie) ; sans indication, c'est le profil
par défaut de profiles.json. Il n'y a pas de contrôle d'accès entre profils : toute personne
authentifiée par le proxy peut ouvrir l'un ou l'autre.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from typing import Any
import json, os, re, socket, subprocess, sys, threading, time

# Les variables ALLURE_* ne servent qu'aux tests locaux ; en production les valeurs par défaut s'appliquent.
ROOT = Path(os.environ.get('ALLURE_ROOT') or '/home/dietpi/.hermes/running')
HOST = os.environ.get('ALLURE_HOST') or '192.168.1.22'
PORT = int(os.environ.get('ALLURE_PORT') or 8092)
PROXY_IP = os.environ.get('ALLURE_PROXY_IP') or '192.168.1.21'
PUBLIC_HOST = os.environ.get('ALLURE_PUBLIC_HOST') or 'run.maxencecaboche.fr'
PUBLIC_ORIGIN = os.environ.get('ALLURE_PUBLIC_ORIGIN') or f'https://{PUBLIC_HOST}'
UPDATE_SOCKET = os.environ.get('ALLURE_UPDATE_SOCKET') or '/run/running-dashboard-update.sock'
UPDATE_LOCK = threading.Lock()       # tenu par le thread de mise à jour pendant toute sa durée
UPDATE_JOB_LOCK = threading.Lock()   # protège UPDATE_JOB
UPDATE_JOB = {'state': 'idle'}       # dernière mise à jour : state = idle | running | ok | error
PROGRAM_PUSH_JOB_LOCK = threading.Lock()
PROGRAM_PUSH_JOB: dict[str, Any] = {'state': 'idle'}
PROGRAM_PUSH_SOCKET = os.environ.get('ALLURE_GARMIN_SOCKET') or '/run/running-garmin-sync.sock'
# Réglages saisis dans le dashboard : un fichier JSON par clé, seul endroit où ce serveur écrit.
# `demande` = bilan de la semaine envoyé à Hermes ; `proposition` (semaine suivante écrite par Hermes) est en lecture seule.
USER_KEYS = ('profil', 'programme', 'annotations', 'demande')
READ_KEYS = USER_KEYS + ('proposition',)
USER_MAX_BYTES = 256 * 1024
USER_LOCK = threading.Lock()
COOKIE = 'allure_profil'
# Fichiers d'installation sur l'écran d'accueil du téléphone (PWA), communs à tous les profils.
STATIC_FILES = {'/manifest.webmanifest': ('manifest.webmanifest', 'application/manifest+json'), '/icon-192.png': ('icon-192.png', 'image/png'),
                '/icon-512.png': ('icon-512.png', 'image/png'), '/apple-touch-icon.png': ('apple-touch-icon.png', 'image/png')}


def load_profiles():
    """(profil par défaut, {profil: dossier}). Relu à chaque requête : ajouter un profil ne demande pas de redémarrage."""
    try:
        d = json.loads((ROOT / 'profiles.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        d = {}
    default = d.get('defaut') or 'defaut'
    out = {}
    for pid in (d.get('profils') or {default: {}}):
        if re.fullmatch(r'[a-z0-9]{1,24}', pid):
            out[pid] = ROOT if pid == default else ROOT / 'profiles' / pid
    if default not in out:
        out[default] = ROOT
    return default, out


def update_job():
    with UPDATE_JOB_LOCK:
        return dict(UPDATE_JOB)


def run_update(pid, root):
    """Thread de fond : déclenche running-dashboard-update via sa socket et attend la fin. UPDATE_LOCK est déjà pris."""
    page = root / 'dashboard.html'
    error = None
    tail = b''
    try:
        before = page.stat().st_mtime_ns if page.exists() else 0
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as trigger:
            trigger.settimeout(1200)
            trigger.connect(UPDATE_SOCKET)
            trigger.sendall(f'{pid}\n'.encode('ascii'))  # le service de mise à jour lit le profil sur son entrée
            trigger.shutdown(socket.SHUT_WR)
            while chunk := trigger.recv(4096):
                tail = (tail + chunk)[-4096:]  # sortie du script (stdout/stderr hérités de la socket)
        after = page.stat().st_mtime_ns if page.exists() else 0
        if after <= before:
            lines = [l for l in tail.decode('utf-8', 'replace').splitlines() if l.strip()]
            detail = f' Dernier message : {lines[-1][:300]}' if lines else ''
            error = f'La mise à jour a échoué.{detail} Voir le journal de running-dashboard-update.'
    except (OSError, TimeoutError) as exc:
        error = f'Déclencheur indisponible ou délai dépassé ({type(exc).__name__}). Voir le journal de running-dashboard-update.'
    except Exception as exc:  # noqa: BLE001 - le thread ne doit jamais laisser l'état bloqué sur « running »
        error = f'Erreur inattendue : {type(exc).__name__}: {exc}'
    finally:
        with UPDATE_JOB_LOCK:
            UPDATE_JOB.update({'state': 'error' if error else 'ok', 'finished_at': time.time(), 'error': error})
        UPDATE_LOCK.release()
    print(f'update {pid}: {"KO " + error if error else "OK"}', flush=True)


def program_push_job(pid):
    with PROGRAM_PUSH_JOB_LOCK:
        job = dict(PROGRAM_PUSH_JOB)
    if job.get('profile') not in (None, pid):
        return {'state': 'running' if job.get('state') == 'running' else 'idle', 'autre_profil': True}
    return job


def run_program_push(pid):
    """Push the server-stored programme through the profile-isolated Garmin MCP worker."""
    error = None
    result = None
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as trigger:
            trigger.settimeout(270)
            trigger.connect(PROGRAM_PUSH_SOCKET)
            trigger.sendall(f'{pid}\npush-program\n'.encode('ascii'))
            trigger.shutdown(socket.SHUT_WR)
            chunks = []
            while chunk := trigger.recv(4096):
                chunks.append(chunk)
        text = b''.join(chunks).decode('utf-8', 'replace').strip()
        try:
            result = json.loads(text)
        except ValueError:
            result = None
        if not isinstance(result, dict) or result.get('profile') != pid:
            error = 'Réponse invalide du worker Garmin.'
        elif result.get('ok') is not True:
            error = 'L’envoi Garmin a échoué ou nécessite une vérification.'
    except (OSError, TimeoutError) as exc:
        error = f'Worker Garmin indisponible ou délai dépassé ({type(exc).__name__}).'
    except Exception as exc:  # noqa: BLE001 - l'état de tâche ne doit jamais rester bloqué
        error = f'Erreur du worker Garmin ({type(exc).__name__}).'
    finally:
        safe_result = None
        if isinstance(result, dict):
            allowed = ('profile', 'sent', 'already', 'blocked', 'failed', 'needs_review', 'message')
            safe_result = {key: result[key] for key in allowed if key in result}
        with PROGRAM_PUSH_JOB_LOCK:
            PROGRAM_PUSH_JOB.update({
                'state': 'error' if error else 'ok', 'finished_at': time.time(),
                'error': error, 'result': safe_result,
            })
        UPDATE_LOCK.release()
    print(f'garmin program push {pid}: {"KO" if error else "OK"}', flush=True)


def read_user(root):
    out = {}
    for k in READ_KEYS:
        try:
            v = json.loads((root / 'state' / 'user' / f'{k}.json').read_text(encoding='utf-8'))
            out[k] = v if isinstance(v, dict) else None
        except (OSError, ValueError):
            out[k] = None
    return out


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = 'Allure'

    def end_headers(self):
        self.send_header('Cache-Control', 'private, no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        super().end_headers()

    def _json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _proxy_only(self):
        # User authentication is handled by the HTTPS reverse proxy.
        if self.client_address and self.client_address[0] == PROXY_IP:
            return True
        self.send_response(403)
        self.send_header('Content-Length', '0')
        self.end_headers()
        return False

    def _same_origin(self):
        host = self.headers.get('Host', '')
        if host not in (PUBLIC_HOST, f'{PUBLIC_HOST}:443', f'{HOST}:{PORT}') or self.headers.get('Origin') != PUBLIC_ORIGIN:
            self._json(403, {'ok': False, 'error': 'Origine de requête refusée.'})
            return False
        return True

    def _route(self):
        """(chemin, profil, dossier du profil, profil donné explicitement dans l'URL)."""
        u = urlsplit(self.path)
        default, profiles = load_profiles()
        asked = (parse_qs(u.query).get('p') or [None])[0]
        if asked in profiles:
            return u.path, asked, profiles[asked], True
        try:
            saved = SimpleCookie(self.headers.get('Cookie', '')).get(COOKIE)
            saved = saved.value if saved else None
        except Exception:  # noqa: BLE001 - cookie illisible : on l'ignore
            saved = None
        pid = saved if saved in profiles else default
        return u.path, pid, profiles[pid], False

    def _page(self, head_only=False):
        path, pid, root, explicit = self._route()
        if path == '/api/state' and not head_only:
            if self._proxy_only():
                self._json(200, {'ok': True, 'profil_allure': pid, **read_user(root)})
            return
        if path == '/api/update/status' and not head_only:
            if self._proxy_only():
                job = update_job()
                if job.get('profil') not in (None, pid):
                    job = {'state': 'running' if job.get('state') == 'running' else 'idle', 'autre_profil': True}
                self._json(200, {'ok': True, 'job': job})
            return
        if path == '/api/programme/garmin-push/status' and not head_only:
            if self._proxy_only():
                self._json(200, {'ok': True, 'job': program_push_job(pid)})
            return
        if path in STATIC_FILES:
            if not self._proxy_only():
                return
            name, ctype = STATIC_FILES[path]
            try:
                body = (ROOT / 'dashboard' / 'pwa' / name).read_bytes()
            except OSError:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            if not head_only:
                self.wfile.write(body)
            return
        if path not in ('/', '/dashboard.html'):
            self.send_error(404)
            return
        if not self._proxy_only():
            return
        try:
            body = (root / 'dashboard.html').read_bytes()
        except OSError:
            body = '<!doctype html><meta charset="utf-8"><title>Allure</title><p style="font:16px system-ui;padding:2em">Le dashboard de ce profil n\'a pas encore été généré.</p>'.encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        if explicit:
            self.send_header('Set-Cookie', f'{COOKIE}={pid}; Path=/; Max-Age=31536000; SameSite=Lax; Secure; HttpOnly')
        self.end_headers()
        if not head_only:
            self.wfile.write(body)

    def do_GET(self):
        self._page()

    def do_HEAD(self):
        self._page(head_only=True)

    def do_PUT(self):
        # PUT /api/state/<clé>?p=<profil> : remplace un des fichiers de réglages (objet JSON, taille bornée).
        path, pid, root, _ = self._route()
        key = path[len('/api/state/'):] if path.startswith('/api/state/') else None
        if key not in USER_KEYS:
            self.send_error(404)
            return
        if not self._proxy_only() or not self._same_origin():
            return
        try:
            length = int(self.headers.get('Content-Length', ''))
        except ValueError:
            length = -1
        if not 0 < length <= USER_MAX_BYTES or self.headers.get('Transfer-Encoding'):
            self._json(413 if length > USER_MAX_BYTES else 400, {'ok': False, 'error': 'Taille de requête refusée.'})
            return
        try:
            value = json.loads(self.rfile.read(length).decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            value = None
        if not isinstance(value, dict):
            self._json(400, {'ok': False, 'error': 'Un objet JSON est attendu.'})
            return
        user_dir = root / 'state' / 'user'
        try:
            with USER_LOCK:
                user_dir.mkdir(parents=True, exist_ok=True)
                tmp = user_dir / f'{key}.json.tmp'
                tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding='utf-8')
                tmp.replace(user_dir / f'{key}.json')
        except OSError:
            self._json(500, {'ok': False, 'error': 'Écriture impossible sur le serveur.'})
            return
        self._json(200, {'ok': True})

    def _accept_proposal(self, root):
        # POST /api/programme/accepter?p=<profil> {"id": "..."} : intègre la semaine proposée par Hermes au programme.
        try:
            length = int(self.headers.get('Content-Length', ''))
        except ValueError:
            length = -1
        if not 0 < length <= 1024 or self.headers.get('Transfer-Encoding'):
            self._json(400, {'ok': False, 'error': 'Corps de requête inattendu.'})
            return
        try:
            pid_ = json.loads(self.rfile.read(length).decode('utf-8')).get('id')
        except (ValueError, UnicodeDecodeError, AttributeError):
            pid_ = None
        if not isinstance(pid_, str) or not re.fullmatch(r'p-[0-9-]{1,40}', pid_):
            self._json(400, {'ok': False, 'error': 'Identifiant de proposition invalide.'})
            return
        env = {'PATH': '/usr/bin:/bin', 'HOME': os.environ.get('HOME', '/tmp'), 'STATE_DIR': str(root / 'state'),
               'ACTIVITIES_DIR': str(root / 'data' / 'activities'), 'ATHLETE_FILE': str(root / 'athlete.json'),
               'HEALTH_DIR': str(root / 'data' / 'health'), 'WEATHER_DIR': str(root / 'data' / 'weather')}
        try:
            with USER_LOCK:
                r = subprocess.run([sys.executable, str(ROOT / 'bin' / 'programme.py'), 'accept', pid_], env=env,
                                   capture_output=True, text=True, timeout=60)
            res = json.loads(r.stdout or '{}')
        except (OSError, ValueError, subprocess.TimeoutExpired):
            self._json(500, {'ok': False, 'error': 'Application impossible sur le serveur.'})
            return
        if not res.get('ok'):
            self._json(409, {'ok': False, 'error': ' ; '.join(res.get('erreurs') or ['Proposition refusée.'])})
            return
        self._json(200, {'ok': True, 'avertissements': res.get('avertissements') or []})

    def do_POST(self):
        path, pid, root, _ = self._route()
        if path == '/api/programme/accepter':
            if self._proxy_only() and self._same_origin():
                self._accept_proposal(root)
            return
        if path == '/api/programme/garmin-push':
            if not self._proxy_only() or not self._same_origin():
                return
            try:
                length = int(self.headers.get('Content-Length', '0'))
            except ValueError:
                length = -1
            if length != 0 or self.headers.get('Transfer-Encoding'):
                self._json(400, {'ok': False, 'error': 'Corps de requête inattendu.'})
                return
            if not UPDATE_LOCK.acquire(blocking=False):
                with PROGRAM_PUSH_JOB_LOCK:
                    job = dict(PROGRAM_PUSH_JOB)
                if job.get('state') == 'running' and job.get('profile') == pid:
                    self._json(202, {'ok': True, 'job': job})
                else:
                    self._json(409, {'ok': False, 'error': 'Une mise à jour ou un envoi Garmin est déjà en cours.'})
                return
            with PROGRAM_PUSH_JOB_LOCK:
                PROGRAM_PUSH_JOB.clear()
                PROGRAM_PUSH_JOB.update({'state': 'running', 'profile': pid, 'started_at': time.time()})
                job = dict(PROGRAM_PUSH_JOB)
            threading.Thread(target=run_program_push, args=(pid,), daemon=True, name=f'garmin-push-{pid}').start()
            self._json(202, {'ok': True, 'job': job})
            return
        if path != '/api/update':
            self.send_error(404)
            return
        if not self._proxy_only() or not self._same_origin():
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            length = -1
        if length != 0 or self.headers.get('Transfer-Encoding'):
            self._json(400, {'ok': False, 'error': 'Corps de requête inattendu.'})
            return
        # La mise à jour dure 1 à 2 minutes : plus que le délai du reverse proxy / de Cloudflare. On répond donc 202
        # tout de suite et la page interroge GET /api/update/status jusqu'à la fin.
        if not UPDATE_LOCK.acquire(blocking=False):
            job = update_job()
            if job.get('state') == 'running' and job.get('profil') == pid:
                self._json(202, {'ok': True, 'job': job})  # déjà lancée pour ce profil : la page suit celle-ci
            else:
                self._json(409, {'ok': False, 'error': 'Une mise à jour est déjà en cours pour un autre profil.'})
            return
        with UPDATE_JOB_LOCK:
            UPDATE_JOB.clear()
            UPDATE_JOB.update({'state': 'running', 'profil': pid, 'started_at': time.time()})
            job = dict(UPDATE_JOB)
        threading.Thread(target=run_update, args=(pid, root), daemon=True, name=f'update-{pid}').start()
        self._json(202, {'ok': True, 'job': job})


if __name__ == '__main__':
    if not (ROOT / 'dashboard.html').is_file():
        raise SystemExit('dashboard.html absent : génère-le avec running.sh dashboard')
    server = ThreadingHTTPServer((HOST, PORT), DashboardHandler)
    server.daemon_threads = True
    print(f'Allure dashboard listening on http://{HOST}:{PORT}', flush=True)
    server.serve_forever()
