"""Which TV guide is used: one by link, or the one of a receiver or server named in Settings. The latter is read and
written down as an ordinary guide file, so the rest of the app treats it like any other. It forgets what has been
on, so the films that have started are remembered here."""
import collections, functools, gzip, time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from . import config, epg, receiver, servertv
from .match import channel_key

REFRESH = 3 * 3600  # seconds between readings, as for a guide by link
KEEP = 8 * 86400  # how long a film that has been on is remembered: the rows and "Missing" go back 7 days
SERIES = 3  # this many different episode numbers of one title in the guide: a series, not films
# "guide" in the settings -> (its part of the settings, how the guide, its channels alone and a channel logo are
# read, the program)
OWN = {"receiver": ("enigma2", receiver.read, receiver.stations, receiver.logo, "Enigma2"),
       "plex": ("plex", servertv.plex, servertv.plex_stations, servertv.plex_logo, "Plex"),
       "jellyfin": ("jellyfin", servertv.jellyfin, servertv.jellyfin_stations, servertv.jellyfin_logo, "Jellyfin")}


def chosen(cfg):
    """The guide the settings name: its address, or e.g. "receiver:" and the receiver's. "" when there is none."""
    if cfg["guide"] not in OWN:
        return cfg["epg_url"]
    url = cfg[OWN[cfg["guide"]][0]]["url"]
    return f"{cfg['guide']}:{url}" if url else ""


def download(cfg):
    return update(cfg) if cfg["guide"] in OWN else epg.download(cfg["epg_url"])


def _read(cfg):
    """What the last reading of the chosen receiver or server gave: its channels and their logos."""
    saved = config.load_json("guide-source.json", {})
    return saved if cfg["guide"] in OWN and saved.get("source") == epg.source(chosen(cfg)) else {}


def missing(cfg):
    """Selected channels the chosen guide does not have. None while it is not downloaded."""
    if saved := _read(cfg):  # a channel may be in the file only for its past films, which is not enough
        return [c for c in cfg["channels"] if c not in saved["channels"]]
    return epg.missing(chosen(cfg), cfg["channels"])


def offered(cfg):
    """{channel identifier: name} that a guide would have, asked before it is chosen. cfg: the settings with it.
    Nothing is saved."""
    if cfg["guide"] not in OWN:
        return epg.channel_list(cfg["epg_url"])
    settings, _, stations, *_ = OWN[cfg["guide"]]
    known = _known(cfg, config.load_json("receiver.json", {}))
    found = {}
    for name, _ in stations(cfg[settings]).values():
        if key := channel_key(name):
            ident, shown, _ = known.get(key) or [name, name, ""]
            found.setdefault(ident, shown)
    return found


def lost(cfg):
    """{identifier: name} of the ticked channels that the chosen guide had and has no more. One it never had is
    skipped without a word. What it has had is remembered from the day it was chosen."""
    if cfg["guide"] not in OWN:
        there = epg.names() if epg.current(cfg["epg_url"]) else {}
    else:  # the file also lists channels for their past films only, so ask what the reading found
        names = epg.names()
        there = {c: names.get(c, c) for c in _read(cfg).get("channels", ())}
    if not there:  # not read yet
        return {}
    source, seen = epg.source(chosen(cfg)), config.load_json("guide-seen.json", {})
    had = seen.get("channels", {}) if seen.get("source") == source else {}
    if (now := {**had, **there}) != had:
        config.save_json("guide-seen.json", {"source": source, "channels": now})
    return {c: had[c] for c in cfg["channels"] if c in had and c not in there}


def remembered():
    """{identifier: name} of channels that some guide had, to name ticks that the present one lacks."""
    found = dict(config.load_json("guide-seen.json", {}).get("channels") or {})
    for ident, name, _ in (config.load_json("receiver.json", {}).get("link") or {}).values():
        if name != ident or ident not in found:  # a tick kept without a name is listed by its identifier
            found[ident] = name
    return found


def logos(cfg):
    """{channel identifier: (what tells the picture apart, how to fetch it)}: the logos of the receiver or server
    the guide is from."""
    if not (saved := _read(cfg)):
        return {}
    settings, _, _, fetch, _ = OWN[cfg["guide"]]
    return {ident: (f"{saved['source']} {ref}", functools.partial(fetch, cfg[settings], ref))
            for ident, ref in saved["logos"].items()}


def _known(cfg, saved):
    """{name key: [identifier, name, logo]} of the guide by link, so that the ticked channels and the logos stay
    the same with another guide. Taken while its file is still there, then remembered."""
    selected = [*cfg["channels"], *(c for ticks in cfg["kept_channels"].values() for c in ticks)]
    known = dict(saved.get("link") or {})
    if epg.current(cfg["epg_url"]):
        icons, fresh = epg.every_icon(), {}
        for ident, name in epg.names().items():
            key = channel_key(name)
            if key and (key not in fresh or ident in selected):
                fresh[key] = [ident, name, icons.get(ident, "")]
        known.update(fresh)
    for name in selected:  # no guide by link so far: the ticked names are all there is
        if channel_key(name):
            known.setdefault(channel_key(name), [name, name, ""])
    return known


def _films(found, stations):
    """{(channel key, start): film} of the films found. found: [(channel, film)], stations: {channel: name key}."""
    found = [(key, f) for channel, f in found if (key := stations.get(channel))]
    episodes = collections.defaultdict(set)
    for _, f in found:
        if f["episode"]:
            episodes[f["title"]].add(f["episode"])
    return {(key, f["start"]): dict(f, key=key) for key, f in found if len(episodes.get(f["title"], ())) < SERIES}


def _from_file(keys, now):
    """Films that are over, from the guide file at hand, whichever guide it is from. Taken at the moment of switching:
    the new guide often lacks them, and the rows of the past days would start empty."""
    fields = ("start", "stop", "title", "year", "dir", "cast", "text")
    on = [ident for ident, name in epg.names().items() if channel_key(name) in keys]
    return [dict({x: f[x] for x in fields}, key=channel_key(f["ch"]), genre=f["cat"]) for f in epg.ended(on, now)]


def _same(a, b):
    """One broadcast: the same channel and mostly the same time, whatever the title and the exact hour."""
    return a["key"] == b["key"] and min(a["stop"], b["stop"]) - max(a["start"], b["start"]) > (a["stop"] - a["start"]) / 2


def _stamp(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y%m%d%H%M%S +0000")


def _write(program, listed, films):
    """listed: {channel key: [identifier, name, logo]}. The guide file, in XMLTV."""
    root = ET.Element("tv", {"generator-info-name": f"antenarr: {program}"})
    for ident, name, logo in listed.values():
        channel = ET.SubElement(root, "channel", id=ident)
        ET.SubElement(channel, "display-name").text = name
        if logo:
            ET.SubElement(channel, "icon", src=logo)
    for f in sorted(films, key=lambda f: (f["start"], f["key"])):
        entry = ET.SubElement(root, "programme", start=_stamp(f["start"]), stop=_stamp(f["stop"]), channel=listed[f["key"]][0])
        ET.SubElement(entry, "title").text = f["title"]
        ET.SubElement(entry, "desc").text = f["text"]
        people = ET.SubElement(entry, "credits")
        for tag, names in (("director", f["dir"]), ("actor", f["cast"])):
            for name in names:
                ET.SubElement(people, tag).text = name
        if f["year"]:
            ET.SubElement(entry, "date").text = str(f["year"])
        for kind in ("Film", f["genre"]):
            if kind:
                ET.SubElement(entry, "category").text = kind
    config.save_bytes("epg.gz", gzip.compress(ET.tostring(root, encoding="utf-8", xml_declaration=True), 6))


def update(cfg):
    """Reads the guide of the receiver or server at most once in 3 hours and writes it down as a guide file."""
    source, meta = epg.source(chosen(cfg)), config.load_json("epg.json", {})
    switching = not epg.current(chosen(cfg))
    # _read(): nothing of it is saved right after an update of the app, which read the guide without the logos
    if not switching and _read(cfg) and time.time() - meta.get("checked", 0) < REFRESH:
        return False
    settings, read, _, _, program = OWN[cfg["guide"]]
    saved = config.load_json("receiver.json", {})  # the name from when only the receiver had a guide of its own
    known = _known(cfg, saved)  # before the file of the guide by link is replaced
    channels, found = read(cfg[settings])
    stations, listed, pictures = {}, {}, {}  # channel there -> name key; name key -> channel in the file; its logo
    for channel, (name, logo) in channels.items():
        if key := channel_key(name):
            stations[channel] = key
            ident = listed.setdefault(key, known.get(key) or [name, name, ""])[0]
            if logo:
                pictures.setdefault(ident, logo)
    now, films = time.time(), _films(found, stations)
    past = [*(saved.get("films") or []), *(_from_file(set(stations.values()), now) if switching else [])]
    for f in past:  # what the guide has forgotten
        if now - KEEP < f["start"] <= now and not any(_same(f, x) for x in films.values()):
            films[f["key"], f["start"]] = f
    for f in films.values():  # a channel gone from the list keeps its past films
        if f["key"] not in listed:
            listed[f["key"]] = known.get(f["key"]) or [f["channel"], f["channel"], ""]
    for key, f in films.items():
        f["channel"] = listed[key[0]][1]
    _write(program, listed, films.values())
    config.save_json("receiver.json", {"link": known, "films": list(films.values())})
    there = sorted({listed[key][0] for key in stations.values()})
    config.save_json("guide-source.json", {"source": source, "channels": there, "logos": pictures})
    config.save_json("epg.json", {"source": source, "checked": now, "etag": None})
    return True
