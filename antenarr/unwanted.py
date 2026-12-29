"""Films the user is not interested in: left out of the panel and of the rows on the servers, at every broadcast on
every channel. Only this list is kept: nothing is deleted from a library or from Radarr."""
import threading, time

from . import config, radarr
from .match import same_film

FILE = "unwanted.json"  # {"films": [{key, title, year, dir, links, at}]}, the newest first
LOCK = threading.RLock()


def films(strict=False):
    """strict: a damaged file is an error, so it is never written over."""
    return config.load_json(FILE, {}, strict=strict).get("films") or []


def same(f, x):
    """Whether the film f, from the guide or from a row, is the hidden one x. By its address on a server also when
    the guide calls it something else there."""
    return same_film(x, f) or bool(set(x["links"]) & set(f.get("links", {}).values()))


def visible(items, gone=None):
    gone = films() if gone is None else gone
    return [f for f in items if not any(same(f, x) for x in gone)] if gone else list(items)


def add(f):
    """f: {title, year, dir, links}. Returns the key of the entry."""
    with LOCK:
        data, links = films(strict=True), set(f.get("links", {}).values())
        x = next((x for x in data if same(f, x)), None)
        if x:
            x["links"] = sorted(links | set(x["links"]))
        else:
            x = {"key": radarr.film_key(f), "title": f["title"], "year": f.get("year"), "dir": f.get("dir") or [],
                 "links": sorted(links), "at": time.time()}
            data.insert(0, x)
        config.save_json(FILE, {"films": data})
        return x["key"]


def remove(key):
    with LOCK:
        config.save_json(FILE, {"films": [x for x in films(strict=True) if x["key"] != key]})


def learn(links):
    """links: {key: addresses of the film on the servers}, found by a pass."""
    if not any(links.values()):
        return
    with LOCK:
        data, changed = films(strict=True), False
        for x in data:
            new = set(x["links"]) | set(links.get(x["key"], ()))
            if len(new) > len(x["links"]):
                x["links"], changed = sorted(new), True
        if changed:
            config.save_json(FILE, {"films": data})
