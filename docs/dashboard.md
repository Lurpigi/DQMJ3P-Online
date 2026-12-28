# Statistics portal: operations

Public championship archive, standings, player
histories and monster catalog, without accounts or logins.

| Part | Where | Runs on |
|---|---|---|
| Result capture | `server/sil/sil_server.py` (`gp_snapshots`, `gp_calendars`, `meta`), `server/nex/nex/ranking.go` and `gcup_week.go` (`history.*`) | the game services, always |
| Importer + public API | `server/dashboard/` (FastAPI, one process) | VPS, Compose profile `portal` |
| HTTPS | `server/caddy/Caddyfile` | VPS, Compose profile `portal` |
| Frontend | `web/` (Vite, React, hash routes, five languages) | GitHub Pages |
| Monster catalog | `tools/import-monsters/` → `server/dashboard/data/monsters.json` | developer machine |

Capture lives in the game services, so stopping or breaking the portal never loses a result and never
delays the game or the weekly G-Cup closing. The portal only reads: SIL's SQLite file through a
read-only mount and connection, the NEX tables through a role limited to the tables it imports.

## What is recorded

- **Grand Prix:** every uploaded entry stays in `gp_results` (as before). Each new upload also gets a
  `gp_snapshots` row in the same SQLite transaction: calendar version, contest number, the name and
  location from `00_UserData` at that moment, decoder version. `gp_calendars` records each
  `--gp-start/--gp-days/--gp-utc-offset` combination the server ran with (edition ids `gp-grade-cal1-n2`).
- **G-Cup:** `history.gcup_submissions` (every race upload of a G-Cup category, with whether it became the
  best), `history.gcup_common_data` (each new team name), `history.gcup_editions` (the cup definition of
  every week) and `history.gcup_finals` (full final standings, written by the weekly closing inside its
  transaction, before the cleanup). `ranking.*` and the game behaviour are unchanged.
- Results stored before this capture existed are imported with their original data; their names come
  from the current profile and are labelled *reconstructed*.

## One-time setup

1. **DNS:** an `A` record for the API name (e.g. `stats.example.org`) pointing at `PUBLIC_IP`.
   Without a domain, use the free [sslip.io](https://sslip.io) name of the IP: the production VPS uses
   `78-47-138-100.sslip.io` (the floating IP). Let's Encrypt issues certificates for it like any other name.
   Open TCP 443 and UDP 443 in the firewall, and keep TCP 80 closed: Caddy gets the certificate through
   the TLS-ALPN challenge on 443 and listens on nothing else. With 80 open, a flood meant for another site
   that still points at the floating IP filled the kernel connection table and dropped game packets.
   The VPS also has a larger table (`/etc/sysctl.d/60-conntrack.conf`: 131072 entries, 30 s for closed
   TCP connections).
2. **`.env`** on the VPS (see `server/.env.example`):
   ```
   COMPOSE_PROFILES=portal
   DASHBOARD_HOSTNAME=stats.example.org
   DASHBOARD_ALLOWED_ORIGINS=https://lurpigi.github.io
   DASHBOARD_IMPORTER_PASSWORD=<openssl rand -hex 16>
   DASHBOARD_API_PASSWORD=<openssl rand -hex 16>
   DASHBOARD_ID_SALT=<openssl rand -hex 16>
   DASHBOARD_ACCOUNTS_PASSWORD=<openssl rand -hex 16>
   ```
   `DASHBOARD_ID_SALT` must never change: public player ids (`/players/p…`) are derived from it.
   Back it up with `.env`. On the production VPS these values were generated on 2026-11-06; the previous
   `.env` is in `/root/env-backup-20261106183230`.
3. **GitHub:** Settings → Pages → Source: *GitHub Actions*. Settings → Variables → `PORTAL_API_URL` =
   `https://stats.example.org/api/v1`. The next push touching `web/` publishes the site at
   `https://lurpigi.github.io/DQMJ3P-Online/`.
4. Push to `main`: the deploy workflow builds `server-dashboard` with `server-nex`, and `remote.sh`
   starts `dashboard-migrate` (tables and roles), `dashboard` and `caddy`, then checks the API health.

Without `COMPOSE_PROFILES=portal` the stack runs exactly as before; capture still happens, so history is
kept from the day the capture-enabled game servers are deployed.

## Azahar accounts (Play online page)

The site's **Play online** page (`web/src/pages/Play.tsx`) issues accounts for Azahar without Pretendo
(see [re/notes/azahar_hle_identity.md](../re/notes/azahar_hle_identity.md)):

1. The browser downloads the release Azahar patch of the chosen language from `web/public/patches/`
   (`azahar-jp.ips` = no translation and English Fixed, `azahar-it.ips` = Italian).
2. It creates a random 16-character secret and sends only `MD5(salt + secret)[:16]` to
   `POST /api/v1/azahar/accounts`.
3. The API stores a random free PID of the reserved range (from `0xF0000000`) with that password in
   `accounts.passwords` and returns the PID.
4. The browser writes PID and secret into the patch (`web/src/azahar.ts`, the same records as
   `make_url_patch.py --identity`) and downloads `code.ips`. The **Update** section rebuilds a personal
   patch on a newer or different base without calling the server.

The API uses its own database role, `dashboard_accounts`, which can only `INSERT (pid, password)` into
`accounts.passwords`: it cannot read, change or delete accounts. `dashboard-migrate` creates it when
`DASHBOARD_ACCOUNTS_PASSWORD` is set. Without that value the endpoint answers 503 and the page says
account creation is unavailable. Limits: 3 accounts per client address and 200 in total per UTC day
(`DASHBOARD_ACCOUNTS_PER_CLIENT_DAY`, `DASHBOARD_ACCOUNTS_PER_DAY`), kept in memory.

When a new release changes the Azahar patches, copy them into `web/public/patches/` and update the
expected hashes in `web/scripts/check-azahar.ts`, which `npm run check` compares with the Python tool.
Personal patches built from the old base keep working until players rebuild them on the page.

## Monster catalog and portraits

```bash
python -I tools/import-monsters/import_monsters.py \
  --sheet "DQM_J3Professional Master's guide IT V1.0 by StrangeServer & Yggdrasil.zip" \
  --kindparam romfs/data/Parameter/KindParam.tp   --kindparam-update update-romfs/data/Parameter/KindParam.tp \
  --translation ../DQMJ3P-IT-FanTranslation \
  --french fr/Message/MonsterKindMessage.mes --french-items fr/Message/ItemMessage.mes \
  --japanese-locations fr/Message/LocationMessage.mes
```

It matches every sheet row to game species ids by name and max stats (never by row order) and writes
`server/dashboard/data/monsters.json` (names in en/it/es/fr/ja, rank, family, size, stats, locations, items),
`web/public/monsters/s####.webp` and `tools/import-monsters/report.md` (match evidence, the rows it could
not match). Large monsters keep their 2–4 stacked tiles, as in the game's party list. It also writes
`server/sil/species_caps.json`, the max stats the SIL server's Grand Prix team check uses.

Rank, family, size and max stats come from the v1.3 update's KindParam (`--kindparam-update`), the one
the game loads: the base romfs only has placeholder stats for species 901–907. Rows are matched on these
values too: with the placeholders, the guide's "Re Vearn" row (Vearn, the Beholder) went to species 901 and
its "Vearn" row (Great King Vearn) stayed unmatched. On 2026-12-03 the portraits were fixed with this
matching (901 and 902, and 835 Kandar, which shares the portrait of its story copy 582); names, locations
and items were kept from the previous catalog.

To refresh only the names, without the guide and the KindParam files:

```bash
python -I tools/import-monsters/import_monsters.py --names-only \
  --translation ../DQMJ3P-IT-FanTranslation --english en-update-romfs/data/Message --spanish es-romfs/data/Message
```

English names come from [DQMJ3P-english-fixed](https://github.com/Akoi89/DQMJ3P-english-fixed) (v2.25 since
2026-12-28), because its players see those names; before 2026-12-23 they were the 2021 patch's. Take them from
its v1.3 **update**: since v2.25 the base game's files keep the old names, and the update's replace them in game.
The update has no `LocationMessage.mes`: add the base game's to the folder.
Spanish names come from the Spanish v1.3 update.

The 721 portraits are committed in `web/public/monsters/` (about 2.7 MB, published with the site). Each
catalog `art` entry records the guide row and the SHA-256 of the source image, so a rerun on another
machine can be checked against them: on 2026-11-06 the IT guide zip reproduced all 720 files byte for byte,
and on 2026-12-03 it reproduced the other 719 (the two Vearn files are new).

The family icons (`web/public/families/`, 16 px) come from [DQMJ3P-Randomizer](https://github.com/Lurpigi/DQMJ3P-Randomizer)
(`img/family_icons`), re-encoded without metadata. Catalog families 8 and 9 (`corrupted`, `unknown`) use its
`break` and `special` icons. The logo and favicons (`logo.png`, `favicon.png`, `apple-touch-icon.png`) are the
pixel-art Slime of *Dragon Quest I & II HD-2D* (gamerguides.com database image): its 24×22 pixel grid,
recovered from the 1053 px source and scaled up with nearest neighbour, on a transparent background.

## Maintenance (SSH)

```bash
cd /opt/dqmj3p/server
docker compose logs -f dashboard                       # import progress and errors
docker compose exec dashboard python -m dashboard import-once
docker compose exec dashboard python -m dashboard revise gp-grade-cal1-n2 "reason"   # new revision if standings changed
docker compose exec dashboard python -m dashboard rename-alias p0123456789ab "Old" "New"
docker compose exec dashboard python -m dashboard hide-player p0123456789ab          # removal request
```

Final standings are revision 1 at closing; corrections add revisions and never rewrite earlier ones.
If SIL's database is restored from an older backup, the importer notices (fingerprint of the row at its
cursor), marks the entries the source no longer has as `source_lost` (kept, out of the standings) and
adds a `source_reconciled` revision to the final editions that change.

Grand Prix results that fail SIL's team check (`gp_results.rejected`, README "Cheats and modified
monsters") are imported as `rejected`: listed with a notice, out of the standings and the usage stats.
SIL checks older results again when its rules change, and the importer follows those decisions, adding a
`team_check` revision to the final editions that change. Entries imported before migration 002 read the
monster level from the level cap byte (+0x3c): the importer decodes their teams again from SIL, 500 per cycle.

`/api/v1/status` is the public summary (import freshness, editions waiting for finalization). An import
lag above 10 minutes marks it *degraded*; internal errors stay in the logs and in
`dashboard.import_checkpoints`.

## Backups, restore and rollback

- Back up as before: PostgreSQL (now also `history` and `dashboard`), `server/data` (SIL SQLite) and `.env`.
  `history` is the only copy of G-Cup attempts and full finals; `dashboard` can be rebuilt.
- Rebuild the portal tables from the sources: stop `dashboard`, `DROP SCHEMA dashboard CASCADE`, run
  `docker compose up -d dashboard-migrate dashboard`. Ids and links stay the same (salt + source ids);
  revisions of corrections are lost, revision 1 is recomputed.
- Rolling back the portal only: `docker tag server-dashboard:previous server-dashboard:latest` and
  `docker compose up -d --no-build dashboard`, or remove `portal` from `COMPOSE_PROFILES`.
- Rolling the **game servers** back to a build without capture leaves a gap in the history; keep a
  capture-enabled build as the rollback baseline.

## Local development

```bash
docker run -d --rm --name portal-pg -p 127.0.0.1:54339:5432 -e POSTGRES_USER=dqmj3p -e POSTGRES_PASSWORD=dqmj3p postgres:16-alpine
cd server/dashboard && python -m pip install -r requirements-dev.txt
DASHBOARD_TEST_DB=postgresql://dqmj3p:dqmj3p@127.0.0.1:54339/dqmj3p python -m pytest -q tests
DASHBOARD_TEST_DB=postgresql://dqmj3p:dqmj3p@127.0.0.1:54339/dqmj3p python tests/demo_data.py /tmp/portal-demo   # synthetic players
DASHBOARD_DB_URL=postgresql://dqmj3p:dqmj3p@127.0.0.1:54339/dqmj3p DASHBOARD_SIL_DB=/tmp/portal-demo/sil.sqlite3 \
  DASHBOARD_SIL_CODE=../sil/sil_server.py DASHBOARD_IMPORT=0 python -m dashboard serve --port 8090
cd ../../web && npm ci && VITE_BASE=/ npm run dev        # http://localhost:5173, /api proxied to :8090
```

## Known limits

- Direct Wi-Fi battles are not recorded (P2P; the server never receives an outcome).
- GP round outcomes: only wins are decoded; other rounds show "not won", never "lost".
- The GP round checksum check follows the reverse engineering and is reported, not enforced, until it is
  confirmed on real uploads (`/status`).
- SIL and G-Cup profiles are separate: there is no proven link between a friend code and a NEX PID.
- Not built yet: rival comparison, share cards, communities pages, weekly recap,
  website-organized events.
