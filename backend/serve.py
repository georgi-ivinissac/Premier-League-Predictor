"""Start the local read-only HTTP API and responsive browser application."""

import argparse
import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from backend.api import FootballApi, NotFoundError
from backend.canonical import CanonicalStore
from backend.config import PROJECT_ROOT
from backend.temporal import DataError


WEB_ROOT = PROJECT_ROOT / 'web'
DATABASE_LOCK = threading.RLock()
STATIC_TYPES = {
    '/': ('index.html', 'text/html; charset=utf-8'),
    '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
    '/styles.css': ('styles.css', 'text/css; charset=utf-8'),
}


def handler_for(database):
    store = CanonicalStore(database, check_same_thread=False)

    class ApplicationHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urlsplit(self.path)
            if parsed.path in STATIC_TYPES:
                filename, content_type = STATIC_TYPES[parsed.path]
                try:
                    content = (WEB_ROOT / filename).read_bytes()
                except OSError:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header('Content-Type', content_type)
                self.send_header('Content-Length', str(len(content)))
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.end_headers()
                self.wfile.write(content)
                return
            if not parsed.path.startswith('/api/'):
                self.send_error(404)
                return
            try:
                params = {key: values[-1] for key, values in parse_qs(
                    parsed.query, keep_blank_values=True).items()}
                with DATABASE_LOCK:
                    payload = FootballApi(store).get(parsed.path, params)
                self._json(200, {'data': payload})
            except NotFoundError as exc:
                self._json(404, {'error': {'code': 'not_found', 'message': str(exc).strip("'")}})
            except DataError as exc:
                self._json(400, {'error': {'code': 'invalid_request', 'message': str(exc)}})
            except (OSError, ValueError) as exc:
                logging.exception('Request failed while reading application data')
                self._json(500, {'error': {'code': 'application_error',
                                           'message': 'The requested data could not be loaded.'}})
            except Exception:
                logging.exception('Unhandled API request failure')
                self._json(500, {'error': {'code': 'application_error',
                                           'message': 'The request could not be completed.'}})

        def _json(self, status, payload):
            content = json.dumps(payload, ensure_ascii=False, allow_nan=False,
                                 separators=(',', ':')).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(content)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, format_string, *args):
            logging.info('%s - %s', self.address_string(), format_string % args)

    ApplicationHandler.close_store = store.close
    return ApplicationHandler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path,
                        default=PROJECT_ROOT / 'data' / 'canonical' / 'football.sqlite')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('--port must be between 1 and 65535')
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    server = ThreadingHTTPServer((args.host, args.port), handler_for(args.database))
    logging.info('Serving Football Predictor at http://%s:%s', *server.server_address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logging.info('Stopping Football Predictor service')
    finally:
        server.server_close()
        server.RequestHandlerClass.close_store()


if __name__ == '__main__':
    main()
