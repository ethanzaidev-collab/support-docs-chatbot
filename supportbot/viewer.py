"""Who is asking, and which articles that person may see.

The audience is decided here, from a credential the server checked. Nothing a person types, no
request field and no model reply can widen it: every read of the knowledge base takes a Viewer.
"""

from __future__ import annotations

from dataclasses import dataclass

PUBLIC, INTERNAL = "public", "internal"
AUDIENCES = (PUBLIC, INTERNAL)


@dataclass(frozen=True)
class Viewer:
    kind: str
    audiences: tuple[str, ...]
    staff: bool = False  # sees tickets
    manages: bool = False  # sees conversations and changes articles

    def may_see(self, audience: str) -> bool:
        return audience in self.audiences


CUSTOMER = Viewer("customer", (PUBLIC,))
AGENT = Viewer("agent", (PUBLIC, INTERNAL), staff=True)
ADMIN = Viewer("admin", (PUBLIC, INTERNAL), staff=True, manages=True)
VIEWERS = {v.kind: v for v in (CUSTOMER, AGENT, ADMIN)}
