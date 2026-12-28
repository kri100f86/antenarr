"""One-time update of an install from the version that was only in Polish: row and tile keys become the English ones,
default row names are dropped (they now follow the language) and the language stays Polish. Collection ids are kept,
so the servers get no duplicates."""
import logging

from . import config, details, i18n

log = logging.getLogger("antenarr")

ROWS = {"teraz": "now", "dzis": "today", "wczoraj": "yesterday", "przedwczoraj": "two_days_ago", "ostatnie": "recent"}
TILES = {"telewizor": "tv", "na-zywo": "live", "liczby": "tiles", **ROWS}


def renamed(data, names=ROWS):
    """The same dict with the old keys replaced; anything else is returned as it was."""
    return {names.get(key, key): value for key, value in data.items()} if isinstance(data, dict) else data


def state(data):
    """state.json: {server: {library: {row: collection id}}}."""
    return {kind: {lib: renamed(ids) for lib, ids in libs.items()} for kind, libs in data.items()}


def shown(data):
    """shown.json: {"server-library": {row: settings}}, and under "new" the ids of collections not shown yet."""
    return {name: value if name == "new" else renamed(value) for name, value in data.items()}


def status(data):
    """status.json: the last pass, shown by the panel until the next one."""
    if "rows" in data:
        data["rows"] = renamed(data["rows"])
    for server in data.get("servers", {}).values():
        for library in server.get("libraries", {}).values():
            if "rows" in library:
                library["rows"] = renamed(library["rows"])
    return data


def radarr(data):
    """radarr.json: genres were stored in Polish, now they are stored as Radarr names them."""
    names = {i18n.PL[key]: name for name, key in details.GENRES.items()}
    for film in data.get("films", {}).values():
        for found in film.get("items", []):
            info = found.get("info")
            if info and "genres" in info:
                info["genres"] = [names.get(genre, genre) for genre in info["genres"]]
    return data


def settings(old):
    cfg = dict(old, language="pl")
    if "rows" in old:
        cfg["rows"] = rows = renamed(old["rows"])
        for key, row in rows.items():
            if key in config.ROWS and config.is_default_name(key, row.get("name", "")):
                rows[key] = dict(row, name="")
    if "home" in old:
        cfg["home"] = renamed(old["home"], TILES)
    return cfg


def run():
    """True when an old install was found and updated."""
    old = config.load_json("config.json", {})  # a damaged file is reported by config.load()
    if not old or "language" in old or not ("password" in old or set(ROWS) & set(old.get("rows", {}))):
        return False
    # collection ids must not get lost: a damaged state.json stops here, before anything is written
    ids = config.load_json("state.json", {}, strict=True)
    if ids:
        config.save_json("state.json", state(ids))
    for name, change in (("shown.json", shown), ("status.json", status), ("radarr.json", radarr)):
        data = config.load_json(name, {})
        if data:
            config.save_json(name, change(data))
    config.save_json("config.json", settings(old))  # last: it marks the update as done, a broken one is repeated
    log.info("updated the settings of an earlier version, the language stays Polish")
    return True
