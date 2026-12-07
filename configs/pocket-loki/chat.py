#!/usr/bin/env python3
"""Expose only Pocket Loki's canonical Hermes Bot Chat to the handheld."""
import argparse
import hmac
import json
import os
import ssl
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen
import subprocess

import work

BOT = 'http://127.0.0.1:8642/p/pocket-loki/api/sessions'


def bot_request(key, path, body=None):
    headers = {'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'}
    data = None if body is None else json.dumps(body).encode()
    with urlopen(Request(BOT + path, data, headers), timeout=55) as response:
        return json.load(response)


def bot_path(key):
    rows = bot_request(key, '?title=Bot%20Chat&include_hidden=1')['data']
    ids = [row['id'] for row in rows if row.get('title') == 'Bot Chat']
    if len(ids) != 1 or not ids[0]:
        raise ValueError('canonical Bot Chat not found or ambiguous')
    return '/' + quote(ids[0], safe='')


def serve(address, port, directory, key):
    directory.mkdir(mode=0o700, exist_ok=True)
    token = (directory / 'device.token').read_bytes().strip()
    if len(token) != 64:
        raise ValueError('invalid device token')
    next_turn = 0

    def load():
        rows = bot_request(key, bot_path(key) + '/messages?limit=24')['data']
        return [dict(role=row['role'], content=row['content'][:8192]) for row in rows
                if row.get('role') in ('user', 'assistant') and isinstance(row.get('content'), str)
                and row['content'].strip()]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def allowed(self):
            if not hmac.compare_digest(self.headers.get('Authorization', '').encode(), b'Bearer ' + token):
                self.send_error(401)
                return False
            return True

        def reply(self, body, kind):
            self.send_response(200)
            self.send_header('Content-Type', kind)
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            if body is not None:
                self.wfile.write(body)

        def do_GET(self):
            if not self.allowed():
                return
            path = self.path
            if path not in ('/thread', '/work') and not path.startswith('/work/'):
                self.send_error(404)
                return
            try:
                if path == '/work':
                    data = work.cards()
                elif path.startswith('/work/'):
                    data = work.detail(path[len('/work/'):])
                else:
                    data = load()
                body = json.dumps(data).encode()
            except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
                self.send_error(502)
                return
            self.reply(body, 'application/json')

        def event(self, **data):
            self.wfile.write(json.dumps(data).encode() + b'\n')
            self.wfile.flush()

        def do_POST(self):
            nonlocal next_turn
            if not self.allowed():
                return
            if self.path.startswith('/handoff/'):
                try:
                    data = work.handoff(directory, self.path[len('/handoff/'):])
                except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
                    self.send_error(502)
                    return
                self.reply(json.dumps(data).encode(), 'application/json')
                return
            if self.path != '/chat':
                self.send_error(404)
                return
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 1 <= length <= 2048:
                    raise ValueError()
                prompt = json.loads(self.rfile.read(length))['message'].strip()
                if not 1 <= len(prompt) <= 400:
                    raise ValueError()
            except (ValueError, KeyError, TypeError, AttributeError, OSError):
                self.send_error(400)
                return
            now = time.monotonic()
            if now < next_turn:
                self.send_error(429)
                return
            next_turn = now + 3
            self.reply(None, 'application/x-ndjson')
            try:
                self.event(ready=True)
                result = bot_request(key, bot_path(key) + '/chat', {'message': prompt})
                answer = result.get('message', {}).get('content')
                if not isinstance(answer, str) or not answer.strip():
                    raise ValueError('no completed reply')
                self.event(delta=answer[:8192])
                self.event(done=True)
            except (OSError, ValueError, KeyError, TypeError):
                try:
                    self.event(error='Check Continue chat before resending.')
                except OSError:
                    pass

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
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('address')
    parser.add_argument('port', type=int)
    parser.add_argument('directory', type=Path)
    parser.add_argument('env', type=Path)
    args = parser.parse_args()
    key = next(line.partition('=')[2].strip() for line in args.env.read_text().splitlines()
               if line.startswith('API_SERVER_KEY='))
    if not key:
        parser.error('empty profile API key')
    serve(args.address, args.port, args.directory, key)
