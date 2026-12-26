# Never Solve It Twice

**ContextCon: Remember Everything** entry — Challenge 02, *Agentic support:
"Never Solve It Twice"*.

Three support agents — **Intake**, **Resolver**, and **Auditor** — share one
governed memory. When a ticket arrives, Intake searches shared memory before
anyone starts work. Resolver reuses a trusted fix in one step, or derives a
new one and writes it back for every future agent. Auditor verifies the
outcome, promotes the fix's provenance, and records a decision trace — itself
a shared memory. The second time a symptom appears, nobody solves it twice:
in the demo, repeat tickets drop from 6 steps to 1.

## Why governed memory, not just shared memory

Shared memory that silently overwrites is a liability: one agent's guess can
replace another's verified fix. Every record here carries **key, version,
author agent, source, confidence, and evidence**. Writing a different value
for an existing key triggers conflict resolution:

- Score = `0.7 × confidence + 0.3 × source trust`
  (`verified_outcome` 1.0 > `human_confirmed` 0.9 > `runbook` 0.8 >
  `agent_inference` 0.5 > `unverified_report` 0.3).
- The higher score stays **active**; the loser is **superseded**, never
  deleted, and the rationale is logged.
- Scores within 0.05 are **contested**: both stay visible for a human or
  auditor instead of a coin-flip overwrite.
- The Resolver only reuses memory scoring ≥ 0.6. The demo seeds an
  unverified "reinstall the VPN client" fix (score 0.51); the team distrusts
  it, derives the real fix, and the conflict log shows why v2 beat v1.

## Run it (zero dependencies, Python 3.10+)

```bash
python3 -m app.server          # http://127.0.0.1:8765
python3 -m unittest discover -s tests -v
```

Open the UI, click **Run all**, and watch the decision trace, the versioned
memory panel, and the conflict log. You can also search shared memory and
teach the team new memories from the page; a low-trust claim that contradicts
a verified fix will be superseded live, with the rationale shown.

A captioned 2-minute demo video is in `demo.mp4`; screenshots are in
`screenshots/`.

## Meko as the context layer

ContextCon requires Meko (by Yugabyte) as the context layer. Meko is open
source (Apache-2.0) and runs locally as a single binary serving MCP at `/mcp`
and REST at `/api/v1` on port 7777; Meko Cloud is the hosted option. This
project ships an adapter (`app/meko_adapter.py`) for Meko's documented REST
routes:

```
POST /api/v1/datapacks/{id}/memories   {text, agent_id, metadata}
POST /api/v1/datapacks/{id}/search     {query, agent_id, limit}
Authorization: Bearer <token from `meko token`>
```

To switch the context layer to a local Meko:

1. Install and start Meko per its README (github.com/yugabyte/meko), create a
   datapack, and note its id.
2. Run with mirroring on — every memory write is mirrored into the datapack
   with its key, version, source, confidence, and status as metadata:

```bash
MEKO_BASE_URL=http://127.0.0.1:7777 \
MEKO_DATAPACK_ID=<your-datapack-id> \
MEKO_TOKEN=$(meko token) \
python3 -m app.server
```

Without those variables the app runs fully offline on the built-in store,
which implements the same write/search contract — so judges can run it with
no account and no keys. Mirroring failures are reported in `/api/state`
(`mirror_log`), never hidden or faked. The adapter was verified live on
2026-12-26 against a local Meko 1.20261215.0 (official yugabyte/meko
release): datapack creation, writes with provenance metadata, search, the
full demo mirroring 14/14 writes, conflict handling, and error paths. See
`docs/meko-verification.md` for exactly what is and is not verified —
including the finding that Meko search does not filter by `status`
metadata, so governance filtering happens app-side.

## Architecture

| File | Role |
|---|---|
| `app/memory.py` | Versioned shared-memory store, search, conflict resolution |
| `app/agents.py` | Intake / Resolver / Auditor pipeline + decision traces |
| `app/meko_adapter.py` | Meko REST adapter + write mirroring |
| `app/server.py` | Zero-dependency web UI and JSON API |
| `tests/test_app.py` | 11 tests: write/search, conflicts, sharing, adapter |

## Measured demo result

5 tickets, 2 of them repeats: derived fixes took 6 steps each, reused fixes
took 1 step each (20 steps total vs 30 with no memory, a 33% reduction on
this synthetic queue). 14 memories written, 1 conflict resolved with a logged
rationale, 5 decision traces recorded.
