"""Grand Prix results on X: one post per finished edition (Masters and Challengers), with a podium
image, and one reply per extra language (Japanese).

Reads only the public portal API and the public monster portraits, so it sees what anyone sees on the
portal (no friend codes, hidden players already left out).

    python xbot.py preview gp-grade-cal1-n8 --out DIR   # writes post-<lang>.txt and podium-<lang>.png
    python xbot.py run [--every 3600]                   # posts the editions finished since XBOT_SINCE

    python xbot.py authorize [--out token.json]         # once: allow the app as the bot account
    python xbot.py import-token < token.json            # copy that token file into XBOT_TOKEN

Only the main post carries the portal link: X charges a post with a URL much more than one without.
Without the X client and the token file, run only logs what it would post.

Settings (environment): XBOT_API (portal API base), XBOT_SITE (portal site), XBOT_CATALOG
(monsters.json), XBOT_ASSETS (game graphics, extract_assets.py), XBOT_STATE (JSON file with the
editions already posted), XBOT_SINCE (post the editions ending on or after this UTC day, YYYY-MM-DD), XBOT_FONT /
XBOT_FONT_CJK, the X app XBOT_CLIENT_ID and XBOT_CLIENT_SECRET (OAuth 2.0, confidential client) and
XBOT_TOKEN (the bot account's tokens, default token.json next to XBOT_STATE).
"""
import argparse
import base64
import datetime
import functools
import hashlib
import io
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
API = os.environ.get("XBOT_API", "https://78-47-138-100.sslip.io/api/v1").rstrip("/")
SITE = os.environ.get("XBOT_SITE", "https://lurpigi.github.io/DQMJ3P-Online").rstrip("/")
CATALOG = os.environ.get("XBOT_CATALOG", os.path.join(HERE, "..", "dashboard", "data", "monsters.json"))
STATE = os.environ.get("XBOT_STATE", os.path.join(HERE, "state.json"))
SINCE = os.environ.get("XBOT_SINCE", "")
X_API = os.environ.get("XBOT_X_API", "https://api.x.com/2").rstrip("/")
# Posted languages: the first one is the main post, the others are replies. TEXT also has it, es and fr.
LANGS = ("en", "ja")
PODIUM = 3
X_LIMIT = 280

TEXT = {
    "mode": {
        "en": {"grade": "Masters GP", "limit": "Challengers GP"},
        "it": {"grade": "Master GP", "limit": "GP Sfida"},
        "es": {"grade": "Masters GP", "limit": "Challengers GP"},
        "fr": {"grade": "Masters GP", "limit": "Challengers GP"},
        "ja": {"grade": "マスターズGP", "limit": "チャレンジャーズGP"},
    },
    "title": {"en": "{mode} #{n} results", "it": "Risultati {mode} n. {n}", "es": "Resultados {mode} n.º {n}",
              "fr": "Résultats {mode} n° {n}", "ja": "{mode} 第{n}回 結果"},
    "points": {"en": "{p} pts", "it": "{p} punti", "es": "{p} pts", "fr": "{p} pts", "ja": "{p}pt"},
    "record": {"en": "{w}W {l}L", "it": "{w}V {l}S", "es": "{w}V {l}D", "fr": "{w}V {l}D", "ja": "{w}勝{l}敗"},
    "players": {"en": "{n} players · {e} results", "it": "{n} giocatori · {e} risultati",
                "es": "{n} jugadores · {e} resultados", "fr": "{n} joueurs · {e} résultats",
                "ja": "参加{n}人・{e}件の結果"},
    "one_player": {"en": "1 player · {e} results", "it": "1 giocatore · {e} risultati", "es": "1 jugador · {e} resultados",
                   "fr": "1 joueur · {e} résultats", "ja": "参加1人・{e}件の結果"},
    "full": {"en": "Full standings:", "it": "Classifica completa:", "es": "Clasificación completa:",
             "fr": "Classement complet :", "ja": "全順位はこちら："},
    "month": {"en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
              "it": ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"],
              "es": ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sept", "oct", "nov", "dic"],
              "fr": ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]},
    "level": {"en": "Lv{n}", "it": "Lv{n}", "es": "Nv{n}", "fr": "Nv{n}", "ja": "Lv{n}"},
}
TAGS = {"en": "#DQMJ3P #DragonQuest", "ja": "#DQMJ3P #ドラクエジョーカー3プロ", "it": "#DQMJ3P #DragonQuest",
        "es": "#DQMJ3P #DragonQuest", "fr": "#DQMJ3P #DragonQuest"}
MEDALS = ["🥇", "🥈", "🥉"]


# --- data ------------------------------------------------------------------------------------
def get(path):
    req = urllib.request.Request(API + path, headers={"User-Agent": "dqmj3p-xbot"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def edition(cid):
    c = get(f"/championships/{cid}")
    rows = get(f"/championships/{cid}/standings?view=final")["rows"]
    return c, rows


def load_catalog():
    with open(CATALOG, encoding="utf-8") as f:
        d = json.load(f)
    return {s["id"]: s for s in d["species"]}


def species_name(cat, sid, lang):
    names = (cat.get(sid) or {}).get("names") or {}
    return names.get(lang) or names.get("en") or f"#{sid}"


def portrait(cat, sid, cache={}):
    art = (cat.get(sid) or {}).get("art")
    if not art:
        return None
    if art not in cache:
        req = urllib.request.Request(f"{SITE}/monsters/{art}.webp", headers={"User-Agent": "dqmj3p-xbot"})
        with urllib.request.urlopen(req, timeout=30) as r:
            sheet = Image.open(io.BytesIO(r.read())).convert("RGBA")
        cache[art] = sheet.crop((0, 0, sheet.width, sheet.width))   # big monsters: top tile, as on the portal
    return cache[art]


def team_names(cat, team, lang):
    return ("、" if lang == "ja" else ", ").join(species_name(cat, m["species"], lang) for m in team)


# --- text ------------------------------------------------------------------------------------
def num(n, lang):
    s = f"{n:,}"
    return {"it": s.replace(",", "."), "es": s.replace(",", "."), "fr": s.replace(",", "\u202f")}.get(lang, s)


def days(c, lang):
    first, last = (datetime.date.fromisoformat(c["days"][k]) for k in ("first", "last"))
    if lang == "ja":
        return f"{first.month}/{first.day}〜{last.month}/{last.day}"
    m = TEXT["month"][lang]
    if lang == "en":
        return (f"{m[first.month - 1]} {first.day}–{last.day}" if first.month == last.month
                else f"{m[first.month - 1]} {first.day} – {m[last.month - 1]} {last.day}")
    return (f"{first.day}–{last.day} {m[last.month - 1]}" if first.month == last.month
            else f"{first.day} {m[first.month - 1]} – {last.day} {m[last.month - 1]}")


def x_length(text):
    """X's weighted length: URLs count 23, CJK and emoji 2, the rest 1."""
    n = 0
    for word in text.split(" "):
        if word.startswith("https://"):
            n += 23 + 1
            continue
        for ch in word:
            o = ord(ch)
            n += 1 if (o <= 0x10FF or 0x2000 <= o <= 0x200D or 0x2010 <= o <= 0x201F or 0x2032 <= o <= 0x2037) else 2
        n += 1
    return n - 1


def post_text(c, rows, cat, lang, with_teams=True, link=True):
    t = lambda k, **kw: TEXT[k][lang].format(**kw)
    lines = [f"🏆 {t('title', mode=TEXT['mode'][lang][c['mode']], n=c['edition'])} ({days(c, lang)})"]
    theme = (c["rules"].get("theme") or {}).get(lang) or (c["rules"].get("theme") or {}).get("en")
    if theme:
        lines.append(theme)
    lines.append("")
    for i, r in enumerate(rows[:PODIUM]):
        won = r["rounds_won"] or 0
        lines.append(f"{MEDALS[i]} {r['player']['name'] or '?'} — {t('points', p=num(r['points']['total'], lang))}"
                     f" · {t('record', w=won, l=(r['rounds'] or 0) - won)}")
        if with_teams and r.get("team"):
            lines.append("   " + team_names(cat, r["team"], lang))
    lines.append("")
    n = c.get("entrants") or len(rows)
    lines.append(t("one_player", e=c.get("entries", 0)) if n == 1 else t("players", n=n, e=c.get("entries", 0)))
    if link:
        lines.append(f"{t('full')} {SITE}/#/{lang}/championships/{c['id']}")
    lines.append(TAGS[lang])
    text = "\n".join(lines)
    if x_length(text) > X_LIMIT and with_teams:
        return post_text(c, rows, cat, lang, with_teams=False, link=link)   # the image still shows the teams
    return text


# --- image -----------------------------------------------------------------------------------
FONT_DIRS = ["/usr/share/fonts", "C:/Windows/Fonts"]
LATIN = [os.environ.get("XBOT_FONT", ""), "NotoSans-Bold.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf"]
CJK = [os.environ.get("XBOT_FONT_CJK", ""), "NotoSansCJK-Bold.ttc", "NotoSansCJKjp-Bold.otf", "YuGothB.ttc", "msgothic.ttc"]


@functools.lru_cache(maxsize=None)
def find_font(names, size):
    for name in names:
        if not name:
            continue
        if os.path.isfile(name):
            return ImageFont.truetype(name, size)
        for d in FONT_DIRS:
            for root, _, files in os.walk(d):
                if name in files:
                    return ImageFont.truetype(os.path.join(root, name), size)
    raise SystemExit(f"no font among {names}")


def font(size, cjk=False):
    return find_font(tuple((CJK + LATIN) if cjk else (LATIN + CJK)), size)


def needs_cjk(s):
    return any(ord(ch) > 0x2E80 for ch in s)


def text_font(s, size):
    return font(size, needs_cjk(s))


def fit(draw, s, size, width):
    while size > 14:
        f = text_font(s, size)
        if draw.textlength(s, font=f) <= width:
            return f
        size -= 2
    return text_font(s, size)


GOLD, SILVER, BRONZE = (255, 205, 60), (205, 214, 230), (222, 150, 90)
ASSETS = os.environ.get("XBOT_ASSETS", os.path.join(HERE, "assets"))


def asset(name):
    path = os.path.join(ASSETS, name + ".png")
    if not os.path.isfile(path):
        raise SystemExit(f"missing {path}: run extract_assets.py on your game dump first")
    return Image.open(path).convert("RGBA")


def outlined(d, xy, text, size, fill, stroke=(20, 16, 40), width=None, anchor="la", sw=4):
    f = fit(d, text, size, width) if width else text_font(text, size)
    d.text(xy, text, font=f, fill=fill, stroke_width=sw, stroke_fill=stroke, anchor=anchor)


def window(img, box, radius=22):
    """Dragon Quest style window: dark blue, white double border."""
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    x0, y0, x1, y1 = box
    d.rounded_rectangle((x0 + 6, y0 + 10, x1 + 6, y1 + 10), radius, fill=(0, 0, 20, 110))
    d.rounded_rectangle(box, radius, fill=(10, 14, 52, 228), outline=(255, 255, 255, 255), width=5)
    d.rounded_rectangle((x0 + 9, y0 + 9, x1 - 9, y1 - 9), radius - 8, outline=(150, 170, 230, 200), width=2)
    img.alpha_composite(layer)


def podium_image(c, rows, cat, lang):
    W, H = 1600, 900
    t = lambda k, **kw: TEXT[k][lang].format(**kw)
    # background: the game's medal light, enlarged and slightly darkened
    bg = asset("light_1").resize((W, int(W * 240 / 256)), Image.LANCZOS)
    img = bg.crop((0, (bg.height - H) // 3, W, (bg.height - H) // 3 + H))
    shade = Image.new("L", (W, H), 0)
    ImageDraw.Draw(shade).ellipse((-W // 4, -H // 3, W + W // 4, H + H // 2), fill=255)
    shade = shade.filter(ImageFilter.GaussianBlur(160)).point(lambda v: 150 - v * 90 // 255)
    img.alpha_composite(Image.merge("RGBA", (*Image.new("RGB", (W, H), (0, 0, 36)).split(), shade)))
    d = ImageDraw.Draw(img)

    # the game's GP banner; its dark bar carries the edition, like the in-game message
    banner = asset("banner_" + c["mode"]).crop((0, 1, 400, 118))
    mask = Image.new("L", (banner.width * 4, banner.height * 4), 0)   # the texture has black corners
    ImageDraw.Draw(mask).rounded_rectangle((6, 4, mask.width - 7, mask.height - 5), 34, fill=255)
    banner.putalpha(mask.resize(banner.size, Image.LANCZOS))
    scale = 2.45
    banner = banner.resize((int(banner.width * scale), int(banner.height * scale)), Image.LANCZOS)
    bx = (W - banner.width) // 2
    img.alpha_composite(banner, (bx, 14))
    n = c.get("entrants") or len(rows)
    bar = f"{t('title', mode=TEXT['mode'][lang][c['mode']], n=c['edition'])}  ·  {days(c, lang)}"
    theme = (c["rules"].get("theme") or {}).get(lang) or (c["rules"].get("theme") or {}).get("en")
    bar_y = 14 + int(101 * scale)          # middle of the dark bar (rows 88-115 of the banner)
    outlined(d, (W // 2, bar_y), bar, 38, (255, 255, 255), anchor="mm", width=banner.width - 90, sw=3)
    sub = (theme + "  ·  " if theme else "") + (t("one_player", e=c.get("entries", 0)) if n == 1
                                                else t("players", n=n, e=c.get("entries", 0)))
    outlined(d, (W // 2, 14 + banner.height + 30), sub, 32, (255, 240, 190), anchor="mm", width=W - 160, sw=4)

    # podium: 2nd, 1st, 3rd, the winner raised
    shown = rows[:PODIUM]
    order = [i for i in (1, 0, 2) if i < len(shown)]
    col_w, gap = 470, 30
    x = (W - (len(order) * col_w + (len(order) - 1) * gap)) // 2
    top = 14 + banner.height + 52
    for i in order:
        r = shown[i]
        y0 = top + (0 if i == 0 else 40)
        y1 = H - 26
        window(img, (x, y0 + 92, x + col_w, y1))
        d = ImageDraw.Draw(img)
        medal = asset(f"medal_{min(r['rank'], 3)}")
        mh = 190 if i == 0 else 160
        medal = medal.resize((int(medal.width * mh / medal.height), mh), Image.LANCZOS)
        img.alpha_composite(medal, (x + (col_w - medal.width) // 2, y0))
        if i == 0:
            crown = asset("winner")
            crown = crown.resize((int(crown.width * 0.9), int(crown.height * 0.9)), Image.LANCZOS)
            img.alpha_composite(crown, (x + col_w - crown.width - 14, y0 + 62))
        d = ImageDraw.Draw(img)
        cx = x + col_w // 2
        yy = y0 + mh + 2
        outlined(d, (cx, yy), r["player"]["name"] or "?", 46, (255, 255, 255), anchor="mt", width=col_w - 40)
        won = r["rounds_won"] or 0
        outlined(d, (cx, yy + 62), t("points", p=num(r["points"]["total"], lang)), 40, (GOLD, SILVER, BRONZE)[min(i, 2)],
                 anchor="mt")
        outlined(d, (cx, yy + 112), t("record", w=won, l=(r["rounds"] or 0) - won), 30, (200, 215, 255), anchor="mt", sw=3)
        team = r.get("team") or []
        size, pad = 86, 10
        px = cx - (len(team) * (size + pad) - pad) // 2
        py = yy + 156
        for m in team:
            d.rounded_rectangle((px - 3, py - 3, px + size + 3, py + size + 3), 12, fill=(255, 255, 255), outline=None)
            d.rounded_rectangle((px, py, px + size, py + size), 10, fill=(40, 52, 120))
            p = portrait(cat, m["species"])
            if p:
                p = p.resize((size - 8, size - 8), Image.NEAREST if p.width * 2 <= size else Image.LANCZOS)
                img.alpha_composite(p, (px + 4, py + 4))
            d = ImageDraw.Draw(img)
            outlined(d, (px + size // 2, py + size + 4), t("level", n=m["level"]), 22, (255, 255, 255), anchor="mt", sw=3)
            px += size + pad
        names = team_names(cat, team, lang)
        if names:
            outlined(d, (cx, py + size + 32), names, 24, (210, 220, 255), anchor="mt", width=col_w - 40, sw=3)
        x += col_w + gap
    return img.convert("RGB")


# --- X -------------------------------------------------------------------------------------
# OAuth 2.0 user context (apps created since December 2026 have no OAuth 1.0a). `authorize` runs the
# PKCE flow once, as the bot account; the bot then refreshes its access token on its own. X rotates the
# refresh token at every use, so the token file is rewritten each time and must have a single user.
CLIENT = ("XBOT_CLIENT_ID", "XBOT_CLIENT_SECRET")
SCOPES = "tweet.read tweet.write users.read media.write offline.access"
AUTHORIZE_URL = os.environ.get("XBOT_AUTHORIZE_URL", "https://x.com/i/oauth2/authorize")
REDIRECT = os.environ.get("XBOT_REDIRECT", "http://127.0.0.1:8765/callback")


def token_path():
    return os.environ.get("XBOT_TOKEN") or os.path.join(os.path.dirname(os.path.abspath(STATE)), "token.json")


def x_ready():
    return all(os.environ.get(k) for k in CLIENT) and os.path.exists(token_path())


def write_private(path, data):
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def token_request(form):
    """POST /2/oauth2/token as a confidential client; stores the new tokens and returns them."""
    cid, secret = (os.environ[k] for k in CLIENT)
    basic = base64.b64encode(f"{cid}:{secret}".encode()).decode()
    req = urllib.request.Request(X_API + "/oauth2/token", data=urllib.parse.urlencode(form).encode(),
                                 headers={"Authorization": "Basic " + basic, "User-Agent": "dqmj3p-xbot",
                                          "Content-Type": "application/x-www-form-urlencoded"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        detail = e.read()[:300].decode("utf-8", "replace")
        raise RuntimeError(f"X token: HTTP {e.code} {detail}") from None
    tok = {"access_token": data["access_token"], "refresh_token": data["refresh_token"],
           "expires_at": int(time.time()) + int(data.get("expires_in", 7200))}
    write_private(token_path(), tok)
    return tok


def access_token():
    with open(token_path(), encoding="utf-8") as f:
        tok = json.load(f)
    if tok.get("expires_at", 0) - time.time() < 120:
        tok = token_request({"grant_type": "refresh_token", "refresh_token": tok["refresh_token"],
                             "client_id": os.environ[CLIENT[0]]})
    return tok["access_token"]


def x_call(path, body=None, idempotency=None):
    url = X_API + path
    headers = {"Authorization": "Bearer " + access_token(), "User-Agent": "dqmj3p-xbot"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    if idempotency:
        headers["Idempotency-Key"] = idempotency
    req = urllib.request.Request(url, data=data, headers=headers, method="GET" if body is None else "POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)["data"]
    except urllib.error.HTTPError as e:
        detail = e.read()[:500].decode("utf-8", "replace")
        raise RuntimeError(f"X {path}: HTTP {e.code} {detail}") from None


def authorize(open_browser=True):
    """One-time PKCE flow: open the printed link while logged in as the bot account and allow the
    app; the callback on 127.0.0.1 receives the code and the tokens go to the token file."""
    import getpass
    import http.server
    import webbrowser
    if not os.environ.get(CLIENT[0]):
        os.environ[CLIENT[0]] = input("Client ID: ").strip()
    if not os.environ.get(CLIENT[1]):
        os.environ[CLIENT[1]] = getpass.getpass("Client Secret (not shown): ").strip()
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    link = AUTHORIZE_URL + "?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": os.environ[CLIENT[0]], "redirect_uri": REDIRECT,
        "scope": SCOPES, "state": state, "code_challenge": challenge, "code_challenge_method": "S256"})
    got = {}

    class Callback(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
            ok = q.get("state") == state and "code" in q
            if ok:
                got["code"] = q["code"]
            self.send_response(200 if ok else 400)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(("OK, you can close this tab." if ok else f"Not authorized: {q.get('error', 'bad state')}").encode())

        def log_message(self, *a):
            pass

    where = urllib.parse.urlsplit(REDIRECT)
    srv = http.server.HTTPServer((where.hostname, where.port), Callback)
    print("Open this link logged in as the bot account and allow the app:\n\n" + link + "\n", flush=True)
    if open_browser:
        webbrowser.open(link)
    while "code" not in got:
        srv.handle_request()
    srv.server_close()
    token_request({"grant_type": "authorization_code", "code": got["code"], "redirect_uri": REDIRECT,
                   "code_verifier": verifier, "client_id": os.environ[CLIENT[0]]})
    me = x_call("/users/me")
    print(f"Authorized as @{me['username']}. Tokens saved to {token_path()}")


def import_token():
    """Reads a token file on stdin (from `authorize` on another computer) into the token file."""
    tok = json.load(sys.stdin)
    write_private(token_path(), {k: tok[k] for k in ("access_token", "refresh_token", "expires_at")})
    me = x_call("/users/me")
    print(f"Token imported for @{me['username']}")


def upload_image(img):
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    if buf.tell() > 5_000_000:
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=90)
    return x_call("/media/upload", {"media": base64.b64encode(buf.getvalue()).decode(),
                                    "media_category": "tweet_image"})["id"]


def create_post(text, media_id, reply_to, key):
    body = {"text": text, "media": {"media_ids": [media_id]}}
    if reply_to:
        body["reply"] = {"in_reply_to_tweet_id": reply_to}
    return x_call("/tweets", body, idempotency=key)["id"]


# --- state -----------------------------------------------------------------------------------
def load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {"editions": {}}


def save_state(state):
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def log(msg):
    print(f"{datetime.datetime.now(datetime.timezone.utc):%Y-%m-%d %H:%M:%S} {msg}", flush=True)


def due_editions():
    """Finished GP editions that ended on or after XBOT_SINCE (UTC day), oldest first."""
    items = get("/championships?status=final&limit=40")["items"]
    out = [c for c in items if c["mode"] in ("grade", "limit") and c["ends_at"][:10] >= SINCE]
    return sorted(out, key=lambda c: (c["ends_at"], c["mode"]))


def publish(c, rows, cat, done):
    """Main post (with link) then one reply per language, each with its own image. `done` maps
    language -> post id and is filled as posts succeed, so a failure resumes where it stopped."""
    parent = done.get(LANGS[0])
    for i, lang in enumerate(LANGS):
        if lang in done:
            parent = done[lang]
            continue
        text = post_text(c, rows, cat, lang, link=(i == 0))
        media = upload_image(podium_image(c, rows, cat, lang))
        done[lang] = create_post(text, media, None if i == 0 else parent, f"dqmj3p-{c['id']}-{lang}")
        parent = done[lang]
        yield lang, done[lang]


def run_once():
    state = load_state()
    cat = None
    for summary in due_editions():
        cid = summary["id"]
        entry = state["editions"].get(cid, {})
        if entry.get("status") in ("posted", "empty"):
            continue
        c, rows = edition(cid)
        if not rows:
            state["editions"][cid] = {"status": "empty"}
            save_state(state)
            log(f"{cid}: no entrants, skipped")
            continue
        if not x_ready():
            log(f"{cid}: would post {len(LANGS)} posts (X not set up)")
            continue
        cat = cat or load_catalog()
        done = entry.setdefault("posts", {})
        state["editions"][cid] = entry
        try:
            for lang, pid in publish(c, rows, cat, done):
                save_state(state)
                log(f"{cid}: {lang} posted {pid}")
        except Exception as e:  # keep what was posted, retry the rest next time
            save_state(state)
            log(f"{cid}: {e}")
            continue
        entry["status"] = "posted"
        save_state(state)


# --- commands --------------------------------------------------------------------------------
def preview(cid, out):
    os.makedirs(out, exist_ok=True)
    c, rows = edition(cid)
    if c["mode"] not in ("grade", "limit") or c["status"] != "final":
        raise SystemExit(f"{cid}: not a finished Grand Prix edition")
    if not rows:
        raise SystemExit(f"{cid}: no entrants, nothing to post")
    cat = load_catalog()
    for i, lang in enumerate(LANGS):
        text = post_text(c, rows, cat, lang, link=(i == 0))
        with open(os.path.join(out, f"post-{lang}.txt"), "w", encoding="utf-8", newline="\n") as f:
            f.write(text + "\n")
        podium_image(c, rows, cat, lang).save(os.path.join(out, f"podium-{lang}.png"), optimize=True)
        print(f"{lang}: {x_length(text)}/{X_LIMIT} characters")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("preview", help="write the posts of one edition to a folder, without posting")
    p.add_argument("championship")
    p.add_argument("--out", default="xbot-preview")
    r = sub.add_parser("run", help="post the editions finished since XBOT_SINCE")
    r.add_argument("--every", type=int, default=0, help="repeat every N seconds")
    a = sub.add_parser("authorize", help="allow the app as the bot account (OAuth 2.0 PKCE, once)")
    a.add_argument("--out", help="token file to write (default XBOT_TOKEN)")
    a.add_argument("--no-browser", action="store_true", help="only print the link")
    sub.add_parser("import-token", help="read a token file from stdin into XBOT_TOKEN")
    args = ap.parse_args()
    if args.cmd == "authorize":
        if args.out:
            os.environ["XBOT_TOKEN"] = os.path.abspath(args.out)
        authorize(not args.no_browser)
        return
    if args.cmd == "import-token":
        import_token()
        return
    if args.cmd == "preview":
        preview(args.championship, args.out)
    elif args.cmd == "run":
        log(f"xbot: X {'ready' if x_ready() else 'client or token not set (dry run)'}, since {SINCE or 'the beginning'}")
        while True:
            try:
                run_once()
            except Exception as e:  # the portal may be restarting: try again later
                log(f"error: {e}")
            if not args.every:
                break
            time.sleep(args.every)


if __name__ == "__main__":
    main()
