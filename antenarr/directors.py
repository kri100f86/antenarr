"""Who directed a film that is not in Radarr's library, from Radarr's own metadata server.

Radarr tells the people only of films in its library. Its metadata server is internal to Radarr and not documented,
so it is only ever a help: when it does not answer, or answers in another shape, matching goes on without it.
Only TMDB numbers are sent: no titles, nothing from the TV guide, no settings."""
import json, logging, threading, time, urllib.request

from .servers import reason

log = logging.getLogger("antenarr")
URL = "https://api.radarr.video/v1/movie/bulk"  # "": never asked
TIMEOUT = 10  # seconds for one answer
MOST = 8 * 1024 * 1024  # bytes of one answer; a film takes about 60 KB
BATCH = 20  # films in one request
KEPT, EMPTY = 30 * 86400, 7 * 86400  # how long an answer is remembered, one without a director shorter
PAUSE = 3600  # seconds without asking after a failure


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def ask(numbers):
    """{TMDB number: ([directors], running time in minutes or 0)} from the server. Raises on anything unexpected."""
    req = urllib.request.Request(URL, data=json.dumps(numbers).encode(), headers={"Content-Type": "application/json"})
    body, end = bytearray(), time.monotonic() + TIMEOUT
    with OPENER.open(req, timeout=TIMEOUT) as r:
        while chunk := r.read1(65536):
            body += chunk
            if len(body) > MOST or time.monotonic() > end:
                raise RuntimeError("the answer is too big or too slow")
    data, out = json.loads(body), {}
    if not isinstance(data, list):
        raise TypeError("not a list")
    for m in data:
        try:
            names = [c["Name"][:100] for c in m["Credits"]["Crew"] if c["Job"] == "Director" and isinstance(c["Name"], str)]
            run = m.get("Runtime")
            out[int(m["TmdbId"])] = (names[:8], run if isinstance(run, int) else 0)
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    if data and not out:
        raise TypeError("another shape")
    return out


class Directors:
    """The answers, remembered in a dict that is saved together with the other Radarr answers."""

    def __init__(self, lock=None):
        self.lock = lock or threading.Lock()  # the one that guards saving
        self.kept = {}  # {"TMDB number": [[directors], running time, when asked]}
        self.pause, self.missed = 0, 0  # not asked until this time; how often an answer was needed and not got

    def __call__(self, numbers):
        """{number: ([directors], running time)} of those that can be told. Never raises."""
        now, out, wanted = time.time(), {}, []
        for n in dict.fromkeys(numbers):
            x = self.kept.get(str(n))
            if x and now - x[2] < (KEPT if x[0] else EMPTY):
                out[n] = (x[0], x[1])
            else:
                wanted.append(n)
        if not wanted or not URL:
            return out
        if now < self.pause:
            self.missed += 1
            return out
        try:
            for i in range(0, len(wanted), BATCH):
                batch = wanted[i:i + BATCH]
                got = ask(batch)
                for n in batch:
                    out[n] = got.get(n, ([], 0))
                    with self.lock:
                        self.kept[str(n)] = [*out[n], now]
        except Exception as ex:
            self.pause, self.missed = now + PAUSE, self.missed + 1
            log.warning("Radarr's metadata server: %s. Films are matched without it.", reason(ex))
        return out

    def use(self, kept):
        """Remembers in this dict from now on, and drops what is too old."""
        for n in [n for n, x in kept.items() if x[2] < time.time() - KEPT]:
            del kept[n]
        self.kept = kept
