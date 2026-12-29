"""One pass: TV guide -> films in the library -> collections."""
import json, logging, os, re, threading, time, traceback
from datetime import datetime, timedelta

from . import art, config, epg, i18n, logos, radarr, thanks, tvguide, unwanted
from .match import matcher, same_film
from .servers import KINDS, Gone, reason, scrub

log = logging.getLogger("antenarr")
FORMAT = 5  # the data in library-*.json changed: fetch the library again
ITEM = "ANTENARRITEM"  # placeholder for the film number in a stored link


def day(ts, day_start):
    """The TV day starts at day_start."""
    return (datetime.fromtimestamp(ts) - timedelta(hours=day_start)).date()


def windows(films, now, day_start, days):
    """Which broadcasts belong to which row."""
    today, on = day(now, day_start), {_key(f): day(f["start"], day_start) for f in films}
    first = today - timedelta(days=days)
    return {
        "now": [f for f in films if f["start"] - 600 <= now <= f["stop"] + 900],
        "today": [f for f in films if on[_key(f)] == today],
        "yesterday": [f for f in films if on[_key(f)] == today - timedelta(days=1)],
        "two_days_ago": [f for f in films if on[_key(f)] == today - timedelta(days=2)],
        "recent": sorted((f for f in films if first <= on[_key(f)] < today), key=lambda f: -f["start"]),
    }


def once(items):
    """The same film (the same link on any server) only once."""
    seen, out = set(), []
    for f in items:
        links = set(f["links"].items())
        if not links & seen:
            out.append(f)
        seen |= links
    return out


def pick(rows, match, when="%H:%M"):
    ids, lines = [], []
    for f in rows:
        item = match(f)
        if item and item not in ids:
            ids.append(item)
            lines.append(f"{datetime.fromtimestamp(f['start']).strftime(when)}  {f['ch']}: {f['title']}")
    return ids, "\n".join(lines)


def poster_url(kind, item, version):
    return f"/poster/{kind}/{item}?v={version}" if version and re.fullmatch(r"[\w-]+", f"{item}{version}") else None


class Engine:
    def __init__(self):
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.reload = False
        self.status = config.load_json("status.json", {})
        self.radarr = radarr.Memory()
        self.finding = threading.Lock()  # one big library in memory at a time
        self.found = (None, {})  # recent results of find()
        self.airing, self.owned = set(), set()  # films in the guide and TMDB numbers in the libraries, from the last pass
        self.blocked = {}  # hidden film -> its addresses on the servers, found by the running pass

    def refresh(self):
        self.reload = True
        self.wake.set()

    def nudge(self):
        """A pass soon, with the film lists already read."""
        self.wake.set()

    def loop(self):
        while True:
            self.wake.clear()
            try:
                self.run()
            except Exception as e:  # the loop must live on
                log.error("pass failed\n%s", scrub(traceback.format_exc()))
                self.status = dict(self.status, errors=[i18n.t("Error: {error}", error=reason(e))])
            try:
                pause = max(1, int(config.load()["interval_min"]))
            except Exception:  # broken settings must not stop the loop
                pause = config.DEFAULTS["interval_min"]
            self.wake.wait(pause * 60)

    def library(self, kind, server, lib, force):
        cache = config.load_json(f"library-{kind}-{lib}.json", {})
        if (force or cache.get("url") != server.url or cache.get("format") != FORMAT
                or time.time() - cache.get("at", 0) > 3600):
            cache = {"url": server.url, "format": FORMAT, "at": time.time(), "films": server.films(lib),
                     "link": server.link(ITEM)}
            config.save_json(f"library-{kind}-{lib}.json", cache)
        return cache["films"]

    def find(self, cfg, f):
        return self.find_all(cfg, [f])[0]

    def find_all(self, cfg, films):
        """Looks for TV films in the stored libraries, without asking the servers. checked: whether all are fetched already."""
        known, libs = self.radarr.known(cfg), [
            (kind, cfg[kind]["url"].rstrip("/"), f"library-{kind}-{lib}.json") for kind in KINDS if cfg[kind]["on"] for lib in cfg[kind]["libraries"]]
        stamp = lambda name: os.path.getmtime(config.path(name)) if os.path.exists(config.path(name)) else 0
        key = lambda f: json.dumps([f["title"], f["year"], f["dir"], known.get(radarr.film_key(f))])
        with self.finding:  # one big library in memory at a time
            have = [(*x, stamp(x[2])) for x in libs]
            if self.found[0] != have or len(self.found[1]) > 500:
                self.found = (have, {})
            done = self.found[1]
            new = {key(f): f for f in films if key(f) not in done}
            if new:  # a big library means hundreds of thousands of comparisons, and a programme lasts hours
                done.update(zip(new, self.search(libs, known, new.values())))
            return [done[key(f)] for f in films]

    @staticmethod
    def search(libs, known, films):
        outs, people = [{"links": {}, "posters": {}, "checked": bool(libs)} for _ in films], config.load_json("jellyfin-directors.json", {})
        for kind, url, name in libs:
            cache = config.load_json(name, {})
            if cache.get("url") != url or cache.get("format") != FORMAT:
                for out in outs:
                    out["checked"] = False
                continue
            library = cache["films"]
            if kind == "jellyfin":
                for m in library:
                    m["d"] = people.get(m["id"], [])
            match = matcher(library, known)
            for f, out in zip(films, outs):
                item = match(f)
                if item and kind not in out["links"]:
                    out["links"][kind] = cache["link"].replace(ITEM, str(item))
                    poster = poster_url(kind, item, next(m.get("p") for m in library if m["id"] == item))
                    if poster:
                        out["posters"][kind] = poster
        return outs

    def holdings(self, cfg, numbers):
        """{TMDB number: {server: link}}: which of these films are in the chosen libraries, from the stored film lists."""
        out = {}
        if numbers:
            with self.finding:
                for kind in KINDS:
                    s = cfg[kind]
                    for lib in s["libraries"] if s["on"] else []:
                        cache = config.load_json(f"library-{kind}-{lib}.json", {})
                        if cache.get("url") == s["url"].rstrip("/") and cache.get("format") == FORMAT:
                            for m in cache["films"]:
                                if m.get("tmdb") in numbers:
                                    out.setdefault(m["tmdb"], {}).setdefault(kind, cache["link"].replace(ITEM, str(m["id"])))
        return out

    def run(self, dry=False):
        force = self.reload
        status = self._run(dry)
        if not dry:
            try:  # only after the rows and without the lock: Radarr can be slow and must not break them
                new = self.radarr.update(config.load(), self.airing, status["missing"], force, self.wake.is_set)
                if new & self.owned:  # a recognised film goes to the rows at once
                    status = self._run()
            except Exception as e:
                log.warning("Radarr: %s", reason(e))
            try:
                thanks.arrived(self.holdings(config.load(), thanks.waiting()))
            except Exception as e:
                log.warning("thanks: %s", reason(e))
        return status

    def _run(self, dry=False):
        with self.lock:
            cfg, now = config.load(), time.time()
            self.owned = set()
            force, self.reload = self.reload, False
            status = {"at": now, "errors": [], "servers": {}, "rows": {}, "missing": [], "days": cfg["days"]}
            guide = tvguide.chosen(cfg)
            if not guide:
                return self.keep(status, i18n.t("No TV guide yet: choose one in Settings."), "guide")
            try:
                tvguide.download(cfg)
            except Exception as e:
                status["errors"].append(i18n.t("TV guide unavailable: {error}", error=reason(e)))
                status["fix"] = "guide"
            if not cfg["channels"]:
                return self.keep(status, i18n.t("No channels selected: choose them in Settings."), "channels")
            if gone := tvguide.lost(cfg):  # one the guide never had is only told in Settings
                status["lacking"] = i18n.n(len(gone), "{count} selected channel has disappeared from the TV guide: {names}. "
                                           "No new films will come from it; untick it in Settings to hide this.",
                                           "{count} selected channels have disappeared from the TV guide: {names}. "
                                           "No new films will come from them; untick them in Settings to hide this.",
                                           names=", ".join(gone.values()))
                status["errors"].append(status["lacking"])  # the panel adds a link to this one
            films = epg.films(cfg["channels"])
            if not films and epg.channels():
                return self.keep(status, i18n.t("No films on the selected channels: a film is recognised by its category "
                                                "in the TV guide. Collections are unchanged."), "channels")
            if not films or max(f["stop"] for f in films) < now:
                return self.keep(status, i18n.t("The TV guide is empty or out of date; collections are unchanged."), "guide")
            self.airing = {radarr.film_key(f) for f in films}
            rows = windows(films, now, cfg["day_start"], cfg["days"])
            links, posters, found, failed = {}, {}, set(), set()
            before = self.status
            state = config.load_json("state.json", {}, strict=True)
            self.blocked = {}
            for kind, cls in KINDS.items():
                try:
                    self.server(kind, cls, cfg, state, rows, films, links, posters, found, failed, status, force,
                                dry)
                except Exception as e:
                    log.warning("%s: %s", kind, reason(e))
                    status["errors"].append(f"{kind.capitalize()}: {reason(e)}")
                    failed.add(kind)
            # a server is down for a moment: its films stay in the panel from the previous pass
            for f in (f for items in before.get("rows", {}).values() for f in items):
                for kind in failed & set(f.get("links", {})):
                    links.setdefault(_key(f), {}).setdefault(kind, f["links"][kind])
                    if kind in f.get("posters", {}):
                        posters.setdefault(_key(f), {}).setdefault(kind, f["posters"][kind])
                    found.add(_key(f))
            for key, items in rows.items():
                status["rows"][key] = [dict(f, links={kind: links[_key(f)][kind] for kind in KINDS if kind in links[_key(f)]},
                                            posters=posters.get(_key(f), {})) for f in items if _key(f) in links]
            status["rows"]["recent"] = once(status["rows"]["recent"])
            seen, first = {}, day(now, cfg["day_start"]) - timedelta(days=cfg["days"])
            for f in films:
                if day(f["start"], cfg["day_start"]) >= first and _key(f) not in found:
                    seen.setdefault((f["title"], f["year"]), f)
            if failed:  # what is on that server is unknown, so no new "missing" films are added
                old = {_key(f) for f in before.get("missing", [])}
                seen = {k: f for k, f in seen.items() if _key(f) in old}
            status["failed"] = sorted(failed)
            checked = any(s["libraries"] for s in status["servers"].values())
            status["missing"] = sorted(seen.values(), key=lambda f: f["start"]) if checked or failed else []
            if not dry:
                unwanted.learn(self.blocked)
                art.forget(state)
                config.save_json("status.json", status)
            self.status = status
            if not dry:
                try:
                    logos.update(cfg)
                except Exception as e:  # logos are decoration and must not break the pass
                    log.warning("station logos: %s", reason(e))
            return status

    def keep(self, status, error, fix):
        """A pass that cannot run: the panel keeps showing what is still in the collections.
        fix: the step of the setup wizard that helps."""
        status["errors"].append(error)
        self.status = dict(dict(status, at=None),
                           **dict(self.status, errors=status["errors"], lacking=status.get("lacking"), fix=fix))
        return self.status

    def server(self, kind, cls, cfg, state, rows, films, links, posters, found, failed, status, force, dry):
        scfg, mine = cfg[kind], state.setdefault(kind, {})
        if not scfg["url"] or not scfg["key"]:
            return
        if not scfg["on"] and not mine:
            return
        server = cls(scfg)
        name = server.info()
        wanted = scfg["libraries"] if scfg["on"] else []
        # unticked libraries and a switched-off server: our collections are cleaned up
        for lib in [x for x in mine if x not in wanted]:
            if not dry:
                for key, cid in list(mine[lib].items()):  # forgotten only once removed
                    self.decorate(art.keep, server, kind, lib, key, cid)
                    server.remove(cid)
                    del mine[lib][key]
                    config.save_json("state.json", state)
                del mine[lib]
                config.save_json("state.json", state)
        if not scfg["on"]:
            return
        entry = status["servers"][kind] = {"name": name, "libraries": {}}
        for lib in wanted:
            hits = {}  # film in the guide -> (link, cover)
            try:
                args = kind, server, lib, cfg, mine.setdefault(lib, {}), state, rows, films, hits, entry
                try:
                    self.sync(*args, force, dry)
                except Gone:  # the remembered film list is stale: fetch it again and try once more
                    log.info("%s, library %s: changed, fetching the film list again", kind, lib)
                    self.sync(*args, True, dry)
            except Exception as e:  # e.g. a deleted library: the others must keep working
                log.warning("%s, library %s: %s", kind, lib, reason(e))
                status["errors"].append(i18n.t("{server}, library {library}: {error}", server=name, library=lib, error=reason(e)))
                failed.add(kind)
            for key, (link, poster) in hits.items():
                found.add(key)
                links.setdefault(key, {}).setdefault(kind, link)
                if poster:
                    posters.setdefault(key, {}).setdefault(kind, poster)

    def decorate(self, step, server, kind, *args):
        try:
            step(server, kind, *args)
        except Exception as e:  # pictures are decoration and must not stop the rows
            log.warning("%s, collection picture: %s", kind, reason(e))

    def sync(self, kind, server, lib, cfg, cids, state, rows, films, hits, entry, force, dry):
        library = self.library(kind, server, lib, force)
        if not library:
            raise RuntimeError(i18n.t("returned no films, nothing changed"))
        known = self.radarr.known(cfg)
        server.complete(library, films, {x for ids in known.values() for x in ids})
        self.owned.update(m["tmdb"] for m in library if m["tmdb"])
        match, images = matcher(library, known), {m["id"]: m.get("p") for m in library}
        hits.clear()
        for f in films:
            item = match(f)
            if item:
                hits[_key(f)] = server.link(item), poster_url(kind, item, images[item])
        blocked = set()  # items of hidden films: left out of the rows also under another title
        for x in unwanted.films(strict=True):
            items = {match(x)} | {match(f) for f in films if same_film(x, f)} - {None}
            blocked |= items - {None}
            self.blocked.setdefault(x["key"], set()).update(server.link(item) for item in items - {None})
        counts = entry["libraries"][lib] = {"films": len(library), "rows": {}}
        name, order_of = f"{kind}-{lib}", {}
        saved = config.load_json("shown.json", {})
        for order, key in enumerate(config.ROWS, 1):
            row = cfg["rows"][key]
            shown = [f for f in rows[key] if match(f) not in blocked] if blocked else rows[key]
            ids, summary = pick(shown, match, i18n.t("%d %b %H:%M") if key == "recent" else "%H:%M") if row["on"] else ([], "")
            counts["rows"][key] = len(ids)
            if dry:
                continue
            if not ids and cids.get(key):  # the collection is about to be removed
                self.decorate(art.keep, server, kind, lib, key, cids[key])

            def created(cid):
                cids[key] = cid
                config.save_json("state.json", state)
                saved.setdefault("new", {}).setdefault(name, []).append(cid)
                config.save_json("shown.json", saved)

            cid = server.sync(lib, cids.get(key), config.row_name(cfg, key), order, ids, summary, created)
            if cid:
                cids[key] = cid
                order_of[key] = cid
                self.decorate(art.apply, server, kind, lib, key, cid, cfg["days"])
            else:
                cids.pop(key, None)
            config.save_json("state.json", state)
        if dry:
            return
        # only new rows and rows with a changed setting go to Plex, so manual changes in Plex stay;
        # new ones are remembered until shown, also across an error and a restart
        new, before = saved.get("new", {}).get(name, []), saved.get(name, {})
        if isinstance(before, list):  # the older format: one setting for all rows
            before = {key: list(config.places(*before).values()) for key in config.ROWS}
        want = {key: [cfg["rows"][key][place] for place in config.PLACES] for key in order_of}
        changed = {cid: want[key] for key, cid in order_of.items() if cid in new or before.get(key) != want[key]}
        if changed:
            server.show(lib, list(order_of.values()), changed, [c for c in new if c in changed])
        if new or saved.get(name) != want:
            saved[name] = want
            saved.get("new", {}).pop(name, None)
            config.save_json("shown.json", saved)


def _key(f):
    return f"{f['ch']}|{f['start']}"
