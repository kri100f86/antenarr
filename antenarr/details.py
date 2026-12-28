"""Details of missing films: ratings, length, genre and links from Radarr's answers, and small posters from TMDB."""
import logging, os, re, threading, time, urllib.error, urllib.parse

from . import config, i18n, logos
from .servers import reason

log = logging.getLogger("antenarr")
TMDB = "https://image.tmdb.org/t/p/w185/"  # the only place posters are downloaded from; about 15 kB each
POSTER = re.compile(r"[\w-]{10,60}\.(?:jpg|png|webp)", re.ASCII)
FILE = "tmdb-"  # prefix of a poster file in the state directory
FETCHING = threading.Semaphore(4)
FAILED, RETRY, PAUSE = {"": 0}, 3600, 30  # name -> do not ask until then; "": the whole of TMDB
FEW = 50  # fewer votes: the rating says little, so such a film goes last in the "by rating" list
RATINGS = (("imdb", "IMDb", 10), ("tmdb", "TMDB", 10), ("trakt", "Trakt", 10),
           ("rottenTomatoes", "Rotten Tomatoes", 100), ("metacritic", "Metacritic", 100))
# Radarr's genre names -> how they are written under a film
GENRES = {g: i18n.mark(g.lower()) for g in ("Action", "Adventure", "Animation", "Comedy", "Crime", "Documentary", "Drama",
                                            "Family", "Fantasy", "History", "Horror", "Music", "Mystery", "Romance",
                                            "Science Fiction", "TV Movie", "Thriller", "War", "Western")}


def genre(name):
    return i18n.t(GENRES[name]) if name in GENRES else name.lower()


def info(movie):
    """One film's data from a Radarr answer. It comes from the internet, so only what has the expected shape is taken."""
    ratings, given = {}, movie.get("ratings") if isinstance(movie.get("ratings"), dict) else {}
    for key, _, top in RATINGS:
        r = given.get(key) if isinstance(given.get(key), dict) else {}
        value, votes = r.get("value"), r.get("votes")
        if isinstance(value, (int, float)) and 0 < value <= top:
            ratings[key] = [round(value, 1), votes if isinstance(votes, int) else 0]
    text = lambda name, form: m[0] if (m := re.fullmatch(form, str(movie.get(name) or ""), re.ASCII)) else ""
    run = movie.get("runtime")
    return {"at": time.time(), "ratings": ratings, "imdb": text("imdbId", r"tt\d{5,12}"),
            "trailer": text("youTubeTrailerId", r"[\w-]{6,20}"), "run": run if isinstance(run, int) and 0 < run < 1000 else 0,
            "genres": [g[:30] for g in movie.get("genres") or [] if isinstance(g, str)][:3],  # translated when shown
            "poster": poster_name(movie.get("images"))}


def poster_name(images):
    for image in images if isinstance(images, list) else []:
        if isinstance(image, dict) and image.get("coverType") == "poster":
            m = re.fullmatch(r"https://image\.tmdb\.org/t/p/\w+/([^/?#]+)", str(image.get("remoteUrl") or ""))
            if m and POSTER.fullmatch(m[1]):
                return m[1]
    return ""


def score(item):
    """For sorting by rating: (0 enough votes, 1 few votes, 2 unrated), then from the highest."""
    ratings = [r for key, _, top in RATINGS if top == 10 and (r := item["info"]["ratings"].get(key))] if item and "info" in item else []
    many = [value for value, votes in ratings if votes >= FEW]
    return (0, -many[0]) if many else (1, -ratings[0][0]) if ratings else (2, 0)


def links(f, item):
    """[(name, address)]. Without a recognised film, only searches for the title from the TV guide."""
    q, more = urllib.parse.quote, (item or {}).get("info", {})
    year = f" {f['year']}" if f["year"] else ""
    imdb, name = more.get("imdb"), (item["o"] or item["t"]) if item else f["title"]
    out = [("IMDb", f"https://www.imdb.com/title/{imdb}/" if imdb else f"https://www.imdb.com/find/?s=tt&q={q(name)}")]
    if imdb:  # Trakt's search needs a login, while a film has a fixed address there with its IMDb number
        out.append(("Trakt", f"https://trakt.tv/movies/{imdb}"))
    out.append(("TMDB", f"https://www.themoviedb.org/movie/{item['tmdb']}" if item else
                f"https://www.themoviedb.org/search/movie?query={q(f['title'] + (year and ' y:' + year[1:]))}"))
    if i18n.language() == "pl":
        out.append(("Filmweb", f"https://www.filmweb.pl/search#/film?query={q(f['title'] + year)}"))
    if more.get("trailer"):
        out.append((i18n.t("Trailer"), f"https://www.youtube.com/watch?v={more['trailer']}"))
    return out


def poster(name):
    """(type, data) of a poster from the state directory, the first time from TMDB. The panel checks the name is on our list."""
    if not POSTER.fullmatch(name):
        return None
    try:
        with open(config.path(FILE + name), "rb") as fh:
            data = fh.read()
        return logos.kind_of(data), data
    except FileNotFoundError:
        pass
    with FETCHING:
        if max(FAILED.get(name, 0), FAILED[""]) > time.time():
            return None
        try:
            data = logos.fetch(TMDB + name)
        except Exception as ex:
            log.warning("TMDB poster: %s", reason(ex))
            if isinstance(ex, OSError) and not isinstance(ex, urllib.error.HTTPError):
                FAILED[""] = time.time() + PAUSE  # no connection: a page with many posters does not wait for each one
            else:
                FAILED[name] = time.time() + RETRY
            return None
    config.save_bytes(FILE + name, data)
    return logos.kind_of(data), data


def clean(wanted):
    """Deletes posters of films no longer in the Radarr memory."""
    for name in os.listdir(config.STATE_DIR):
        if name.startswith(FILE) and POSTER.fullmatch(name[len(FILE):]) and name[len(FILE):] not in wanted:
            os.remove(config.path(name))
    for name in [n for n, until in FAILED.items() if n and until < time.time()]:
        del FAILED[name]
