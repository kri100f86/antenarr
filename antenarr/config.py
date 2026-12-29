"""Settings and state files (in a directory only the service can read)."""
import copy, json, os, secrets, threading

from . import i18n

LOCK = threading.RLock()  # read, change and write the settings as one unit
STATE_DIR = os.environ.get("ANTENARR_STATE", "/var/lib/antenarr")
ROWS = ("now", "today", "yesterday", "two_days_ago", "recent")
ROW_NAMES = {"now": i18n.mark("Now on TV"), "today": i18n.mark("Today on TV"),
             "yesterday": i18n.mark("Yesterday on TV"), "two_days_ago": i18n.mark("Two days ago on TV")}
# where Plex shows a row: my home screen, everybody's home screen, "Recommended" in the library
PLACES = ("own", "shared", "recommended")
SHOWN = {"own": True, "shared": False, "recommended": True}
# The only TV guide the app knows by itself is Polish; in other languages the panel asks for one.
POLISH_GUIDE = {
    "epg_url": "https://epg.ovh/plar.gz",
    "channels": ["TVP 1", "TVP 2", "Polsat", "TVN", "TV 4", "TVN 7", "TV Puls", "Puls 2", "TV 6",
                 "Super Polsat", "TTV", "Stopklatka TV", "TVP Kultura", "METRO", "ZOOM TV", "WP"],
}
THEMES = ("default", "turquoise")  # default: orange accent
current_theme = "default"  # of the loaded settings, for the pages


def use_theme(cfg):
    global current_theme
    if cfg.get("theme") not in THEMES:
        cfg["theme"] = "default"
    current_theme = cfg["theme"]


DEFAULTS = {
    "language": i18n.DEFAULT,
    "theme": "default",
    "epg_url": "",
    "guide_country": "",  # which country's list in Settings the address was chosen from
    "guide": "",  # "receiver", "plex" or "jellyfin": the guide of that device or server, instead of the address above
    "channels": [],
    "kept_channels": {},  # the ticks of the guides left, to come back with their guide
    "day_start": 5,
    "interval_min": 5,
    "days": 3,  # the "recent days" row and the "Missing" list
    # an empty name is the default one, which follows the language
    "rows": {key: {"on": key != "recent", "name": "", **SHOWN} for key in ROWS},
    "plex": {"on": False, "url": "", "key": "", "libraries": []},
    "jellyfin": {"on": False, "url": "", "key": "", "libraries": []},
    "radarr": {"on": False, "url": "", "link": "", "key": "", "profile": 0, "folder": "", "search": False},
    "enigma2": {"url": "", "login": "", "password": ""},
    # what "On now" shows. The view only: "rows" switches the rows in Plex and Jellyfin
    "home": {"tiles": True, **dict.fromkeys(ROWS, True)},
    "password": "",
}


def path(name):
    return os.path.join(STATE_DIR, name)


def load_json(name, default, strict=False):
    """strict: a damaged file is an error, not a missing file. Otherwise broken settings would take the password
    off the panel, and broken state would make the app forget its collections and create them a second time."""
    try:
        with open(path(name), encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, type(default)):
            return data
    except FileNotFoundError:
        return default
    except (OSError, ValueError):
        pass
    if strict:
        raise RuntimeError(i18n.t("The file {name} is damaged or unreadable. Fix it or delete it on the server.",
                                  name=name))
    return default


def save_json(name, data):
    save_bytes(name, json.dumps(data, ensure_ascii=False).encode())


def save_bytes(name, data):
    tmp = f"{path(name)}.{threading.get_ident()}.tmp"  # the panel and the engine may write one file at once
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path(name))


def setup_code():
    """The one-time code for the first password. Only who reads the server's files or its log can know it,
    so the first visitor from the network cannot take the panel."""
    target = path("setup-code")
    if not os.path.exists(target):
        tmp = f"{target}.{os.getpid()}.{threading.get_ident()}.tmp"
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="ascii") as fh:
            fh.write(secrets.token_hex(8))
        try:
            os.link(tmp, target)  # never over a code another process has just made
        except FileExistsError:
            pass
        finally:
            os.remove(tmp)
    with open(target, encoding="ascii") as fh:
        return fh.read()


def forget_setup_code():
    try:
        os.remove(path("setup-code"))
    except FileNotFoundError:
        pass


def load():
    cfg = copy.deepcopy(DEFAULTS)
    saved = load_json("config.json", {}, strict=True)
    # every saved file has a password. An empty one is how to ask for a new one; a missing one means a broken file
    if not isinstance(saved.get("password"), str) and os.path.exists(path("config.json")):
        raise RuntimeError(i18n.t('config.json has no password. To set a new one, add "password": "" to it, '
                                  "or delete the file."))
    for key, value in saved.items():
        if key == "rows":
            for name, row in value.items():
                cfg[key].setdefault(name, {}).update(row)
        elif isinstance(value, dict) and isinstance(cfg.get(key), dict):
            cfg[key].update(value)
        else:
            cfg[key] = value
    # the older format: two Plex switches shared by all rows
    old = [cfg["plex"].pop("home", None), cfg["plex"].pop("shared", None)]
    if old != [None, None]:
        for row in cfg["rows"].values():
            row.update(places(old[0] is not False, old[1]))
    if cfg["language"] == "pl":
        for key, value in POLISH_GUIDE.items():
            cfg[key] = cfg[key] or copy.copy(value)
    i18n.set_language(cfg["language"])
    use_theme(cfg)
    return cfg


def places(home, shared):
    """The former "home" and "shared" switches as three places. Each of them also turned on "Recommended"."""
    return {"own": bool(home), "shared": bool(shared), "recommended": bool(home or shared)}


def default_name(key, days):
    if key == "recent":
        return i18n.n(days, "Last day on TV", "Last {count} days on TV")
    return i18n.t(ROW_NAMES[key])


def is_default_name(key, name):
    """In any language, so a name typed back as it was offered keeps following the language."""
    for code in i18n.LANGUAGES:
        with i18n.using(code):
            if name in [default_name(key, days) for days in (range(1, 8) if key == "recent" else (0,))]:
                return True
    return False


def row_name(cfg, key):
    return cfg["rows"][key]["name"] or default_name(key, cfg["days"])


def save(cfg):
    save_json("config.json", cfg)
    i18n.set_language(cfg["language"])
    use_theme(cfg)
