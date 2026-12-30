# X bot: Grand Prix results

When a Grand Prix edition (Masters or Challengers) closes, the bot posts its podium on X. The main post is
in English and carries the image and the link to the edition on the portal. One reply follows in
Japanese, with its own image and no link. The Italian, Spanish and French texts are still in `xbot.py`:
add a language to `LANGS` to post it again.

| Part | Where |
|---|---|
| Bot | `server/xbot/xbot.py`, Compose service `xbot` (profile `xbot`, needs `portal`) |
| Game graphics | `server/xbot/extract_assets.py`, run on your own game dump |
| Tests | `server/xbot/test_xbot.py` (publish against a fake X API, token refresh) |

## What a post contains

- Edition, days, number of players and of results, the Challengers theme.
- The first three: name, points, rounds won and lost over the whole week (`11W 10L`), team.
- The image: the in-game GP banner (its dark bar holds the edition and days), the gold, silver and
  bronze medals and the WINNER crown of the tournament screens, a Dragon Quest style window for each
  player with the monster portraits and levels.

The bot reads only the public portal API and the public portraits on GitHub Pages: it sees what anyone
sees on the portal. Friend codes never reach it, and players hidden on the portal stay hidden.

Editions with no players are skipped. Editions that ended before `XBOT_SINCE` are never posted.

## Cost

The X API is pay-per-use. The pricing page lists $0.015 for a post and $0.20 for a post with a URL;
check the [current prices](https://docs.x.com/x-api/getting-started/pricing). Only the main post carries
a link, so an edition costs about $0.22 plus any charge for the image uploads. That is two editions a week at most.

## Setup

1. **X account and app.** In the [developer console](https://console.x.com), logged in as the bot
   account, open the app and set up **User authentication settings**: *Read and write*, type *Web app,
   automated app or bot*, callback `http://127.0.0.1:8765/callback`. Keep the OAuth 2.0 **Client ID**
   and **Client Secret**. Apps created since December 2026 have no OAuth 1.0a. Buy credits.
2. **Game graphics.** The textures are Square Enix's and are not in this repository. On a computer with
   your game dump (`PackEnglishV9/MainFS/data/Layout` or the romfs `data/Layout`):

   ```
   python server/xbot/extract_assets.py PATH/TO/data/Layout xbot-assets
   scp -r xbot-assets root@VPS:/opt/dqmj3p/server/
   ```

3. **`.env` on the VPS:** add `xbot` to `COMPOSE_PROFILES` (for example `portal,xbot`), set
   `XBOT_SINCE` (the editions ending on or after that day are posted), `XBOT_CLIENT_ID` and
   `XBOT_CLIENT_SECRET`.
4. **Bot token, once.** On your computer, with a browser logged in as the bot account:

   ```
   python server/xbot/xbot.py authorize --out token.json
   ```

   It asks for the Client ID and Secret, opens the X consent page and writes `token.json` when you
   allow the app. Copy it into the bot's volume, then delete the local copy: X rotates the refresh
   token at each use, so only one copy can stay valid.

   ```
   docker compose run --rm -T xbot python -I xbot.py import-token < token.json
   ```

5. `docker compose up -d xbot`. The bot checks every hour and refreshes its token on its own.

Without the client or the token the bot runs dry: it logs `would post` for each edition and posts
nothing. Start that way to check the log. If the token stops working (app revoked, unused for months),
run step 4 again.

## Operations

- **Log:** `docker compose logs xbot`. Each post is logged with its id.
- **Preview** of any edition, without posting:

  ```
  XBOT_ASSETS=xbot-assets python server/xbot/xbot.py preview gp-grade-cal1-n8 --out preview
  ```

- **State:** `/state/state.json` in the `xbot_state` volume records each edition (`posted`, `empty`) and
  the id of every post. After an error the bot keeps what went out and retries only the missing posts
  an hour later; X's `Idempotency-Key` guards against a double post.
- **Post an edition again:** delete its entry from the state file, then restart the bot.
