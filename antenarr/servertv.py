"""The TV guide of Plex and of Jellyfin, the one they keep for live television. Only read: nothing is set or changed
on the server. tvguide.py writes it down."""
import re, time
from datetime import datetime, timezone

from . import epg, i18n
from .receiver import EPISODE, YEAR, _list, _number, clean
from .servers import Jellyfin, Plex, reason

AHEAD, BEHIND = 7, 1  # days of the guide that are read; older films are remembered
PAGE, MOST = 1000, 500_000  # Jellyfin programmes per request and at most
NAME = re.compile(r"[\w.:-]{1,100}")


def _problem(server, ex):
    return RuntimeError(f"{server}: {reason(ex)}")


def _film(start, stop, title, year, text, genres, directors=(), cast=(), number=None):
    """A film of the guide in the form of receiver.film(), or None."""
    if not 0 < start < 2 ** 33 or not 3600 <= stop - start <= 86400:
        return None
    title, episode, text = clean(title)[:200], str(number or ""), clean(text)
    if numbered := EPISODE.search(title):
        title, episode = title[:numbered.start()].strip(), numbered[1]
    if not title or epg.excluded(" ".join(genres).lower()):
        return None
    year, found = _number(year), YEAR.search(text)
    return {"start": start, "stop": stop, "title": title, "episode": episode,
            "year": year if 1880 < year < 2100 else int(found[1]) if found else None,
            "dir": list(directors)[:12], "cast": list(cast)[:12],
            "genre": ", ".join(g for g in genres if g.lower() not in epg.PLAIN)[:60], "text": epg.shorten(text)}


def _plex_channel(media, by):
    """Which channel of the lineup a broadcast of the grid is on."""
    for field, kind in (("channelID", "id"), ("channelIdentifier", "id"), ("channelIdentifier", "number"),
                        ("channelCallSign", "sign"), ("channelVcn", "number"), ("channelTitle", "title"),
                        ("channelTitle", "sign")):
        if ident := by[kind].get(str(media.get(field))):
            return ident
    return None


def _plex_film(m, media):
    tags = lambda name: [tag for x in _list(m.get(name)) if (tag := clean(x.get("tag"))[:120])]
    return _film(_number(media.get("beginsAt")), _number(media.get("endsAt")), m.get("title"), m.get("year"),
                 m.get("summary"), tags("Genre"), tags("Director"), tags("Role"))


def _plex_lineups(server):
    """[(guide, {channel: (name, logo)}, {kind: {value in the grid: channel}})] of the DVRs of Plex."""
    guides = [g for d in _list(server.get("/livetv/dvrs").get("Dvr"))
              if NAME.fullmatch(g := str(d.get("epgIdentifier") or ""))]
    out = []
    for guide in dict.fromkeys(guides):
        channels, by = {}, {"id": {}, "sign": {}, "number": {}, "title": {}}
        for c in _list(server.get(f"/{guide}/lineups/dvr/channels").get("Channel")):
            ident, name = str(c.get("id") or c.get("gridKey") or ""), clean(c.get("title") or c.get("callSign"))[:80]
            if not ident or not name:
                continue
            channels[ident] = (name, str(c.get("thumb") or "")[:500])
            for field, kind in (("id", "id"), ("gridKey", "id"), ("callSign", "sign"), ("vcn", "number"), ("title", "title")):
                if c.get(field):
                    by[kind].setdefault(str(c[field]), ident)
        out.append((guide, channels, by))
    if not any(channels for _, channels, _ in out):
        raise RuntimeError(i18n.t("Plex has no TV guide: set up live television in Plex first"))
    return out


def _plex(server):
    channels, films, programmes = {}, {}, False
    now = int(time.time())
    for guide, stations, by in _plex_lineups(server):
        channels.update(stations)
        for day in range(-BEHIND, AHEAD):  # a day at a time: a week of all channels is a lot for one answer
            # Plex reads "beginsAt<=" and "endsAt>=": what is on at any time of this day
            box = server.get(f"/{guide}/grid", type=1, **{"beginsAt<": now + (day + 1) * 86400, "endsAt>": now + day * 86400})
            for m in _list(box.get("Metadata")):
                for media in _list(m.get("Media")):
                    programmes = True
                    if (ident := _plex_channel(media, by)) and (f := _plex_film(m, media)):
                        films[ident, f["start"]] = f
    if not programmes:  # the guide at hand is better than an empty one
        raise RuntimeError(i18n.t("Plex has not downloaded its TV guide yet"))
    return channels, [(ident, f) for (ident, _), f in films.items()]


def _ask(kind, cls, cfg, what, timeout=120):
    try:
        return what(cls(cfg, timeout=timeout))
    except RuntimeError as ex:
        raise RuntimeError(f"{kind}: {ex}") from None
    except Exception as ex:
        raise _problem(kind, ex) from None


def plex(cfg):
    """cfg: the Plex settings. ({channel: (name, logo)}, [(channel, film)]) of the guide of Plex."""
    return _ask("Plex", Plex, cfg, _plex)


def plex_stations(cfg):
    """{channel: (name, logo)} alone, to tell what this guide would have."""
    return _ask("Plex", Plex, cfg, lambda server: {k: v for _, channels, _ in _plex_lineups(server)
                                                   for k, v in channels.items()}, timeout=30)


def plex_logo(cfg, address):
    """The logo of a channel is mostly on Plex's own site: the Plex server fetches it, so the app only talks to it."""
    if not address.startswith(("http://", "https://", "/")):
        raise ValueError(i18n.t("this is not an image"))
    return Plex(cfg, timeout=10).image("/photo/:/transcode", url=address, width=400, height=400, minSize=1,
                                       upscale=0, format="png")[1]


def _seconds(text):
    """"2026-12-29T19:25:00.0000000Z" -> seconds since 1970, 0 when it is not a time."""
    try:
        return int(datetime.strptime(str(text)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp())
    except ValueError:
        return 0


def _stamp(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _jellyfin_film(p):
    """Jellyfin does not mark films in its guide: told by the genre, and never an episode of a series."""
    genres = [g for x in p.get("Genres") or [] if (g := clean(x)[:60])]
    if p.get("IsSeries") or p.get("ParentIndexNumber") is not None or not epg.is_film(" ".join(genres).lower()):
        return None
    return _film(_seconds(p.get("StartDate")), _seconds(p.get("EndDate")), p.get("Name"), p.get("ProductionYear"),
                 p.get("Overview"), genres, number=p.get("IndexNumber"))


def _jellyfin_stations(server):
    channels = {}
    for c in _list(server.call("/LiveTv/Channels", enableImages="true", enableUserData="false").get("Items")):
        ident, name = str(c.get("Id") or ""), clean(c.get("Name"))[:80]
        tags = c.get("ImageTags")
        tag = str((tags.get("Primary") if isinstance(tags, dict) else "") or "")
        if NAME.fullmatch(ident) and name:
            channels[ident] = (name, f"{ident} {tag}" if NAME.fullmatch(tag) else "")
    if not channels:
        raise RuntimeError(i18n.t("Jellyfin has no TV channels: set up Live TV in Jellyfin first"))
    return channels


def _jellyfin(server):
    channels = _jellyfin_stations(server)
    now, films, start = time.time(), [], 0
    window = {"minEndDate": _stamp(now - BEHIND * 86400), "maxStartDate": _stamp(now + AHEAD * 86400)}
    while True:
        page = server.call("/LiveTv/Programs", fields="Genres,Overview", enableImages="false", enableUserData="false",
                           sortBy="StartDate,SortName", startIndex=start, limit=PAGE, **window)
        items = _list(page.get("Items"))
        films += [(str(p.get("ChannelId")), f) for p in items if (f := _jellyfin_film(p))]
        start += len(items)
        total = _number(page.get("TotalRecordCount"))
        if not items or (start >= total if total else len(items) < PAGE):
            break
        if start > MOST:
            raise RuntimeError(i18n.t("the server's answer is too big"))
    if not start:  # the guide at hand is better than an empty one
        raise RuntimeError(i18n.t("Jellyfin has not downloaded its TV guide yet"))
    return channels, films


def jellyfin(cfg):
    """cfg: the Jellyfin settings. ({channel: (name, logo)}, [(channel, film)]) of the guide of Jellyfin."""
    return _ask("Jellyfin", Jellyfin, cfg, _jellyfin)


def jellyfin_stations(cfg):
    """{channel: (name, logo)} alone, to tell what this guide would have."""
    return _ask("Jellyfin", Jellyfin, cfg, _jellyfin_stations, timeout=30)


def jellyfin_logo(cfg, ref):
    ident, _, tag = ref.partition(" ")
    return Jellyfin(cfg, timeout=10).image(f"/Items/{ident}/Images/Primary", maxWidth=400, tag=tag)[1]
