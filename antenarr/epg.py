"""A TV guide in XMLTV format: download, channels, films."""
import collections, contextlib, gzip, hashlib, lzma, os, re, tempfile, time, urllib.error, urllib.request, zipfile
import xml.etree.ElementTree as ET
import xml.parsers.expat
from datetime import datetime, timezone

from . import config, i18n, net

# Guides name genres in their own language. Polish ones are matched by stem, English ones by whole word.
# "film" is the word in many other languages too; Finnish and Bulgarian have their own.
FILM = ("film", "komedi", "dramat", "thriller", "western", "horror", "baśń", "cinéma", "cinema", "elokuva", "филм")
FILM_WORD = re.compile(r"\b(movies?|films?)\b")
PLAIN = ("film", "film fabularny", "feature film", "movie", "movies", "cinéma", "cinema", "spielfilm", "spielfilme",
         "filme", "filmy", "elokuvat", "филм")  # say nothing about the genre
NOT_FILM = ("dokument", "erotycz", "magazyn", "krótkometraż", "serial",
            "serie", "série", "documentaire", "erotik", "érotique", "porn", "kurzfilm", "court métrage", "court-métrage",
            "culture cinéma",
            "erotiek", "documentar", "documentár", "seriál", "magazín", "сериал", "документ")
# what some guides file under films
NOT_TITLE = ("infomercials", "teleshopping")
NOT_FILM_WORD = re.compile(r"\b(series|mini-?series|episode|soap|sitcom|documentary|documentaries|adults?|erotic\w*|sex|magazine|short)\b")
# German and French guides often give only the genre, the same for a film and an episode of a series
BARE = ("drama", "komödie", "abenteuer", "action", "krimi", "romanze", "fantasy", "science-fiction", "sci-fi",
        "drame", "comédie", "policier", "aventure", "romance", "fantastique", "suspense")
SEASON = re.compile(r"\bS\d+\W*E\d+", re.I)
FORMAT = 6  # the data in films.json changed: read the guide again
# the largest real guides tried are about 150 MB of XML and 10 kB for one programme
MAX_BYTES = 300 * 1024 * 1024  # of the file as downloaded
MAX_UNPACKED = 1024 * 1024 * 1024  # of the XML in it
MAX_ENTRY = 1024 * 1024  # of one channel or programme
MAX_CHANNELS, MAX_FILMS = 50_000, 100_000
MAX_ZIP_LIST = 1024 * 1024  # the list of files inside a zip
XZ_MEMORY = 200 * 1024 * 1024


def too_big():
    raise ValueError(i18n.t("the TV guide file is too big"))


def excluded(kind):
    return any(x in kind for x in NOT_FILM) or bool(NOT_FILM_WORD.search(kind))


def is_film(kind):
    """kind: the genre from the TV guide, lower case."""
    return (any(x in kind for x in FILM) or bool(FILM_WORD.search(kind))) and not excluded(kind)


def season(el):
    """A season number marks an episode of a series. A film shown in parts has only a part or episode number."""
    return any((e.text or "").split(".")[0].strip() if e.get("system") == "xmltv_ns"
               else e.get("system") in ("onscreen", None) and SEASON.search(e.text or "")
               for e in el.findall("episode-num"))


def film_programme(el, kind):
    """Whether a programme of the guide is a film. kind: all its categories, lower case."""
    if season(el):
        return False
    if is_film(kind):
        return True
    # a bare German or French genre: a film when it looks like one, with a director and a year and no episode
    return (any((c.get("lang") or "")[:2].lower() in ("de", "fr") for c in el.findall("category"))
            and any(x in kind for x in BARE) and not excluded(kind)
            and el.find("sub-title") is None and el.find("episode-num") is None
            and el.find("credits/director") is not None and bool(el.findtext("date")))


def source(url):
    return hashlib.sha256(url.encode()).hexdigest()  # the address can carry a token: it is not copied to other files


def current(url):
    """Whether the downloaded guide file is the one of this address."""
    return bool(url) and config.load_json("epg.json", {}).get("source") == source(url) and os.path.exists(config.path("epg.gz"))


def _fetch(url, target, etag=None):
    """Writes the file at this address down. Returns its ETag."""
    req = urllib.request.Request(url, headers={"User-Agent": "antenarr/1.0"})
    if etag:
        req.add_header("If-None-Match", etag)
    with net.PUBLIC.open(req, timeout=180) as r, open(target, "wb") as fh:
        size = 0
        while chunk := r.read(1 << 20):
            size += len(chunk)
            if size > MAX_BYTES:
                too_big()
            fh.write(chunk)
        return r.headers.get("ETag")


def download(url):
    """Downloads the guide at most once in 3 hours, with an ETag. True when a new version arrived."""
    meta = config.load_json("epg.json", {})
    have = current(url)
    if have and time.time() - meta.get("checked", 0) < 3 * 3600:
        return False
    tmp = config.path("epg.tmp")
    try:
        etag = _fetch(url, tmp, meta.get("etag") if have else None)
    except urllib.error.HTTPError as e:
        if e.code != 304:
            raise
        config.save_json("epg.json", dict(meta, checked=time.time()))
        return False
    # the whole file, not only its start: one cut off in transfer must not replace a good one
    if not collections.deque(elements(tmp, "programme"), maxlen=1):
        raise ValueError(i18n.t("the file has no TV guide in it"))
    os.replace(tmp, config.path("epg.gz"))
    config.save_json("epg.json", {"source": source(url), "checked": time.time(), "etag": etag})
    return True


class Bounded:
    """The XML of a guide, ending with an error when it is far bigger than any guide: a small file can unpack
    into gigabytes, and one endless entry can take all the memory. entry: bytes since the last complete one."""

    def __init__(self, fh):
        self.fh, self.total, self.entry = fh, 0, 0

    def read(self, size=-1):
        data = self.fh.read(size if 0 <= size < 1 << 16 else 1 << 16)
        self.total += len(data)
        self.entry += len(data)
        if self.total > MAX_UNPACKED or self.entry > MAX_ENTRY:
            too_big()
        return data


class XZ:
    """Like lzma.open(), which has no memory limit: a few bytes of a file could ask for gigabytes."""

    def __init__(self, raw):
        self.raw, self.decoder = raw, self.new()

    @staticmethod
    def new():
        return lzma.LZMADecompressor(lzma.FORMAT_XZ, memlimit=XZ_MEMORY)

    def read(self, size):
        while True:
            data = b""
            if self.decoder.eof:  # another stream may follow, after zero padding
                data = self.decoder.unused_data
                while not data.lstrip(b"\0"):
                    data = self.raw.read(1 << 16)
                    if not data:
                        return b""
                self.decoder, data = self.new(), data.lstrip(b"\0")
            elif self.decoder.needs_input:
                data = self.raw.read(1 << 16)
                if not data:
                    raise EOFError("Compressed file ended before the end-of-stream marker was reached")
            if out := self.decoder.decompress(data, size):
                return out


def unsupported():
    raise ValueError(i18n.t("the TV guide file is packed in a way that is not read"))


@contextlib.contextmanager
def unpacked(source):
    """The XML of a guide file, whatever it is packed with."""
    with open(source, "rb") as raw:
        start = raw.read(6)
        end = zipfile._EndRecData(raw) if start.startswith(b"PK\x03\x04") else None
    if start.startswith(b"PK\x03\x04"):
        if end and end[zipfile._ECD_SIZE] > MAX_ZIP_LIST:  # read whole into memory when the file is opened
            too_big()
        with zipfile.ZipFile(source) as packed:
            files = [x for x in packed.infolist() if not x.is_dir()]
            chosen = next((x for x in files if x.filename.lower().endswith((".xml", ".xmltv"))), files[0])
            # the other methods can turn a few bytes into gigabytes in one step
            if chosen.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                unsupported()
            with packed.open(chosen) as fh:
                yield Bounded(fh)
        return
    if start == b"\xfd7zXZ\x00":
        with open(source, "rb") as raw:
            yield Bounded(XZ(raw))
        return
    with (gzip.open if start.startswith(b"\x1f\x8b") else open)(source, "rb") as fh:
        yield Bounded(fh)


class Root(Exception):
    pass


def no_entities(source):
    """A guide needs no XML entities of its own, and a few lines of them can grow into gigabytes.
    Only the part before the first element is read: entities cannot be declared later."""
    def declared(*_):
        raise ValueError(i18n.t("the TV guide file declares its own XML entities and is not read"))

    def root(*_):
        raise Root

    parser = xml.parsers.expat.ParserCreate()
    parser.EntityDeclHandler, parser.StartElementHandler = declared, root
    with unpacked(source) as fh:
        try:
            while chunk := fh.read(1 << 16):
                parser.Parse(chunk, False)
        except (Root, xml.parsers.expat.ExpatError):  # a broken file is reported by the real reading
            pass


def elements(source, tag):
    no_entities(source)
    with unpacked(source) as fh:
        context = ET.iterparse(fh, events=("start", "end"))
        _, root = next(context)
        for event, el in context:
            if event == "end" and el.tag in ("programme", "channel"):
                fh.entry = 0
                if el.tag == tag:
                    yield el
                root.clear()


def _cached(name, key, build):
    cache = config.load_json(name, {})
    if cache.get("key") != key:
        cache = {"key": key, "data": build()}
        config.save_json(name, cache)
    return cache["data"]


def _version():
    try:
        return os.path.getmtime(config.path("epg.gz"))
    except OSError:
        return 0


def _names(source=None):
    out = {}
    for el in elements(source or config.path("epg.gz"), "channel"):
        ident = el.get("id")
        if ident and ident not in out:
            shown = [n for n in ((d.text or "").strip() for d in el.findall("display-name")) if n]
            # some guides use a code as the identifier; where it is the name itself ("TVP 1"), it stays
            same = not shown or any(n.casefold().startswith(ident.casefold()) for n in shown)
            out[ident] = ident if same else shown[0][:80]
            if len(out) > MAX_CHANNELS:
                too_big()
    return out


def names():
    """Channel identifier -> name, all channels of the guide, in the order of the names."""
    if not _version():
        return {}
    return _cached("channels.json", [_version(), FORMAT],
                   lambda: dict(sorted(_names().items(), key=lambda c: c[1].casefold())))


def channels():
    return list(names())


def channel_list(url):
    """{identifier: name} of the guide at an address that is not the chosen one (yet): nothing of it is kept."""
    if current(url):
        return names()
    handle, tmp = tempfile.mkstemp(suffix=".tmp", dir=config.STATE_DIR)  # the engine may be downloading too
    os.close(handle)
    try:
        _fetch(url, tmp)
        found = _names(tmp)
    finally:
        os.remove(tmp)
    if not found:
        raise ValueError(i18n.t("the file has no TV guide in it"))
    return found


def missing(url, selected):
    """Selected channels that the guide of this address does not have. None while it is not downloaded."""
    known = names() if current(url) else {}
    return [c for c in selected if known and c not in known]


def shown(selected):
    """Names of the selected channels, as the films have them. Only what the last pass read: the panel cannot wait."""
    data = config.load_json("channels.json", {}).get("data")
    return [data.get(c, c) if isinstance(data, dict) else c for c in selected]


def _icons(selected):
    out = {}
    for el in elements(config.path("epg.gz"), "channel"):
        icon = el.find("icon")
        if el.get("id") in selected and icon is not None and icon.get("src"):
            out.setdefault(el.get("id"), icon.get("src"))
            if len(out) == len(selected):  # channels come first in the file, no need to read on
                break
    return out


def every_icon():
    """Logo addresses of all channels of the guide file."""
    return _icons(set(names()))


def icons(selected):
    """Channel -> logo address from the guide file."""
    if not _version():
        return {}
    return _cached("icons.json", [_version(), selected], lambda: _icons(selected))


def _stamp(text):
    if len(text.split()) == 1:  # XMLTV: no time zone means UTC
        return int(datetime.strptime(text, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc).timestamp())
    return int(datetime.strptime(text, "%Y%m%d%H%M%S %z").timestamp())


def shorten(text, limit=600):
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0].rstrip(" ,.;:") + "…"


def _parse(selected):
    out, known, order = [], names(), {c: i for i, c in enumerate(selected)}
    for el in elements(config.path("epg.gz"), "programme"):
        channel = el.get("channel")
        if channel not in order:
            continue
        cat = " ".join((c.text or "") for c in el.findall("category")).lower()
        if not film_programme(el, cat):
            continue
        try:
            start, stop = _stamp(el.get("start") or ""), _stamp(el.get("stop") or "")
        except ValueError:  # one broken entry does not stop the whole guide
            continue
        if stop - start < 3600:
            continue
        title = (el.findtext("title") or "").strip()
        if title.lower() in NOT_TITLE:
            continue
        named = re.search(r"\s*\(((?:19|20)\d\d)\)$", title)  # some guides put the year in the title
        if named:
            title = title[:named.start()]
        date = el.findtext("date") or ""
        year = None if date.startswith("19700101") else re.search(r"(19|20)\d\d", date)  # some guides' "unknown"
        film = {"ch": known.get(channel, channel), "start": start, "stop": stop,
                    "title": re.sub(r"^(Spielfilm|Film|Movie):\s+", "", title),
                    "year": int(named[1]) if named else int(year.group()) if year else None,
                    "dir": [d.text.strip() for d in el.findall("credits/director") if d.text],
                    # "Character - Actor", as many guides write it, or the role in XMLTV's attribute
                    "cast": [" - ".join(x for x in (a.get("role"), a.text.strip()) if x)[:120]
                             for a in el.findall("credits/actor")[:12] if a.text],
                    "cat": ", ".join(dict.fromkeys(c for x in el.findall("category") if (c := (x.text or "").strip()) and c.lower() not in PLAIN))[:60],
                    "text": shorten(el.findtext("desc") or "")}
        out.append((start, order[channel], film))
        if len(out) > MAX_FILMS:
            too_big()
    return [film for _, _, film in sorted(out, key=lambda x: x[:2])]


def ended(selected, now):
    """Films of these channels that are over. Past the cache, which holds the films of the chosen channels."""
    return [f for f in _parse(selected) if f["stop"] <= now] if _version() else []


def films(selected):
    if not _version():
        return []
    return _cached("films.json", [_version(), selected, FORMAT], lambda: _parse(selected))
