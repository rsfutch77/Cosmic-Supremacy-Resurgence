"""
turn_analytics.py: one Google Analytics event for each stored turn submission

The relay reports a `turn_submitted` event to a GA4 data stream through the
Measurement Protocol, so the stream's Active users counts players who sent a
turn recently. Nothing is sent from the launcher or the game.

Three environment variables turn it on; any one empty turns it off:

    CS_GA_MEASUREMENT_ID    the stream's id, G-XXXXXXXXXX
    CS_GA_API_SECRET        the stream's Measurement Protocol API secret
    CS_GA_ID_KEY            the key the client id is hashed with

The secret and the key belong in the function's environment, never in the
repo.

The event carries the turn number and a client id that is a keyed hash of the
player's uid, so nobody without the key can link a uid to it. It carries no
name, no civilisation, no email and no address, and Google sees only the
relay's own address.
"""
import hashlib
import hmac
import json
import os
import urllib.request

ENDPOINT = 'https://www.google-analytics.com/mp/collect'

# Seconds the relay waits on Google before it gives up and answers the player.
TIMEOUT = float(os.environ.get('CS_GA_TIMEOUT', '2'))

EVENT = 'turn_submitted'

def client_id(uid: str, key: str = None) -> str:
    """A stable id for one player that is not their uid."""
    key = os.environ.get('CS_GA_ID_KEY', '') if key is None else key
    return hmac.new(key.encode(), uid.encode(),
                    hashlib.sha256).hexdigest()[:32]


def payload(uid: str, turn: int) -> dict:
    """The Measurement Protocol body for one submission.

    `engagement_time_msec` is what makes GA count the event toward Active
    users.
    """
    return {
        'client_id': client_id(uid),
        'events': [{
            'name': EVENT,
            'params': {'turn': int(turn), 'engagement_time_msec': 1},
        }],
    }


def enabled() -> bool:
    return bool(os.environ.get('CS_GA_MEASUREMENT_ID')
                and os.environ.get('CS_GA_API_SECRET')
                and os.environ.get('CS_GA_ID_KEY'))


def turn_submitted(uid: str, turn: int, opener=urllib.request.urlopen) -> bool:
    """Report one stored submission; True when Google accepted it.

    Never raises: a refused or slow Google must not fail a player's submission.
    `opener` is a seam for tests.
    """
    if not enabled():
        return False
    url = (f"{ENDPOINT}?measurement_id={os.environ['CS_GA_MEASUREMENT_ID']}"
           f"&api_secret={os.environ['CS_GA_API_SECRET']}")
    req = urllib.request.Request(
        url, data=json.dumps(payload(uid, turn)).encode(),
        headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with opener(req, timeout=TIMEOUT) as resp:
            return 200 <= resp.status < 300
    except Exception:                                           # noqa: BLE001
        return False
