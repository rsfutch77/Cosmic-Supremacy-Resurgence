"""
vt_scan.py: a release's zip and each of its executables, scanned on VirusTotal.

    python release/vt_scan.py dist/CosmicSupremacy-Resurgence-v0.9.0.zip
    python release/vt_scan.py dist/CosmicSupremacy-Resurgence-v0.9.0.zip --lookup

Release Checklist REL-4. The site cannot scan the files inside a zip this size,
so each .exe in the staged folder beside the zip is sent on its own as well. A
file VirusTotal already knows by its SHA-256 is not sent again. `--lookup`
sends nothing and reports only what is already known.

Uses the public API: 4 requests a minute, 500 a day, for non-commercial use.
Every file sent is shared with VirusTotal's community and partners, so only a
release that is about to be published is scanned. The key is read from
`CS_VT_APIKEY`, or from `release/virustotal_key.txt` (gitignored), and is
never printed.

Writes `<zip>.virustotal.json` beside the zip and prints one line per file.
The exit code is 1 when any engine calls a file malicious.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

API = "https://www.virustotal.com/api/v3"
KEY_ENV = "CS_VT_APIKEY"
KEY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "virustotal_key.txt")
DIRECT_LIMIT = 32 * 1024 * 1024     # bytes; larger files go through upload_url
GAP_S = 15.5                        # seconds between requests, for 4 a minute
WAIT_S = 20 * 60                    # how long a scan may take before giving up


def api_key() -> str:
    key = os.environ.get(KEY_ENV, "").strip()
    if not key and os.path.exists(KEY_FILE):
        with open(KEY_FILE, encoding="utf-8") as fh:
            key = fh.read().strip()
    if not key:
        sys.exit(f"no VirusTotal key: set {KEY_ENV} or write {KEY_FILE}")
    return key


class Client:
    """The public API, paced to its per-minute limit."""

    def __init__(self, key: str):
        self.key = key
        self.last = 0.0
        self.calls = 0

    def _send(self, req: urllib.request.Request, timeout: float = 120.0):
        wait = self.last + GAP_S - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        req.add_header("x-apikey", self.key)
        req.add_header("accept", "application/json")
        self.calls += 1
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, json.load(resp)
        except urllib.error.HTTPError as exc:
            body = exc.read()
            try:
                return exc.code, json.loads(body)
            except ValueError:
                return exc.code, {"error": {"message": body[:200].decode("latin-1")}}
        finally:
            self.last = time.monotonic()

    def get(self, url: str):
        return self._send(urllib.request.Request(url))

    def post_file(self, url: str, path: str):
        boundary = uuid.uuid4().hex
        with open(path, "rb") as fh:
            data = fh.read()
        head = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
                f"filename=\"{os.path.basename(path)}\"\r\n"
                "Content-Type: application/octet-stream\r\n\r\n").encode()
        body = head + data + f"\r\n--{boundary}--\r\n".encode()
        req = urllib.request.Request(url, data=body, method="POST")
        req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
        return self._send(req, timeout=600.0)


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def targets(zip_path: str) -> list:
    """The zip, then every .exe in the staged folder of the same name."""
    found = [zip_path]
    folder = os.path.splitext(zip_path)[0]
    if os.path.isdir(folder):
        for root, _dirs, files in os.walk(folder):
            found += sorted(os.path.join(root, f) for f in files
                            if f.lower().endswith(".exe"))
    return found


def known(client: Client, digest: str):
    """The file's last analysis stats and flagging engines, or None if unknown."""
    status, doc = client.get(f"{API}/files/{digest}")
    if status == 404:
        return None
    if status != 200:
        raise RuntimeError(f"lookup {digest[:12]}: HTTP {status} {doc.get('error')}")
    attrs = doc["data"]["attributes"]
    stats = attrs.get("last_analysis_stats") or {}
    if not any(stats.values()):
        # Known but never analysed: VirusTotal lists a zip's files as it
        # unpacks it, before any engine has looked at them.
        return None
    flagged = sorted(name for name, r in (attrs.get("last_analysis_results") or {}).items()
                     if r.get("category") in ("malicious", "suspicious"))
    return {"stats": stats, "flagged": flagged}


def upload(client: Client, path: str) -> str:
    url = f"{API}/files"
    if os.path.getsize(path) > DIRECT_LIMIT:
        status, doc = client.get(f"{API}/files/upload_url")
        if status != 200:
            raise RuntimeError(f"upload_url: HTTP {status} {doc.get('error')}")
        url = doc["data"]
    status, doc = client.post_file(url, path)
    if status != 200:
        raise RuntimeError(f"upload {os.path.basename(path)}: HTTP {status} {doc.get('error')}")
    return doc["data"]["id"]


def finished(client: Client, analysis_id: str) -> bool:
    status, doc = client.get(f"{API}/analyses/{analysis_id}")
    if status != 200:
        raise RuntimeError(f"analysis: HTTP {status} {doc.get('error')}")
    return doc["data"]["attributes"].get("status") == "completed"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("zip", help="the release zip; its staged folder sits beside it")
    ap.add_argument("--lookup", action="store_true", help="send nothing, report what is known")
    a = ap.parse_args(argv)
    client = Client(api_key())
    base = os.path.dirname(os.path.abspath(a.zip))
    files = [(p, sha256(p)) for p in targets(a.zip)]
    report, pending = {}, {}
    for path, digest in files:
        got = known(client, digest)
        if got is not None:
            report[path] = got
        elif not a.lookup:
            pending[path] = upload(client, path)
            print(f"  sent     {os.path.relpath(path, base)}")
    deadline = time.monotonic() + WAIT_S
    while pending and time.monotonic() < deadline:
        for path in list(pending):
            if finished(client, pending[path]):
                del pending[path]
    for path, digest in files:
        if path not in report and not a.lookup and path not in pending:
            report[path] = known(client, digest)
    out, bad = {}, False
    for path, digest in files:
        name = os.path.relpath(path, base)
        got = report.get(path)
        link = f"https://www.virustotal.com/gui/file/{digest}"
        if got is None:
            note = "still scanning" if path in pending else "not known"
            print(f"  {note:<14} {name}")
            out[name] = {"sha256": digest, "link": link, "result": note}
            continue
        s = got["stats"]
        bad = bad or s.get("malicious", 0) > 0
        print(f"  {s.get('malicious', 0):>2} malicious {s.get('suspicious', 0):>2} suspicious "
              f"{s.get('undetected', 0):>3} undetected {s.get('timeout', 0):>2} timed out  "
              f"{name}" + (f"  flagged by {', '.join(got['flagged'])}" if got["flagged"] else ""))
        out[name] = {"sha256": digest, "link": link, **got}
    with open(a.zip + ".virustotal.json", "w", encoding="utf-8") as fh:
        json.dump({"scanned": time.strftime("%Y-%m-%d %H:%M:%S"), "files": out}, fh, indent=2)
    print(f"  {client.calls} requests; report in {os.path.basename(a.zip)}.virustotal.json")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
