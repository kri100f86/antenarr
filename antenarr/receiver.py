"""The TV guide of an Enigma2 receiver, read over OpenWebif. Only read: nothing is ever set on the receiver.

It is written down as an ordinary guide file, so the rest of the app treats it like any other. The receiver forgets
what has been on, so the films that have started are remembered here."""
import base64, collections, gzip, html, re, time, urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from . import config, epg, i18n
from .match import channel_key
from .servers import Server, reason, timed_out

REFRESH = 3 * 3600  # seconds between readings, as for a guide by link
KEEP = 8 * 86400  # how long a film that has been on is remembered: the rows and "Missing" go back 7 days
# "Title 1 (odc. 3)": the receiver numbers films of a cycle and episodes of a series the same way
EPISODE = re.compile(r"(?:(?<=\S)\s+\d{1,2})?\s*\((?:odc\.|odcinek|ep\.|episode)\s*(\d*)[^)]*\)?\s*$", re.I)
SERIES = 3  # this many different episode numbers of one title in the guide: a series, not films
DIRECTOR = re.compile(r"(?mi)^(?:reżyser(?:ia|zy)?|directors?|directed by)\s*:\s*(.+)$")
CAST = re.compile(r"(?mi)^(?:występują|obsada|cast|starring|actor)\s*:\s*(.+)$")
# "US,AU, 2013" or "comedy drama (Poland, 2007)"
YEAR = re.compile(r"(?m)^(?:[A-Z]{2,3}(?:[,/ ]+[A-Z]{2,3})*, |[^()\d\n]{3,40} \([^()\n]*?)((?:19|20)\d\d)\b")
ORIGINAL = "Tytuł oryginalny:"


def address(url):
    """In Settings a bare IP address is enough, with or without a port."""
    return url if not url or "://" in url else "http://" + url


def chosen(cfg):
    """The guide the settings name: its address, or "receiver:" and the receiver's. "" when there is none."""
    if cfg["guide"] != "receiver":
        return cfg["epg_url"]
    return "receiver:" + cfg["enigma2"]["url"] if cfg["enigma2"]["url"] else ""


def download(cfg):
    """Fetches the chosen guide when it is due. True when a new version arrived."""
    return update(cfg) if cfg["guide"] == "receiver" else epg.download(cfg["epg_url"])


def problem(ex):
    if isinstance(ex, urllib.error.HTTPError) and ex.code in (401, 403):
        return i18n.t("the receiver rejected the login or password (HTTP {code})", code=ex.code)
    return i18n.t("the receiver does not answer") if timed_out(ex) else reason(ex)


def _number(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError, OverflowError):
        return 0


def _list(value):
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def clean(value):
    """Text from the receiver without HTML codes and characters that XML cannot carry."""
    text = html.unescape(str(value or "")).replace("\x8a", "\n")
    return re.sub(r"[^\t\n\x20-\x7e\xa0-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", text).strip()


def broadcast(ref):
    """An ordinary TV channel. Internet ones carry an address, often with a password, and are left alone."""
    parts = str(ref or "").split(":")
    return len(parts) >= 10 and parts[:2] == ["1", "0"] and not "".join(parts[10:11]) and parts[2].upper() not in ("2", "A")


class Box(Server):
    limit = 64 * 1024 * 1024  # a week of guide for 200 channels is about 20 MB

    def __init__(self, cfg, timeout=120):
        super().__init__(dict(cfg, url=address(cfg["url"])), timeout)

    def headers(self):
        if not self.cfg["login"]:
            return {}
        pair = f"{self.cfg['login']}:{self.cfg['password']}".encode()
        return {"Authorization": "Basic " + base64.b64encode(pair).decode()}

    def services(self, **params):
        found = self.call("/api/getservices", **params)
        if not isinstance(found, dict) or not isinstance(found.get("services"), list):
            raise RuntimeError(i18n.t("no OpenWebif answers at this address"))
        return _list(found["services"])

    def guide(self):
        """({channel address: name}, programmes) of the first channel list (bouquet) of the receiver."""
        lists = (str(x.get("servicereference")) for x in self.services())
        first = next((ref for ref in lists if "FROM BOUQUET" in ref), None)
        channels = {str(x.get("servicereference")): clean(x.get("servicename"))[:80]
                    for x in self.services(sRef=first) if broadcast(x.get("servicereference"))} if first else {}
        if not channels:
            raise RuntimeError(i18n.t("the first channel list of the receiver has no TV channels"))
        return channels, _list(self.call("/api/epgmulti", bRef=first).get("events"))


def film(event):
    """What is kept of a programme of the receiver, or None when it is not a film."""
    start, length = _number(event.get("begin_timestamp")), _number(event.get("duration_sec"))
    # 16-31 is a film or drama in the DVB standard
    if not 16 <= _number(event.get("genreid")) <= 31 or length < 3600 or not 0 < start < 2 ** 33 or length > 86400:
        return None
    # "Film/Dramat: komedia"; one group also holds melodramas, so "serial" or "soap" in its name says nothing
    genre = "/".join(x for x in clean(event.get("genre")).partition(":")[2].strip().lower().split("/")
                     if x not in ("serial", "soap", "film", "movie", "dramat", "drama", ""))[:60]
    title, episode = clean(event.get("title"))[:200], ""
    if numbered := EPISODE.search(title):
        title, episode = title[:numbered.start()].strip(), numbered[1]
    if not title or epg.excluded(genre):
        return None
    long = clean(event.get("longdesc"))
    text = clean(event.get("shortdesc"))
    if not text:  # some put the summary before the original title, some after the people
        before, found, after = long.partition(ORIGINAL)
        lines = before.splitlines() if before.strip() else after.splitlines()[1:] if found else []
        text = next((x for x in lines if len(x) > 40 and not CAST.match(x) and not DIRECTOR.match(x)), "")
    year = YEAR.search(long)
    people = lambda pattern: list(dict.fromkeys(name.strip()[:120] for line in pattern.findall(long)
                                                for name in line.split(",") if name.strip()))[:12]
    return {"start": start, "stop": start + length, "title": title, "episode": episode,
            "year": int(year[1]) if year else None, "dir": people(DIRECTOR), "cast": people(CAST),
            "genre": genre, "text": epg.shorten(text)}


def _known(cfg, saved):
    """{name key: [identifier, name, logo]} of the guide by link, so that the ticked channels and the logos stay
    the same with the receiver's guide. Taken while its file is still there, then remembered."""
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


def _films(events, stations):
    """{(channel key, start): film} of the films among the receiver's programmes."""
    found = [(key, f) for e in events if (key := stations.get(str(e.get("sref")))) and (f := film(e))]
    episodes = collections.defaultdict(set)
    for _, f in found:
        if f["episode"]:
            episodes[f["title"]].add(f["episode"])
    return {(key, f["start"]): dict(f, key=key) for key, f in found if len(episodes.get(f["title"], ())) < SERIES}


def _from_link(cfg, known, keys, now):
    """Films that are over, from the guide by link while its file is still there, i.e. at the moment of switching:
    the receiver no longer has them, and the rows of the past days would start empty."""
    if not epg.current(cfg["epg_url"]):
        return []
    fields = ("start", "stop", "title", "year", "dir", "cast", "text")
    return [dict({x: f[x] for x in fields}, key=channel_key(f["ch"]), genre=f["cat"])
            for f in epg.ended([known[key][0] for key in keys if key in known], now)]


def _same(a, b):
    """One broadcast: the same channel and mostly the same time, whatever the title and the exact hour."""
    return a["key"] == b["key"] and min(a["stop"], b["stop"]) - max(a["start"], b["start"]) > (a["stop"] - a["start"]) / 2


def _stamp(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y%m%d%H%M%S +0000")


def _write(listed, films):
    """listed: {channel key: [identifier, name, logo]}. The guide file, in XMLTV."""
    root = ET.Element("tv", {"generator-info-name": "antenarr: Enigma2"})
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
    """Reads the receiver's guide at most once in 3 hours and writes it down as a guide file."""
    source, meta = epg.source(chosen(cfg)), config.load_json("epg.json", {})
    if epg.current(chosen(cfg)) and time.time() - meta.get("checked", 0) < REFRESH:
        return False
    saved = config.load_json("receiver.json", {})
    known = _known(cfg, saved)  # before the file of the guide by link is replaced
    try:
        channels, events = Box(cfg["enigma2"]).guide()
    except Exception as ex:
        raise RuntimeError(problem(ex)) from None
    if not events:  # e.g. just after a restart: the guide at hand is better than an empty one
        raise RuntimeError(i18n.t("the receiver has no TV guide yet"))
    stations, listed = {}, {}  # channel address -> name key; name key -> channel in the file
    for ref, name in channels.items():
        if key := channel_key(name):
            stations[ref] = key
            listed.setdefault(key, known.get(key) or [name, name, ""])
    now, films = time.time(), _films(events, stations)
    # what the receiver has forgotten
    for f in [*(saved.get("films") or []), *_from_link(cfg, known, set(stations.values()), now)]:
        if now - KEEP < f["start"] <= now and not any(_same(f, x) for x in films.values()):
            films[f["key"], f["start"]] = f
    for f in films.values():  # a channel gone from the list keeps its past films
        if f["key"] not in listed:
            listed[f["key"]] = known.get(f["key"]) or [f["channel"], f["channel"], ""]
    for key, f in films.items():
        f["channel"] = listed[key[0]][1]
    _write(listed, films.values())
    config.save_json("receiver.json", {"link": known, "films": list(films.values())})
    config.save_json("epg.json", {"source": source, "checked": now, "etag": None})
    return True
