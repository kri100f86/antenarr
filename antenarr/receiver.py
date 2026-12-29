"""The TV guide of an Enigma2 receiver, read over OpenWebif. Only read: nothing is ever set on the receiver.
tvguide.py writes it down."""
import base64, html, re, urllib.error, urllib.parse

from . import epg, i18n
from .servers import Server, reason, timed_out

# "Title 1 (odc. 3)": the receiver numbers films of a cycle and episodes of a series the same way
EPISODE = re.compile(r"(?:(?<=\S)\s+\d{1,2})?\s*\((?:odc\.|odcinek|ep\.|episode)\s*(\d*)[^)]*\)?\s*$", re.I)
DIRECTOR = re.compile(r"(?mi)^(?:reżyser(?:ia|zy)?|directors?|directed by)\s*:\s*(.+)$")
CAST = re.compile(r"(?mi)^(?:występują|obsada|cast|starring|actor)\s*:\s*(.+)$")
# "US,AU, 2013" or "comedy drama (Poland, 2007)"
YEAR = re.compile(r"(?m)^(?:[A-Z]{2,3}(?:[,/ ]+[A-Z]{2,3})*, |[^()\d\n]{3,40} \([^()\n]*?)((?:19|20)\d\d)\b")
ORIGINAL = "Tytuł oryginalny:"


def address(url):
    """In Settings a bare IP address is enough, with or without a port."""
    return url if not url or "://" in url else "http://" + url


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

    def stations(self):
        """({channel address: (name, logo)} of the first channel list (bouquet) of the receiver, its address)."""
        lists = (str(x.get("servicereference")) for x in self.services())
        first = next((ref for ref in lists if "FROM BOUQUET" in ref), None)
        channels = {str(x.get("servicereference")): (clean(x.get("servicename"))[:80], picon(x.get("picon")))
                    for x in self.services(sRef=first, picon=1) if broadcast(x.get("servicereference"))} if first else {}
        if not channels:
            raise RuntimeError(i18n.t("the first channel list of the receiver has no TV channels"))
        return channels, first

    def guide(self):
        """({channel address: (name, logo)}, programmes) of that list."""
        channels, first = self.stations()
        return channels, _list(self.call("/api/epgmulti", bRef=first).get("events"))


def picon(path):
    """Where a channel logo is on the receiver. Its default picture stands for no logo."""
    path = str(path or "")
    return path if re.fullmatch(r"/picon/[^?#\\\x00-\x1f]{1,200}", path) and ".." not in path else ""


def logo(cfg, path):
    return Box(cfg, timeout=10).image(urllib.parse.quote(path, safe="/%"))[1]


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


def stations(cfg):
    """{channel: (name, logo)} without the programmes, to tell what this guide would have."""
    try:
        return Box(cfg, timeout=30).stations()[0]
    except Exception as ex:
        raise RuntimeError(problem(ex)) from None


def read(cfg):
    """What tvguide.py writes down: ({channel: (name, logo)}, [(channel, film)])."""
    try:
        channels, events = Box(cfg).guide()
    except Exception as ex:
        raise RuntimeError(problem(ex)) from None
    if not events:  # e.g. just after a restart: the guide at hand is better than an empty one
        raise RuntimeError(i18n.t("the receiver has no TV guide yet"))
    return channels, [(str(e.get("sref")), f) for e in events if (f := film(e))]
