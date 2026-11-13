#!/usr/bin/python3
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from functools import partial
import base64, hmac, json, os, socket, threading

ROOT = Path(os.environ.get('RUNNING_ROOT', Path(__file__).resolve().parent.parent))
AUTH_FILE = Path(os.environ.get('RUNNING_DASHBOARD_AUTH_FILE', ROOT / 'state/dashboard.auth'))
HOST = os.environ.get('RUNNING_DASHBOARD_HOST', '127.0.0.1')
PORT = int(os.environ.get('RUNNING_DASHBOARD_PORT', '8092'))
UPDATE_SOCKET = os.environ.get('RUNNING_UPDATE_SOCKET', '/run/running-dashboard-update.sock')
EXPECTED_ORIGIN = f'http://{HOST}:{PORT}'
UPDATE_LOCK = threading.Lock()


def load_credentials():
    raw = AUTH_FILE.read_text(encoding='utf-8').strip()
    username, password = raw.split(':', 1)
    if not username or not password:
        raise RuntimeError('Identifiants dashboard invalides')
    return username, password


class AuthHandler(SimpleHTTPRequestHandler):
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

    def _authorized(self):
        username, password = load_credentials()
        header = self.headers.get('Authorization', '')
        try:
            scheme, encoded = header.split(' ', 1)
            supplied = base64.b64decode(encoded, validate=True).decode('utf-8')
            user, pw = supplied.split(':', 1)
        except Exception:
            user, pw, scheme = '', '', ''
        ok = scheme.lower() == 'basic' and hmac.compare_digest(user, username) and hmac.compare_digest(pw, password)
        if not ok:
            self.send_response(401)
            self.send_header('WWW-Authenticate', 'Basic realm="Allure Running", charset="UTF-8"')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', '0')
            self.end_headers()
        return ok

    def do_GET(self):
        if self.path not in ('/', '/dashboard.html'):
            self.send_error(404)
            return
        if self._authorized():
            self.path = '/dashboard.html'
            super().do_GET()

    def do_HEAD(self):
        if self.path not in ('/', '/dashboard.html'):
            self.send_error(404)
            return
        if self._authorized():
            self.path = '/dashboard.html'
            super().do_HEAD()

    def do_POST(self):
        if self.path != '/api/update':
            self.send_error(404)
            return
        if not self._authorized():
            return
        # Basic auth over HTTP is vulnerable to cross-site request forgery unless
        # writes require an exact same-origin browser request.
        if self.headers.get('Host') != f'{HOST}:{PORT}' or self.headers.get('Origin') != EXPECTED_ORIGIN:
            self._json(403, {'ok': False, 'error': 'Origine de requête refusée.'})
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
    load_credentials()
    server = ThreadingHTTPServer((HOST, PORT), partial(AuthHandler, directory=str(ROOT)))
    server.daemon_threads = True
    print(f'Allure dashboard listening on http://{HOST}:{PORT}', flush=True)
    server.serve_forever()
