"""Three support agents that share one memory: Intake, Resolver, Auditor.

Scenario (ContextCon Challenge 02, "Never Solve It Twice"): a ticket arrives,
Intake classifies it and searches shared memory before anyone works on it,
Resolver reuses a known fix or derives a new one and writes it back, and
Auditor verifies the outcome and records a decision trace. A later ticket
with the same symptom is answered from memory in one step.
"""
from __future__ import annotations

from .memory import SharedMemory

# Deterministic symptom -> fix knowledge the Resolver can derive the slow way.
DERIVABLE_FIXES = {
    "vpn-timeout": "Raise the VPN gateway idle timeout to 1800s and push the updated client profile.",
    "password-loop": "Clear the stale SSO refresh token, then force one fresh login.",
    "printer-offline": "Restart the print spooler and re-register the printer's mDNS record.",
    "slow-dashboard": "Add the missing index on events(created_at) and warm the cache.",
}


class Agent:
    role = "agent"

    def __init__(self, memory: SharedMemory, trace: list[dict]) -> None:
        self.memory = memory
        self.trace = trace

    def log(self, action: str, detail: str) -> None:
        self.trace.append({"agent": self.role, "action": action, "detail": detail})


class IntakeAgent(Agent):
    role = "intake"

    def classify(self, ticket: dict) -> dict:
        hits = self.memory.search(ticket["symptom"])
        known = self.memory.get(f"fix:{ticket['symptom_id']}")
        self.log("classify", f"ticket {ticket['id']}: {ticket['symptom']}")
        self.log("search_memory",
                 f"{len(hits)} relevant memories; known fix: "
                 f"{'yes (v%d by %s)' % (known.version, known.agent) if known else 'no'}")
        return {"known_fix": known, "hits": hits}


class ResolverAgent(Agent):
    role = "resolver"

    def resolve(self, ticket: dict, known_fix) -> dict:
        if (known_fix is not None and known_fix.status == "active"
                and known_fix.score >= 0.6):  # below this, memory is a hint, not an answer
            self.log("reuse_fix",
                     f"reused fix v{known_fix.version} written by {known_fix.agent} "
                     f"({known_fix.source}, confidence {known_fix.confidence})")
            return {"fix": known_fix.value, "reused": True, "steps": 1}
        if known_fix is not None:
            self.log("distrust_memory",
                     f"existing fix v{known_fix.version} scores {known_fix.score} "
                     f"({known_fix.source}); not trusted enough to reuse")
        fix = DERIVABLE_FIXES[ticket["symptom_id"]]
        self.log("derive_fix", "no trusted memory; worked the problem from scratch (6 steps)")
        record = self.memory.write(
            key=f"fix:{ticket['symptom_id']}", value=fix, agent=self.role,
            source="agent_inference", confidence=0.75,
            evidence=f"derived while resolving ticket {ticket['id']}")
        self.log("write_memory", f"stored fix as v{record.version} for every future agent")
        return {"fix": fix, "reused": False, "steps": 6}


class AuditorAgent(Agent):
    role = "auditor"

    def verify(self, ticket: dict, resolution: dict) -> dict:
        # A reused fix that resolves the ticket upgrades its provenance; a
        # fresh fix is confirmed once, so the next agent can trust it.
        record = self.memory.write(
            key=f"fix:{ticket['symptom_id']}", value=resolution["fix"],
            agent=self.role, source="verified_outcome", confidence=0.95,
            evidence=f"ticket {ticket['id']} closed successfully with this fix")
        self.log("verify", f"outcome verified; fix promoted to v{record.version} "
                           f"(verified_outcome, confidence 0.95)")
        self.memory.write(
            key=f"decision:{ticket['id']}",
            value=(f"{'Reused shared fix' if resolution['reused'] else 'Derived new fix'} "
                   f"for {ticket['symptom_id']} in {resolution['steps']} step(s)."),
            agent=self.role, source="verified_outcome", confidence=1.0,
            evidence="decision trace")
        self.log("decision_trace", f"recorded decision:{ticket['id']}")
        return {"verified_version": record.version}


class SupportTeam:
    """Runs tickets through the three agents over one shared memory."""

    def __init__(self, memory: SharedMemory | None = None) -> None:
        self.memory = memory or SharedMemory()
        self.trace: list[dict] = []
        self.intake = IntakeAgent(self.memory, self.trace)
        self.resolver = ResolverAgent(self.memory, self.trace)
        self.auditor = AuditorAgent(self.memory, self.trace)
        self.tickets_done: list[dict] = []

    def handle(self, ticket: dict) -> dict:
        start = len(self.trace)
        intake = self.intake.classify(ticket)
        resolution = self.resolver.resolve(ticket, intake["known_fix"])
        audit = self.auditor.verify(ticket, resolution)
        result = {**ticket, **resolution, **audit,
                  "trace": self.trace[start:]}
        self.tickets_done.append(result)
        return result

    def seed_conflict_demo(self) -> None:
        """Plant a plausible-but-wrong fix so conflict handling is visible."""
        self.memory.write(
            key="fix:vpn-timeout",
            value="Tell the user to reinstall the VPN client from scratch.",
            agent="intake", source="unverified_report", confidence=0.6,
            evidence="one user said reinstalling seemed to help")
