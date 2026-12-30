"""Offline tests: a full publish against a fake X API, with the OAuth 2.0 token refreshed on the way
 (python -I test_xbot.py, needs Pillow). Without XBOT_ASSETS it draws placeholder game graphics."""
import base64
import json
import os
import sys
import tempfile
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xbot  # noqa: E402
from PIL import Image  # noqa: E402

if not os.environ.get("XBOT_ASSETS"):
    xbot.ASSETS = tempfile.mkdtemp()
    for name, size in {"banner_grade": (400, 120), "banner_limit": (400, 120), "winner": (90, 90),
                       **{f"medal_{i}": (208, 240) for i in (1, 2, 3)}, **{f"light_{i}": (256, 240) for i in (1, 2, 3)}}.items():
        Image.new("RGBA", size, (200, 120, 40, 255)).save(os.path.join(xbot.ASSETS, name + ".png"))


C = {"id": "gp-grade-cal1-n8", "mode": "grade", "edition": 8, "status": "final", "rules": {"kind": "open"},
     "starts_at": "2026-12-13T23:00:00Z", "ends_at": "2026-12-20T23:00:00Z", "entrants": 2, "entries": 9,
     "days": {"first": "2026-12-14", "last": "2026-12-20"}}
ROWS = [{"position": 1, "rank": 1, "player": {"id": "p1", "name": "Alpha"}, "rounds": 21, "rounds_won": 11,
         "points": {"total": 6448}, "team": [{"species": 828, "level": 52}, {"species": 101, "level": 50}]},
        {"position": 2, "rank": 2, "player": {"id": "p2", "name": "ベータ"}, "rounds": 6, "rounds_won": 6,
         "points": {"total": 3306}, "team": [{"species": 870, "level": 120}]}]


def test_publish():
    calls, posted, refreshes, failed = [], [], [], []

    class X(BaseHTTPRequestHandler):
        def do_POST(self):
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            if self.path == "/2/oauth2/token":   # refresh: a new access token and a rotated refresh token
                form = dict(urllib.parse.parse_qsl(raw.decode()))
                assert self.headers["Authorization"] == "Basic " + base64.b64encode(b"cid:csecret").decode()
                assert form["grant_type"] == "refresh_token" and form["refresh_token"] == f"r{len(refreshes)}"
                refreshes.append(form)
                n = len(refreshes)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"access_token": f"a{n}", "refresh_token": f"r{n}",
                                             "expires_in": 7200}).encode())
                return
            body = json.loads(raw)
            assert self.headers["Authorization"] == f"Bearer a{len(refreshes)}", self.headers["Authorization"]
            calls.append((self.path, body, self.headers.get("Idempotency-Key")))
            fail = self.path == "/2/tweets" and self.headers["Idempotency-Key"].endswith("-ja") and not failed
            if fail:
                failed.append(1)
            pid = str(len(calls))
            if self.path == "/2/tweets" and not fail:
                posted.append((pid, body))
            self.send_response(503 if fail else 200)
            self.end_headers()
            self.wfile.write(json.dumps({"data": {"id": pid}}).encode())

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), X)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    tmp = tempfile.mkdtemp()
    xbot.X_API = f"http://127.0.0.1:{srv.server_port}/2"
    xbot.STATE = os.path.join(tmp, "state.json")
    xbot.SINCE = "2026-12-14"
    os.environ.pop("XBOT_TOKEN", None)
    os.environ["XBOT_CLIENT_ID"], os.environ["XBOT_CLIENT_SECRET"] = "cid", "csecret"
    # an expired access token: the first call refreshes it and stores the rotated refresh token
    json.dump({"access_token": "old", "refresh_token": "r0", "expires_at": 0}, open(xbot.token_path(), "w"))
    xbot.get = lambda path: {"items": [C, {**C, "id": "gp-limit-cal1-n8", "mode": "limit"},
                                       {**C, "id": "gp-grade-cal1-n7", "ends_at": "2026-12-13T23:00:00Z"}]}
    xbot.edition = lambda cid: (C, ROWS) if cid == C["id"] else ({**C, "id": cid}, [])
    xbot.portrait = lambda cat, sid: None

    xbot.run_once()   # the Japanese reply fails: en stays posted
    state = json.load(open(xbot.STATE, encoding="utf-8"))
    assert state["editions"]["gp-limit-cal1-n8"] == {"status": "empty"}
    assert "gp-grade-cal1-n7" not in state["editions"]
    assert set(state["editions"][C["id"]]["posts"]) == {"en"} and "status" not in state["editions"][C["id"]]
    assert len(refreshes) == 1
    assert json.load(open(xbot.token_path()))["refresh_token"] == "r1"
    xbot.run_once()   # resumes with ja
    assert len(refreshes) == 1   # the access token is still valid
    state = json.load(open(xbot.STATE, encoding="utf-8"))
    assert state["editions"][C["id"]]["status"] == "posted"
    posts = [(b, k) for p, b, k in calls if p == "/2/tweets"]
    assert [k for _, k in posts] == [f"dqmj3p-{C['id']}-{l}" for l in ("en", "ja", "ja")]
    main, *replies = [b for b, _ in posts]
    assert "reply" not in main and "https://" in main["text"]
    assert all("https://" not in b["text"] for b in replies)
    # a thread: every reply answers the previous post that went through
    assert [b.get("reply", {}).get("in_reply_to_tweet_id") for _, b in posted] == [None] + [p for p, _ in posted[:-1]]
    assert [b["media"]["media_ids"][0] != "" for _, b in posted] == [True] * 2
    assert all(p != "/2/media/upload" or b["media_category"] == "tweet_image" for p, b, _ in calls)
    calls.clear()
    xbot.run_once()   # nothing new
    assert not calls
    srv.shutdown()


if __name__ == "__main__":
    test_publish()
    print("xbot tests OK")
