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

    def may_see(self, audience: str) -> bool:
        return audience in self.audiences


CUSTOMER = Viewer("customer", (PUBLIC,))
AGENT = Viewer("agent", (PUBLIC, INTERNAL))
VIEWERS = {v.kind: v for v in (CUSTOMER, AGENT)}
