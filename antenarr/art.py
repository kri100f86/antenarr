"""The picture of each of our collections. The drawing replaces only the server's automatic picture: one that
somebody chose is left alone, and comes back with a row that ran empty and was created again."""
import hashlib, os

from . import config

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = {"now": "now-on-tv", "today": "today-on-tv", "yesterday": "yesterday-on-tv",
         "two_days_ago": "two-days-ago-on-tv"}
RECORD = "art.json"  # "server:collection" -> {"picture": the server's name of it, "drawing": checksum, "" if not ours}


def name(key, days):
    if key != "recent":
        return f"poster-{FILES[key]}.png"
    days = min(max(days, 1), 7)
    return f"poster-last-{days}-day{'s' if days > 1 else ''}-on-tv.png"


def read(path):
    with open(path, "rb") as fh:
        return fh.read()


def checksum(data):
    return hashlib.sha256(data).hexdigest()


def drawing_on(server, cid, seen, current):
    """Checksum of the drawing that is the collection's picture, "" when somebody else chose the picture."""
    if seen and seen["picture"] == current:
        return seen["drawing"]
    try:  # a picture we did not leave there can still be a drawing, e.g. chosen again by hand
        found = checksum(server.picture_file(cid))
    except ValueError:  # too big or not a usual image: not ours
        return ""
    ours = {name(key, days) for key in config.ROWS for days in range(1, 8)}
    return found if found in {checksum(read(os.path.join(HERE, file))) for file in ours} else ""


def kept(kind, lib, key):
    return f"kept-poster-{kind}-{lib}-{key}"


def apply(server, kind, lib, key, cid, days):
    records = config.load_json(RECORD, {})
    seen, current = records.get(f"{kind}:{cid}"), server.picture(cid)
    data = read(os.path.join(HERE, name(key, days)))
    drawing = checksum(data)
    if current is None:
        if seen:  # it had a picture and somebody went back to the automatic one
            return
        if os.path.exists(config.path(kept(kind, lib, key))):
            data, drawing = read(config.path(kept(kind, lib, key))), ""
    else:
        old = drawing_on(server, cid, seen, current)
        if not old or old == drawing:
            if seen != {"picture": current, "drawing": old}:
                records[f"{kind}:{cid}"] = {"picture": current, "drawing": old}
                config.save_json(RECORD, records)
            return
    server.set_picture(cid, data)
    picture = server.picture(cid)
    if picture is not None:
        records[f"{kind}:{cid}"] = {"picture": picture, "drawing": drawing}
        config.save_json(RECORD, records)


def keep(server, kind, lib, key, cid):
    """Before a row that ran empty is removed: saves a picture somebody chose, for when the row returns."""
    if not server.ours(cid):
        return
    seen, current = config.load_json(RECORD, {}).get(f"{kind}:{cid}"), server.picture(cid)
    if current is not None and not drawing_on(server, cid, seen, current):
        config.save_bytes(kept(kind, lib, key), server.picture_file(cid))
    elif os.path.exists(config.path(kept(kind, lib, key))):
        os.remove(config.path(kept(kind, lib, key)))


def forget(state):
    """Drops the records of collections that are gone."""
    records = config.load_json(RECORD, {})
    alive = {f"{kind}:{cid}" for kind, libs in state.items() for cids in libs.values() for cid in cids.values()}
    if set(records) - alive:
        config.save_json(RECORD, {k: v for k, v in records.items() if k in alive})
