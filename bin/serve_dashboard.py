#!/usr/bin/python3
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from functools import partial
import json, os, socket, threading

# Les variables ALLURE_* ne servent qu'aux tests locaux ; en production les valeurs par défaut s'appliquent.
ROOT = Path(os.environ.get('ALLURE_ROOT') or '/home/dietpi/.hermes/running')
HOST = os.environ.get('ALLURE_HOST') or '192.168.1.112'
PORT = int(os.environ.get('ALLURE_PORT') or 8092)
PROXY_IP = os.environ.get('ALLURE_PROXY_IP') or '192.168.1.198'
PUBLIC_HOST = os.environ.get('ALLURE_PUBLIC_HOST') or 'run.maxencecaboche.fr'
PUBLIC_ORIGIN = os.environ.get('ALLURE_PUBLIC_ORIGIN') or f'https://{PUBLIC_HOST}'
UPDATE_SOCKET = '/run/running-dashboard-update.sock'
UPDATE_LOCK = threading.Lock()
# Réglages saisis dans le dashboard : un fichier JSON par clé, seul dossier où ce serveur écrit.
USER_DIR = ROOT / 'state' / 'user'
USER_KEYS = ('profil', 'programme', 'annotations')
USER_MAX_BYTES = 256 * 1024
USER_LOCK = threading.Lock()


def read_user():
    out = {}
    for k in USER_KEYS:
        try:
            v = json.loads((USER_DIR / f'{k}.json').read_text(encoding='utf-8'))
            out[k] = v if isinstance(v, dict) else None
        except (OSError, ValueError):
            out[k] = None
    return out


class DashboardHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, directory=None, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        self.send_header('Cache-Control', 'private, no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        super().end_headers()

    def log_message(self, fmt, *args):
        # Log method/path/status only; never log Authorization headers.
        super().log_message(fmt, *args)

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
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', '0')
        self.end_headers()
        return False

    def _same_origin(self):
        host = self.headers.get('Host', '')
        if host not in (PUBLIC_HOST, f'{PUBLIC_HOST}:443', f'{HOST}:{PORT}') or self.headers.get('Origin') != PUBLIC_ORIGIN:
            self._json(403, {'ok': False, 'error': 'Origine de requête refusée.'})
            return False
        return True

    def do_PUT(self):
        # PUT /api/state/<clé> : remplace un des fichiers de réglages (objet JSON, taille bornée).
        key = self.path[len('/api/state/'):] if self.path.startswith('/api/state/') else None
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
        try:
            with USER_LOCK:
                USER_DIR.mkdir(parents=True, exist_ok=True)
                tmp = USER_DIR / f'{key}.json.tmp'
                tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding='utf-8')
                tmp.replace(USER_DIR / f'{key}.json')
        except OSError:
            self._json(500, {'ok': False, 'error': 'Écriture impossible sur le serveur.'})
            return
        self._json(200, {'ok': True})

    def do_GET(self):
        if self.path == '/api/state':
            if self._proxy_only():
                self._json(200, {'ok': True, **read_user()})
            return
        if self.path not in ('/', '/dashboard.html'):
            self.send_error(404)
            return
        if self._proxy_only():
            self.path = '/dashboard.html'
            super().do_GET()

    def do_HEAD(self):
        if self.path not in ('/', '/dashboard.html'):
            self.send_error(404)
            return
        if self._proxy_only():
            self.path = '/dashboard.html'
            super().do_HEAD()

    def do_POST(self):
        if self.path != '/api/update':
            self.send_error(404)
            return
        if not self._proxy_only():
            return
        if not self._same_origin():
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            length = -1
        if length != 0 or self.headers.get('Transfer-Encoding'):
            self._json(400, {'ok': False, 'error': 'Corps de requête inattendu.'})
            return
        if not UPDATE_LOCK.acquire(blocking=False):
            self._json(409, {'ok': False, 'error': 'Une mise à jour est déjà en cours.'})
            return
        try:
            before = (ROOT / 'dashboard.html').stat().st_mtime_ns
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as trigger:
                trigger.settimeout(900)
                trigger.connect(UPDATE_SOCKET)
                trigger.shutdown(socket.SHUT_WR)
                while trigger.recv(4096):
                    pass
            after = (ROOT / 'dashboard.html').stat().st_mtime_ns
        except (OSError, TimeoutError):
            self._json(503, {'ok': False, 'error': 'Déclencheur indisponible ou délai dépassé. Vérifie le journal de running-dashboard-update.'})
            return
        finally:
            UPDATE_LOCK.release()
        if after <= before:
            self._json(503, {'ok': False, 'error': 'La mise à jour a échoué. Vérifie le journal de running-dashboard-update.'})
            return
        self._json(200, {'ok': True, 'message': 'Mise à jour terminée.'})


if __name__ == '__main__':
    if not (ROOT / 'dashboard.html').is_file():
        raise SystemExit('dashboard.html absent : génère-le avec running.sh dashboard')
    server = ThreadingHTTPServer((HOST, PORT), partial(DashboardHandler, directory=str(ROOT)))
    server.daemon_threads = True
    print(f'Allure dashboard listening on http://{HOST}:{PORT}', flush=True)
    server.serve_forever()
