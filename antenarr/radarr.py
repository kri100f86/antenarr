"""Radarr: recognises TV films stored under another title and adds missing ones, but only on a click in the panel."""
import copy, json, logging, threading, time, urllib.error

from . import config, details, i18n
from .match import norm
from .servers import Server, reason

log = logging.getLogger("antenarr")
FILE = "radarr.json"  # remembered answers
WEEK, HOUR = 7 * 86400, 3600
ROUND = 90  # seconds for one round of searching; the other films in the next one
SHOWN = 6  # at most this many candidates
POLISH = 12  # the language number in Radarr's API


def film_key(f):
    return f"{f['title']}|{f['year'] or ''}"


def ready(cfg):
    s = cfg["radarr"]
    return bool(s["on"] and s["url"] and s["key"])


class Radarr(Server):
    """A Radarr library can exceed 100 MB, so it is never asked for as a whole and big answers are not read."""
    limit = 8 * 1024 * 1024

    def __init__(self, cfg, timeout=30):
        super().__init__(cfg, timeout)

    def headers(self):
        return {"X-Api-Key": self.cfg["key"]}

    def items(self, path, **params):
        found = self.call("/api/v3/" + path, **params)
        if not isinstance(found, list):
            raise RuntimeError(i18n.t("unexpected answer from the server"))
        return found

    def info(self):
        data = self.call("/api/v3/system/status")
        if not isinstance(data, dict) or data.get("appName") != "Radarr":
            raise RuntimeError(i18n.t("no Radarr answers at this address"))
        return f"Radarr {data.get('version', '')}".strip()

    def profiles(self):
        return [(int(p["id"]), p["name"]) for p in self.items("qualityprofile")]

    def folders(self):
        return [f["path"] for f in self.items("rootfolder")]

    def lookup(self, term):
        """Radarr's film search (asks the internet, takes seconds). A film from Radarr's library has an id here."""
        return self.items("movie/lookup", term=term)

    def find(self, tmdb, **params):
        """One film from Radarr's library, or None."""
        return next((m for m in self.items("movie", tmdbId=int(tmdb), **params) if m.get("tmdbId") == tmdb), None)

    def details(self, tmdb):
        """One film by number, also from outside Radarr's library."""
        found = self.call("/api/v3/movie/lookup/tmdb", tmdbId=int(tmdb))
        if not isinstance(found, dict) or found.get("tmdbId") != tmdb:
            raise RuntimeError(i18n.t("unexpected answer from the server"))
        return details.info(found)

    def add(self, item):
        body = {"tmdbId": item["tmdb"], "title": item["t"], "year": item["y"], "qualityProfileId": self.cfg["profile"],
                "rootFolderPath": self.cfg["folder"], "monitored": True, "minimumAvailability": "released",
                "addOptions": {"searchForMovie": bool(self.cfg["search"])}}
        try:
            self.call("/api/v3/movie", "POST", body=body)
        except urllib.error.HTTPError as ex:
            if ex.code != 400:
                raise
            try:
                why = "; ".join(x["errorMessage"] for x in json.loads(ex.read(100_000)))[:300]
            except (ValueError, KeyError, TypeError):
                why = "HTTP 400"
            raise RuntimeError(i18n.t("Radarr refused: {why}", why=why)) from None


def state(movie):
    """"": not in Radarr, "waiting": there without a file, "file": there with a file."""
    if not movie or not movie.get("id"):
        return ""
    return "file" if movie.get("hasFile") or movie.get("movieFileId") else "waiting"


def titles(movie):
    every = [movie.get("title"), movie.get("originalTitle"), *(a.get("title") for a in movie.get("alternateTitles") or [])]
    return {norm(t).replace(" ", "") for t in every} - {""}


def sure(entry):
    """The candidate chosen in the panel, or those confirmed by title and year. Exactly one: can be added without choosing."""
    return [m for m in entry["items"] if (m["tmdb"] == entry["pick"] if entry.get("pick") else m["sure"])]


def shown(entry, f):
    """(film, is it certain) whose ratings and poster can be shown with f. Several candidates or none: (None, False)."""
    items = entry["items"] if entry else []
    exact = sure(entry) if entry else []
    if len(exact) == 1:
        return exact[0], True
    return (items[0], False) if len(items) == 1 and f["year"] else (None, False)


def lost(ex):
    """Radarr itself is down, not the search for one film."""
    return (isinstance(ex, (urllib.error.URLError, ConnectionError)) and not isinstance(ex, urllib.error.HTTPError)
            or getattr(ex, "code", 0) in (401, 403))


def candidates(server, f):
    """Films from Radarr's search that may be the film f. Without a year in the guide none is certain."""
    name, year, found = norm(f["title"]).replace(" ", ""), f["year"], {}
    # once more without the year, because the guide may be off by one
    for term in ([f"{f['title']} {year}"] if year else []) + [f["title"]]:
        for m in server.lookup(term):
            tmdb, years = m.get("tmdbId"), [y for y in (m.get("year"), m.get("secondaryYear")) if y]
            if not isinstance(tmdb, int) or tmdb <= 0 or tmdb in found:
                continue
            if year and not any(abs(y - year) <= 1 for y in years):
                continue
            ok = bool(year) and name in titles(m)
            # the Polish title comes from translations; Radarr gives it only for its own films
            if m.get("id") and year and not ok and i18n.language() == "pl":
                ok = name in titles(server.find(tmdb, languageId=POLISH) or {})
            found[tmdb] = {"tmdb": tmdb, "t": str(m.get("title") or "")[:200], "o": str(m.get("originalTitle") or "")[:200],
                           "y": m.get("year") or None, "text": str(m.get("overview") or "")[:280], "sure": ok, "state": state(m), "info": details.info(m),
                           "off": min((abs(y - year) for y in years), default=9) if year else 0}
        if any(m["sure"] for m in found.values()):
            break
    return sorted(found.values(), key=lambda m: (not m["sure"], m["off"]))[:SHOWN]


class Memory:
    """Remembered Radarr answers: a search every week, the state in Radarr's library every hour."""

    def __init__(self):
        self.lock, self.adding = threading.Lock(), threading.Lock()
        self.data = {"url": "", "films": {}, **config.load_json(FILE, {})}
        self.error, self.name = "", ""  # result of the last connection

    def save(self):
        with self.lock:
            config.save_json(FILE, self.data)

    def entry(self, cfg, f):
        with self.lock:
            return copy.deepcopy(self.data["films"].get(film_key(f))) if self.data["url"] == cfg["radarr"]["url"] else None

    def known(self, cfg):
        """{title|year: [TMDB numbers]} of certain films, closest by year."""
        out = {}
        with self.lock:
            if ready(cfg) and self.data["url"] == cfg["radarr"]["url"]:
                for key, entry in self.data["films"].items():
                    items = sure(entry)
                    if items:
                        near = min(m["off"] for m in items)
                        out[key] = [m["tmdb"] for m in items if m["off"] == near]
        return out

    def posters(self):
        """Names of posters the panel may download from TMDB."""
        with self.lock:
            return {m["info"].get("poster") for x in self.data["films"].values() for m in x["items"] if "info" in m} - {None, ""}

    def mark(self, tmdb, value):
        with self.lock:
            for entry in self.data["films"].values():
                for m in entry["items"]:
                    if m["tmdb"] == tmdb:
                        m["state"] = value

    def update(self, cfg, airing, missing, force, stop):
        """Checks missing films in Radarr. airing: keys of films in the guide. Returns TMDB numbers of newly recognised films."""
        if not ready(cfg):
            self.error = self.name = ""
            return set()
        url, now, end, new = cfg["radarr"]["url"], time.time(), time.monotonic() + ROUND, set()
        with self.lock:
            if self.data["url"] != url:
                self.data = {"url": url, "films": {}}
            films = self.data["films"]
            for key in [k for k, x in films.items() if k not in airing and x["at"] < now - 2 * WEEK]:
                del films[key]
        busy = lambda: stop() or time.monotonic() > end
        try:
            server = Radarr(cfg["radarr"])
            self.name, bad = server.info(), 0
            old = lambda f: (x := films.get(film_key(f), {"at": 0}))["at"] < now - WEEK and not x.get("pick")
            for f in sorted(filter(old, missing), key=lambda f: abs(f["start"] - now)):
                if busy():
                    break
                try:
                    items, bad = candidates(server, f), 0
                except Exception as ex:
                    if lost(ex):
                        raise
                    bad += 1  # the search failed for this film: again in an hour, and the previous answer stays
                    with self.lock:
                        films[film_key(f)] = {"items": [], "seen": now, **films.get(film_key(f), {}), "at": now - WEEK + HOUR,
                                              "failed": True}
                    if bad == 3:
                        raise
                    continue
                with self.lock:
                    films[film_key(f)] = {"at": now, "seen": now, "items": items}
                new |= {m["tmdb"] for m in items if m["sure"]}
            for f in missing:
                entry = films.get(film_key(f))
                if not entry or not entry["items"] or (entry["seen"] > now - HOUR and not force) or entry["seen"] == now:
                    continue
                if busy():
                    break
                for m in entry["items"]:
                    if m["sure"] or m["state"]:
                        with self.adding:  # not to overwrite the state of a film being added from the panel right now
                            self.mark(m["tmdb"], state(server.find(m["tmdb"])))
                entry["seen"] = now
            self.describe(server, sorted(missing, key=lambda f: abs(f["start"] - now)), now, busy)
            details.clean(self.posters())
            self.error = ""
        except Exception as ex:
            log.warning("Radarr: %s", reason(ex))
            self.error = reason(ex)
        finally:
            self.save()
        return new

    def describe(self, server, missing, now, busy):
        """Fetches ratings and posters of films remembered without them, in rounds. The choice and the state in Radarr stay."""
        bad = 0
        for f in missing:
            for m in (self.data["films"].get(film_key(f)) or {"items": []})["items"]:
                if m.get("info", {"at": 0})["at"] > now - WEEK:
                    continue
                if busy() or bad == 3:
                    return
                try:
                    new, bad = server.details(m["tmdb"]), 0
                except Exception as ex:
                    if lost(ex):
                        raise
                    log.warning("Radarr, film details: %s", reason(ex))
                    new, bad = {**m.get("info", {"ratings": {}}), "at": now - WEEK + HOUR}, bad + 1  # again in an hour
                with self.lock:
                    m["info"] = new

    def add(self, cfg, f, tmdb):
        """Adds the film chosen in the panel. Only one of this film's candidates, and only when it is not in Radarr."""
        s, entry = cfg["radarr"], self.entry(cfg, f)
        item = next((m for m in entry["items"] if m["tmdb"] == tmdb), None) if entry else None
        if not ready(cfg) or not item:
            raise RuntimeError(i18n.t("this film is no longer on the list, refresh the page"))
        if not (s["profile"] and s["folder"]):
            raise RuntimeError(i18n.t("choose a quality profile and folder in Settings"))
        with self.adding:  # a double click adds once
            server = Radarr(s, timeout=60)
            movie = server.find(tmdb)
            if not movie:
                server.add(item)
            self.mark(tmdb, state(movie) or "waiting")
            with self.lock:  # the choice stays: by it the film is recognised once it is in the library
                self.data["films"].get(film_key(f), {})["pick"] = tmdb
        self.save()
