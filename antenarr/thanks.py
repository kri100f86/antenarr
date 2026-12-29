"""The record behind "Collected": the films that came to the library because of the app.

Kept from the day it was added and never trimmed, unlike the memory of Radarr's answers. A film counts only when
Antenarr itself added it to Radarr, which did not have it, and it was not in a library already."""
import os, threading, time

from . import config

FILE = "thanks.json"  # {"since": when the counting began, "films": [...]}
LOCK = threading.Lock()


def load():
    """strict: a damaged record is an error, so it is never written over."""
    data = config.load_json(FILE, {}, strict=True)
    return {"since": data.get("since") or time.time(), "films": data.get("films") or []}


def added(m, title, held):
    """Notes a film Antenarr has just added to Radarr. m: the film chosen there. title: what the TV guide calls it.
    held: it is in a library already."""
    if held:
        return
    with LOCK:
        data = load()
        if not any(x["via"] == "radarr" and x["tmdb"] == m["tmdb"] for x in data["films"]):
            data["films"].append({"via": "radarr", "tmdb": m["tmdb"], "t": title, "o": m["t"], "y": m["y"], "at": time.time()})
        config.save_json(FILE, data)


def waiting():
    """TMDB numbers of the noted films not seen in a library yet."""
    with LOCK:
        return {x["tmdb"] for x in load()["films"] if x.get("tmdb") and not x.get("seen")}


def checked(found):
    """found: {TMDB number: whether Radarr has a file of the film now}. Noted for when Radarr does not answer."""
    with LOCK:
        data, changed = load(), False
        for x in data["films"]:
            if x.get("tmdb") in found and x.get("file") != found[x["tmdb"]]:
                x["file"], changed = found[x["tmdb"]], True
        if changed:
            config.save_json(FILE, data)
        return data


def arrived(held):
    """Notes which films have reached the library by now and returns the record. held: {TMDB number: links}."""
    with LOCK:
        data, changed = load(), not os.path.exists(config.path(FILE))  # the first time: the counting begins
        for x in data["films"]:
            if not x.get("seen") and x.get("tmdb") in held:
                x["seen"], changed = time.time(), True
        if changed:
            config.save_json(FILE, data)
        return data
