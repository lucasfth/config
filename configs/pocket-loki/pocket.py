# -*- coding: utf-8 -*-
"""SDL handheld client; curl handles authenticated TLS outside the render loop."""
from __future__ import print_function
import json
import os
import subprocess
import sys
import threading
try:
    import Queue as queue
except ImportError:
    import queue

import pygame as pg

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = '/mnt/SDCARD/.tmp_update'
BG, PANEL = (13, 20, 29), (21, 33, 45)
TEXT, MUTED, MINT, INK = (235, 242, 249), (168, 189, 205), (111, 235, 200), (13, 25, 30)
KEYS = ['abcdefghij', 'klmnopqrst', 'uvwxyz0123', '456789?!.,', ' Space| Delete| Send'.split('|')]
MENU = ('Continue chat', 'Ask Loki', 'Work cartridge')


def request(events, base, cert, header, message=None, route='/thread'):
    command = [ROOT + '/bin/curl', '-q', '-fsSN', '--noproxy', '*', '--proto', '=https',
               '--cacert', cert, '--header', '@' + header, '--connect-timeout', '4', '--max-time', '65']
    if message is not None:
        command += ['-H', 'Content-Type: application/json', '--data-binary', json.dumps({'message': message})]
    if route.startswith('/handoff/'):
        command += ['--data-binary', '']
    command += ['--', base + (route if message is None else '/chat')]
    try:
        process = subprocess.Popen(command, stdout=subprocess.PIPE)
    except OSError:
        events.put(('error', 'Could not start the network client.'))
        events.put(('end', None))
        return
    events.put(('process', process))
    try:
        if message is None:
            data = process.stdout.read(300001)
            if process.wait() or len(data) > 300000:
                raise ValueError()
            events.put((route.split('/')[1] if route != '/thread' else 'history', json.loads(data)))
        else:
            done = False
            for line in iter(lambda: process.stdout.readline(65537), b''):
                if len(line) > 65536:
                    raise ValueError()
                event = json.loads(line)
                if 'delta' in event:
                    events.put(('delta', event['delta']))
                if event.get('done'):
                    done = True
            if process.wait() or not done:
                raise ValueError()
    except (ValueError, IOError, TypeError):
        events.put(('error', 'Connection interrupted. Try again.'))
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait()
        events.put(('end', None))


def wrap(font, value, width):
    lines = []
    for paragraph in value.split('\n'):
        line = ''
        for word in paragraph.split():
            part = (line + ' ' + word).lstrip()
            if font.size(part)[0] <= width:
                line = part
                continue
            if line:
                lines.append(line)
            line = ''
            for char in word:
                if font.size(line + char)[0] > width:
                    lines.append(line)
                    line = ''
                line += char
        lines.append(line)
    return lines


class App(object):
    def __init__(self):
        pg.display.init()
        pg.font.init()
        self.screen = pg.display.set_mode((640, 480), pg.FULLSCREEN)
        font = '/customer/app/Helvetica-Neue-2.ttf'
        self.small, self.body, self.title = [pg.font.Font(font, n) for n in (17, 22, 34)]
        self.mode, self.row, self.col, self.ky = 'home', 0, 0, 0
        self.selection = 0.0
        self.draft, self.notice = '', ''
        self.messages, self.pending = [], None
        self.offset = 0
        self.events = self.process = None
        self.animate = True
        self.cancelled = False
        self.cards, self.card, self.selected = [], None, 0

    def start(self, message=None, route='/thread'):
        if self.events is not None:
            return
        self.notice = ''
        self.cancelled = False
        self.events = queue.Queue()
        if message is not None:
            self.pending = [message, '']
            self.offset = 0
        try:
            with open(os.path.join(HERE, 'chat.url')) as f:
                base = f.read().strip().rstrip('/')
            if not base.startswith('https://'):
                raise ValueError()
        except (IOError, ValueError):
            self.notice, self.events, self.pending = 'Private connection is not configured.', None, None
            return
        args = (self.events, base, os.path.join(HERE, 'briefing.pem'), os.path.join(HERE, 'briefing.header'), message, route)
        task = threading.Thread(target=request, args=args)
        task.daemon = True
        task.start()

    def stop(self):
        self.cancelled = True
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()

    def pump(self):
        while self.events is not None:
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                return
            if kind == 'process':
                self.process = value
                if self.cancelled:
                    self.stop()
            elif kind == 'history' and not self.cancelled:
                self.messages = value
            elif kind == 'work' and not self.cancelled:
                if isinstance(value, list):
                    self.cards, self.selected = value, 0
                else:
                    self.card, self.offset = value, 0
            elif kind == 'handoff' and not self.cancelled:
                self.notice = 'Saved for your Mac.' if value.get('saved') is True else 'Not saved.'
            elif kind == 'delta' and not self.cancelled:
                if self.offset:
                    old = len(self.transcript())
                    self.pending[1] += value
                    self.offset += len(self.transcript()) - old
                else:
                    self.pending[1] += value
            elif kind == 'error' and not self.cancelled:
                self.notice = value
            elif kind == 'end':
                if self.pending and not self.notice and not self.cancelled:
                    self.messages.extend(dict(role=role, content=text) for role, text in zip(('user', 'assistant'), self.pending))
                self.pending = self.process = self.events = None
                if self.cancelled:
                    self.notice = 'Stopped. Continue when ready.'

    def input(self, key):
        # Onion v4.3.1-1 keymap_sw.h.
        a, b, y = (pg.K_SPACE, pg.K_RETURN), (pg.K_LCTRL, pg.K_ESCAPE), (pg.K_LALT,)
        if self.mode == 'home':
            if key in b:
                return False
            if key in y:
                self.animate = not self.animate
            if key in (pg.K_UP, pg.K_DOWN):
                self.row = (self.row + (1 if key == pg.K_DOWN else -1)) % len(MENU)
            if key in a:
                if self.row == 2:
                    self.mode, self.cards, self.card = 'work', [], None
                    self.start(route='/work')
                else:
                    self.mode = 'chat' if not self.row else 'type'
                    if not self.messages:
                        self.start()
        elif self.mode == 'work':
            if key in b:
                if self.events:
                    self.stop()
                elif self.card:
                    self.card, self.notice = None, ''
                else:
                    self.mode = 'home'
            elif self.cards and not self.events:
                if self.card:
                    if key in (pg.K_UP, pg.K_DOWN):
                        self.offset = max(0, min(len(self.work_lines()) - 9, self.offset + (1 if key == pg.K_DOWN else -1)))
                    if key in y:
                        self.start(route='/handoff/' + self.card['id'])
                elif key in a:
                    self.start(route='/work/' + self.cards[self.selected]['id'])
                elif key in (pg.K_UP, pg.K_DOWN):
                    self.selected = (self.selected + (1 if key == pg.K_DOWN else -1)) % len(self.cards)
        elif self.mode == 'chat':
            if key in b:
                if self.events:
                    self.stop()
                else:
                    self.mode = 'home'
            if key in y + a and not self.events:
                self.mode = 'type'
            if key in (pg.K_UP, pg.K_DOWN):
                self.offset = min(max(0, len(self.transcript()) - 9), max(0, self.offset + (1 if key == pg.K_UP else -1)))
        else:
            if key in b:
                self.mode = 'chat'
            elif key in y:
                self.draft = self.draft[:-1]
            elif key in (pg.K_UP, pg.K_DOWN):
                self.ky = (self.ky + (1 if key == pg.K_DOWN else -1)) % len(KEYS)
                self.col = min(self.col, len(KEYS[self.ky]) - 1)
            elif key in (pg.K_LEFT, pg.K_RIGHT):
                self.col = (self.col + (1 if key == pg.K_RIGHT else -1)) % len(KEYS[self.ky])
            elif key in a:
                char = KEYS[self.ky][self.col].strip()
                if char == 'Send':
                    if self.draft.strip() and not self.events:
                        self.start(self.draft.strip())
                        self.draft, self.mode = '', 'chat'
                elif char == 'Delete':
                    self.draft = self.draft[:-1]
                elif len(self.draft) < 280:
                    self.draft += ' ' if char == 'Space' else char
        return True

    def text(self, value, x, y, font=None, color=TEXT):
        self.screen.blit((font or self.body).render(value, True, color), (x, y))

    def transcript(self):
        messages = self.messages[-24:]
        if self.pending:
            messages = messages + [dict(role=role, content=text) for role, text in zip(('user', 'assistant'), self.pending)]
        lines = []
        for message in messages:
            lines.append(('YOU' if message['role'] == 'user' else 'LOKI', MINT))
            lines.extend((line, TEXT) for line in wrap(self.body, message['content'], 540))
            lines.append(('', TEXT))
        return lines

    def work_lines(self):
        c = self.card
        lines = wrap(self.body, c['title'], 548)
        lines += [c['workflow'], c['branch'] + ' / ' + c['status'], 'Checked ' + c['checked'][:16].replace('T', ' ') + ' UTC', '']
        for check in c['checks']:
            lines.extend(wrap(self.body, check['status'] + ': ' + check['name'], 548))
        return lines + ['No jobs reported.'] if not c['checks'] else lines

    def draw(self):
        self.screen.fill(BG)
        self.text('Pocket Loki', 32, 24, self.title)
        label = 'STREAMING' if self.pending and self.pending[1] else ('CONNECTING' if self.events else 'MIYOO EDITION')
        self.text(label, 426, 34, self.small, MINT)
        beat = (pg.time.get_ticks() // 130) % 4 if self.events and self.animate else 0
        pg.draw.polygon(self.screen, MINT, [(587, 35), (612, 28 + beat), (603, 43), (587, 48), (594, 41)], 0)
        pg.draw.line(self.screen, PANEL, (32, 77), (608, 77), 2)
        if self.mode == 'home':
            self.text('Your conversation, right where you left it.', 32, 101, self.body, MUTED)
            self.selection += (self.row - self.selection) * (0.32 if self.animate else 1.0)
            for i, title in enumerate(MENU):
                pg.draw.rect(self.screen, PANEL, (32, 157 + 76*i, 576, 62))
            pg.draw.rect(self.screen, MINT, (32, 157 + int(76*self.selection), 4, 62))
            for i, title in enumerate(MENU):
                self.text(title, 56, 173 + 76*i, color=MINT if i == self.row else TEXT)
            footer = 'A  Open     B  Exit     Y  Motion ' + ('on' if self.animate else 'off')
        elif self.mode == 'work':
            if self.card:
                for i, line in enumerate(self.work_lines()[self.offset:self.offset+9]):
                    self.text(line, 44, 99 + i*32)
            else:
                self.text('Config / Recent runs', 44, 98, color=MINT)
                for i, card in enumerate(self.cards):
                    color = MINT if i == self.selected else MUTED
                    self.text(card['status'] + '  /  ' + card['workflow'], 44, 138 + 49*i, self.small, color)
                    self.text(wrap(self.body, card['title'], 540)[0], 44, 156 + 49*i, color=color)
                if not self.cards and not self.events and not self.notice:
                    self.text('No runs reported.', 44, 140, color=MUTED)
            if self.notice:
                self.text(self.notice, 44, 406, self.small, MUTED)
            footer = 'B  Stop waiting' if self.events else ('Y  Save for Mac     B  Back' if self.card else 'A  Inspect run     B  Back')
        elif self.mode == 'type':
            pg.draw.rect(self.screen, PANEL, (32, 96, 576, 60))
            line = self.draft or 'Write a question'
            while self.body.size(line)[0] > 535:
                line = line[1:]
            self.text(line, 48, 113, color=TEXT if self.draft else MUTED)
            for row, keys in enumerate(KEYS):
                width = 576 // len(keys)
                for col, letter in enumerate(keys):
                    x, cy = 32 + col*width, 171 + 49*row
                    active = (row, col) == (self.ky, self.col)
                    pg.draw.rect(self.screen, MINT if active else PANEL, (x, cy, width-5, 43))
                    self.text(letter.strip().upper(), x+10, cy+10, self.small, INK if active else TEXT)
            footer = 'A  Select     B  Back     Y  Delete'
        else:
            lines = self.transcript()
            if not lines:
                self.text('No messages yet. Press Y to ask Loki.', 44, 115, color=MUTED)
            if lines:
                end = len(lines) - self.offset
                for i, (line, color) in enumerate(lines[max(0, end-9):end]):
                    self.text(line, 44, 98 + 33*i, color=color)
            if self.notice:
                self.text(self.notice, 44, 406, self.small, MUTED)
            footer = 'Up/Down  Scroll     B  Stop' if self.events else 'Up/Down  Scroll     Y  Reply     B  Menu'
        self.text(footer, 32, 446, self.small, MUTED)
        pg.display.flip()


def main():
    app = App()
    if '--smoke' in sys.argv:
        app.draw()
        app.input(pg.K_DOWN)
        calls = []
        app.start = lambda message=None, route='/thread': calls.append(route)
        app.input(pg.K_SPACE)
        assert app.mode == 'type'
        app.input(pg.K_SPACE)
        assert app.draft == 'a'
        app.input(pg.K_LALT)
        assert not app.draft
        app.draw()
        app.input(pg.K_LCTRL)
        assert app.mode == 'chat'
        app.messages = [dict(role='assistant', content='A very long message ' * 70)]
        assert all(app.body.size(line)[0] <= 540 for line, _ in app.transcript())
        app.input(pg.K_UP)
        assert app.offset == 1
        app.draw()
        app.input(pg.K_LCTRL)
        assert app.mode == 'home'
        app.row = 2
        app.input(pg.K_SPACE)
        assert app.mode == 'work' and calls[-1] == '/work'
        app.cards = [dict(id='123', title='Config check', workflow='CI', status='success')]
        app.draw()
        app.input(pg.K_SPACE)
        assert calls[-1] == '/work/123'
        app.card = dict(app.cards[0], branch='main', checked='2026-01-01T10:00:00',
                        checks=[dict(name='Unit tests', status='success')])
        app.offset = 0
        app.draw()
        app.input(pg.K_LALT)
        assert calls[-1] == '/handoff/123'
        app.input(pg.K_LCTRL)
        app.input(pg.K_LCTRL)
        assert app.mode == 'home' and not app.input(pg.K_LCTRL)
        print('SDL chat and Work Cartridge select, inspect, handoff and exit passed')
        return
    clock = pg.time.Clock()
    try:
        while True:
            for event in pg.event.get():
                if event.type == pg.QUIT or (event.type == pg.KEYDOWN and not app.input(event.key)):
                    return
            app.pump()
            app.draw()
            clock.tick(24)
    finally:
        app.stop()
        pg.quit()


if __name__ == '__main__':
    main()
