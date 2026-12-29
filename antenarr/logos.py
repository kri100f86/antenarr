"""Station logos: from the receiver or server the guide is from, else the address in the TV guide. Images are kept
in the state directory and the browser gets them from the panel."""
import functools, hashlib, logging, os, re, time, urllib.error, urllib.parse, urllib.request

from . import config, epg, i18n, net, tvguide
from .servers import reason

log = logging.getLogger("antenarr")
MAX_LOGO = 1024 * 1024
ROUND = 20  # seconds for downloading in one pass, the rest in the next
KEEP, RETRY = 30 * 86400, 6 * 3600  # how long a good image is kept and how long a broken one is left alone
FAILED = {}  # address -> when it failed
NAME = re.compile(r"[0-9a-f]{20}")


def kind_of(data):
    """The type from the file's content, not from what the server says. No SVG: it may carry a script."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def address(src, epg_url):
    """A logo address comes from a file off the internet, so it must not point at another computer (e.g. on the home
    network). Computer, port and protocol come from the guide's address, only the path from the file."""
    try:
        logo, home = urllib.parse.urlsplit(src), urllib.parse.urlsplit(epg_url)
        same = (logo.hostname or "").removeprefix("www.") == (home.hostname or "").removeprefix("www.")
    except ValueError:
        return None
    if not same or not logo.hostname or logo.scheme not in ("http", "https"):
        return None
    path = urllib.parse.quote(logo.path + ("?" + logo.query if logo.query else ""), safe="/%+?&=~!$'()*,;:@")
    return f"{home.scheme}://{home.netloc}{path}"


def checked(data):
    if len(data) > MAX_LOGO or not kind_of(data):
        raise ValueError(i18n.t("this is not an image, or it is too big"))
    return data


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "antenarr/1.0", "Accept": "image/*"})
    with net.PUBLIC.open(req, timeout=10) as r:
        return checked(r.read(MAX_LOGO + 1))


def update(cfg):
    """Downloads missing logos of the selected channels and removes unneeded ones. logos.json: channel name -> image name.
    The logo of the receiver or server the guide is from goes first, then the one of the address in the guide."""
    channels = cfg["channels"]
    icons, own, ready, wanted = epg.icons(channels), tvguide.logos(cfg), {}, set()
    end, silent = time.monotonic() + ROUND, set()  # silent: where nothing answers, tried again in the next pass
    for channel, called in zip(channels, epg.shown(channels)):
        url = address(icons.get(channel) or "", cfg["epg_url"])
        sources = [("own", *own[channel])] if channel in own else []
        if url:
            sources.append(("link", url, functools.partial(fetch, url)))
        found = None
        for site, what, get in sources:
            name, now = hashlib.sha256(what.encode()).hexdigest()[:20], time.time()
            file = config.path("logo-" + name)
            wanted.add("logo-" + name)  # also the one not shown: it comes back with its guide
            if found:
                continue
            fresh = os.path.exists(file) and now - os.path.getmtime(file) < KEEP
            if not fresh and site not in silent and time.monotonic() < end and now - FAILED.get(what, 0) > RETRY:
                try:
                    config.save_bytes("logo-" + name, checked(get()))
                except Exception as ex:
                    log.warning("logo %s: %s", channel, reason(ex))
                    if isinstance(ex, OSError) and not isinstance(ex, urllib.error.HTTPError):
                        silent.add(site)
                    else:
                        FAILED[what] = now
            if os.path.exists(file):
                found = name
        if found:
            ready[called] = found
    for name in os.listdir(config.STATE_DIR):
        if name.startswith("logo-") and NAME.fullmatch(name[5:]) and name not in wanted:
            os.remove(config.path(name))
    if ready != config.load_json("logos.json", {}):
        config.save_json("logos.json", ready)


def image(name):
    """(type, data) of a logo, or None."""
    if not NAME.fullmatch(name) or name not in config.load_json("logos.json", {}).values():
        return None
    try:
        with open(config.path("logo-" + name), "rb") as fh:
            data = fh.read()
    except FileNotFoundError:
        return None
    return kind_of(data), data
