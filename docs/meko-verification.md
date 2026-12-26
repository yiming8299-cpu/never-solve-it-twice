# Meko verification status

Date: 2026-12-26 (live-instance verification completed this day)

## Instance verified against

- Meko **1.20261215.0** (commit `073f3bb`), official release
  `meko-v1.20261215.0` from github.com/yugabyte/meko (Apache-2.0),
  linux-x64 tarball, SHA-256
  `fbc0fabc6de2c15aef7924df9595a8d022907346328f4a7d838c8152f9c02a84`
  matching the digest published with the release asset. Installed and run
  locally (server + context engine ready, REST at `http://127.0.0.1:7777/api/v1`,
  anonymous usage stats disabled in the local config).
- A dedicated datapack `never-solve-it-twice-verify`
  (`affcd111-cbd5-42bc-aca9-c56260ae1aae`) was created on that instance for
  this verification. The client token was obtained with `meko token` and is
  not recorded anywhere in this repo.

## Verified live (2026-12-26, real instance, adapter code unchanged)

- **Datapack provisioning:** `GET /api/v1/datapacks` → 200 (default datapack
  present from first start); `POST /api/v1/datapacks`
  `{name, description}` → 201 with `datapack_id`, `name`, `web_url`
  (note: the id field is `datapack_id`, not `id`).
- **Write (`add_memory`):** `POST /api/v1/datapacks/{id}/memories` with the
  adapter's exact payload `{text, agent_id, metadata}` → 200,
  `{data: {results: [{id, memory, event: "ADD", actor_id, role}]}}`.
  Metadata is stored and returned verbatim, including numeric values
  (`version: 2`, `confidence: 0.95`); Meko adds its own `meko_agent_id`,
  `meko_conversation_id`, `meko_datapack_id`, `meko_user_id` fields.
- **Search:** `POST /api/v1/datapacks/{id}/search`
  `{query, agent_id, limit}` → 200,
  `{data: {results: {knowledge_base, memory, conversation}, token_savings}}`.
  The just-written VPN fix was the top memory hit (score 0.551) for
  "VPN drops when idle, what is the fix?", and the verified SSO fix was the
  top hit for "SSO login loop fix". Each hit carries the full provenance
  metadata (key, version, source, confidence, status).
- **Full demo mirroring:** the seeded conflict plus all 5 demo tickets ran
  through `MirroringMemory` against the live datapack — **14/14 writes
  mirrored, zero failures** (seed, derived fixes, verified promotions,
  decision traces). Repeated end to end through the web app with
  `MEKO_BASE_URL` / `MEKO_DATAPACK_ID` / `MEKO_TOKEN` set:
  `POST /api/run-all` → steps 6/6/1/6/1, `GET /api/state` reported
  `meko_mirroring: true` with 14/14 entries mirrored.
- **Conflict write:** an unverified guess ("Reboot the laptop three
  times.", confidence 0.5) written through the governed store was
  superseded locally (verified fix stayed active) and mirrored to Meko
  with `status: "superseded"` in its metadata.
- **Error paths:** wrong bearer token → 401 `UNAUTHORIZED`; writing to a
  nonexistent datapack id → 404 `NOT_FOUND`. Both surface through the
  adapter as exceptions and are recorded in `mirror_log`, never faked.
- **Datapack contents:** `GET /api/v1/memories?datapack_id=…` listed the
  mirrored memories (16 after the probe write + demo + conflict write),
  newest first, with agent ids intact.
- Automated tests still pass: **11/11** (`python3 -m unittest discover -s tests`).

## Findings / differences from assumptions

- Responses use a `{data, error}` envelope; the adapter does not parse
  response bodies, so no code change was needed.
- Meko stores every mirrored write as its own memory (identical text at
  different versions = separate memories, same hash). Versioning and
  conflict governance live in this app; Meko holds the governed result
  plus provenance metadata, as designed.
- **Meko search does not filter by our `status` metadata:** after the
  conflict write, "How do we fix the VPN idle timeout?" ranked the
  superseded "reboot three times" guess first (score 0.728). The status
  is returned in each hit's metadata, so a consumer must filter
  superseded/contested hits app-side — which is exactly the governance
  layer this project adds. The app's own search (local store) already
  skips superseded records.
- In the demo pipeline, reads/searches run on the local governed store;
  Meko is the shared context layer every write mirrors into, and its
  search route is verified above but not yet wired into Intake's read
  path.

## Not verified

- Meko Cloud (hosted) — only the local open-source binary was run.
- MCP transport (`/mcp`) — verification used the REST routes the adapter
  actually calls.
- Knowledge-base file upload, conversations, artifacts, promotion —
  not used by this project, not exercised.
- Multi-machine / multi-user sharing of one datapack.

## Reproduce

```bash
# install Meko from github.com/yugabyte/meko releases, start it, create a datapack
MEKO_BASE_URL=http://127.0.0.1:7777 \
MEKO_DATAPACK_ID=<your-datapack-id> \
MEKO_TOKEN=$(meko token) \
python3 -m app.server
# then Run all in the UI; GET /api/state shows meko_mirroring and mirror_log
```
