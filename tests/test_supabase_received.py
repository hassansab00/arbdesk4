"""Each process says how many bytes Supabase sent it, and nothing private."""
import gzip
import http.server
import importlib.util
import json
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'scripts'), str(ROOT / 'tools')]
import common  # noqa: E402
import supabase_received  # noqa: E402

BODY = gzip.compress(json.dumps([{'a': 1}] * 5000).encode())


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Encoding', 'gzip')
        if 'chunked' in self.path:
            self.send_header('Transfer-Encoding', 'chunked')
            self.end_headers()
            for part in (BODY[:40], BODY[40:]):
                self.wfile.write(b'%x\r\n%s\r\n' % (len(part), part))
            self.wfile.write(b'0\r\n\r\n')
            return
        self.send_header('Content-Length', str(len(BODY)))
        self.end_headers()
        self.wfile.write(BODY)

    def log_message(self, *a):
        pass


@pytest.fixture
def server(monkeypatch):
    s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{s.server_port}'
    monkeypatch.setattr(common, '_config', {'url': url, 'key': 'sb_secret_x'})
    monkeypatch.setattr(common, '_received', {})
    monkeypatch.setenv('NO_PROXY', '127.0.0.1')
    yield url
    s.shutdown()
    s.server_close()


def test_it_counts_the_compressed_bytes_and_names_only_the_table(server):
    assert len(common.rest('bands', {'token': 'eq.private'})) == 5000
    common.rest('bands')
    line = common.received_line()
    assert supabase_received.parse('2026-12-31T00:00Z ' + line) == [
        {'bytes': 2 * len(BODY), 'requests': 2, 'top': {'bands': 2 * len(BODY)}}]
    assert 'private' not in line and 'sb_secret' not in line


def test_a_body_sent_in_chunks_is_counted_too(server):
    """Supabase's usual answer. It read 0 on the first live run."""
    assert len(common.rest('chunked')) == 5000
    assert common._received == {'chunked': (1, len(BODY))}


def test_importing_the_helpers_twice_does_not_count_twice(server):
    spec = importlib.util.spec_from_file_location('common_again', ROOT / 'scripts' / 'common.py')
    spec.loader.exec_module(importlib.util.module_from_spec(spec))
    common.rest('chunked')
    assert common._received == {'chunked': (1, len(BODY))}


def test_another_host_is_not_counted_and_no_reads_say_nothing(server):
    common._get(f'{server}/rest/v1/bands')     # no key: a public request
    assert common.received_line() is None


def test_a_response_it_cannot_measure_is_still_returned(server):
    class Odd:
        status_code = 200
        url = None
        raw = object()
    odd = Odd()
    assert common._quota_observe(('http', 'x'), odd) is odd


def test_the_totals_add_up():
    assert supabase_received.add([
        {'bytes': 3, 'requests': 1, 'top': {'a': 3}},
        {'bytes': 5, 'requests': 2, 'top': {'a': 1, 'b': 4}}])[:2] == (8, 3)
