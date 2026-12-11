"""
test_turn_analytics.py: the relay's Google Analytics report for a stored turn
=============================================================================
    server\\.venv\\Scripts\\python.exe server\\tests\\test_turn_analytics.py

No network and no emulator: the opener is a stand-in for Google.
"""
import json
import os
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'functions'))

import turn_analytics as ta                                     # noqa: E402

KEYS = ('CS_GA_MEASUREMENT_ID', 'CS_GA_API_SECRET', 'CS_GA_ID_KEY')


class Reply:
    def __init__(self, status=204):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Opener:
    def __init__(self, status=204, error=None):
        self.status, self.error, self.calls = status, error, []

    def __call__(self, req, timeout=None):
        self.calls.append((req, timeout))
        if self.error:
            raise self.error
        return Reply(self.status)


def configure(on):
    for key in KEYS:
        os.environ.pop(key, None)
    if on:
        os.environ['CS_GA_MEASUREMENT_ID'] = 'G-TEST000001'
        os.environ['CS_GA_API_SECRET'] = 'secret-for-test'
        os.environ['CS_GA_ID_KEY'] = 'key-for-test'


def test_off_sends_nothing():
    for partial in ({}, {KEYS[0]: 'G-X'}, {KEYS[1]: 's'},
                    {KEYS[0]: 'G-X', KEYS[1]: 's'}):
        configure(False)
        os.environ.update(partial)
        op = Opener()
        assert ta.turn_submitted('uid-1', 5, opener=op) is False
        assert op.calls == []


def test_on_posts_one_event():
    configure(True)
    op = Opener()
    assert ta.turn_submitted('uid-1', 5, opener=op) is True
    (req, timeout), = op.calls
    parsed = urllib.parse.urlparse(req.full_url)
    query = urllib.parse.parse_qs(parsed.query)
    assert parsed.netloc == 'www.google-analytics.com'
    assert parsed.path == '/mp/collect'
    assert query['measurement_id'] == ['G-TEST000001']
    assert query['api_secret'] == ['secret-for-test']
    assert req.get_method() == 'POST'
    assert timeout == ta.TIMEOUT
    body = json.loads(req.data)
    (event,) = body['events']
    assert event['name'] == 'turn_submitted'
    assert event['params'] == {'turn': 5, 'engagement_time_msec': 1}


def test_payload_holds_no_identity():
    text = json.dumps(ta.payload('rfutch@example.com', 12))
    assert 'rfutch' not in text and 'example.com' not in text
    assert ta.client_id('a') == ta.client_id('a')
    assert ta.client_id('a') != ta.client_id('b')
    assert ta.client_id('a') != 'a'


def test_client_id_needs_the_key():
    assert ta.client_id('uid-1', 'one') != ta.client_id('uid-1', 'two')
    import hashlib
    old = hashlib.sha256(b'cs-resurgence-turn-analytics:uid-1').hexdigest()
    assert ta.client_id('uid-1', 'one') != old[:32]


def test_failures_never_raise():
    configure(True)
    assert ta.turn_submitted('u', 1, opener=Opener(status=500)) is False
    assert ta.turn_submitted('u', 1, opener=Opener(error=OSError('down'))) \
        is False
    assert ta.turn_submitted('u', 1, opener=Opener(error=TimeoutError())) \
        is False


if __name__ == '__main__':
    tests = [v for k, v in sorted(globals().items()) if k.startswith('test_')]
    for fn in tests:
        fn()
        print('ok', fn.__name__)
    configure(False)
    print(f'{len(tests)} passed')
