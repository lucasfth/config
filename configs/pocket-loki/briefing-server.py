#!/usr/bin/env python3
"""Serve one fixed Pocket Loki action over authenticated LAN HTTPS."""
import argparse
import hmac
import json
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import ssl
import time
import urllib.request


def briefing(key):
    now = datetime.now().astimezone().strftime('%A %d %B, %H:%M %Z')
    payload = {
        'model': 'hermes-agent',
        'input': f'Pocket Loki check-in at {now}. Give Lucas one short practical focus suggestion. '
                 'Answer in plain ASCII text in at most 180 characters. Do not use any tools, '
                 'look up personal information, take actions, or invent schedule details.',
        'store': False,
    }
    req = urllib.request.Request('http://127.0.0.1:8642/v1/responses', json.dumps(payload).encode(),
                                 {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=40) as response:
        data = json.load(response)
    parts = [part['text'] for item in data.get('output', []) if item.get('type') == 'message'
             for part in item.get('content', []) if part.get('type') == 'output_text']
    result = ' '.join(' '.join(parts).encode('ascii', 'replace').decode().split())
    if not result:
        raise ValueError('empty gateway response')
    return (result[:357] + '...' if len(result) > 360 else result).encode()


def serve(address, port, directory, gateway_key):
    expected = b'Bearer ' + (directory / 'device.token').read_bytes().strip()
    if len(expected) != 71:
        raise ValueError('invalid device token')
    cache = b''
    expires = 0
    next_attempt = 0

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            nonlocal cache, expires, next_attempt
            if self.path != '/briefing':
                self.send_error(404)
                return
            if not hmac.compare_digest(self.headers.get('Authorization', '').encode(), expected):
                self.send_error(401)
                return
            now = time.monotonic()
            if now >= expires:
                if now < next_attempt:
                    self.send_error(429)
                    return
                next_attempt = now + 60
                try:
                    cache = briefing(gateway_key)
                except (OSError, ValueError, KeyError, TypeError) as error:
                    print(f'Briefing upstream failure: {type(error).__name__}', flush=True)
                    self.send_error(502)
                    return
                expires = time.monotonic() + 300
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain; charset=us-ascii')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(cache)))
            self.end_headers()
            self.wfile.write(cache)

    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(directory / 'server.pem', directory / 'server.key')

    class Server(HTTPServer):
        def get_request(self):
            sock, peer = super().get_request()
            sock.settimeout(4)
            try:
                return tls.wrap_socket(sock, server_side=True), peer
            except OSError:
                sock.close()
                raise

    with Server((address, port), Handler) as server:
        server.serve_forever()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('address')
    parser.add_argument('port', type=int)
    parser.add_argument('directory', type=Path)
    parser.add_argument('hermes_env', type=Path)
    args = parser.parse_args()
    key = next(line.partition('=')[2].strip().strip('"\'')
               for line in args.hermes_env.read_text().splitlines() if line.startswith('API_SERVER_KEY='))
    if not key:
        parser.error('Hermes API key is empty')
    serve(args.address, args.port, args.directory, key)
