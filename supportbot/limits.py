"""How many requests one caller may make. Counted in memory: a restart forgets, and each process counts for itself."""

from __future__ import annotations

import ipaddress
import re
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable

MAX_CALLERS = 10_000


def network(address: str) -> str:
    """Who an address belongs to. One IPv6 customer has at least 2^64 addresses, so the first half counts."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address
    if ip.version == 4:
        return address
    return str(ip.ipv4_mapped or ipaddress.ip_network(f"{ip.packed[:8].hex(':', 2)}::/64"))


class Limiter:
    """At most `count` requests per caller in any stretch of `seconds`. A count of 0 means no limit."""

    def __init__(self, count: int, seconds: float, clock: Callable[[], float] = time.monotonic) -> None:
        self.count, self.seconds, self._clock = count, seconds, clock
        self._seen: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    @classmethod
    def parse(cls, text: str) -> Limiter:
        """ "20/60" is 20 requests in 60 seconds, "off" is no limit."""
        if text.strip().lower() == "off":
            return cls(0, 1)
        match = re.fullmatch(r"\s*([1-9]\d{0,6})\s*/\s*([1-9]\d{0,6})\s*", text)
        if not match:
            raise ValueError(f"A limit is written as requests/seconds, such as 20/60, or off. Not {text!r}")
        return cls(int(match[1]), int(match[2]))

    def share(self, parts: int) -> Limiter:
        """A limit for one caller, so that nobody can use up what is meant for all."""
        return Limiter(-(-self.count // parts), self.seconds, self._clock)

    def wait(self, caller: str) -> int:
        """0 if this request is allowed (it is then counted), else the seconds until the next one is."""
        if not self.count:
            return 0
        now = self._clock()
        with self._lock:
            times = self._seen.setdefault(caller, deque())
            self._seen.move_to_end(caller)
            while times and times[0] <= now - self.seconds:
                times.popleft()
            if len(times) >= self.count:
                return max(1, int(times[0] + self.seconds - now + 0.999))
            times.append(now)
            while len(self._seen) > MAX_CALLERS:  # forget whoever has been quiet the longest
                self._seen.popitem(last=False)
        return 0

    def blocked(self, caller: str) -> int:
        """Like wait(), without counting anything."""
        now = self._clock()
        with self._lock:
            times = [t for t in self._seen.get(caller, ()) if t > now - self.seconds]
        return max(1, int(times[0] + self.seconds - now + 0.999)) if self.count and len(times) >= self.count else 0
