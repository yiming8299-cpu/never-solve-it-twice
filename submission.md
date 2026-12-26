# ContextCon submission — Never Solve It Twice

HackerEarth field-by-field copy. Theme: 02 · Agentic support —
"Never Solve It Twice".

## Title

Never Solve It Twice — governed shared memory for support agents

## One-liner / short description

Three support agents share one governed memory, so a fix one agent verifies
is a fix every agent reuses — and a guess can never silently overwrite a
verified answer.

## Problem

Support agents re-derive the same fixes ticket after ticket because each
session starts from zero. Worse, naive shared memory lets the newest write
win, so one agent's unverified guess can replace a proven fix.

## What we built (detailed description)

- **Intake** classifies each ticket and searches shared memory first.
- **Resolver** reuses a trusted fix in 1 step, or derives a new one
  (6 steps) and writes it back for the whole team.
- **Auditor** verifies the outcome, promotes the fix to
  `verified_outcome` provenance, and records a decision trace as a shared
  memory — anyone can answer "why did the agent do that?" from the trace.
- **Governed conflicts:** every memory carries version, author, source,
  confidence, and evidence. Contradictory writes are resolved by
  `0.7 × confidence + 0.3 × source trust`; losers are superseded (never
  deleted) with a logged rationale, and near-ties stay **contested** for a
  human instead of being coin-flipped. Memory below a trust threshold is a
  hint, not an answer — the demo seeds an unverified "reinstall the VPN"
  fix (score 0.51) that the team correctly distrusts and replaces; later a
  fresh unverified guess ("reboot three times", 0.44) is superseded by the
  verified fix (0.965) with the rationale shown live.

## How it uses Meko (context layer)

Meko is the context layer via its REST API
(`POST /api/v1/datapacks/{id}/memories` and `/search`, bearer token from
`meko token`): set `MEKO_BASE_URL`, `MEKO_DATAPACK_ID`, and `MEKO_TOKEN` and
every memory write mirrors into the datapack with key/version/source/
confidence/status metadata. With no variables set, the same write/search
contract runs on a built-in local store, so the demo runs offline with no
account. **Verified live on 2026-12-26** against a local Meko
1.20261215.0 (official yugabyte/meko release): datapack creation, memory
writes with provenance metadata stored verbatim, semantic search returning
the verified fixes as top hits, the full 5-ticket demo mirroring 14/14
writes with zero failures, a conflicting unverified guess superseded and
mirrored as such, and 401/404 error paths. One honest finding: Meko search
does not filter by our `status` metadata — a superseded guess can rank
first — which is precisely why the governance layer filters app-side.
Scope and evidence: `docs/meko-verification.md` in the repo. Mirror
failures are surfaced, never faked.

## Tech stack

Python 3.10+ standard library only (zero dependencies) — versioned
shared-memory store with conflict resolution, three-agent pipeline with
decision traces, Meko REST adapter, built-in web UI and JSON API.
11 automated tests (write/search, conflict resolution, multi-agent reuse,
adapter contract).

## Results (synthetic demo queue, measured)

5 tickets (2 repeats): derived fixes 6 steps, reused fixes 1 step —
20 steps vs 30 without memory (−33%). 14 memories, 1 conflict resolved with
rationale, 5 decision traces. With Meko mirroring on, all 14 writes landed
in the live datapack (verified 2026-12-26).

## Repository

https://github.com/yiming8299-cpu/never-solve-it-twice
<!-- TODO before submitting: repository creation via the GitHub integration
     was refused (403, integration permission) on 2026-12-26; create the
     public repo under this exact name and push, then remove this note. -->

## Demo video

2:00, captioned (no voiceover): problem → seeded unverified memory
distrusted → verified fix written back → repeat ticket reused in 1 step →
conflict governance → Meko context layer → results. Upload/host the file
and paste the public link in the video field. Note on timing: the video
was recorded earlier on 2026-12-26, before the live-instance verification
later that day, so its Meko segment says live verification was pending at
recording time; the verification has since been completed against Meko
1.20261215.0 — see `docs/meko-verification.md` for the evidence and exact
scope.
<!-- TODO: paste hosted video link here once uploaded. -->

## Run it

```bash
python3 -m app.server        # http://127.0.0.1:8765, zero dependencies
python3 -m unittest discover -s tests -v
```

## Still to do before submitting

- [ ] Create public GitHub repo `never-solve-it-twice` and push (blocked
      2026-12-26 by integration permission; files are ready and scanned).
- [ ] Host `demo.mp4` and paste the public video link above.
- [x] Run once against a local Meko and note the datapack evidence —
      done 2026-12-26 (Meko 1.20261215.0, datapack
      `never-solve-it-twice-verify`, 14/14 demo writes mirrored;
      `docs/meko-verification.md`).
