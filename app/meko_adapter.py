"""Context-layer adapter: local store by default, Meko when configured.

Meko (by Yugabyte) is the context engine ContextCon requires. It is open
source (Apache-2.0, github.com/yugabyte/meko) and runs locally as a single
binary serving MCP at ``/mcp`` and REST at ``/api/v1`` on port 7777; Meko
Cloud is the hosted option and needs an account/API key. This adapter talks
to the documented REST routes of a local Meko:

  POST /api/v1/datapacks/{id}/memories   {text, agent_id, metadata}
  POST /api/v1/datapacks/{id}/search     {query, agent_id, limit}

with ``Authorization: Bearer <token>`` (the token printed by ``meko token``).
It is only used when MEKO_BASE_URL, MEKO_DATAPACK_ID and MEKO_TOKEN are set;
otherwise the app runs fully offline on the local shared-memory store, which
implements the same write/search contract. No Meko call is ever faked: a
failed mirror is reported in the result, not hidden.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request


class MekoAdapter:
    def __init__(self, base_url: str, datapack_id: str, token: str,
                 timeout: float = 5.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.datapack_id = datapack_id
        self.token = token
        self.timeout = timeout

    @classmethod
    def from_env(cls) -> "MekoAdapter | None":
        base = os.environ.get("MEKO_BASE_URL")
        datapack = os.environ.get("MEKO_DATAPACK_ID")
        token = os.environ.get("MEKO_TOKEN")
        if base and datapack and token:
            return cls(base, datapack, token)
        return None

    def _post(self, path: str, payload: dict) -> dict:
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self.token}"},
            method="POST")
        with urllib.request.urlopen(request, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode() or "{}")

    def add_memory(self, *, text: str, agent_id: str, metadata: dict) -> dict:
        return self._post(f"/api/v1/datapacks/{self.datapack_id}/memories",
                          {"text": text, "agent_id": agent_id,
                           "metadata": metadata})

    def search(self, *, query: str, agent_id: str, limit: int = 5) -> dict:
        return self._post(f"/api/v1/datapacks/{self.datapack_id}/search",
                          {"query": query, "agent_id": agent_id, "limit": limit})


class MirroringMemory:
    """Wraps SharedMemory; mirrors every write to Meko when configured."""

    def __init__(self, inner, meko: MekoAdapter | None) -> None:
        self.inner = inner
        self.meko = meko
        self.mirror_log: list[dict] = []

    def write(self, **kwargs):
        record = self.inner.write(**kwargs)
        if self.meko is not None:
            entry = {"key": record.key, "version": record.version}
            try:
                self.meko.add_memory(
                    text=f"[{record.key}] {record.value}",
                    agent_id=record.agent,
                    metadata={"key": record.key, "version": record.version,
                              "source": record.source,
                              "confidence": record.confidence,
                              "status": record.status})
                entry["mirrored"] = True
            except (urllib.error.URLError, OSError, ValueError) as exc:
                entry["mirrored"] = False
                entry["error"] = str(exc)
            self.mirror_log.append(entry)
        return record

    def __getattr__(self, name):
        return getattr(self.inner, name)
