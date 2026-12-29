"""Tests on made-up data: a fake Plex, Jellyfin and TV guide on this computer, state in a temporary directory.

python3 -m unittest discover -s tests -v
"""
import ast, base64, contextlib, glob, gzip, hashlib, http.client, io, json, lzma, os, re, shutil, socket, string, sys, tempfile, threading, time
import unittest, urllib.error, urllib.parse, urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from antenarr import __main__, art, config, details, directors, epg, guides, i18n, logos, migrate, net, radarr, receiver  # noqa: E402
from antenarr import thanks  # noqa: E402
from antenarr import prefs, servers, web  # noqa: E402
from antenarr.engine import Engine, windows  # noqa: E402

KEY = {"plex": "TAJNY-plex-1", "jellyfin": "TAJNY-jelly-2", "radarr": "TAJNY-radarr-3"}  # ask() checks that none of this reaches the browser
PASSWORD = "dobre haslo ąę"
PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 300
JPEG = b"\xff\xd8\xff\xe0" + b"x" * 500
SLEEP = time.sleep
SAVED_PASSWORD = web.hash_password(PASSWORD)
STATE_BEFORE = config.STATE_DIR
directors.URL = ""  # no test asks the real server of Radarr; some start a fake one


def setUpModule():
    # a directory made here and nothing else: config may have been imported earlier, pointing at a real install
    config.STATE_DIR = tempfile.mkdtemp(prefix="antenarr-test-")


def tearDownModule():
    made, config.STATE_DIR = config.STATE_DIR, STATE_BEFORE
    shutil.rmtree(made)


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, data, kind="application/json", status=200, **headers):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def any(self):
        s, u = self.server, urllib.parse.urlsplit(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        s.seen.append((self.command, self.path, dict(self.headers)))
        for method, pattern, status in s.fail:
            if method == self.command and re.search(pattern, self.path):
                return self.send(b"awaria", "text/plain", status)
        if s.redirect:
            return self.send(b"", status=302, Location=s.redirect + self.path)
        s.answer(self, u.path, q, body)

    do_GET = do_POST = do_PUT = do_DELETE = any


def start(answer, **attrs):
    s = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    s.seen, s.fail, s.redirect, s.answer = [], [], None, answer
    s.colls, s.hubs, s.next = {}, {}, 900  # hubs: collection -> places in Plex
    s.pictures, s.uploads = {}, {}  # collection -> (type, bytes) chosen now; name -> every picture ever uploaded
    s.dvrs = 0
    for k, v in attrs.items():
        setattr(s, k, v)
    s.url = f"http://127.0.0.1:{s.server_port}"
    threading.Thread(target=s.serve_forever, args=(0.02,), daemon=True).start()
    return s


def name_of(data):
    return "upload://posters/" + hashlib.sha1(data).hexdigest()


def choose(s, cid, data, kind="image/png"):
    """A picture of a collection, as uploaded to the fake server."""
    s.uploads[name_of(data)] = s.pictures[cid] = kind, data


def places(q):
    return "".join(q[f"promotedTo{name}"] for name in ("OwnHome", "SharedHome", "Recommended"))


def plex(h, path, q, body):
    s = h.server
    if h.headers.get("X-Plex-Token") != KEY["plex"]:
        return h.send({}, status=401)
    box = lambda **kw: h.send({"MediaContainer": kw})
    if path == "/":
        return box(machineIdentifier="m1", friendlyName="Testowy", version="1.0-x")
    guides = getattr(s, "guides", {})  # guide identifier -> (lineup channels, broadcasts of the grid)
    if path == "/livetv/dvrs":
        return box(size=s.dvrs or len(guides), **({"Dvr": [{"epgIdentifier": g} for g in guides]} if guides else {}))
    m = re.fullmatch(r"/([\w.:]+)/(lineups/dvr/channels|grid)", path)
    if m and m[1] in guides:
        channels, shown = guides[m[1]]
        if m[2] != "grid":
            return box(Channel=channels)
        assert q["type"] == "1", "not the films only"
        return box(Metadata=[dict(x, Media=media) for x in shown if (media := [
            a for a in x["Media"] if a["beginsAt"] <= int(q["beginsAt<"]) and a["endsAt"] >= int(q["endsAt>"])])])
    if path == "/library/sections":
        return box(Directory=[{"key": "1", "title": "Filmy", "type": "movie"}, {"key": "2", "title": "Seriale", "type": "show"}])
    if re.fullmatch(r"/library/sections/\d+/all", path):
        if h.command == "PUT":
            c = s.colls[q["id"]]
            if "label[0].tag.tag" in q:
                c["Label"] = [{"tag": q["label[0].tag.tag"]}]
            for k in ("title", "summary"):
                c[k] = q.get(k + ".value", c.get(k))
            return box()
        return box(Metadata=s.films if path.split("/")[3] == "1" else [])
    if path == "/library/collections" and h.command == "POST":
        s.next += 1
        cid = str(s.next)
        s.colls[cid] = {"ratingKey": cid, "type": "collection", "title": q["title"], "ids": q["uri"].split("/")[-1].split(",")}
        return box(Metadata=[s.colls[cid]])
    m = re.fullmatch(r"/library/metadata/(\d+)/(posters|thumb/\d+)", path)
    if m and m[1] in s.colls:
        chosen = s.pictures.get(m[1])
        if m[2] != "posters":
            return h.send(chosen[1], chosen[0]) if chosen else h.send(b"collage " + PNG, "image/png")
        if h.command == "POST":
            choose(s, m[1], body, h.headers["Content-Type"])
            return box()
        selected = name_of(chosen[1]) if chosen else "default://"
        return box(Metadata=[{"ratingKey": k, "selected": k == selected} for k in ["default://", *s.uploads]])
    m = re.fullmatch(r"/library/(?:collections|metadata)/(\d+)(/\w+)?(?:/(\w+))?(/move)?", path)
    if m and m[1] in s.colls:
        c = s.colls[m[1]]
        if m[3] and m[3] not in c["ids"]:
            return h.send({}, status=404)
        if h.command == "DELETE":
            c["ids"].remove(m[3]) if m[3] else s.colls.pop(m[1])
        elif h.command == "PUT" and m[4]:
            c["ids"].remove(m[3])
            c["ids"].insert(c["ids"].index(q["after"]) + 1 if "after" in q else 0, m[3])
        elif h.command == "PUT" and m[2] == "/items":
            c["ids"] += q["uri"].split("/")[-1].split(",")
        elif m[2] == "/children":
            return box(Metadata=[{"ratingKey": i} for i in c["ids"]])
        return box(Metadata=[dict(c, thumb=f"/library/metadata/{m[1]}/thumb/1" if m[1] in s.pictures else
                                  f"/library/collections/{m[1]}/composite/1?width=400&height=600")] if h.command == "GET" else [c])
    m = re.fullmatch(r"/hubs/sections/1/manage(?:/custom\.collection\.1\.(\d+))?(/move)?", path)
    if m:
        if h.command == "POST":
            s.hubs[q["metadataItemId"]] = places(q)
        elif h.command == "PUT" and m[1] not in s.hubs:
            return h.send({}, status=404)
        elif h.command == "PUT" and not m[2]:
            s.hubs[m[1]] = places(q)
        return box(Hub=[{"identifier": f"custom.collection.1.{c}"} for c in s.hubs])
    m = re.fullmatch(r"/library/metadata/([\d,]+)", path)
    if m:  # skips the missing ones, and when there is none, answers 404
        found = [f for f in s.films if f["ratingKey"] in m[1].split(",")]
        return box(Metadata=found) if found else h.send({}, status=404)
    if path == "/photo/:/transcode" or re.fullmatch(r"/library/metadata/\d+/thumb/\d+", path):
        return h.send(s.poster[1], s.poster[0])
    h.send({}, status=404)


def jellyfin(h, path, q, body):
    s = h.server
    if KEY["jellyfin"] not in h.headers.get("Authorization", ""):
        return h.send({}, status=401)
    if len(h.path) > 8000:  # a real Jellyfin refuses a too long address
        return h.send({}, status=414)
    if path == "/System/Info":
        return h.send({"ServerName": "Jelly", "Version": "10", "LocalAddress": s.url})
    if path == "/LiveTv/Channels":
        return h.send({"Items": s.live, "TotalRecordCount": len(s.live)})
    if path == "/LiveTv/Programs" and "startIndex" in q:
        return guide_part(h, q)
    if path == "/Users":
        return h.send([{"Id": "adm", "Policy": {"IsAdministrator": True}}])
    if path == "/Library/VirtualFolders":
        return h.send([{"ItemId": "lib1", "Name": "Filmy", "CollectionType": "movies"}])
    if path == "/Items":
        if q.get("ParentId") in s.colls:
            return h.send({"Items": [{"Id": i} for i in s.colls[q["ParentId"]]["ids"]]})
        ids = q["Ids"].split(",") if "Ids" in q else None
        return h.send({"Items": [f for f in s.films if ids is None or f["Id"] in ids]})
    if path.startswith("/Collections") and h.command == "POST" and set(q["ids"].split(",")) - {f["Id"] for f in s.films}:
        return h.send(b"No item exists with the supplied Id", "text/plain", 400)
    if path == "/Collections":
        s.next += 1
        s.colls[f"c{s.next}"] = {"Id": f"c{s.next}", "Type": "BoxSet", "Name": q["name"], "ids": q["ids"].split(",")}
        return h.send({"Id": f"c{s.next}"})
    m = re.fullmatch(r"/(Items|Collections)/(\w+)(/Items|/Images/Primary)?", path)
    if m and m[3] == "/Images/Primary":
        if m[2] not in s.colls:
            return h.send(s.poster[1], s.poster[0])
        if h.command == "POST":
            choose(s, m[2], base64.b64decode(body), h.headers["Content-Type"])
        chosen = s.pictures.get(m[2])
        return h.send(chosen[1], chosen[0]) if chosen else h.send({}, status=404)
    if m and m[2] in s.colls:
        c = s.colls[m[2]]
        if m[3]:
            ids = q["ids"].split(",")
            c["ids"] = c["ids"] + ids if h.command == "POST" else [i for i in c["ids"] if i not in ids]
        elif h.command == "DELETE":
            del s.colls[m[2]]
        elif h.command == "POST":
            c.update(json.loads(body))
        picture = s.pictures.get(m[2])
        return h.send(dict(c, ImageTags={"Primary": name_of(picture[1])} if picture else {}))
    h.send({}, status=404)


def guide_part(h, q):
    """The whole TV guide of Jellyfin, part by part. s.most: how much it gives at once."""
    s = h.server
    assert set(q["fields"].split(",")) == {"Genres", "Overview"}
    found = [p for p in s.shows if p["EndDate"][:19] >= q["minEndDate"][:19] and p["StartDate"][:19] <= q["maxStartDate"][:19]]
    start, most = int(q["startIndex"]), min(int(q["limit"]), getattr(s, "most", 1000))
    return h.send({"Items": found[start:start + most], "TotalRecordCount": len(found)})


def movie(tmdb, title, year, **more):
    return dict({"tmdbId": tmdb, "title": title, "originalTitle": title, "alternateTitles": [], "year": year,
                 "secondaryYear": None, "overview": f"Opis {title} <b>"}, **more)


def fake_radarr(h, path, q, body):
    """s.found: searched text -> films, s.movies: the Radarr library, s.polish: tmdb -> Polish title from translations."""
    s = h.server
    if h.headers.get("X-Api-Key") != KEY["radarr"]:
        return h.send({}, status=401)
    if path == "/filmy/api/v3/system/status":
        return h.send({"appName": s.app, "version": "5.1"})
    if path == "/filmy/api/v3/qualityprofile":
        return h.send([{"id": 4, "name": "HD <1080>"}, {"id": 6, "name": "4K"}])
    if path == "/filmy/api/v3/rootfolder":
        return h.send([{"path": "/filmy/pl"}, {"path": "/filmy/dzieci"}])
    if path == "/filmy/api/v3/movie/lookup":
        return h.send([dict(m, **{k: v for k, v in s.movies.get(m["tmdbId"], {}).items() if k != "hasFile"})
                       for m in s.found.get(q["term"], [])])
    if path == "/filmy/api/v3/movie/lookup/tmdb":
        found = next((m for some in s.found.values() for m in some if m["tmdbId"] == int(q["tmdbId"])), None)
        return h.send(found or {}, status=200 if found else 404)
    if path == "/filmy/api/v3/movie" and h.command == "GET":
        assert "tmdbId" in q, "zapytanie o całą bibliotekę"
        found = s.movies.get(int(q["tmdbId"]))
        if found and q.get("languageId") == "12":
            found = dict(found, title=s.polish.get(found["tmdbId"], found["title"]))
        return h.send([found] if found else [])
    if path == "/filmy/api/v3/credit":
        return h.send(getattr(s, "credits", {}).get(int(q["movieId"]), []))
    if path == "/filmy/api/v3/movie" and h.command == "POST":
        new = json.loads(body)
        SLEEP(0.05)
        if new["tmdbId"] in s.movies or s.refuse:
            return h.send([{"propertyName": "x", "errorMessage": s.refuse or "This movie has already been added"}], status=400)
        s.added.append(new)
        s.movies[new["tmdbId"]] = dict(new, id=len(s.movies) + 1, hasFile=False)
        return h.send(new, status=201)
    h.send({}, status=404)


def fake_metadata(h, path, q, body):
    """Radarr's metadata server. s.films: tmdb -> (director, running time), s.got: the bodies, s.reply: another answer."""
    s = h.server
    s.got.append(json.loads(body))
    if s.reply is not None:
        return h.send(s.reply)
    h.send([{"TmdbId": n, "Runtime": s.films[n][1], "Credits": {"Cast": [], "Crew": [
        {"Name": "Ktoś Od Zdjęć", "Job": "Director of Photography"}, {"Name": s.films[n][0], "Job": "Director"}]}}
            for n in s.got[-1] if n in s.films])


def programme(now, extra=""):
    stamp = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y%m%d%H%M%S +0000")
    films = [("Pierwszy Film", 1999, now - 1800, "Anna Nowak"), ("Drugi <Film>", 2005, now - 1200, "Jan Kos"),
             ("Nieobecny", 2011, now + 600, "Ktoś Inny")]
    rows = "".join(f'<programme channel="K{i}" start="{stamp(t)}" stop="{stamp(t + 7200)}"><title>'
                   f'{n.replace("<", "&lt;").replace(">", "&gt;")}</title><credits><director>{d}</director></credits>'
                   f'<date>{y}</date><category>film</category></programme>' for i, (n, y, t, d) in enumerate(films))
    ids = "".join(f'<channel id="K{i}"/>' for i in range(3))
    return f"<tv>{ids}{extra}{rows}</tv>".encode()


def read(name):
    with open(config.path(name), "rb") as fh:
        return fh.read()


class Base(unittest.TestCase):
    def setUp(self):
        for name in os.listdir(config.STATE_DIR):
            os.remove(config.path(name))
        for box in (web.SESSIONS, web.TRIES, web.POSTERS, web.DOWN, logos.FAILED):
            box.clear()
        details.FAILED.clear(), details.FAILED.update({"": 0})
        self.now = time.time()
        self.tv = start(lambda h, *a: h.send(h.server.data, "application/xml"), data=programme(self.now))
        self.plex = start(plex, poster=("image/jpeg", JPEG), films=[
            {"ratingKey": "11", "title": "Pierwszy film", "year": 1999, "thumb": "/library/metadata/11/thumb/170",
             "Director": [{"tag": "Anna Nowak"}]},
            {"ratingKey": "12", "title": "Drugi <Film>", "year": 2005, "Director": []},
            {"ratingKey": "13", "title": "Prywatny", "year": 2020, "thumb": "/library/metadata/13/thumb/171"}])
        self.jelly = start(jellyfin, poster=("image/webp", b"RIFFxxxxWEBP"), films=[
            {"Id": "aa1", "Name": "Pierwszy Film", "ProductionYear": 1999, "ImageTags": {"Primary": "tag9"}}])
        cfg = config.load()
        cfg.update(language="pl", epg_url=self.tv.url + "/tv.xml", channels=["K0", "K1", "K2"], password=SAVED_PASSWORD)
        cfg["plex"].update(on=True, url=self.plex.url, key=KEY["plex"], libraries=["1"])
        cfg["jellyfin"].update(on=True, url=self.jelly.url, key=KEY["jellyfin"], libraries=["lib1"])
        config.save(cfg)
        self.engine = Engine()
        handler = type("H", (web.Handler,), {"engine": self.engine})
        self.panel = web.Panel(("127.0.0.1", 0), handler)
        threading.Thread(target=self.panel.serve_forever, args=(0.02,), daemon=True).start()
        patch = mock.patch.object(web.time, "sleep")
        patch.start()
        self.addCleanup(patch.stop)
        self.cookie = None

    def tearDown(self):
        for s in (self.tv, self.plex, self.jelly, self.panel):
            s.shutdown()
            s.server_close()

    def ask(self, method, path, form=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.panel.server_port, timeout=20)
        if self.cookie:
            headers["Cookie"] = "antenarr=" + self.cookie
        c.request(method, path, None if form is None else urllib.parse.urlencode(form, doseq=True),
                  {k.replace("_", "-"): v for k, v in headers.items()})
        r = c.getresponse()
        r.data = r.read()
        r.text = r.data.decode("utf-8", "replace")
        c.close()
        for secret in KEY.values():
            self.assertNotIn(secret, r.text + str(r.getheaders()))
        return r

    def first(self, password, **form):
        return self.ask("POST", "/start", dict(form, password=password, code=config.setup_code()))

    def other(self, answer=lambda h, *a: h.send({}), **attrs):
        s = start(answer, **attrs)
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        return s

    def login(self):
        r = self.ask("POST", "/login", {"password": PASSWORD})
        self.cookie = r.getheader("Set-Cookie").split(";")[0].partition("=")[2]
        self.token = web.SESSIONS[self.cookie][1]
        return r

    def change(self, **fields):
        cfg = config.load()
        for name, value in fields.items():
            kind, _, field = name.partition("_")
            cfg[kind][field] = value
        config.save(cfg)

    def last_days(self):
        """A guide of three days: the same film twice, and one film from five days ago."""
        day, noon = 86400, datetime.fromtimestamp(self.now).replace(hour=12, minute=0, second=0).timestamp()
        noon -= day if datetime.fromtimestamp(self.now).hour < 5 else 0
        shows = [("Pierwszy Film", 1999, noon - 3 * day), ("Drugi &lt;Film&gt;", 2005, noon - 2 * day),
                 ("Pierwszy Film", 1999, noon - day), ("Dawny brak", 1970, noon - 5 * day), ("Świeży brak", 1971, noon - 3 * day + 9000),
                 ("Jutrzejszy", 2020, noon + day)]
        stamp = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y%m%d%H%M%S +0000")
        self.tv.data = ('<tv><channel id="K0"/><channel id="K1"/><channel id="K2"/>' + "".join(
            f'<programme channel="K0" start="{stamp(t)}" stop="{stamp(t + 7200)}"><title>{n}</title><date>{y}</date>'
            '<category>film</category></programme>' for n, y, t in shows) + "</tv>").encode()

    def row(self, key, **fields):
        cfg = config.load()
        cfg["rows"][key].update(fields)
        config.save(cfg)

    def old_config(self, **plex):
        """Settings saved by the version with two Plex switches and four rows."""
        cfg = config.load()
        cfg["plex"].update(plex)
        cfg["rows"] = {key: {"on": key != "yesterday", "name": f"Mój {key}"} for key in config.ROWS[:4]}
        del cfg["days"]
        config.save(cfg)

    def sent(self, server):
        """Requests changing something on the server since the last check."""
        out = [(m, urllib.parse.urlsplit(p).path) for m, p, _ in server.seen if m != "GET"]
        server.seen.clear()
        return out

    def form(self, **fields):
        base = {"token": self.token, "plex_on": 1, "plex_url": self.plex.url, "plex_lib": "1", "jellyfin_on": 1,
                "jellyfin_url": self.jelly.url, "jellyfin_lib": "lib1", "epg_url": self.tv.url, "channel": ["K0", "K1"],
                "day_start": 5, "interval_min": 5, "days": 3}
        return {k: v for k, v in dict(base, **fields).items() if v is not None}

    def save(self, topic, **fields):
        """The form of one Settings screen, which says what it has."""
        rows = [f"row_{key}" for key in config.ROWS if any(f.startswith(f"row_{key}_") for f in fields)]
        shown = {"tv": ["channels"], "view": [], "collections": rows}.get(topic, [topic])
        return self.ask("POST", f"/settings/{topic}", self.form(**fields, shown=shown))


class EngineTest(Base):
    def test_status_has_card_data(self):
        st = self.engine.run()
        self.assertEqual(st["errors"], [])
        first, second = st["rows"]["now"]
        self.assertEqual(first["posters"], {"plex": "/poster/plex/11?v=170", "jellyfin": "/poster/jellyfin/aa1?v=tag9"})
        self.assertEqual(first["stop"] - first["start"], 7200)
        self.assertEqual((set(second["links"]), second["posters"]), ({"plex"}, {}))
        self.assertEqual([f["title"] for f in st["missing"]], ["Nieobecny"])
        saved = read("status.json").decode()
        self.assertEqual(json.loads(saved)["rows"], st["rows"])
        for secret in KEY.values():
            self.assertNotIn(secret, saved)

    def test_second_run_changes_nothing(self):
        self.engine.run()
        self.plex.seen.clear(), self.jelly.seen.clear()
        self.engine.run()
        self.assertEqual({m for s in (self.plex, self.jelly) for m, _, _ in s.seen}, {"GET"})

    def test_last_days_window(self):
        at = lambda day, hour, minute=0: datetime(2026, 12, day, hour, minute).timestamp()
        film = lambda name, *when: {"title": name, "ch": "K", "start": at(*when), "stop": at(*when) + 5400}
        films = [film("za stary", 24, 4, 59), film("najstarszy", 24, 5), film("środek", 25, 20), film("po północy", 27, 1),
                 film("ostatni", 27, 4, 59), film("dziś", 27, 5), film("jutro", 28, 20)]
        names = lambda days, now=at(27, 12): [f["title"] for f in windows(films, now, 5, days)["recent"]]
        self.assertEqual(names(3), ["ostatni", "po północy", "środek", "najstarszy"])
        self.assertEqual(names(1), ["ostatni", "po północy"])
        self.assertEqual(names(4)[-1], "za stary")
        self.assertEqual(names(1, at(27, 4)), ["środek"])  # before 5:00 it is still yesterday's TV day

    def test_last_days_row(self):
        self.last_days()
        self.engine.run()
        self.assertNotIn("Z ostatnich 3 dni", [c["title"] for c in self.plex.colls.values()])  # off by default
        self.row("recent", on=True)
        st = self.engine.run()
        self.assertEqual(st["errors"], [])
        self.assertEqual([f["title"] for f in st["rows"]["recent"]], ["Pierwszy Film", "Drugi <Film>"])
        coll = next(c for c in self.plex.colls.values() if c["title"] == "Z ostatnich 3 dni")
        self.assertEqual(coll["ids"], ["11", "12"])
        yesterday = datetime.fromtimestamp(st["rows"]["recent"][0]["start"])
        self.assertEqual(coll["summary"].splitlines()[0], f"{yesterday:%d.%m} 12:00  K0: Pierwszy Film")
        self.assertIn("Z ostatnich 3 dni", [c["Name"] for c in self.jelly.colls.values()])
        cfg = config.load()
        cfg["days"] = 1
        config.save(cfg)
        self.engine.run()
        self.assertEqual((coll["title"], coll["ids"]), ("Z ostatniego dnia", ["11"]))

    def test_plex_moves_only_what_is_out_of_place(self):
        server = servers.Plex(config.load()["plex"])
        server.info()
        ids = [str(i) for i in range(1, 51)]
        self.plex.films = [{"ratingKey": i} for i in ids + ["99"]]
        cid = server.sync("1", None, "Rząd", 1, ids, "", lambda c: None)
        shuffled = ids[::7] + [i for i in ids if i not in ids[::7]]
        for want, moves in ((["99"] + ids, 1), (["99"] + ids[1:] + ["1"], 1), (ids[1:] + ["1"], 0),
                            (ids, 1), (ids[::-1], 49), (shuffled, None)):
            self.plex.seen.clear()
            server.sync("1", cid, "Rząd", 1, want, "", lambda c: None)
            self.assertEqual(self.plex.colls[cid]["ids"], want)
            if moves is not None:
                self.assertEqual(sum("/move" in path for _, path, _ in self.plex.seen), moves, want[:3])

    def test_long_jellyfin_row_goes_in_parts(self):
        jelly = servers.Jellyfin(config.load()["jellyfin"])
        jelly.info()
        ids, more = [f"{i:032x}" for i in range(650)], [f"{i:032x}" for i in range(100, 900)]
        self.jelly.films = [{"Id": i} for i in ids + more]
        cid = jelly.sync("lib1", None, "Długi rząd", 1, ids, "", lambda c: None)
        self.assertEqual(self.jelly.colls[cid]["ids"], ids)
        self.assertEqual(jelly.sync("lib1", cid, "Długi rząd", 1, more, "", lambda c: None), cid)
        self.assertEqual(self.jelly.colls[cid]["ids"], more)

    def test_missing_covers_chosen_days(self):
        self.last_days()
        for days, names in ((3, ["Świeży brak"]), (5, ["Dawny brak", "Świeży brak"]), (2, [])):
            cfg = config.load()
            cfg["days"] = days
            config.save(cfg)
            st = self.engine.run()
            self.assertEqual([f["title"] for f in st["missing"] if f["title"] != "Jutrzejszy"], names, days)
            self.assertEqual(st["days"], days)

    def test_old_settings_are_converted(self):
        for home, shared, places in ((True, False, (True, False, True)), (True, True, (True, True, True)),
                                     (False, True, (False, True, True)), (False, False, (False, False, False))):
            self.old_config(home=home, shared=shared)
            cfg = config.load()
            for key in config.ROWS:
                self.assertEqual(tuple(cfg["rows"][key][p] for p in config.PLACES), places, (key, home, shared))
            self.assertEqual({k: (cfg["rows"][k]["on"], cfg["rows"][k]["name"]) for k in config.ROWS},
                             {"now": (True, "Mój now"), "today": (True, "Mój today"), "yesterday": (False, "Mój yesterday"),
                              "two_days_ago": (True, "Mój two_days_ago"), "recent": (False, "")})
            self.assertEqual((cfg["days"], set(cfg["plex"]) & {"home", "shared"}), (3, set()))
            config.save(cfg)
            self.assertEqual(config.load(), cfg)

    def test_update_from_old_version_sends_nothing(self):
        for home, shared in ((True, False), (False, True), (True, True)):
            self.old_config(home=home, shared=shared)
            self.engine.run()
            old = {name: [home, shared] for name in config.load_json("shown.json", {}) if name != "new"}
            config.save_json("shown.json", old)
            by_hand = {cid: "010" for cid in self.plex.hubs}
            self.plex.hubs = dict(by_hand)
            self.sent(self.plex), self.sent(self.jelly)
            self.engine.run()
            self.engine.run()
            self.assertEqual((self.sent(self.plex), self.sent(self.jelly), self.plex.hubs), ([], [], by_hand))

    def test_only_changed_row_goes_to_plex(self):
        self.last_days()
        self.row("today", on=False)
        self.engine.run()
        ids = {c["title"]: cid for cid, c in self.plex.colls.items()}
        self.assertEqual(set(self.plex.hubs.values()), {"101"})
        self.plex.hubs[ids["Przedwczoraj w TV"]] = "000"  # changed by hand in Plex
        self.sent(self.plex)
        self.row("yesterday", own=False, shared=True, recommended=False)
        self.engine.run()
        self.assertEqual(self.sent(self.plex), [("PUT", "/hubs/sections/1/manage/custom.collection.1." + ids["Wczoraj w TV"])])
        self.row("recent", on=True, shared=True)
        self.engine.run()
        new = next(cid for cid, c in self.plex.colls.items() if c["title"] == "Z ostatnich 3 dni")
        self.assertEqual(self.plex.hubs, {ids["Wczoraj w TV"]: "010", ids["Przedwczoraj w TV"]: "000", new: "111"})

    def test_row_without_places_stays_collection(self):
        self.last_days()
        self.row("recent", on=True, own=False, recommended=False)
        self.plex.hubs = {}
        st = self.engine.run()
        self.assertEqual(st["errors"], [])
        new = next(cid for cid, c in self.plex.colls.items() if c["title"] == "Z ostatnich 3 dni")
        self.assertNotIn(new, self.plex.hubs)
        self.sent(self.plex)
        self.engine.run()
        self.assertEqual(self.sent(self.plex), [])

    def test_dry_run_changes_nothing(self):
        self.engine.run(dry=True)
        self.assertEqual({m for s in (self.plex, self.jelly) for m, _, _ in s.seen}, {"GET"})

    def test_server_down_keeps_its_films(self):
        good = self.engine.run()
        self.plex.fail = [("GET", ".", 500)]
        st = self.engine.run()
        self.assertEqual(st["rows"], good["rows"])
        self.assertEqual(st["missing"], good["missing"])
        self.assertEqual(st["errors"], ["Plex: HTTP 500"])
        order = [list(f["links"]) for films in st["rows"].values() for f in films]
        self.assertIn(["plex", "jellyfin"], order)
        self.assertNotIn(["jellyfin", "plex"], order)

    def test_one_broken_library_does_not_stop_others(self):
        self.change(plex_libraries=["7", "1"])
        st = self.engine.run()
        self.assertEqual(len(st["errors"]), 1)
        self.assertIn("plex", st["rows"]["now"][0]["links"])

    def replace_files(self):
        """A file replaced: the film gets a new number on the server, and the old one disappears from collections too."""
        self.plex.films[0].update(ratingKey="21", thumb="/library/metadata/21/thumb/180")
        self.jelly.films[0].update(Id="bb2")
        for server, old in ((self.plex, "11"), (self.jelly, "aa1")):
            for c in server.colls.values():
                c["ids"] = [i for i in c["ids"] if i != old]
            server.seen.clear()

    def downloads(self):
        """How many times the film list was fetched from Plex and from Jellyfin."""
        return (sum(m == "GET" and "/sections/1/all" in p and "Container-Start=0" in p for m, p, _ in self.plex.seen),
                sum("ParentId=lib1" in p and "StartIndex=0" in p for _, p, _ in self.jelly.seen))

    def test_replaced_file_refreshes_library_once(self):
        old = self.engine.run()["rows"]["now"][0]
        self.replace_files()
        st = self.engine.run()
        self.assertEqual((st["errors"], st["failed"], self.downloads()), ([], [], (1, 1)))
        self.assertEqual({tuple(c["ids"]) for c in self.plex.colls.values()}, {("21", "12")})
        self.assertEqual({tuple(c["ids"]) for c in self.jelly.colls.values()}, {("bb2",)})
        film = st["rows"]["now"][0]
        self.assertEqual((film["title"], film["posters"]),
                         (old["title"], {"plex": "/poster/plex/21?v=180", "jellyfin": "/poster/jellyfin/bb2?v=tag9"}))
        self.assertTrue(film["links"]["plex"].endswith("21") and film["links"]["jellyfin"].endswith("bb2"), film["links"])
        self.plex.seen.clear(), self.jelly.seen.clear()
        self.engine.run()
        self.assertEqual((self.downloads(), self.sent(self.plex), self.sent(self.jelly)), ((0, 0), [], []))

    def test_replaced_file_before_first_collection(self):
        self.engine.run(dry=True)
        self.replace_files()
        self.assertEqual((self.engine.run()["errors"], self.downloads()), ([], (1, 1)))
        self.assertEqual([c["ids"] for c in self.plex.colls.values()], [["21", "12"]] * 2)
        self.assertEqual([c["ids"] for c in self.jelly.colls.values()], [["bb2"]] * 2)

    def test_deleted_film_moves_to_missing(self):
        self.engine.run(dry=True)
        del self.plex.films[0], self.jelly.films[0]
        self.jelly.films.append({"Id": "cc3", "Name": "Inny", "ProductionYear": 2001})
        st = self.engine.run()
        self.assertEqual((st["errors"], [f["title"] for f in st["rows"]["now"]]), ([], ["Drugi <Film>"]))
        self.assertEqual([f["title"] for f in st["missing"]], ["Pierwszy Film", "Nieobecny"])

    def test_film_still_gone_changes_nothing(self):
        self.engine.run()
        for server in (self.plex, self.jelly):
            for c in server.colls.values():
                c["ids"] = ["12"]
            server.seen.clear()
        with mock.patch.object(servers.Plex, "present", return_value=set()), \
                mock.patch.object(servers.Jellyfin, "present", return_value=set()):
            st = self.engine.run()
        self.assertEqual((len(st["errors"]), st["failed"], self.downloads()), (2, ["jellyfin", "plex"], (1, 1)))
        self.assertIn("film zniknął z serwera", st["errors"][0])
        self.assertEqual((self.sent(self.plex), self.sent(self.jelly)), ([], []))
        self.assertEqual(self.engine.run()["errors"], [])

    def test_which_films_are_present(self):
        for kind, films in (("plex", ["11", "12"]), ("jellyfin", ["aa1"])):
            server = servers.KINDS[kind](config.load()[kind])
            self.assertEqual((server.present(films + ["77"]), server.present(["77"])), (set(films), set()))
            server.check(films)
            server.check([])
            with self.assertRaises(servers.Gone):
                server.check(films * 100 + ["77"])
        self.plex.fail = [("GET", ".", 500)]
        with self.assertRaises(urllib.error.HTTPError):
            servers.Plex(config.load()["plex"]).present(["11"])

    def test_outdated_programme_keeps_status(self):
        good = self.engine.run()
        config.save_json("epg.json", {})
        self.tv.data = programme(self.now - 9 * 86400)
        st = self.engine.run()
        self.assertEqual((st["rows"], st["at"]), (good["rows"], good["at"]))
        self.assertIn("nieaktualny", st["errors"][0])

    def test_unfinished_collections_are_not_left_behind(self):
        self.plex.fail = [("PUT", "label", 500)]
        self.jelly.fail = [("POST", "^/Items/", 500)]
        for _ in range(3):
            self.engine.run()
        self.assertEqual((self.plex.colls, self.jelly.colls), ({}, {}))
        self.plex.fail = self.jelly.fail = []
        self.engine.run()
        self.assertEqual((len(self.plex.colls), len(self.jelly.colls)), (2, 2))

    def test_late_error_does_not_duplicate(self):
        self.plex.fail = [("PUT", "summary", 500)]
        for _ in range(3):
            self.engine.run()
        self.assertEqual(len(self.plex.colls), 1)

    def test_show_is_retried(self):
        self.plex.fail = [("POST", "/manage", 500)]
        self.engine.run()
        self.assertEqual(self.plex.hubs, {})
        self.plex.fail = []
        self.engine.run()
        self.assertEqual(set(self.plex.hubs), set(self.plex.colls))

    def test_failed_cleanup_is_retried(self):
        self.engine.run()
        self.change(plex_on=False)
        self.plex.fail = [("DELETE", ".", 500)]
        self.engine.run()
        self.assertTrue(self.plex.colls)
        self.plex.fail = []
        self.engine.run()
        self.assertEqual(self.plex.colls, {})
        self.assertTrue(self.jelly.colls)

    def test_foreign_collection_is_never_touched(self):
        self.engine.run()
        for c in list(self.plex.colls.values()):
            c["Label"] = [{"tag": "cudza"}]
        foreign = json.dumps(self.plex.colls, sort_keys=True)
        self.change(plex_on=False)
        self.engine.run()
        self.assertEqual(json.dumps(self.plex.colls, sort_keys=True), foreign)

    def test_token_does_not_follow_redirect(self):
        other = start(lambda h, *a: h.send({}))
        self.addCleanup(other.server_close)
        self.addCleanup(other.shutdown)
        self.plex.redirect = other.url.replace("127.0.0.1", "localhost")
        st = self.engine.run()
        self.assertEqual(other.seen, [])
        self.assertIn("przekierowuje", st["errors"][0])

    def test_damaged_state_stops_instead_of_duplicating(self):
        self.engine.run()
        count = len(self.plex.colls)
        open(config.path("state.json"), "w").close()
        self.assertRaises(RuntimeError, self.engine.run)
        self.assertEqual(len(self.plex.colls), count)

    def test_loop_survives_damaged_config(self):
        open(config.path("config.json"), "w").close()
        t = threading.Thread(target=self.engine.loop, daemon=True)
        with self.assertLogs("antenarr"):
            t.start()
            SLEEP(0.3)
        self.assertTrue(t.is_alive())
        self.assertIn("config.json", self.engine.status["errors"][0])


class PosterTest(Base):
    """The pictures of our collections."""

    def cid(self, server, key):
        return config.load_json("state.json", {})[{self.plex: "plex", self.jelly: "jellyfin"}[server]][
            "1" if server is self.plex else "lib1"][key]

    def shown(self, server, key):
        kind, data = server.pictures[self.cid(server, key)]
        files = {art.read(os.path.join(art.HERE, art.name(k, d))): art.name(k, d) for k in config.ROWS for d in range(1, 8)}
        return files.get(data, data)

    def uploads(self):
        return [p for s in (self.plex, self.jelly) for m, p in self.sent(s) if m == "POST" and ("posters" in p or "Images" in p)]

    def test_every_row_gets_its_drawing(self):
        self.last_days()
        self.row("recent", on=True)
        self.assertEqual(self.engine.run()["errors"], [])
        both = {"yesterday": "poster-yesterday-on-tv.png", "recent": "poster-last-3-days-on-tv.png"}
        for server, rows in ((self.plex, dict(both, two_days_ago="poster-two-days-ago-on-tv.png")), (self.jelly, both)):
            self.assertEqual({key: self.shown(server, key) for key in rows}, rows)
        self.uploads()
        self.engine.run()
        self.assertEqual(self.uploads(), [])

    def test_all_drawings_are_there(self):
        for key in config.ROWS:
            for days in range(1, 8):
                self.assertEqual(art.read(os.path.join(art.HERE, art.name(key, days)))[:4], b"\x89PNG")
        self.assertEqual(art.name("recent", 1), "poster-last-1-day-on-tv.png")

    def test_last_days_poster_follows_the_setting(self):
        self.last_days()
        self.row("recent", on=True)
        self.engine.run()
        for days, expected in ((5, "poster-last-5-days-on-tv.png"), (1, "poster-last-1-day-on-tv.png"),
                               (4, "poster-last-4-days-on-tv.png")):
            cfg = config.load()
            cfg["days"] = days
            config.save(cfg)
            self.engine.run()
            self.assertEqual((self.shown(self.plex, "recent"), self.shown(self.jelly, "recent")), (expected, expected))

    def test_chosen_picture_stays(self):
        self.engine.run()
        for server in (self.plex, self.jelly):
            choose(server, self.cid(server, "now"), b"own " + PNG)
        self.uploads()
        self.engine.run()
        os.remove(config.path("art.json"))  # even when we forgot what we did
        self.engine.run()
        self.assertEqual(self.uploads(), [])
        self.assertEqual((self.shown(self.plex, "now"), self.shown(self.jelly, "now")), (b"own " + PNG,) * 2)

    def test_drawing_comes_back_with_the_row(self):
        self.engine.run()
        before = self.cid(self.plex, "now")
        self.row("now", on=False)
        self.engine.run()
        self.row("now", on=True)
        self.engine.run()
        self.assertNotEqual(self.cid(self.plex, "now"), before)
        for server in (self.plex, self.jelly):
            self.assertEqual(self.shown(server, "now"), "poster-now-on-tv.png")
        self.assertNotIn(f"plex:{before}", config.load_json("art.json", {}))

    def test_chosen_picture_comes_back_with_the_row(self):
        self.engine.run()
        for server in (self.plex, self.jelly):
            choose(server, self.cid(server, "now"), JPEG, "image/jpeg")
        for _ in range(2):  # also the second time, when the picture was put back by us
            self.row("now", on=False)
            self.engine.run()
            self.row("now", on=True)
            self.engine.run()
            for server in (self.plex, self.jelly):
                self.assertEqual(server.pictures[self.cid(server, "now")], ("image/jpeg", JPEG))
        self.row("now", on=False)  # and when the library is unticked
        cfg = config.load()
        cfg["plex"]["libraries"], cfg["jellyfin"]["libraries"] = [], []
        config.save(cfg)
        self.engine.run()
        self.row("now", on=True)
        cfg = config.load()
        cfg["plex"]["libraries"], cfg["jellyfin"]["libraries"] = ["1"], ["lib1"]
        config.save(cfg)
        self.engine.run()
        for server in (self.plex, self.jelly):
            self.assertEqual(server.pictures[self.cid(server, "now")], ("image/jpeg", JPEG))

    def test_back_to_automatic_is_left_alone(self):
        self.engine.run()
        del self.plex.pictures[self.cid(self.plex, "now")]  # the collage chosen again in Plex
        self.uploads()
        self.engine.run()
        self.assertEqual(self.uploads(), [])
        self.assertNotIn(self.cid(self.plex, "now"), self.plex.pictures)

    def test_picture_failure_does_not_stop_the_rows(self):
        self.plex.fail.append(("POST", "/posters", 500))
        with self.assertLogs("antenarr", "WARNING"):
            self.assertEqual(self.engine.run()["errors"], [])
        self.assertEqual((len(self.plex.colls), self.plex.pictures), (2, {}))
        self.plex.fail.clear()
        self.engine.run()
        self.assertEqual(self.shown(self.plex, "now"), "poster-now-on-tv.png")


class LogoTest(Base):
    def setUp(self):
        super().setUp()
        self.files = {"/logo/A+1.png": PNG}
        self.icons(K0="http://127.0.0.1/logo/A+1.png")
        self.asked = []

        def answer(h, path, q, body):
            if path == "/tv.xml":
                return h.send(h.server.data, "application/xml")
            self.asked.append(path)
            found = self.files.get(path, 404)
            if callable(found):
                return found(h)
            h.send(found, "text/html") if isinstance(found, bytes) else h.send(b"", status=found)
        self.tv.answer = answer

    def icons(self, **urls):
        tags = "".join(f'<channel id="{ch}"><display-name>{ch}</display-name><icon src="{url}"/></channel>' for ch, url in urls.items())
        rest = "".join(f'<channel id="{ch}"/>' for ch in ("K0", "K1", "K2") if ch not in urls)
        text = programme(self.now).decode()
        self.tv.data = (text[:4] + tags + rest + text[text.index("<programme"):]).encode()
        for name in ("epg.json", "epg.gz", "icons.json"):
            if os.path.exists(config.path(name)):
                os.remove(config.path(name))

    def stored(self):
        return sorted(n for n in os.listdir(config.STATE_DIR) if n.startswith("logo-"))

    def test_logo_when_the_identifier_is_a_code(self):
        self.tv.data = self.tv.data.replace(b"<display-name>K0</display-name>", b"<display-name>Kino</display-name>")
        self.assertEqual(self.engine.run()["errors"], [])
        name = config.load_json("logos.json", {})["Kino"]
        self.login()
        self.assertIn(f'<img class="logo" src="/logo/{name}" alt="" title="Kino" loading="lazy"', self.ask("GET", "/").text)

    def test_logo_on_cards(self):
        self.assertEqual(self.engine.run()["errors"], [])
        name = config.load_json("logos.json", {})["K0"]
        self.assertEqual(self.ask("GET", "/logo/" + name).status, 401)
        self.login()
        r = self.ask("GET", "/logo/" + name)
        self.assertEqual((r.status, r.getheader("Content-Type"), r.data), (200, "image/png", PNG))
        page = self.ask("GET", "/").text
        now = page.partition('id="now"')[2].partition("</section>")[0]
        self.assertIn(f'<img class="logo" src="/logo/{name}" alt="" title="K0" loading="lazy" data-mark="K0">K0</div>', now)
        self.assertIn('<span class="chanmark" aria-hidden="true">K1</span>K1</div>', now)  # without a logo the circle stays
        self.assertIn('loading="lazy">1999<span class="cn"> · K0</span></p>', page)
        self.assertIn("<p>2005 · K1</p>", page)
        for path in ("/logo/", "/logo/" + "0" * 20, "/logo/../config.json", "/logo/%2e%2e/config.json", "/logo/" + name + "/x"):
            self.assertEqual(self.ask("GET", path).status, 404, path)

    def test_downloaded_once_and_cleaned(self):
        self.engine.run()
        self.engine.run()
        self.assertEqual((self.asked, len(self.stored())), (["/logo/A+1.png"], 1))
        file = config.path(self.stored()[0])
        os.utime(file, (1, 1))  # an old logo is refreshed, and when that fails, it stays
        self.files.clear()
        self.engine.run()
        self.engine.run()
        self.assertEqual((len(self.asked), len(self.stored())), (2, 1))
        cfg = config.load()
        cfg["channels"] = ["K1"]
        config.save(cfg)
        self.engine.run()
        self.assertEqual((self.stored(), config.load_json("logos.json", {})), ([], {}))

    def test_bad_logo_is_rejected(self):
        big = PNG + b"x" * logos.MAX_LOGO
        for bad in (b"<svg xmlns='http://www.w3.org/2000/svg'><script/></svg>", b"<html>", b"", big, 404, 500):
            logos.FAILED.clear()
            self.files["/logo/A+1.png"] = bad
            st = self.engine.run()
            self.assertEqual((st["errors"], self.stored()), ([], []), str(bad)[:30])
        self.engine.run()  # no retries for a few hours
        self.assertEqual(len(self.asked), 6)

    def test_logo_only_from_programme_server(self):
        other = start(lambda h, *a: h.send(PNG, "image/png"))
        self.addCleanup(other.server_close)
        self.addCleanup(other.shutdown)
        self.files["/logo/A+1.png"] = lambda h: h.send(b"", status=302, Location=other.url.replace("127.0.0.1", "localhost") + "/x")
        self.engine.run()
        self.assertEqual((other.seen, self.stored()), ([], []))
        home = "https://epg.ovh/plar.gz"
        self.assertEqual(logos.address("http://epg.ovh/logo/TVP+1.png", home), "https://epg.ovh/logo/TVP+1.png")
        self.assertEqual(logos.address("http://www.epg.ovh:81/logo/a%c5%82 ł.png", home), "https://epg.ovh/logo/a%c5%82%20%C5%82.png")
        for bad in ("http://192.0.2.1/x.png", "http://epg.ovh@192.0.2.1/x.png", "http://epg.ovh.zly.example/x.png", "file:///etc/passwd",
                    "//epg.ovh/x.png", "/logo/x.png", "http://[zly/x.png", ""):
            self.assertIsNone(logos.address(bad, home), bad)

    def test_site_down_is_asked_once(self):
        self.icons(K0="http://127.0.0.1/a.png", K1="http://127.0.0.1/b.png", K2="http://127.0.0.1/c.png")
        self.files.update({"/a.png": PNG, "/b.png": PNG, "/c.png": PNG})
        with mock.patch.object(logos, "fetch", side_effect=TimeoutError()) as fetch:
            self.assertEqual(self.engine.run()["errors"], [])
            self.assertEqual(fetch.call_count, 1)
        self.engine.run()
        self.assertEqual(len(self.stored()), 3)

    def test_dry_run_downloads_nothing(self):
        self.engine.run(dry=True)
        self.assertEqual((self.asked, self.stored()), ([], []))


class EpgTest(Base):
    def test_truncated_file_is_rejected(self):
        epg.download(self.tv.url)
        good = read("epg.gz")
        config.save_json("epg.json", {})
        self.tv.data = gzip.compress(programme(self.now) + b" " * 50000 + os.urandom(50000))[:-3000]
        self.assertRaises(Exception, epg.download, self.tv.url)
        self.assertEqual(read("epg.gz"), good)

    def test_broken_entry_is_skipped(self):
        self.tv.data = programme(self.now, '<programme channel="K0"><title>x</title><category>film</category></programme>'
                                 '<programme channel="K0" start="zle" stop="zle"><category>film</category></programme>')
        epg.download(self.tv.url)
        self.assertEqual(len(epg.films(["K0", "K1", "K2"])), 3)
        self.assertEqual(epg._stamp("20260101000000"), epg._stamp("20260101010000 +0100"))

    def test_guide_packed_with_gzip_xz_or_zip(self):
        guide = programme(self.now)
        zipped = io.BytesIO()
        with zipfile.ZipFile(zipped, "w", zipfile.ZIP_DEFLATED) as packed:
            packed.writestr("readme.txt", "not the guide")
            packed.writestr("tv.xml", guide)
        for data in (guide, gzip.compress(guide), lzma.compress(guide), zipped.getvalue()):
            config.save_json("epg.json", {})
            config.save_json("films.json", {})
            config.save_json("channels.json", {})
            self.tv.data = data
            self.assertTrue(epg.download(self.tv.url), data[:4])
            self.assertEqual(epg.channels(), ["K0", "K1", "K2"])
            self.assertEqual(len(epg.films(["K0", "K1", "K2"])), 3, data[:4])

    def test_channel_names_when_the_identifier_is_a_code(self):
        channel = lambda ident, name: f'<channel id="{ident}"><display-name>{name}</display-name></channel>'
        self.tv.data = programme(self.now).replace(b'<channel id="K0"/><channel id="K1"/><channel id="K2"/>', (
            channel("K0", "Das Erste") + channel("K1", "Cine") + channel("K2", "Cine") + channel("TVP 1", "TVP 1 HD")).encode())
        self.engine.run()
        self.assertEqual(list(epg.names().items()), [("K1", "Cine"), ("K2", "Cine"), ("K0", "Das Erste"), ("TVP 1", "TVP 1")])
        self.assertEqual([f["ch"] for f in epg.films(["K0", "K1", "K2"])], ["Das Erste", "Cine", "Cine"])
        self.assertEqual(epg.shown(["K0", "K9"]), ["Das Erste", "K9"])
        self.login()
        page = self.ask("GET", "/settings/tv").text
        self.assertIn('value="K0" checked><span title="Das Erste">', page)
        self.assertIn('value="K1" checked><span title="Cine (K1)">', page)
        self.assertIn("Das Erste", self.ask("GET", "/").text)

    def test_guide_without_film_categories(self):
        self.tv.data = programme(self.now).replace(b"<category>film</category>", b"")
        self.assertIn("kategorii", self.engine.run()["errors"][0])
        self.assertEqual(self.plex.colls, {})

    def test_channels_missing_from_the_guide_are_reported(self):
        self.tv.data = programme(self.now).replace(b'<channel id="K1"/><channel id="K2"/>', b'<channel id="Nowy"/>')
        url = config.load()["epg_url"]
        self.assertEqual(epg.missing(url, ["K0", "K1"]), [])  # nothing downloaded yet
        self.assertEqual(self.engine.run()["errors"], [])  # ones the guide never had are skipped quietly
        self.assertEqual(epg.missing(url, ["K0", "K1"]), ["K1"])
        self.assertEqual(epg.missing(url + "?other", ["K1"]), [])
        self.assertEqual(config.load()["channels"], ["K0", "K1", "K2"])  # they stay ticked
        self.login()
        page = self.ask("GET", "/settings/tv").text
        self.assertIn("2 zaznaczonych kanałów nie ma w tym programie TV, więc są pomijane: K1, K2.", page)
        self.assertIn('value="K1" checked', page)
        self.tv.data = self.tv.data.replace(b'<channel id="K0"/>', b"")
        config.save_json("epg.json", {})  # due for a new download
        self.assertIn("1 wybrany kanał zniknął z programu TV: K0.", " ".join(self.engine.run()["errors"]))

    def test_films_in_foreign_guides(self):
        def entry(title, category, more="", lang="de", date="2019", director=True):
            credits = "<credits><director>Anna Nowak</director></credits>" if director else ""
            return (f'<programme channel="K0" start="20260101200000 +0000" stop="20260101220000 +0000"><title>{title}</title>'
                    f'<category lang="{lang}">{category}</category>{credits}<date>{date}</date>{more}</programme>')

        number = '<episode-num system="{}">{}</episode-num>'.format
        films = [entry("genre only, German", "Komödie"), entry("genre only, French", "Drame", lang="fr"),
                 entry("French word", "Cinéma", lang="fr", director=False),
                 entry("Film: prefix and year (2005)", "Spielfilm", date=""),
                 entry("broadcast date instead of the year (1974)", "Movie", date="20260101", lang="en"),
                 entry("unknown date", "Movie", date="19700101000000", lang="en"),
                 entry("film in two parts", "film", number("onscreen", "E1/2")),
                 entry("part without a season", "movie", number("xmltv_ns", " . 0/2 . "), lang="en")]
        other = [entry("French series", "Série dramatique", lang="fr"), entry("erotic", "Erotikfilm"),
                 entry("German series", "Westernserie"), entry("episode", "Drama", number("xmltv_ns", " . 11 . ")),
                 entry("episode with a name", "Krimi", "<sub-title>Folge</sub-title>"),
                 entry("season", "Movie", number("xmltv_ns", "1 . 2 . "), lang="en"),
                 entry("season on screen", "Film", number("onscreen", "S2 E3"), lang="en"),
                 entry("genre only, no director", "Drama", director=False), entry("genre only, no year", "Drama", date=""),
                 entry("genre only, English", "Drama", lang="en"), entry("about cinema", "Culture Cinéma", lang="fr"),
                 entry("documentary", "Film documentaire", lang="fr"),
                 entry("Infomercials", "Entertainment | Movie", lang="en"), entry("Teleshopping", "Spielfilm")]
        self.tv.data = f'<tv><channel id="K0"/>{"".join(films + other)}</tv>'.encode()
        epg.download(self.tv.url)
        self.assertEqual([(f["title"], f["year"]) for f in epg.films(["K0"])], [
            ("genre only, German", 2019), ("genre only, French", 2019), ("French word", 2019), ("prefix and year", 2005),
            ("broadcast date instead of the year", 1974), ("unknown date", None), ("film in two parts", 2019),
            ("part without a season", 2019)])


class SettingsScreensTest(Base):
    """One screen per topic, each saving only what it has."""

    def setUp(self):
        super().setUp()
        cfg = config.load()
        cfg.update(day_start=7, interval_min=9, days=6, theme="turquoise", channels=["K2", "K0"])
        cfg["home"]["tiles"] = False
        cfg["rows"]["today"] = {"on": True, "name": "Moje", "own": True, "shared": False, "recommended": True}
        cfg["radarr"].update(on=True, url="http://127.0.0.1:9", key=KEY["radarr"], profile=4, folder="/filmy", search=True)
        cfg["enigma2"].update(url="127.0.0.1:9", login="root", password="haslo")
        config.save(cfg)
        self.login()
        self.before = config.load()

    def test_a_bare_request_changes_nothing(self):
        stray = {"plex_on": "", "radarr_on": "", "enigma2_clear": 1, "home": "today", "gone": "drop", "lacked": "K0"}
        for topic in prefs.SAVERS:
            for fields in ({}, stray):
                r = self.ask("POST", f"/settings/{topic}", dict(fields, token=self.token))
                self.assertEqual(r.status, 303, topic)
                self.assertEqual(config.load(), self.before, (topic, fields))

    def test_a_screen_leaves_the_others_alone(self):
        for topic, group, fields in (
                ("plex", "plex", {"plex_url": self.plex.url}), ("jellyfin", "jellyfin", {"jellyfin_url": self.jelly.url}),
                ("radarr", "radarr", {"radarr_url": "http://127.0.0.1:9"}), ("decoder", "enigma2", {"enigma2_url": "127.0.0.1:7"}),
                ("view", "theme", {"theme": "default"}), ("collections", "days", {"days": 2}),
                ("tv", "interval_min", {"interval_min": 30, "shown": ""})):
            config.save(self.before)
            form = dict({"token": self.token, "shown": topic}, **fields)
            if topic == "decoder":
                form.update(enigma2_login="root", enigma2_password="nowe")
            self.assertEqual(self.ask("POST", f"/settings/{topic}", form).status, 303, topic)
            after = config.load()
            self.assertNotEqual(after[group], self.before[group], topic)
            self.assertEqual({k: v for k, v in after.items() if k != group},
                             {k: v for k, v in self.before.items() if k != group}, topic)

    def test_the_old_form_saves_nothing(self):
        """A page left open since before the update posts everything at once, without what the screens say."""
        r = self.ask("POST", "/settings", self.form(plex_on=None, jellyfin_lib=None, interval_min=99, channel=["K1"]))
        self.assertIn("nic nie zostało zapisane", r.text)
        self.assertEqual(config.load(), self.before)

    def test_emptied_numbers_stay(self):
        self.assertEqual(self.save("tv", day_start="", interval_min="", channel=["K2", "K0"],
                                   epg_url=self.before["epg_url"]).status, 303)
        self.assertEqual(self.save("collections", days="").status, 303)
        self.assertEqual(config.load(), self.before)

    def test_the_lists_ask_no_server(self):
        self.engine.run()
        self.plex.seen.clear(), self.jelly.seen.clear()
        menu = self.ask("GET", "/settings").text
        for topic in prefs.TOPICS:
            self.assertIn(f'<a class="tlink" href="/settings/{topic}">', menu)
        self.assertIn("Radarr: brak połączenia", menu)
        devices = self.ask("GET", "/settings/connections").text
        for key in prefs.DEVICES:
            self.assertIn(f'<a class="tlink" href="/settings/{key}">', devices)
        self.assertEqual((self.plex.seen, self.jelly.seen), ([], []))
        self.assertIn('href="/setup"', menu)

    def test_screens(self):
        for topic in prefs.SCREENS:
            page = self.ask("GET", f"/settings/{topic}").text
            up = "/settings/connections" if topic in prefs.DEVICES else "/settings"
            self.assertIn(f'<p class="back"><a href="{up}">', page, topic)
            self.assertEqual('<div class="savebar">' in page, topic in prefs.SAVERS, topic)
            self.assertNotIn("haslo", page)
        self.assertIn("Zniknie tylko w Antenarr", self.ask("GET", "/settings/view").text)
        self.assertIn("Wyłączenie rzędu usuwa jego kolekcję", self.ask("GET", "/settings/collections").text)
        self.assertIn("Zapisano.", self.ask("GET", "/settings/view?saved=1").text)
        for path in ("/settings/nic", "/settings/tv/x", "/settings/"):
            self.assertIn(self.ask("GET", path).status, (200, 404) if path == "/settings/" else (404,), path)
        self.assertEqual(self.ask("POST", "/settings/nic", {"token": self.token}).getheader("Location"), "/")
        self.assertEqual(config.load(), self.before)

    def test_the_way_on_after_saving(self):
        for then, location in (("/settings/tv", "/settings/tv"), ("/settings#x", "/settings#x"), ("/", "/"),
                               ("//zla.example", "/settings/view?saved=1"), ("http://zla.example", "/settings/view?saved=1"),
                               ("/settings\r\nSet-Cookie: a=b", "/settings/view?saved=1")):
            r = self.ask("POST", "/settings/view", {"token": self.token, "then": then})
            self.assertEqual(r.getheader("Location"), location, then)


class PanelTest(Base):
    def test_everything_needs_login(self):
        self.engine.run()
        for path in ("/", "/missing", "/settings"):
            r = self.ask("GET", path)
            self.assertIn('action="/login"', r.text)
            self.assertNotIn("Pierwszy", r.text)
        self.assertEqual(self.ask("GET", "/poster/plex/11").status, 401)

    def test_footer_links_the_source_on_every_page(self):
        link = '<a href="https://github.com/kri100f86/antenarr" target="_blank" rel="noopener noreferrer">'
        for language, text in (("pl", "Kod źródłowy na GitHubie"), ("en", "Source code on GitHub")):
            cfg = config.load()
            cfg["language"] = language
            config.save(cfg)
            self.cookie = None
            self.assertIn(link + text, self.ask("GET", "/").text)  # the sign-in page
            self.login()
            for path in ("/", "/missing", "/settings"):
                self.assertEqual(self.ask("GET", path).text.count(link + text), 1, path)

    def test_views(self):
        self.engine.run()
        self.login()
        r = self.ask("GET", "/")
        self.assertIn("Drugi &lt;Film&gt;", r.text)
        self.assertNotIn("<Film>", r.text)
        self.assertIn("Nieobecny", self.ask("GET", "/missing").text)
        self.assertIn("Połączono · Testowy", self.ask("GET", "/settings/plex").text)
        self.assertEqual(self.ask("GET", "/nie-ma").status, 404)

    def test_cards(self):
        self.engine.run()
        self.login()
        r = self.ask("GET", "/").text
        self.assertIn('src="/poster/plex/11?v=170" data-next="/poster/jellyfin/aa1?v=tag9"', r)
        self.assertIn('data-start="%d" data-stop="%d"' % (int(self.now) - 1800, int(self.now) + 5400), r)
        self.assertIn('aria-valuenow="25"', r)
        self.assertRegex(r, "<em>jeszcze 1 h (29|30) min</em>")
        self.assertRegex(r, r'href="/missing"><i>.*?<b>1</b><span>Brakuje')
        self.assertIn('<span class="count">1</span>', r)
        self.assertIn('tiles n5', r)

    def test_time_left(self):
        f = {"start": 1000, "stop": 1000 + 7200}
        for now, text in ((1000 - 61, "za 2 min"), (1000, "jeszcze 2 h"), (4541, "jeszcze 1 h 1 min"), (8199, "jeszcze 1 min"),
                          (8200, "już po filmie")):
            self.assertEqual(web.left(f, now), text)
        self.assertEqual([web.films_count(n) for n in (1, 2, 5, 12, 22, 0)],
                         ["1 film", "2 filmy", "5 filmów", "12 filmów", "22 filmy", "0 filmów"])
        self.assertEqual([web.initials(c) for c in ("TVP 1", "Kino Polska", "TVN", "TVN 7", "+")], ["TV1", "KP", "TVN", "TV7", "TV"])

    def test_disabled_row_is_hidden(self):
        self.engine.run()
        self.login()
        self.assertIn('id="yesterday"', self.ask("GET", "/").text)
        cfg = config.load()
        cfg["rows"]["yesterday"]["on"] = False
        config.save(cfg)
        r = self.ask("GET", "/").text
        self.assertNotIn('yesterday"', r)
        self.assertIn("tiles n4", r)

    def test_last_days_in_panel(self):
        EngineTest.last_days(self)
        self.row("recent", on=True)
        self.engine.run()
        self.login()
        r = self.ask("GET", "/").text
        self.assertIn("tiles n6", r)
        self.assertRegex(r, r'href="#recent"><i>.*?<b>2</b><span>Ostatnie 3 dni')
        card = r.partition('id="recent"')[2]
        self.assertIn("Z ostatnich 3 dni", card)
        self.assertRegex(card, r'class="badge">\d\d\.\d\d</span>')
        self.assertIn("<p>12:00 · K0 · 1999</p>", card)
        self.assertIn("Filmy z ostatnich 3 dni i nadchodzące", self.ask("GET", "/missing").text)

    def test_row_settings_form(self):
        self.login()
        for n, name, stored, shown in ((5, "Z ostatnich 3 dni", "", "Z ostatnich 5 dni"), (1, "", "", "Z ostatniego dnia"),
                                       (99, "Moje filmy", "Moje filmy", "Moje filmy"), (0, "Z ostatnich 7 dni", "", "Z ostatniego dnia")):
            self.save("collections", days=n, row_recent_on=1, row_recent_name=name, row_recent_shared=1,
                      row_today_own=1, row_today_name="")
            cfg = config.load()
            self.assertEqual((cfg["days"], cfg["rows"]["recent"]["name"], config.row_name(cfg, "recent")),
                             (min(7, max(1, n)), stored, shown))
            self.assertIn(f'value="{shown}"', self.ask("GET", "/settings/collections").text)
        self.assertEqual(cfg["rows"]["recent"], {"on": True, "name": "", "own": False, "shared": True, "recommended": False})
        self.assertEqual(cfg["rows"]["today"], {"on": False, "name": "", "own": True, "shared": False, "recommended": False})
        self.assertIn('class="err"', self.save("collections", days="x").text)

    def test_server_state_in_menu(self):
        self.login()
        state = lambda: re.findall(r'class="srv (.*?)".*?</span>\w+<span>(.*?)<', self.ask("GET", "/missing").text)
        self.assertEqual(state(), [("plex off", "jeszcze nie sprawdzony"), ("jf off", "jeszcze nie sprawdzony")])
        self.assertIn("Jeszcze nie sprawdzono", self.ask("GET", "/missing").text)
        self.plex.fail = [("GET", ".", 500)]
        self.engine.run()
        self.assertEqual(state(), [("plex bad", "błąd"), ("jf", "połączony")])
        self.change(plex_url="", plex_key="", jellyfin_on=False)
        self.assertEqual(state(), [("plex off", "nie podłączony"), ("jf off", "wyłączony")])
        self.assertIn("Nie podłączono serwera", self.ask("GET", "/").text)

    def test_running_update_refreshes_page(self):
        self.engine.run()
        self.login()
        self.assertNotIn('http-equiv="refresh"', self.ask("GET", "/").text)
        with self.engine.lock:
            r = self.ask("GET", "/").text
        self.assertIn('http-equiv="refresh"', r)
        self.assertIn("Trwa aktualizacja", r)

    def test_icons_before_login(self):
        for path, size in (("/icon-64.png", 64), ("/icon-180.png", 180), ("/icon-192.png", 192), ("/icon-512.png", 512), ("/favicon.ico", 64)):
            r = self.ask("GET", path)
            self.assertEqual((r.status, r.getheader("Content-Type"), r.data[:4]), (200, "image/png", b"\x89PNG"))
            self.assertEqual(int.from_bytes(r.data[16:20], "big"), size)

    def test_add_to_phone_screen(self):
        page = self.ask("GET", "/")  # before signing in
        self.assertIn("<title>Logowanie · Antenarr</title>", page.text)
        for text in ('rel="manifest" href="/manifest.webmanifest"', 'name="apple-mobile-web-app-title" content="Antenarr"',
                     'name="application-name" content="Antenarr"', 'href="/icon-180.png?v=default"'):
            self.assertIn(text, page.text)
        self.assertIn("manifest-src 'self'", page.getheader("Content-Security-Policy"))
        r = self.ask("GET", "/manifest.webmanifest")
        self.assertEqual((r.status, r.getheader("Content-Type")), (200, "application/manifest+json"))
        found = json.loads(r.data)
        self.assertEqual((found["name"], found["short_name"], found["display"], found["start_url"]), ("Antenarr", "Antenarr", "standalone", "/"))
        self.assertEqual([i["sizes"] for i in found["icons"]], ["192x192", "512x512"])
        for i in found["icons"]:
            self.assertEqual(self.ask("GET", i["src"]).status, 200)

    def test_look(self):
        """Orange is the default, also for settings saved before there was a choice; turquoise stays as the second look."""
        cfg = config.load()
        del cfg["theme"]  # saved by an earlier version
        config.save_json("config.json", cfg)
        self.assertEqual(config.load()["theme"], "default")
        page = self.ask("GET", "/").text  # the sign-in screen
        self.assertIn('<html lang="pl">', page)
        self.assertIn("--a:#ff3e00", page)
        orange = self.ask("GET", "/icon-64.png").data
        self.login()
        settings = self.ask("GET", "/settings/view").text
        for text in ('<select name="theme">', '<option value="default" selected>Domyślny</option>', '<option value="turquoise">Turkusowy</option>'):
            self.assertIn(text, settings)
        cfg = config.load()
        for theme in ("turquoise", "pink"):  # an unknown value changes nothing
            r = self.save("view", theme=theme)
            self.assertEqual((r.status, config.load()["theme"]), (303, "turquoise"))
        page = self.ask("GET", "/settings/view").text
        for text in ('<html lang="pl" data-theme="turquoise">', 'href="/icon-180.png?v=turquoise"', 'src="/icon-512.png?v=turquoise"'):
            self.assertIn(text, page)
        self.assertNotEqual(self.ask("GET", "/icon-64.png?v=turquoise").data, orange)
        for icon in json.loads(self.ask("GET", "/manifest.webmanifest").data)["icons"]:
            self.assertTrue(icon["src"].endswith("?v=turquoise"))
            self.assertEqual(self.ask("GET", icon["src"]).data[:4], b"\x89PNG")

    def test_new_name_everywhere(self):
        self.login()
        for path in ("/", "/program", "/missing", "/mine", "/settings", "/nic"):
            text = self.ask("GET", path).text
            self.assertIn(" · Antenarr</title>", text)
        self.assertEqual(servers.LABEL, "antenarr")

    def test_settings_keep_values(self):
        """Saving an untouched screen does not change the settings."""
        cfg = config.load()
        cfg.update(day_start=7, interval_min=9, days=6, theme="turquoise", channels=["K2", "K0"])
        cfg["home"]["tiles"] = False
        cfg["rows"]["today"] = {"on": False, "name": "Moje", "own": True, "shared": False, "recommended": True}
        cfg["radarr"].update(on=True, url="http://127.0.0.1:9", key=KEY["radarr"], profile=4, folder="/filmy", search=True)
        cfg["enigma2"].update(url="127.0.0.1:9", login="root", password="haslo")
        config.save(cfg)
        self.login()
        before = config.load()
        for topic in prefs.SAVERS:
            page = self.ask("GET", f"/settings/{topic}").text
            text = page.partition(f'action="/settings/{topic}"')[2].partition("</form>")[0]
            form = {}
            for tag in re.findall(r"<input ([^>]*)>", text):
                a = dict(re.findall(r'(\w+)="([^"]*)"', tag))
                if "name" in a and (a.get("type") not in ("checkbox", "radio") or re.search(r" checked(?![^ ])", tag)):
                    if " disabled" not in tag and a.get("value", ""):
                        form.setdefault(a["name"], []).append(a.get("value", ""))
            for name, options in re.findall(r'<select name="(\w+)"[^>]*>(.*?)</select>', text, re.S):
                form[name] = re.findall(r'<option value="([^"]*)" selected', options)[:1]
            r = self.ask("POST", f"/settings/{topic}", form)
            self.assertEqual(r.getheader("Location"), f"/settings/{topic}?saved=1", (topic, r.text))
            self.assertEqual(config.load(), before, topic)

    def test_script_matches_policy(self):
        import base64, hashlib
        r = self.ask("GET", "/")
        script = re.search(r"<script>(.*?)</script>", r.text, re.S)[1]
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn(f"'sha256-{digest}'", r.getheader("Content-Security-Policy"))
        self.login()
        for path in ("/settings", *(f"/settings/{topic}" for topic in prefs.SCREENS)):
            self.assertIsNone(re.search(r"\son\w+=|src=.?http", self.ask("GET", path).text), path)

    def test_poster(self):
        self.engine.run()
        self.login()
        for path, body in (("/poster/plex/11?v=170", JPEG), ("/poster/jellyfin/aa1?v=tag9", b"RIFFxxxxWEBP")):
            r = self.ask("GET", path)
            self.assertEqual((r.status, r.data), (200, body))
            self.assertIn("private", r.getheader("Cache-Control"))
        self.plex.seen.clear()
        self.ask("GET", "/poster/plex/11")
        self.assertEqual(self.plex.seen, [])  # from memory

    def test_poster_only_from_status(self):
        self.engine.run()
        self.login()
        self.plex.seen.clear()
        for path in ("/poster/plex/13", "/poster/plex/12", "/poster/plex/11/../13", "/poster/plex/11%2F..%2F13", "/poster/plex/",
                     "/poster/inny/11", "/poster/plex/11/x", "/poster/jellyfin/11"):
            self.assertEqual(self.ask("GET", path).status, 404, path)
        self.assertEqual(self.plex.seen, [])

    def test_poster_must_be_image(self):
        self.engine.run()
        self.login()
        for bad in (("text/html", b"<script>"), ("image/svg+xml", b"<svg/>"), ("image/jpeg", b"x" * (servers.MAX_IMAGE + 1))):
            self.plex.poster = bad
            r = self.ask("GET", "/poster/plex/11")
            self.assertEqual((r.status, r.data), (502, b""))

    def test_poster_server_down(self):
        self.engine.run()
        self.login()
        self.change(plex_url="http://127.0.0.1:9")
        self.assertEqual(self.ask("GET", "/poster/plex/11").status, 502)
        self.assertEqual(self.ask("GET", "/poster/plex/11").status, 404)  # no retries for 30 s
        self.assertEqual(self.ask("GET", "/poster/jellyfin/aa1").status, 200)

    def test_foreign_form_is_rejected(self):
        self.login()
        before = config.load()
        for headers in ({"Origin": "http://zla.example"}, {"Sec_Fetch_Site": "cross-site"}, {"Origin": "null"}):
            for path in ("/settings", "/settings/tv"):
                self.assertEqual(self.ask("POST", path, self.form(interval_min=77), **headers).status, 403)
        for token in ("", "zly", "żółć"):
            r = self.ask("POST", "/settings/tv", self.form(interval_min=77, token=token))
            self.assertEqual((r.status, r.getheader("Location")), (303, "/"))
        self.assertEqual(config.load(), before)
        own = {"Origin": f"http://127.0.0.1:{self.panel.server_port}"}
        r = self.ask("POST", "/settings/tv", self.form(interval_min=77), **own)
        self.assertEqual(r.getheader("Location"), "/settings/tv?saved=1")
        self.assertEqual(config.load()["interval_min"], 77)

    def test_first_password(self):
        config.save(dict(config.load(), password=""))
        self.assertEqual(self.ask("POST", "/start", {"password": "obce haslo"}, Origin="http://zla.example").status, 403)
        self.assertEqual(config.load()["password"], "")
        with ThreadPoolExecutor(8) as pool:
            answers = list(pool.map(lambda i: self.first(f"haslo numer {i}"), range(8)))
        self.assertEqual(sum(bool(r.getheader("Set-Cookie")) for r in answers), 1)
        saved = config.load()["password"]
        self.ask("POST", "/start", {"password": "kolejne haslo"})
        self.assertEqual(config.load()["password"], saved)

    def test_password_guessing_is_limited(self):
        with ThreadPoolExecutor(15) as pool:
            codes = list(pool.map(lambda i: self.ask("POST", "/login", {"password": f"zle{i}"}).status, range(15)))
        self.assertEqual((codes.count(200), codes.count(429)), (web.TRY_LIMIT, 15 - web.TRY_LIMIT))
        self.assertEqual(self.ask("POST", "/login", {"password": PASSWORD}).status, 429)
        web.TRIES["127.0.0.1"] = [time.time() - web.TRY_TIME - 1]
        self.assertEqual(self.login().status, 303)
        self.assertEqual(web.TRIES, {})

    def test_change_password(self):
        self.login()
        r = self.ask("POST", "/password", {"token": self.token, "old": "nie to", "new": "nowe haslo 1"})
        self.assertIn("obecne jest inne", r.text)
        self.ask("POST", "/password", {"token": self.token, "old": PASSWORD, "new": "nowe haslo 1"})
        self.assertIn('action="/login"', self.ask("GET", "/").text)
        self.assertTrue(web.check_password("nowe haslo 1", config.load()["password"]))

    def test_logout(self):
        self.login()
        self.ask("POST", "/logout", {"token": self.token})
        self.assertIn('action="/login"', self.ask("GET", "/").text)

    def test_damaged_config_does_not_open_panel(self):
        self.login()
        open(config.path("config.json"), "w").close()
        with self.assertLogs("antenarr"):
            for method, path, form in (("GET", "/", None), ("POST", "/start", {"password": "nowe haslo"})):
                r = self.ask(method, path, form)
                self.assertEqual(r.status, 500)
                self.assertIn("uszkodzony", r.text)
        self.assertEqual(os.path.getsize(config.path("config.json")), 0)

    def test_saved_token_never_goes_to_new_address(self):
        other = start(lambda h, *a: h.send({}))
        self.addCleanup(other.server_close)
        self.addCleanup(other.shutdown)
        self.login()
        r = self.save("plex", plex_url=other.url)
        self.assertIn("jeszcze raz", r.text)
        self.assertIn(f'value="{other.url}"', r.text)  # typed values stay in the form
        self.assertIn(" data-dirty", r.text)
        self.assertEqual((other.seen, config.load()["plex"]["url"]), ([], self.plex.url))

    def test_bad_settings(self):
        self.login()
        before = config.load()
        for topic, bad in (("plex", {"plex_url": "file:///etc/passwd"}), ("plex", {"plex_url": "http://"}),
                           ("plex", {"plex_url": "http://a:zz", "plex_key": "x"}),
                           ("plex", {"plex_url": "http://a/?X-Plex-Token=q", "plex_key": "x"}), ("plex", {"plex_key": "zły klucz"}),
                           ("tv", {"epg_url": "file:///x"}), ("plex", {"plex_key": 'a"b'}), ("tv", {"channel": None}),
                           ("tv", {"interval_min": "abc"})):
            self.assertIn('class="err"', self.save(topic, **bad).text, bad)
            self.assertEqual(config.load(), before, bad)
        self.save("plex", plex_lib=["../../x", "1", "1"])
        self.assertEqual(config.load()["plex"]["libraries"], ["1"])

    def test_removing_server_address(self):
        self.engine.run()
        self.login()
        r = self.save("plex", plex_on=None, plex_url=None)
        self.assertIn("najpierw wyłącz", r.text)
        self.change(plex_on=False)
        self.engine.run()
        self.save("plex", plex_on=None, plex_url=None)
        self.assertEqual((config.load()["plex"]["url"], config.load()["plex"]["key"]), ("", ""))

    def test_bad_requests(self):
        for length in ("abc", "-5", "999999999"):
            self.assertEqual(self.ask("POST", "/login", Content_Length=length).status, 413)
        self.assertEqual(self.ask("GET", "/health").text, "ok")

    def test_parallel_writes(self):
        with ThreadPoolExecutor(16) as pool:
            list(pool.map(lambda i: config.save_json("proba.json", {"i": i, "x": "y" * 9000}), range(200)))
        self.assertEqual(len(config.load_json("proba.json", {}, strict=True)["x"]), 9000)
        self.assertEqual([n for n in os.listdir(config.STATE_DIR) if n.endswith(".tmp")], [])


class RadarrTest(Base):
    def setUp(self):
        super().setUp()
        self.radarr = start(fake_radarr, app="Radarr", movies={}, polish={}, added=[], refuse="",
                            found={"Nieobecny 2011": [movie(77, "The Absent", 2010, originalTitle="Nieobecny")]})
        self.addCleanup(self.radarr.server_close)
        self.addCleanup(self.radarr.shutdown)

    def on(self, **more):
        cfg = config.load()
        cfg["radarr"].update({"on": True, "url": self.radarr.url + "/filmy", "key": KEY["radarr"], "profile": 4,
                              "folder": "/filmy/pl", "search": False, **more})
        config.save(cfg)

    def asked(self, part="lookup"):
        out = [urllib.parse.unquote_plus(p) for _, p, _ in self.radarr.seen if part in p]
        self.radarr.seen.clear()
        return out

    def add(self, tmdb, film="Nieobecny|2011", **more):
        return self.ask("POST", "/radarr", dict({"token": self.token, "film": film, "tmdb": tmdb}, **more))

    def card(self, path="/missing"):
        """Just the list, without the side menu."""
        return self.ask("GET", path).text.partition("<main")[2]

    def restarted(self):
        """The missing list after a restart of the service."""
        self.engine.radarr = radarr.Memory()
        return self.card()

    def stale(self, field, seconds):
        for entry in self.engine.radarr.data["films"].values():
            entry[field] -= seconds

    def test_director_from_radarrs_metadata_server(self):
        meta = start(fake_metadata, films={77: ("Ktoś Inny", 90)}, got=[], reply=None)
        self.addCleanup(meta.server_close)
        self.addCleanup(meta.shutdown)
        self.radarr.found = {"Nieobecny 2011": [movie(77, "The Absent", 2011)]}
        self.tv.data = programme(self.now)
        self.on()
        judged = lambda: self.engine.radarr.data["films"]["Nieobecny|2011"]
        with mock.patch.object(directors, "URL", "http://127.0.0.1:1/v1/movie/bulk"):
            with self.assertLogs("antenarr", "WARNING"):
                self.engine.run()
        # nobody answers: judged as without it, nothing shown as an error, and searched again tomorrow
        self.assertEqual([(m["tmdb"], m["sure"]) for m in judged()["items"]], [(77, False)])
        self.assertEqual(self.engine.radarr.error, "")
        self.assertNotIn("failed", judged())
        self.assertLess(judged()["at"], time.time() - radarr.WEEK + radarr.DAY + 60)
        self.stale("at", radarr.DAY + 60)
        self.engine.radarr = radarr.Memory()
        self.engine.radarr.data = json.loads(read("radarr.json"))
        for entry in self.engine.radarr.data["films"].values():
            entry["at"] -= radarr.DAY + 60
        with mock.patch.object(directors, "URL", meta.url + "/v1/movie/bulk"):
            self.engine.run()
        self.assertEqual([(m["tmdb"], m["sure"]) for m in judged()["items"]], [(77, True)])
        self.assertGreater(judged()["at"], time.time() - 60)
        self.assertEqual(meta.got, [[77]])
        self.assertEqual(json.loads(read("radarr.json"))["directors"]["77"][:2], [["Ktoś Inny"], 90])

    def test_cast_of_the_guide_confirms_a_film(self):
        self.tv.data = programme(self.now).replace("<director>Ktoś Inny</director>".encode(), (
            "<director>Ktoś Inny</director><actor>Kassie - Maria Zet</actor><actor role=\"Bruno\">Jan Lis</actor>").encode())
        self.radarr.found = {"Nieobecny 2011": [movie(77, "The Absent", 2011, overview="Kassie and Bruno wait.")]}
        self.on()
        self.engine.run()
        entry = self.engine.radarr.data["films"]["Nieobecny|2011"]
        self.assertEqual([(m["tmdb"], m["sure"]) for m in entry["items"]], [(77, True)])
        # films judged by older rules are searched again
        del entry["rules"]
        self.asked()
        self.engine.run()
        self.assertTrue(self.asked())

    def test_off_by_default(self):
        self.assertFalse(config.DEFAULTS["radarr"]["on"])
        self.on(on=False)
        self.engine.run()
        self.login()
        self.assertNotIn("Radarr", self.card())
        self.assertNotIn("Radarr", self.ask("GET", "/").text)
        self.add(77)
        self.assertEqual((self.radarr.seen, self.radarr.added), ([], []))

    def test_settings_card(self):
        self.login()
        page = self.ask("GET", "/settings/radarr").text
        self.assertIn('name="radarr_url"', page)
        self.assertNotIn('<select name="radarr_', page)
        fields = {"radarr_on": 1, "radarr_url": self.radarr.url + "/filmy/", "radarr_key": KEY["radarr"]}
        self.assertEqual(self.save("radarr", **fields).status, 303)
        page = self.ask("GET", "/settings/radarr").text
        for text in ("Połączono · Radarr 5.1", '<option value="4">HD &lt;1080&gt;</option>', '<option value="/filmy/dzieci">',
                     "Wybierz profil jakości i folder", "Zapisany (puste = bez zmian)"):
            self.assertIn(text, page)
        self.save("radarr", **dict(fields, radarr_key="", radarr_profile="6", radarr_folder="/filmy/pl", radarr_search=1))
        self.assertEqual(config.load()["radarr"], {"on": True, "url": self.radarr.url + "/filmy", "link": "", "key": KEY["radarr"],
                                                   "profile": 6, "folder": "/filmy/pl", "search": True})
        page = self.ask("GET", "/settings/radarr").text
        self.assertIn('<option value="6" selected>', page)
        self.assertIn('<option value="/filmy/pl" selected>', page)

    def test_settings_keep_choice_without_connection(self):
        self.on()
        self.login()
        self.radarr.fail.append(("GET", "api", 503))
        page = self.ask("GET", "/settings/radarr").text
        self.assertIn("Brak połączenia: HTTP 503", page)
        self.assertIn('name="radarr_profile" value="4"', page)
        self.assertIn('name="radarr_folder" value="/filmy/pl"', page)
        self.radarr.fail.clear()
        self.radarr.app = "Sonarr"
        self.assertIn("nie odpowiada Radarr", self.ask("GET", "/settings/radarr").text)

    def test_key_never_goes_to_new_address(self):
        self.on()
        self.login()
        other = start(fake_radarr, app="Radarr")
        self.addCleanup(other.server_close), self.addCleanup(other.shutdown)
        fields = {"radarr_on": 1, "radarr_url": other.url, "radarr_key": "", "radarr_profile": 4, "radarr_folder": "/filmy/pl"}
        page = self.save("radarr", **fields).text
        self.assertIn("Radarr: po zmianie adresu wpisz token lub klucz jeszcze raz.", page)
        self.assertEqual((other.seen, config.load()["radarr"]["url"]), ([], self.radarr.url + "/filmy"))
        self.save("radarr", **dict(fields, radarr_key="nowy"))
        s = config.load()["radarr"]
        self.assertEqual((s["url"], s["key"], s["profile"], s["folder"]), (other.url, "nowy", 0, ""))  # another Radarr, other profiles
        self.assertIn("Radarr: adres musi", self.save("radarr", radarr_url="http://a/?apikey=1").text)

    def test_add_from_the_guide_screen(self):
        self.on()
        self.engine.run()
        self.login()
        page = self.card("/program?q=nieobecny")
        self.assertIn("Dodaj do Radarr", page)
        self.assertIn('name="from" value="program"', page)
        self.radarr.refuse = "Folder <zajęty>"
        r = self.add(77, **{"from": "program", "q": "nieobecny"})
        self.assertEqual(r.status, 200)
        self.assertIn("<title>Program · Antenarr</title>", r.text)
        self.assertIn("Folder &lt;zajęty&gt;", r.text)
        self.radarr.refuse = ""
        r = self.add(77, **{"from": "program", "q": "nieobecny"})
        where = r.getheader("Location")
        self.assertEqual((r.status, where.partition("#")[0]), (303, "/program?q=nieobecny"))
        page = self.card(where.partition("#")[0])
        self.assertIn(f'id="{where.partition("#")[2]}"', page)
        self.assertIn("w Radarr, czeka", page)

    def test_add_sure_film(self):
        self.on()
        self.engine.run()
        self.assertEqual(self.radarr.added, [])  # nothing is added by itself
        self.login()
        page = self.card()
        self.assertIn("Dodaj do Radarr", page)
        self.assertIn("The Absent", page)
        r = self.add(77)
        self.assertEqual(r.status, 303)
        self.assertIn(f'id="{r.getheader("Location").partition("#")[2]}"', self.card())
        self.assertEqual(self.radarr.added, [{"tmdbId": 77, "title": "The Absent", "year": 2010, "qualityProfileId": 4,
                                              "rootFolderPath": "/filmy/pl", "monitored": True, "minimumAvailability": "released",
                                              "addOptions": {"searchForMovie": False}}])
        page = self.card()
        self.assertIn("w Radarr, czeka", page)
        self.assertNotIn("Dodaj do Radarr", page)
        self.assertIn("w Radarr, czeka", self.restarted())

    def test_thanks_counts_what_it_added(self):
        self.on(link="http://radarr.dom")
        self.engine.run()
        self.login()
        self.assertIn('href="/mine"', self.ask("GET", "/").text)
        page = self.card("/mine")
        self.assertIn("Jeszcze nic", page)
        since = json.loads(read("thanks.json"))["since"]
        self.add(77)
        self.add(77)  # a second click: still one
        data = json.loads(read("thanks.json"))
        self.assertEqual(data["since"], since)
        self.assertEqual([(x["via"], x["tmdb"], x["t"], x["o"], x["y"]) for x in data["films"]],
                         [("radarr", 77, "Nieobecny", "The Absent", 2010)])
        page = self.card("/mine")
        for text in ("<h1>", "Zebrane</h1>", "<b>0</b><span>W bibliotece</span>", "Jeszcze nic"):
            self.assertIn(text, page)
        self.assertNotIn("Nieobecny", page)  # still waited for: not shown
        # it arrives in the libraries, but Radarr has no file of it: not shown
        self.plex.films.append({"ratingKey": "14", "title": "The Absent", "year": 2010, "Guid": [{"id": "tmdb://77"}]})
        self.jelly.films.append({"Id": "bb2", "Name": "The Absent", "ProductionYear": 2010, "ProviderIds": {"Tmdb": "77"}})
        self.engine.reload = True
        self.engine.run()
        self.assertTrue(json.loads(read("thanks.json"))["films"][0]["seen"])  # noted by the hourly refresh
        self.assertNotIn("Nieobecny", self.card("/mine"))
        self.radarr.movies[77]["hasFile"] = True  # downloaded: with a button to every server that has it
        page = self.card("/mine")
        for text in ("Dodane przez Radarr", "Nieobecny (2010)", "The Absent", "Dodane ", 'href="http://radarr.dom/movie/77"'):
            self.assertIn(text, page)
        self.assertIn(">jest w bibliotece<", page)
        self.assertIn("<b>1</b><span>W bibliotece</span>", page)
        self.assertIn('class="btn sm srvb', page)
        self.assertIn("bb2", page)
        # not in the libraries yet: the file in Radarr is enough
        self.plex.films.pop(), self.jelly.films.pop()
        self.engine.reload = True
        self.engine.run()
        page = self.card("/mine")
        self.assertIn("Nieobecny (2010)", page)
        self.assertNotIn('class="btn sm srvb', page)
        # Radarr silent: the list of the last check, and it says so
        cfg = config.load()
        url, cfg["radarr"]["url"] = cfg["radarr"]["url"], "http://127.0.0.1:1"
        config.save(cfg)
        page = self.card("/mine")
        for text in ("Radarr nie odpowiada: lista z ostatniego sprawdzenia.", "Nieobecny (2010)"):
            self.assertIn(text, page)
        # removed again: gone from the page, the record stays
        cfg["radarr"]["url"] = url
        config.save(cfg)
        self.radarr.movies[77]["hasFile"] = False
        page = self.card("/mine")
        self.assertNotIn("Nieobecny", page)
        self.assertIn("<b>0</b><span>W bibliotece</span>", page)
        self.assertTrue(json.loads(read("thanks.json"))["films"][0]["seen"])

    def test_thanks_outlives_the_memory_of_radarr(self):
        self.on()
        self.engine.run()
        self.login()
        self.add(77)
        self.tv.data = b'<tv><channel id="K0"/></tv>'  # no longer on TV: its answer is forgotten
        for entry in self.engine.radarr.data["films"].values():
            entry["at"] -= 100 * radarr.DAY
            entry["seen"] = entry["at"]
        self.engine.reload = True
        self.engine.run()
        self.assertEqual([x["tmdb"] for x in json.loads(read("thanks.json"))["films"]], [77])
        self.radarr.movies[77]["hasFile"] = True
        self.assertIn("Nieobecny (2010)", self.card("/mine"))
        # without a connected Radarr the libraries tell
        self.on(on=False)
        self.assertNotIn("Nieobecny", self.card("/mine"))
        self.plex.films.append({"ratingKey": "14", "title": "The Absent", "year": 2010, "Guid": [{"id": "tmdb://77"}]})
        self.engine.reload = True
        self.engine.run()
        self.assertIn("Nieobecny (2010)", self.card("/mine"))

    def test_thanks_leaves_out_what_radarr_or_the_library_had(self):
        self.on()
        self.engine.run()
        self.login()
        self.radarr.movies[77] = dict(movie(77, "The Absent", 2010), id=1, hasFile=False)  # added elsewhere meanwhile
        self.add(77)
        self.assertEqual(self.radarr.added, [])
        self.assertIn("Jeszcze nic", self.card("/mine"))
        # in the library already, under a name the guide does not give: added, but it did not arrive thanks to the app
        self.radarr.movies.clear()
        self.plex.films.append({"ratingKey": "14", "title": "Zupełnie inaczej", "year": 2010, "Guid": [{"id": "tmdb://77"}]})
        self.engine.reload = True
        self.engine.run()
        self.engine.radarr.mark(77, "")
        cfg = config.load()
        self.assertEqual(list(self.engine.holdings(cfg, {77, 78})), [77])
        thanks.added({"tmdb": 77, "t": "The Absent", "y": 2010}, "Nieobecny", bool(self.engine.holdings(cfg, {77})))
        self.assertIn("Jeszcze nic", self.card("/mine"))

    def test_search_at_once(self):
        self.on(search=True, profile=6, folder="/filmy/dzieci")
        self.engine.run()
        self.login()
        self.add(77)
        self.assertEqual([(a["addOptions"], a["qualityProfileId"], a["rootFolderPath"]) for a in self.radarr.added],
                         [({"searchForMovie": True}, 6, "/filmy/dzieci")])

    def test_double_click_adds_once(self):
        self.on()
        self.engine.run()
        self.login()
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual({r.status for r in pool.map(lambda _: self.add(77), range(4))}, {303})
        self.assertEqual(len(self.radarr.added), 1)

    def test_add_is_guarded(self):
        self.on()
        self.engine.run()
        self.login()
        self.add(77, token="zły")
        self.ask("POST", "/radarr", {"token": self.token, "film": "Nieobecny|2011", "tmdb": 77}, Sec_Fetch_Site="cross-site")
        for tmdb, film in ((78, "Nieobecny|2011"), (77, "Pierwszy Film|1999"), ("77;x", "Nieobecny|2011"), ("", "")):
            self.assertIn("Nie dodano do Radarr", self.add(tmdb, film).text)
        good, self.cookie = self.cookie, None
        self.add(77)
        self.assertIn("Podaj hasło", self.ask("GET", "/radarr?film=x").text)
        self.assertEqual(self.radarr.added, [])
        self.cookie = good
        self.change(radarr_folder="")
        self.assertIn("wybierz w Ustawieniach profil", self.add(77).text)
        self.assertNotIn("Dodaj do Radarr", self.card())
        self.assertIn('href="/settings/radarr"', self.card())
        self.assertEqual(self.radarr.added, [])

    def test_refusal_is_shown(self):
        self.on()
        self.engine.run()
        self.login()
        self.radarr.refuse = "Folder <zajęty>"
        self.assertIn("Radarr odmówił: Folder &lt;zajęty&gt;", self.add(77).text)
        self.radarr.server_close(), self.radarr.shutdown()
        self.assertIn("Nie dodano do Radarr: brak połączenia", self.add(77).text)

    def test_ambiguous_shows_candidates(self):
        self.radarr.found = {"Nieobecny 2011": [movie(77, "Nieobecny", 2011), movie(78, "Nieobecny", 2012, id=9),
                                                movie(79, "Zupełnie inny", 2011), movie(80, "Nieobecny", 1990)]}
        self.radarr.movies = {78: movie(78, "Nieobecny", 2012, id=9, hasFile=False)}
        self.on()
        self.engine.run()
        self.login()
        page = self.card()
        self.assertNotIn("Dodaj do Radarr", page)
        link = re.search(r'href="(/radarr\?[^"]+)"', page)[1]
        page = self.card(link)
        self.assertEqual(re.findall(r'name="tmdb" value="(\d+)"', page), ["77", "79"])  # 78 is waiting in Radarr, 80 is another year
        self.assertIn("w Radarr, czeka", page)
        self.assertEqual(re.findall(re.escape(self.radarr.url) + r'/filmy/movie/(\d+)"', page), ["78"])
        self.assertIn("Opis Nieobecny &lt;b&gt;", page)
        self.assertEqual(self.add(79).status, 303)
        self.assertEqual([a["tmdbId"] for a in self.radarr.added], [79])
        self.stale("at", 8 * 86400)
        self.engine.run()
        self.assertIn("w Radarr, czeka", self.card())  # the choice is remembered, also after a week
        self.assertNotIn("Wybierz film", self.card())
        self.plex.films.append({"ratingKey": "14", "title": "Zupełnie inny", "year": 2011, "Guid": [{"id": "tmdb://79"}]})
        self.engine.reload = True
        self.assertEqual(self.engine.run()["missing"], [])
        self.assertEqual(self.ask("GET", "/radarr?film=obcy").getheader("Location"), "/missing")

    def test_unsure_film_is_not_added_blindly(self):
        for found, text in (([movie(77, "Podobny tytuł", 2011)], "Wybierz film w Radarr"),
                            ([movie(77, "Nieobecny", 2013)], "Radarr nie znalazł"), ([], "Radarr nie znalazł")):
            self.radarr.found = {"Nieobecny": found}
            self.engine.radarr.data["films"].clear()
            self.on()
            self.engine.run()
            self.login()
            page = self.card()
            self.assertIn(text, page)
            self.assertNotIn("Dodaj do Radarr", page)

    def test_no_year_means_choice(self):
        self.tv.data = self.tv.data.replace(b"<date>2011</date>", b"")
        self.radarr.found = {"Nieobecny": [movie(77, "Nieobecny", 2011)]}
        self.plex.films.append({"ratingKey": "14", "title": "X", "year": 2011, "Guid": [{"id": "tmdb://77"}]})
        self.on()
        self.engine.run()
        self.login()
        self.assertEqual([f["title"] for f in self.engine.status["missing"]], ["Nieobecny"])
        self.assertIn("Wybierz film w Radarr", self.card())
        self.add(77, "Nieobecny|")
        self.assertEqual(self.engine.run()["missing"], [])  # confirmed in the panel

    def test_states_from_radarr(self):
        for has, text in ((False, "w Radarr, czeka"), (True, "w Radarr, plik już jest")):
            self.engine.radarr.data["films"].clear()
            self.radarr.movies = {77: movie(77, "The Absent", 2010, originalTitle="Nieobecny", id=5, hasFile=has, movieFileId=int(has))}
            self.on()
            self.engine.run()
            self.login()
            page = self.card()
            self.assertIn(text, page)
            self.assertNotIn("Dodaj do Radarr", page)
            self.assertIn(self.shows(self.radarr.url + "/filmy/movie/77"), page)  # the address from Settings, with its URL Base

    def shows(self, url):
        return f'<a class="btn sm rad" href="{url}" target="_blank" rel="noopener noreferrer">Pokaż w Radarr</a>'

    def test_show_in_radarr(self):
        self.on()
        self.engine.run()
        self.login()
        self.assertNotIn("Pokaż w Radarr", self.card())  # not in Radarr
        self.assertEqual(self.add(77).status, 303)
        self.assertIn(self.shows(self.radarr.url + "/filmy/movie/77"), self.card())
        self.on(link="http://nas.example:7878/films&more")
        self.assertIn(self.shows("http://nas.example:7878/films&amp;more/movie/77"), self.card())

    def test_address_for_links(self):
        self.on()
        self.login()
        browsers = start(fake_radarr, app="Radarr")
        self.addCleanup(browsers.server_close), self.addCleanup(browsers.shutdown)
        fields = {"radarr_on": 1, "radarr_url": self.radarr.url + "/filmy", "radarr_key": "", "radarr_profile": 4,
                  "radarr_folder": "/filmy/pl"}
        self.assertEqual(self.save("radarr", **fields, radarr_link=browsers.url + "/films/").status, 303)
        self.assertEqual(config.load()["radarr"]["link"], browsers.url + "/films")
        page = self.ask("GET", "/settings/radarr").text
        self.assertIn(f'name="radarr_link" value="{browsers.url}/films"', page)
        self.assertIn("Adres do linków (opcjonalnie)", page)
        self.engine.run()
        self.assertEqual(browsers.seen, [])  # only the browser goes there, never the app with its key
        for bad in ("javascript:alert(1)", "http://a/?apikey=1", "http://user:pass@a"):
            page = self.save("radarr", **fields, radarr_link=bad).text
            self.assertIn("Radarr: adres do linków musi", page)
            self.assertEqual(config.load()["radarr"]["link"], browsers.url + "/films")
        self.save("radarr", **fields, radarr_link="")  # an emptied field: the address from above again
        self.assertEqual(config.load()["radarr"]["link"], "")

    def test_state_is_refreshed(self):
        self.on()
        self.engine.run()
        self.radarr.movies = {77: movie(77, "The Absent", 2010, id=5, hasFile=False)}  # added by hand in Radarr
        self.radarr.seen.clear()
        self.engine.run()
        self.assertEqual(self.asked("movie"), [])  # remembered
        self.stale("seen", 3700)
        self.engine.run()
        self.assertEqual(self.asked("movie"), ["/filmy/api/v3/movie?tmdbId=77"])
        self.assertEqual(self.engine.radarr.data["films"]["Nieobecny|2011"]["items"][0]["state"], "waiting")
        self.radarr.movies.clear()
        self.engine.reload = True  # "Refresh now"
        self.engine.run()
        self.assertEqual(self.engine.radarr.data["films"]["Nieobecny|2011"]["items"][0]["state"], "")
        self.stale("at", 8 * 86400)
        self.radarr.seen.clear()
        self.engine.run()
        self.assertEqual(self.asked(), ["/filmy/api/v3/movie/lookup?term=Nieobecny 2011"])

    def owned(self):
        self.plex.films.append({"ratingKey": "14", "title": "The Absent", "year": 2010, "Director": [{"tag": "Ktoś Inny"}],
                                "Guid": [{"id": "imdb://tt1"}, {"id": "tmdb://77"}]})
        self.jelly.films.append({"Id": "aa4", "Name": "The Absent", "ProductionYear": 2010, "ProviderIds": {"Imdb": "tt1", "Tmdb": "77"},
                                 "People": [{"Name": "Ktoś Inny", "Type": "Director"}]})

    def test_other_title_is_recognized(self):
        self.owned()
        st = self.engine.run()
        self.assertEqual([f["title"] for f in st["missing"]], ["Nieobecny"])  # without Radarr the old way
        self.on()
        st = self.engine.run()
        self.assertEqual((st["errors"], st["missing"]), ([], []))
        row = next(f for f in st["rows"]["now"] if f["title"] == "Nieobecny")
        self.assertEqual(set(row["links"]), {"plex", "jellyfin"})
        self.assertIn("14", next(c for c in self.plex.colls.values() if c["title"] == "Teraz w TV")["ids"])
        self.assertIn("aa4", next(c for c in self.jelly.colls.values() if c["Name"] == "Teraz w TV")["ids"])
        self.plex.seen.clear(), self.jelly.seen.clear(), self.radarr.seen.clear()
        self.engine.run()
        self.assertEqual({m for s in (self.plex, self.jelly) for m, _, _ in s.seen}, {"GET"})
        self.assertEqual(self.asked(), [])
        # a recognised film stays when Radarr is down
        self.radarr.fail.append(("GET", "api", 500))
        self.engine.radarr.data["films"]["Nieobecny|2011"]["at"] = 1
        st = self.engine.run()
        self.assertEqual((st["errors"], st["missing"]), ([], []))

    def test_polish_title_from_translation(self):
        self.owned()
        self.radarr.found = {"Nieobecny 2011": [movie(77, "The Absent", 2010)]}
        self.on()
        self.assertEqual(len(self.engine.run()["missing"]), 1)
        self.engine.radarr.data["films"].clear()
        self.radarr.movies, self.radarr.polish = {77: movie(77, "The Absent", 2010, id=5, hasFile=True)}, {77: "Nieobecny"}
        self.assertEqual(self.engine.run()["missing"], [])

    def test_other_director_is_not_the_same_film(self):
        self.owned()
        self.plex.films[-1]["Director"] = [{"tag": "Zofia Wąs"}]
        self.jelly.films[-1]["People"][0]["Name"] = "Zofia Wąs"
        self.on()
        self.assertEqual([f["title"] for f in self.engine.run()["missing"]], ["Nieobecny"])

    def test_old_plex_agent(self):
        self.assertEqual(servers.Plex.tmdb({"guid": "com.plexapp.agents.themoviedb://603?lang=pl"}), 603)
        self.assertIsNone(servers.Plex.tmdb({"guid": "plex://movie/5d776825880197001ec90a8c", "Guid": [{"id": "tvdb://5"}]}))
        self.assertIsNone(servers.Jellyfin.tmdb({"ProviderIds": {"Tmdb": ""}}))

    def test_failure_does_not_touch_rows(self):
        self.on()
        for fail, text in ((("GET", "status", 401), "odrzucił token lub klucz"), (("GET", "lookup", 503), None)):
            self.radarr.fail[:] = [fail]
            st = self.engine.run()
            self.assertEqual((st["errors"], len(st["rows"]["now"])), ([], 2))
            self.login()
            if text:
                self.assertIn(text, self.card())
                self.assertIn('<div class="srv rad bad">', self.ask("GET", "/").text)
        self.asked()
        self.engine.run()
        self.assertEqual(self.asked(), [])  # a failed search is retried after an hour, not every pass
        self.radarr.fail.clear()
        self.stale("at", 3700)
        self.engine.run()
        self.assertIn("Dodaj do Radarr", self.card())

    def many(self, n):
        self.engine.run()
        films = [{"title": f"Brak {i}", "year": 2000, "dir": [], "ch": "K0", "start": self.now + i, "stop": self.now + 9} for i in range(n)]
        return films, {radarr.film_key(f) for f in films}

    def test_round_stops_after_three_failures_and_moves_on(self):
        self.on()
        films, airing = self.many(5)
        self.radarr.fail.append(("GET", "lookup", 503))
        self.radarr.seen.clear()
        never = lambda: False
        self.engine.radarr.update(config.load(), airing, films, False, never)
        self.assertEqual((len(self.asked()), self.engine.radarr.error), (3, "HTTP 503"))
        self.engine.radarr.update(config.load(), airing, films, False, never)
        self.assertEqual([p.partition("=")[2] for p in self.asked()], ["Brak 3 2000", "Brak 4 2000"])

    def test_round_stops_on_request_and_on_time(self):
        self.on()
        films, airing = self.many(3)
        self.radarr.seen.clear()
        self.engine.radarr.update(config.load(), airing, films, False, lambda: True)
        with mock.patch.object(radarr, "ROUND", -1):
            self.engine.radarr.update(config.load(), airing, films, False, lambda: False)
        self.assertEqual(self.asked(), [])
        self.login()
        self.engine.radarr.data["films"].clear()
        self.assertIn("Radarr sprawdza tytuły: 0 z 1", self.card())

    def test_too_big_answer_is_refused(self):
        self.on()
        with mock.patch.object(radarr.Radarr, "limit", 40):
            server = radarr.Radarr(config.load()["radarr"])
            with self.assertRaisesRegex(RuntimeError, "zbyt duża"):
                server.folders()

    def test_memory_belongs_to_one_radarr(self):
        self.on()
        self.engine.run()
        old, airing = self.engine.radarr.data["films"], self.engine.airing
        old["Dawny|1990"] = {"at": 1, "seen": 1, "items": []}
        self.engine.run()
        self.assertEqual(list(old), ["Nieobecny|2011"])  # the film is no longer in the guide
        self.on(url=self.radarr.url)
        self.assertEqual(self.engine.radarr.known(config.load()), {})
        self.engine.radarr.update(config.load(), airing, [], False, lambda: False)
        self.assertEqual(self.engine.radarr.data, {"url": self.radarr.url, "films": {}, "directors": {}})
        self.assertNotIn(KEY["radarr"], read("radarr.json").decode())


class Answers:
    """Radarr for the matching alone: searched text -> films, and the people of library films."""

    def __init__(self, found, credits=None):
        self.found, self.credits, self.asked = found, credits or {}, []

    def lookup(self, term):
        self.asked.append(term)
        return self.found.get(term, [])

    def find(self, tmdb, **params):
        return None

    def items(self, path, movieId):
        return self.credits[movieId]


def director(name):
    return [{"type": "crew", "job": "Director", "personName": name}]


class MatchingTest(unittest.TestCase):
    """The people of the TV guide tell which film it is, also when the titles are in different languages."""

    def guide(self, title="Świąteczny list", year=2020, directors=(), cast=("Kassie Nowak - Maria Zet", "Bruno - Luke Perry")):
        return {"title": title, "year": year, "dir": list(directors), "cast": list(cast)}

    def judged(self, film, found, **credits):
        server = Answers({f"{film['title']} {film['year']}": found}, {int(k[1:]): v for k, v in credits.items()})
        return [(m["tmdb"], m["sure"]) for m in radarr.candidates(server, film)]

    def test_two_names_in_the_description_make_it_certain(self):
        other = movie(2, "Another Letter", 2020, overview="Kassie finds an old letter.")
        right = movie(1, "The Letter", 2020, overview="Kassie and Bruno wait for a letter.")
        self.assertEqual(self.judged(self.guide(), [other, right]), [(1, True), (2, False)])

    def test_one_name_is_not_enough(self):
        for text in ("Kassie finds a letter.", "A drama with Luke Perry.", "A woman and a man in christmas town.",
                     "kassie and bruno in lower case"):
            self.assertEqual(self.judged(self.guide(), [movie(1, "The Letter", 2020, overview=text)]), [(1, False)], text)
        self.assertEqual(self.judged(self.guide(), [movie(1, "The Letter", 2020, overview="Luke Perry meets Kassie.")]), [(1, True)])

    def test_words_of_the_title_are_not_names(self):
        film = self.guide("Janosik Perry", cast=["Janosik - Marek Perepeczko", "Perry - Ewa Lem"])
        self.assertEqual(self.judged(film, [movie(1, "The Outlaw", 2020, overview="Janosik and Perry.")]), [(1, False)])

    def test_two_films_confirmed_leave_the_choice(self):
        text = "Kassie and Bruno wait for a letter."
        found = [movie(1, "The Letter", 2020, overview=text), movie(2, "A Letter", 2020, overview=text)]
        self.assertEqual(self.judged(self.guide(), found), [(1, False), (2, False)])

    def test_title_and_people_that_disagree_leave_the_choice(self):
        found = [movie(1, "Świąteczny list", 2020), movie(2, "The Letter", 2020, overview="Kassie and Bruno.")]
        self.assertEqual(sum(sure for _, sure in self.judged(self.guide(), found)), 2)

    def test_people_choose_among_films_of_one_title(self):
        found = [movie(1, "Świąteczny list", 2020), movie(2, "Świąteczny list", 2020, overview="Kassie and Bruno.")]
        self.assertEqual(self.judged(self.guide(), found), [(2, True), (1, False)])

    def test_director_of_a_library_film(self):
        film, found = self.guide(directors=["Anna Żak"], cast=[]), [movie(1, "The Letter", 2020, id=5)]
        self.assertEqual(self.judged(film, found, m5=director("Anna Zak")), [(1, True)])
        self.assertEqual(self.judged(film, found, m5=director("Jan Kos")), [(1, False)])
        same_title = [movie(1, "Świąteczny list", 2020, id=5)]
        self.assertEqual(self.judged(film, same_title, m5=director("Jan Kos")), [(1, False)])
        self.assertEqual(self.judged(film, same_title, m5=[]), [(1, True)])

    def test_another_part_of_a_series_is_not_certain(self):
        found = [movie(1, "The Letter", 2020, overview="Kassie and Bruno.")]
        self.assertEqual(self.judged(self.guide("Świąteczny list 2"), found), [(1, False)])
        second = [movie(1, "The Letter II", 2020, overview="Kassie and Bruno.")]
        self.assertEqual(self.judged(self.guide("Świąteczny list 2"), second), [(1, True)])

    def test_parts_of_the_title_are_searched_when_the_whole_gives_nothing(self):
        film = self.guide("Redbad: Droga wojownika", directors=["Roel Reiné"])
        found = {"Redbad": [movie(1, "Redbad", 2020, id=5), movie(2, "Redbad Two", 2020, id=6)]}
        server = Answers(found, {5: director("Roel Reiné"), 6: director("Jan Kos")})
        self.assertEqual([(m["tmdb"], m["sure"]) for m in radarr.candidates(server, film)], [(1, True)])
        self.assertEqual(server.asked, ["Redbad: Droga wojownika 2020", "Redbad: Droga wojownika", "Redbad", "Droga wojownika"])

    def test_without_a_year_nothing_is_certain(self):
        film = self.guide(year=None)
        server = Answers({film["title"]: [movie(1, "Świąteczny list", 2020, overview="Kassie and Bruno.")]})
        self.assertEqual([m["sure"] for m in radarr.candidates(server, film)], [False])

    def told(self, film, found, **films):
        """Like judged, with the directors of films outside the library: m1=("name", running time)."""
        server, self.numbers = Answers({f"{film['title']} {film['year']}": found}), []

        def ask(numbers):
            self.numbers += numbers
            return {int(k[1:]): ([v[0]], v[1]) for k, v in films.items() if int(k[1:]) in numbers}
        return [(m["tmdb"], m["sure"]) for m in radarr.candidates(server, film, ask)]

    def test_director_of_a_film_outside_the_library(self):
        film = self.guide(directors=["Anna Żak"], cast=[])
        found = [movie(1, "The Letter", 2020), movie(2, "Another Letter", 2021)]
        self.assertEqual(self.told(film, found, m1=("Zak Anna", 90), m2=("Jan Kos", 90)), [(1, True), (2, False)])
        self.assertEqual(self.told(film, found), [(1, False), (2, False)])  # nothing told: as without the server
        # one person made both: the director does not tell which
        self.assertEqual(self.told(film, found, m1=("Anna Zak", 90), m2=("Anna Zak", 90)), [(1, False), (2, False)])
        # the title and the year fit, but another director made it
        same_title = [movie(1, "Świąteczny list", 2020)]
        self.assertEqual(self.told(film, same_title), [(1, True)])
        self.assertEqual(self.told(film, same_title, m1=("Jan Kos", 90)), [(1, False)])
        self.assertEqual(self.told(self.guide("Świąteczny list 2", directors=["Anna Żak"], cast=[]), found[:1],
                                   m1=("Anna Zak", 90)), [(1, False)])

    def test_director_does_not_confirm_a_short_or_a_longer_film(self):
        film = dict(self.guide(directors=["Anna Żak"], cast=[]), start=0, stop=100 * 60)
        for run, sure in ((0, True), (90, True), (110, True), (20, False), (150, False)):
            self.assertEqual(self.told(film, [movie(1, "The Letter", 2020)], m1=("Anna Zak", run)), [(1, sure)], run)

    def test_only_films_that_need_it_are_asked_about(self):
        found = [movie(1, "The Letter", 2020), movie(2, "An Old Letter", 1990), movie(3, "My Letter", 2020, id=5)]
        server = Answers({"Świąteczny list 2020": found}, {5: director("Jan Kos")})
        asked = []
        radarr.candidates(server, self.guide(cast=[]), lambda numbers: asked.append(numbers) or {})
        self.assertEqual(asked, [])  # the guide names no director
        radarr.candidates(server, self.guide(directors=["Anna Żak"]), lambda numbers: asked.append(numbers) or {})
        self.assertEqual(asked, [[1]])


class DirectorsTest(unittest.TestCase):
    """The client of Radarr's metadata server: only a help, so whatever the server does, it never raises."""

    def setUp(self):
        self.server = start(fake_metadata, films={n: (f"Osoba {n}", 90) for n in range(1, 60)}, got=[], reply=None)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        patcher = mock.patch.object(directors, "URL", self.server.url + "/v1/movie/bulk")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_only_numbers_are_sent_and_the_answers_are_remembered(self):
        ask = directors.Directors()
        self.assertEqual(ask([2, 3, 2, 99]), {2: (["Osoba 2"], 90), 3: (["Osoba 3"], 90), 99: ([], 0)})
        self.assertEqual(self.server.got, [[2, 3, 99]])
        self.assertEqual([(m, p, "X-Api-Key" in h, "Cookie" in h) for m, p, h in self.server.seen],
                         [("POST", "/v1/movie/bulk", False, False)])
        self.assertEqual(ask([3, 99]), {3: (["Osoba 3"], 90), 99: ([], 0)})
        self.assertEqual(len(self.server.got), 1)
        kept = json.loads(json.dumps(ask.kept))  # as saved and loaded again
        kept["3"][2] -= directors.EMPTY + 1
        kept["99"][2] -= directors.EMPTY + 1
        again = directors.Directors()
        again.use(kept)
        again([2, 3, 99])
        self.assertEqual(self.server.got[-1], [99])  # an answer without a director is asked again sooner
        kept["3"][2] -= directors.KEPT
        again.use(kept)
        self.assertNotIn("3", kept)

    def test_many_films_go_in_batches(self):
        self.assertEqual(len(directors.Directors()(list(range(1, 46)))), 45)
        self.assertEqual([len(x) for x in self.server.got], [20, 20, 5])

    def test_a_server_that_fails_or_changes_is_left_alone(self):
        def check(why):
            ask = directors.Directors()
            with self.assertLogs("antenarr", "WARNING"):
                self.assertEqual(ask([1]), {}, why)
            self.assertEqual((ask.missed, ask.kept), (1, {}), why)
            sent = len(self.server.got), len(self.server.seen)
            self.assertEqual((ask([1]), ask.missed), ({}, 2), why)  # not asked again for a while
            self.assertEqual((len(self.server.got), len(self.server.seen)), sent, why)
            ask.pause = 0
            return ask

        for reply in ({"films": []}, "tekst", [1, 2], [{"tmdbId": 1}], [{"TmdbId": 1, "Credits": None}], b"<html>"):
            self.server.reply = reply
            check(reply)
        self.server.reply = None
        for status in (404, 500):
            self.server.fail = [("POST", "bulk", status)]
            ask = check(status)
        self.server.fail = []
        self.assertEqual(ask([1]), {1: (["Osoba 1"], 90)})  # the server is back
        self.server.redirect = self.server.url + "/elsewhere"
        check("redirect")
        self.assertNotIn("elsewhere/v1", "".join(p for _, p, _ in self.server.seen if not p.startswith("/v1")))
        self.server.redirect = None
        with mock.patch.object(directors, "MOST", 50):
            check("too big")
        with mock.patch.object(directors, "URL", "http://127.0.0.1:1/v1/movie/bulk"):
            check("nobody there")
        with mock.patch.object(directors, "URL", "nonsense"):
            check("not an address")


class DetailsTest(Base):
    """Ratings, posters and links in "Missing". A separate server plays TMDB."""
    ART = "abcDEF123456_-x.jpg"
    FULL = dict(originalTitle="Oryginał <&>", imdbId="tt0111161", youTubeTrailerId="abc-DEF_123", runtime=100, genres=["Drama", "Nowy"],
                images=[{"coverType": "fanart", "remoteUrl": "https://image.tmdb.org/t/p/original/fanartfanart.jpg"},
                        {"coverType": "poster", "remoteUrl": "https://image.tmdb.org/t/p/original/" + ART}],
                ratings={"imdb": {"value": 7.25, "votes": 900}, "tmdb": {"value": 6, "votes": 80}, "trakt": {"value": 8.04, "votes": 60},
                         "rottenTomatoes": {"value": 91, "votes": 0}, "metacritic": {"value": 55, "votes": 0}})

    def setUp(self):
        super().setUp()
        self.radarr = start(fake_radarr, app="Radarr", movies={}, polish={}, added=[], refuse="", found={})
        self.tmdb = start(lambda h, *a: h.send(h.server.data, "image/jpeg"), data=JPEG)
        for s in (self.radarr, self.tmdb):
            self.addCleanup(s.server_close)
            self.addCleanup(s.shutdown)
        patch = mock.patch.object(details, "TMDB", self.tmdb.url + "/t/p/w185/")
        patch.start()
        self.addCleanup(patch.stop)

    def on(self, *found, **more):
        self.radarr.found["Nieobecny 2011"] = list(found)
        cfg = config.load()
        cfg["radarr"].update({"on": True, "url": self.radarr.url + "/filmy", "key": KEY["radarr"], "profile": 4, "folder": "/filmy/pl", **more})
        config.save(cfg)
        self.engine.run()
        self.login()

    def card(self, path="/missing"):
        return self.ask("GET", path).text.partition("<main")[2].partition("</main>")[0]

    def items(self):
        return self.engine.radarr.data["films"]["Nieobecny|2011"]["items"]

    def test_certain_film_has_everything(self):
        self.on(movie(77, "Nieobecny", 2011, **self.FULL))
        page = self.card()
        for text in (f'<img src="/cover/{self.ART}" alt="" loading="lazy">', "<p>2011 · 1 h 40 min · dramat, nowy</p>",
                     "Tytuł oryginalny: Oryginał &lt;&amp;&gt;</p>", '<li title="głosów: 900">IMDb <b>7,2</b></li>', "TMDB <b>6,0</b>",
                     "Trakt <b>8,0</b>", "<li>Rotten Tomatoes <b>91%</b></li>", "<li>Metacritic <b>55</b></li>",
                     "Opis Nieobecny &lt;b&gt;", 'href="https://www.imdb.com/title/tt0111161/"', 'href="https://trakt.tv/movies/tt0111161"',
                     'href="https://www.themoviedb.org/movie/77"', 'href="https://www.filmweb.pl/search#/film?query=Nieobecny%202011"',
                     'href="https://www.youtube.com/watch?v=abc-DEF_123"', "Dodaj do Radarr"):
            self.assertIn(text, page)
        for text in ("niepewne", "unsure", "Szukaj:", "image.tmdb.org"):
            self.assertNotIn(text, page)
        out = re.findall(r'<a href="https://[^>]*>', page.partition("<footer")[0])
        self.assertEqual((len(out), {'target="_blank" rel="noopener noreferrer"' in a for a in out}), (5, {True}))

    def test_uncertain_film_is_marked(self):
        self.on(movie(5, "Someone Else", 2011, **self.FULL))
        page = self.card()
        note = page.partition('class="maybe"')[2].partition("</p>")[0]
        self.assertIn("Dopasowanie niepewne.", note)
        self.assertIn("Oryginał &lt;&amp;&gt; / Someone Else (2011)", note)
        self.assertIn('class="poster unsure"', page)
        self.assertIn("IMDb <b>7,2</b>", page)
        self.assertNotIn("Tytuł oryginalny", page)
        self.assertIn("Wybierz film w Radarr", page)
        pick = self.card("/radarr?film=Nieobecny%7C2011")
        for text in (f"/cover/{self.ART}", "Metacritic <b>55</b>", "/title/tt0111161/", "/movie/5"):
            self.assertIn(text, pick)

    def test_several_or_no_films_show_only_search(self):
        for found in ([movie(5, "Someone", 2011, **self.FULL), movie(6, "Else", 2011, **self.FULL)], []):
            self.engine.radarr = radarr.Memory()
            self.engine.radarr.data["films"].clear()
            self.on(*found)
            page = self.card()
            for text in ("/cover/", "scores", "niepewne", "trakt.tv", "youtube", "Someone", "1 h 40 min"):
                self.assertNotIn(text, page)
            for text in ("Szukaj:", "https://www.imdb.com/find/?s=tt&amp;q=Nieobecny\"", "/search/movie?query=Nieobecny%20y%3A2011", "filmweb.pl"):
                self.assertIn(text, page)

    def test_uncertain_without_year_in_programme(self):
        entry = {"items": [{"tmdb": 5, "sure": False}]}
        self.assertEqual(radarr.shown(entry, {"year": None}), (None, False))
        self.assertEqual(radarr.shown(entry, {"year": 2011}), (entry["items"][0], False))
        self.assertEqual(radarr.shown({**entry, "pick": 5}, {"year": None}), (entry["items"][0], True))
        self.assertEqual(radarr.shown(None, {"year": 2011}), (None, False))

    def test_strange_data_is_dropped(self):
        poster = lambda url: [{"coverType": "poster", "remoteUrl": url}]
        for url in ("https://example.com/t/p/original/" + self.ART, "http://image.tmdb.org/t/p/original/" + self.ART,
                    "https://image.tmdb.org.example.com/t/p/original/" + self.ART, "https://image.tmdb.org/t/p/original/../config.json",
                    "https://image.tmdb.org/t/p/original/abcdefghijkl.svg", "https://image.tmdb.org/t/p/original/abcdefghijkl.jpg?x", None, 5):
            self.assertEqual(details.info({"images": poster(url)})["poster"], "", url)
        bad = details.info({"ratings": {"imdb": {"value": "9"}, "tmdb": {"value": 0}, "trakt": {"value": 11}, "metacritic": 5}, "genres": [1, None],
                            "imdbId": 'tt1"><script>', "youTubeTrailerId": "a b&c=dddd", "runtime": -5, "images": {"a": 1}})
        self.assertEqual({k: v for k, v in bad.items() if k != "at"},
                         {"ratings": {}, "imdb": "", "trailer": "", "run": 0, "genres": [], "poster": ""})
        self.assertEqual(details.info({"ratings": [], "images": None, "genres": None})["ratings"], {})

    def test_programme_describes_first(self):
        self.tv.data = programme(self.now).replace(
            b"<category>film</category></programme></tv>",
            f"<category>film</category><category>film obyczajowy</category><desc>Opis &lt;i&gt; z\n programu {'słowo ' * 200}</desc></programme></tv>".encode())
        self.on(movie(5, "Someone Else", 2011, **self.FULL))
        page = self.card()
        self.assertIn("· film obyczajowy</p>", page)
        self.assertIn("Opis &lt;i&gt; z programu słowo", page)
        self.assertIn("słowo…</summary>", page)
        self.assertNotIn("Opis Someone", page)
        self.assertLess(len(page.partition("<summary")[2].partition("</summary>")[0]), 700)

    def test_programme_saved_by_old_version_is_read_again(self):
        self.engine.run()
        cache = config.load_json("films.json", {})
        for f in cache["data"]:
            del f["cat"], f["text"]
        config.save_json("films.json", {**cache, "key": cache["key"][:2]})
        self.assertIn("text", epg.films(["K0", "K1", "K2"])[0])

    def test_old_memory_is_filled_once(self):
        self.on(movie(5, "Someone", 2011, **self.FULL), movie(6, "Else", 2011, **self.FULL))
        entry = self.engine.radarr.data["films"]["Nieobecny|2011"]
        entry["pick"] = 6
        for m in entry["items"]:
            del m["info"]
            m["state"] = "file"
        self.engine.radarr.save()
        self.engine.radarr = radarr.Memory()
        self.assertIn("Radarr uzupełnia plakaty i oceny: 0 z ", self.card())
        self.radarr.seen.clear()
        self.engine.run()
        asked = [p for _, p, _ in self.radarr.seen if "lookup" in p]
        self.assertEqual(sorted(p.partition("?")[0][-11:] + p[-1] for p in asked), ["lookup/tmdb5", "lookup/tmdb6"])
        entry = self.engine.radarr.data["films"]["Nieobecny|2011"]
        self.assertEqual((entry["pick"], [m["state"] for m in entry["items"]]), (6, ["file", "file"]))
        page = self.card()
        self.assertIn("IMDb <b>7,2</b>", page)
        self.assertNotIn("uzupełnia", page)
        self.radarr.seen.clear()
        self.engine.run()
        self.assertEqual([p for _, p, _ in self.radarr.seen if "lookup" in p], [])
        saved = config.load_json("radarr.json", {})["films"]["Nieobecny|2011"]["items"]
        self.assertEqual(saved[0]["info"]["ratings"]["imdb"], [7.2, 900])

    def test_failed_details_wait_an_hour(self):
        self.on(movie(5, "Someone Else", 2011, **self.FULL))
        good = self.items()[0].pop("info")
        self.radarr.fail.append(("GET", "lookup/tmdb", 503))
        self.engine.run()
        self.assertEqual(self.engine.radarr.error, "")
        page = self.card()
        self.assertIn("Dopasowanie niepewne.", page)
        self.assertNotIn("scores", page)
        self.radarr.fail.clear()
        self.radarr.seen.clear()
        self.engine.run()
        self.assertEqual([p for _, p, _ in self.radarr.seen if "lookup" in p], [])
        self.items()[0]["info"]["at"] -= radarr.HOUR
        self.engine.run()
        self.assertEqual(self.items()[0]["info"]["ratings"], good["ratings"])

    def test_three_failures_end_the_turn(self):
        films = [{"title": str(i), "year": 2000, "start": i, "ch": "K0"} for i in range(6)]
        memory, server = radarr.Memory(), mock.Mock()
        memory.data["films"] = {radarr.film_key(f): {"items": [{"tmdb": f["start"]}]} for f in films}
        server.details.side_effect = ValueError("x")
        memory.describe(server, films, self.now, lambda: False)
        self.assertEqual(server.details.call_count, 3)
        server.details.side_effect = lambda tmdb: {"at": self.now, "ratings": {}, "n": tmdb}
        memory.describe(server, films, self.now, lambda: True)
        self.assertEqual(server.details.call_count, 3)  # end of the round
        memory.describe(server, films, self.now, lambda: False)
        self.assertEqual(server.details.call_count, 6)  # the failed ones only after an hour
        server.details.side_effect = ConnectionRefusedError()
        self.assertRaises(ConnectionRefusedError, memory.describe, server, films, self.now + 2 * radarr.HOUR, lambda: False)

    def test_poster_through_panel(self):
        self.on(movie(77, "Nieobecny", 2011, **self.FULL))
        path = "/cover/" + self.ART
        good, self.cookie = self.cookie, None
        self.assertEqual((self.ask("GET", path).status, self.tmdb.seen), (401, []))
        self.cookie = good
        for other in ("/cover/", "/cover/abcdefghijklmn.jpg", "/cover/../config.json", "/cover/%2e%2e/config.json", path + "/x"):
            self.assertEqual(self.ask("GET", other).status, 404, other)
        self.assertEqual(self.tmdb.seen, [])  # the panel does not fetch foreign names
        for _ in range(2):
            r = self.ask("GET", path)
            self.assertEqual((r.status, r.getheader("Content-Type"), r.data), (200, "image/jpeg", JPEG))
            self.assertIn("private", r.getheader("Cache-Control"))
        self.assertEqual([p for _, p, _ in self.tmdb.seen], ["/t/p/w185/" + self.ART])
        self.engine.run()
        self.assertTrue(os.path.exists(config.path("tmdb-" + self.ART)))
        self.items()[0]["info"]["poster"] = ""
        self.engine.run()
        self.assertFalse(os.path.exists(config.path("tmdb-" + self.ART)))

    def test_poster_failures(self):
        self.on(movie(77, "Nieobecny", 2011, **self.FULL))
        path = "/cover/" + self.ART
        self.tmdb.data = b"<html>to nie obrazek</html>"
        self.assertEqual([self.ask("GET", path).status for _ in range(2)], [404, 404])
        self.assertEqual((len(self.tmdb.seen), details.FAILED[""]), (1, 0))  # only this poster waits
        details.FAILED.pop(self.ART)
        self.tmdb.data = JPEG
        with mock.patch.object(details.logos, "fetch", side_effect=TimeoutError) as fetch:
            self.assertEqual([self.ask("GET", path).status for _ in range(2)], [404, 404])
            self.assertEqual(fetch.call_count, 1)
        self.assertGreater(details.FAILED[""], time.time())  # no connection: a short break for everyone
        self.assertIn("Dodaj do Radarr", self.card())
        details.FAILED[""] = 0
        self.assertEqual(self.ask("GET", path).status, 200)

    def test_order_by_rating(self):
        rated = lambda tmdb, title, year, value, votes: movie(tmdb, title, year, ratings={"imdb": {"value": value, "votes": votes}} if value else {})
        self.plex.films, self.jelly.films = self.plex.films[2:], [{"Id": "b", "Name": "Prywatny", "ProductionYear": 2020}]
        self.radarr.found.update({"Pierwszy Film 1999": [rated(1, "Pierwszy Film", 1999, 6.4, 500)],
                                  "Drugi <Film> 2005": [rated(2, "Drugi <Film>", 2005, 5.1, 500)]})
        self.on(rated(77, "Nieobecny", 2011, 9.9, 3))
        titles = lambda page: re.findall(r"<h3>(.*?)</h3>", page)
        plain, sorted_ = self.card(), self.card("/missing?order=rating")
        self.assertEqual(titles(plain), ["Nieobecny", "Drugi &lt;Film&gt;", "Pierwszy Film"])
        self.assertIn('<a href="/missing" aria-current=true>Po terminie</a>', plain)
        self.assertIn('<a href="/missing?order=rating" aria-current=true>Po ocenie</a>', sorted_)
        self.assertEqual(titles(sorted_), ["Nieobecny", "Pierwszy Film", "Drugi &lt;Film&gt;"])
        self.assertEqual(titles(self.card('/missing?order="><b>')), titles(plain))
        item = lambda **r: {"info": {"ratings": r}}
        order = [item(imdb=[7.0, 50]), item(tmdb=[6.0, 900], imdb=[9.9, 49]), item(imdb=[9.8, 3]), item(trakt=[4.0, 1]), item(metacritic=[90, 0]), None]
        self.assertEqual(sorted(reversed(order[:4]), key=details.score), order[:4])
        self.assertEqual([details.score(x)[0] for x in order], [0, 0, 1, 1, 2, 2])

    def test_order_stays_after_click(self):
        self.on(movie(77, "Nieobecny", 2011, **self.FULL))
        self.assertIn('name="order" value="rating"', self.card("/missing?order=rating"))
        self.assertNotIn('name="order"', self.card())
        form = {"token": self.token, "film": "Nieobecny|2011", "tmdb": 78, "order": "rating"}
        page = self.ask("POST", "/radarr", form).text
        self.assertIn("Nie dodano do Radarr", page)
        self.assertIn('order=rating" aria-current=true', page)
        r = self.ask("POST", "/radarr", dict(form, tmdb=77))
        self.assertRegex(r.getheader("Location"), r"^/missing\?order=rating#f[0-9a-f]{8}$")
        self.assertRegex(self.ask("POST", "/radarr", dict(form, tmdb=77, order="//x")).getheader("Location"), r"^/missing#f[0-9a-f]{8}$")
        self.assertEqual(self.ask("GET", "/radarr?film=x&order=rating").getheader("Location"), "/missing?order=rating")

    def test_without_radarr(self):
        self.on(movie(77, "Nieobecny", 2011, **self.FULL), on=False)
        page = self.card("/missing?order=rating")
        self.assertIn("<h3>Nieobecny</h3>", page)
        self.assertIn("Szukaj:", page)
        for text in ("Radarr", "Po ocenie", "/cover/", "scores"):
            self.assertNotIn(text, page)

    def test_radarr_down_keeps_details(self):
        self.on(movie(77, "Nieobecny", 2011, **self.FULL))
        self.radarr.fail.append(("GET", "api", 503))
        self.engine.run()
        self.assertIn("IMDb <b>7,2</b>", self.card())


def openwebif(h, path, q, body):
    """s.channels: [(address, name)] of the first list, s.events: its programmes, s.login: "name:password" or ""."""
    s = h.server
    if s.login and h.headers.get("Authorization") != "Basic " + base64.b64encode(s.login.encode()).decode():
        return h.send({}, status=401)
    logos = lambda r: {"picon": getattr(s, "picons", {}).get(r, "/images/default_picon.png")} if q.get("picon") else {}
    services = lambda items: h.send({"services": [dict({"servicereference": r, "servicename": n}, **logos(r)) for r, n in items]})
    if path.startswith("/picon/"):
        return h.send(PNG + path.encode(), "image/png")
    if path == "/api/getservices":
        first = ('1:7:1:0:0:0:0:0:0:0:FROM BOUQUET "userbouquet.pl.tv" ORDER BY bouquet', "Polskie")
        second = ('1:7:1:0:0:0:0:0:0:0:FROM BOUQUET "userbouquet.fta.tv" ORDER BY bouquet', "FTA")
        return services(s.channels if q.get("sRef") == first[0] else [] if "sRef" in q else [first, second])
    if path == "/api/epgmulti" and "userbouquet.pl" in q.get("bRef", ""):
        return h.send({"events": s.events})
    h.send({}, status=404)


def broadcast_ref(n):
    return f"1:0:19:{n}:1:13E:820000:0:0:0:"


def event(n, title, start, **more):
    return dict({"sref": broadcast_ref(n), "title": title, "begin_timestamp": int(start), "duration_sec": 7200, "genreid": 21,
                 "genre": "Film/Dramat: komedia", "shortdesc": "", "longdesc": ""}, **more)


class ReceiverTest(Base):
    def setUp(self):
        super().setUp()
        stamp = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y%m%d%H%M%S +0000")
        self.tv.data = ('<tv><channel id="tvp1.pl"><display-name>TVP 1</display-name><icon src="/logo/1.png"/></channel>'
                        '<channel id="tvp2.pl"><display-name>TVP 2</display-name></channel>'
                        '<channel id="other.pl"><display-name>Inny</display-name></channel>'
                        f'<programme channel="tvp1.pl" start="{stamp(self.now - 600)}" stop="{stamp(self.now + 6600)}">'
                        '<title>Z linku</title><category>film</category></programme></tv>').encode()
        channels = [(broadcast_ref(1), "TVP 1 HD"), (broadcast_ref(2), "TVP2"), (broadcast_ref(3), "Nowy Kanał"),
                    ("1:64:1:0:0:0:0:0:0:0:", "--- znacznik ---"), ("1:0:2:9:1:13E:820000:0:0:0:", "Radio"),
                    ("4097:0:1:0:0:0:0:0:0:0:http%3a//u%3ahaslo@h/x", "Internet"),
                    ("1:0:1:0:0:0:0:0:0:0:http%3a//u%3ahaslo@h/y", "Internet 2")]
        long = ("Tytuł oryginalny: The Film\nUS,AU, 2013\nReżyseria: Anna Nowak\nWystępują: Jan Kos, Ewa Lis\n"
                "Długie streszczenie filmu, które ma ponad czterdzieści znaków.")
        self.films = [event(1, "Miniony Film", self.now - 7200, longdesc=long), event(2, "Film &amp; Spółka", self.now + 3600)]
        self.box = self.other(openwebif, login="", channels=channels, events=[
            *self.films,
            event(3, "Nowość (odc. 2)", self.now + 9000, shortdesc="Krótki opis.", longdesc="comedy drama (Poland, 2007)\n"
                  "director: Jan Kos\nactor: Ewa Lis"),
            *(event(1, f"Długi Serial {n} (odc. {n})", self.now + 20000 * n) for n in (1, 2, 3)),
            event(1, "Odcinek", self.now, genreid=240), event(1, "Krótki", self.now, duration_sec=1800),
            event(1, "Przyroda", self.now, genre="Film: dokumentalny"), event(1, "Zepsuty", self.now, begin_timestamp="x"),
            event(9, "Spoza listy", self.now), dict(event(1, "Z internetu", self.now), sref=channels[-1][0])])
        cfg = config.load()
        cfg["channels"] = ["tvp1.pl", "tvp2.pl"]
        config.save(cfg)
        self.engine.run()
        self.login()

    def pick(self, guide="receiver", **fields):
        """The decoder saved on its screen, then the guide chosen on its own. Returns the first answer with errors."""
        fields.setdefault("enigma2_url", self.box.url.partition("://")[2])
        decoder = {name: fields.pop(name) for name in list(fields) if name.startswith("enigma2_")}
        r = self.save("decoder", **{"enigma2_login": "", "enigma2_password": "", **decoder})
        if r.status != 303:
            return r
        fields.setdefault("epg_url", self.tv.url + "/tv.xml")
        fields.setdefault("channel", config.load()["channels"])
        return self.save("tv", guide=guide, **fields)

    def read_again(self):
        config.save_json("epg.json", dict(config.load_json("epg.json", {}), checked=0))
        return self.engine.run()

    def titles(self):
        return sorted((f["ch"], f["title"]) for f in epg.films(config.load()["channels"]))

    def test_films_of_the_receiver(self):
        self.assertEqual(self.pick().status, 303)
        status = self.engine.run()
        self.assertEqual(status["errors"], [])
        self.assertEqual(epg.names(), {"tvp1.pl": "TVP 1", "tvp2.pl": "TVP 2", "Nowy Kanał": "Nowy Kanał"})
        self.assertEqual(epg.icons(["tvp1.pl"]), {"tvp1.pl": "/logo/1.png"})  # the logo of the guide by link
        films = {f["title"]: f for f in epg.films(["tvp1.pl", "tvp2.pl", "Nowy Kanał"])}
        self.assertEqual(sorted(films), ["Film & Spółka", "Miniony Film", "Nowość"])
        first = films["Miniony Film"]
        self.assertEqual((first["ch"], first["year"], first["dir"], first["cast"], first["cat"]),
                         ("TVP 1", 2013, ["Anna Nowak"], ["Jan Kos", "Ewa Lis"], "komedia"))
        self.assertEqual(first["text"], "Długie streszczenie filmu, które ma ponad czterdzieści znaków.")
        self.assertEqual((films["Nowość"]["year"], films["Nowość"]["dir"], films["Nowość"]["text"]),
                         (2007, ["Jan Kos"], "Krótki opis."))
        self.assertEqual({method for method, _, _ in self.box.seen}, {"GET"})  # the receiver is only read
        with gzip.open(config.path("epg.gz")) as fh:
            written = fh.read().decode() + read("receiver.json").decode()
        self.assertNotIn("haslo", written)
        self.box.seen.clear()
        self.engine.run()
        self.assertEqual(self.box.seen, [])  # not before 3 hours

    def test_logos_of_the_receiver(self):
        self.box.login = "root:dobre"
        self.box.picons = {broadcast_ref(1): "/picon/TVP 1.png", broadcast_ref(3): "/picon/1_0_19_3.png"}
        self.pick(enigma2_login="root", enigma2_password="dobre", channel=["tvp1.pl", "tvp2.pl"])
        self.box.seen.clear()
        self.assertEqual(self.engine.run()["errors"], [])
        logos_now = config.load_json("logos.json", {})
        self.assertEqual(sorted(logos_now), ["TVP 1"])  # TVP2 has only the default one, and there is no other
        self.login()
        self.assertEqual(self.ask("GET", "/logo/" + logos_now["TVP 1"]).data, PNG + b"/picon/TVP%201.png")
        self.assertEqual([p for _, p, _ in self.box.seen if p.startswith(("/picon/", "/images"))], ["/picon/TVP%201.png?"])
        os.remove(config.path("guide-source.json"))  # a guide read by an older version: read again at once
        os.remove(config.path("logos.json"))
        self.assertEqual(self.engine.run()["errors"], [])
        self.assertEqual(config.load_json("logos.json", {}), logos_now)
        self.assertEqual({method for method, _, _ in self.box.seen}, {"GET"})
        self.assertEqual([receiver.picon(x) for x in ("/picon/../etc/passwd", "/images/default_picon.png",
                                                       "http://inny/picon/a.png", "/picon/a.png?x=1", None)], [""] * 5)

    def test_past_films_are_remembered(self):
        self.pick()
        self.engine.run()
        self.box.events = [self.films[1]]  # the receiver forgets what has been on
        self.read_again()
        self.assertEqual(self.titles(), [("TVP 1", "Miniony Film"), ("TVP 2", "Film & Spółka")])
        self.box.channels = self.box.channels[1:]  # even of a channel gone from the list
        self.read_again()
        self.assertIn(("TVP 1", "Miniony Film"), self.titles())
        saved = config.load_json("receiver.json", {})
        saved["films"].append(dict(saved["films"][0], title="Sprzed dwóch tygodni", start=int(self.now) - 14 * 86400))
        config.save_json("receiver.json", saved)
        self.box.events = [dict(self.films[1], title="Poprawiony tytuł")]  # the future is as the receiver says now
        self.read_again()
        self.assertEqual(self.titles(), [("TVP 1", "Miniony Film"), ("TVP 2", "Poprawiony tytuł")])

    def test_past_days_start_with_the_guide_by_link(self):
        stamp = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y%m%d%H%M%S +0000")
        past = lambda title, start: (f'<programme channel="tvp1.pl" start="{stamp(start)}" stop="{stamp(start + 7200)}">'
                                     f'<title>{title}</title><date>2001</date><category>film</category></programme>')
        self.tv.data = self.tv.data.replace(b"</tv>", (past("Przedwczorajszy", self.now - 2 * 86400)
                                                      + past("Ten sam pod innym tytułem", self.now - 7500) + "</tv>").encode())
        self.read_again()
        self.pick()
        self.engine.run()
        self.assertEqual([t for c, t in self.titles() if c == "TVP 1"], ["Miniony Film", "Przedwczorajszy"])
        self.box.events = [self.films[1]]
        self.read_again()
        self.assertEqual([t for c, t in self.titles() if c == "TVP 1"], ["Miniony Film", "Przedwczorajszy"])

    def test_back_to_the_guide_by_link(self):
        before = config.load()
        self.pick()
        cfg = config.load()
        self.assertEqual((cfg["guide"], cfg["epg_url"], cfg["channels"]), ("receiver", before["epg_url"], before["channels"]))
        self.engine.run()
        self.pick(channel=["tvp2.pl"])  # fewer ticks with the receiver
        self.assertEqual(config.load()["channels"], ["tvp2.pl"])
        self.assertEqual(self.pick(guide="own", channel=["tvp2.pl"]).status, 303)
        cfg = config.load()
        self.assertEqual((cfg["guide"], cfg["epg_url"], cfg["channels"]), ("", before["epg_url"], before["channels"]))
        self.engine.run()
        self.assertEqual(self.titles(), [("TVP 1", "Z linku")])
        self.pick(channel=["tvp1.pl"])
        self.assertEqual(config.load()["channels"], ["tvp2.pl"])  # as left the last time

    def test_new_address_of_the_receiver_keeps_the_ticks(self):
        self.pick()
        self.engine.run()
        self.pick(channel=["tvp2.pl"])
        self.pick(guide="own")
        self.pick()
        self.pick(channel=["tvp1.pl"], enigma2_url="192.0.2.1")
        self.assertEqual(config.load()["channels"], ["tvp1.pl"])

    def test_check_before_the_receiver_is_chosen(self):
        self.pick()  # saved with the address, then back to the link
        self.pick(guide="own")
        config.save(dict(config.load(), kept_channels={}))
        self.box.seen.clear()
        form = self.form(guide="receiver", channel=["tvp1.pl", "tvp2.pl", "other.pl"])
        answer = json.loads(self.ask("POST", "/guide-check", form).text)
        self.assertIn("nie ma w tym programie: Inny.", answer["text"])
        self.assertEqual({(method, "epg" in path) for method, path, _ in self.box.seen}, {("GET", False)})

    def test_settings_of_the_receiver(self):
        page = self.ask("GET", "/settings/tv").text
        self.assertRegex(page, r'name="guide" value="receiver"[^>]*>')
        self.assertIn("Dekoder (Enigma2)", page)
        r = self.pick(enigma2_url="")
        self.assertIn("Dekoder: podaj adres.", r.text)
        self.assertEqual(config.load()["guide"], "")
        self.assertEqual(self.pick(enigma2_login="root", enigma2_password="tajne-haslo").status, 303)
        page = self.ask("GET", "/settings/tv").text
        self.assertRegex(page, r'value="receiver" id="receiver" checked>')
        self.assertNotIn("tajne-haslo", page + self.ask("GET", "/settings/decoder").text)
        r = self.pick(enigma2_url="192.0.2.7", enigma2_login="root")
        self.assertIn("po zmianie adresu wpisz hasło jeszcze raz", r.text)
        self.assertEqual(config.load()["enigma2"]["url"], self.box.url.partition("://")[2])
        self.assertEqual(self.pick(enigma2_login="root").status, 303)  # the same address: the password stays
        self.assertEqual(config.load()["enigma2"]["password"], "tajne-haslo")
        r = self.pick(enigma2_url="http://u:sekret@192.0.2.7", enigma2_login="root")
        self.assertNotIn("sekret", r.text)

    def test_receiver_errors(self):
        self.box.login = "root:dobre"
        self.pick(enigma2_login="root", enigma2_password="zle")
        status = self.engine.run()
        self.assertIn("dekoder odrzucił login lub hasło (HTTP 401)", status["errors"][0])
        self.pick(enigma2_login="root", enigma2_password="dobre")
        self.assertEqual(self.read_again()["errors"], [])
        good = read("epg.gz")
        self.box.events = []
        self.assertIn("dekoder nie ma jeszcze programu TV", self.read_again()["errors"][0])
        self.assertEqual(read("epg.gz"), good)
        self.box.channels = []
        self.assertIn("nie ma kanałów TV", self.read_again()["errors"][0])
        self.assertEqual(self.titles()[0], ("TVP 1", "Miniony Film"))


class ServerGuideTest(Base):
    """The guide of Plex or of Jellyfin, and channel logos of the source of the guide."""

    def setUp(self):
        super().setUp()
        self.files = {"/logo/1.png": PNG + b"1", "/logo/2.png": PNG + b"2"}
        stamp = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y%m%d%H%M%S +0000")
        channel = lambda ident, name, n: (f'<channel id="{ident}"><display-name>{name}</display-name>'
                                          f'<icon src="http://127.0.0.1/logo/{n}.png"/></channel>')
        self.guide = ("<tv>" + channel("tvp1.pl", "TVP 1", 1) + channel("tvp2.pl", "TVP 2", 2)
                      + f'<programme channel="tvp1.pl" start="{stamp(self.now - 3 * 86400)}" stop="{stamp(self.now - 3 * 86400 + 7200)}">'
                        '<title>Z linku</title><date>2001</date><category>film</category></programme>'
                      f'<programme channel="tvp1.pl" start="{stamp(self.now + 3600)}" stop="{stamp(self.now + 7200)}">'
                        '<title>Jutro z linku</title><category>film</category></programme></tv>').encode()

        def answer(h, path, q, body):
            if path == "/tv.xml":
                return h.send(self.guide, "application/xml")
            h.send(self.files[path], "image/png") if path in self.files else h.send(b"", status=404)
        self.tv.answer = answer
        iso = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.0000000Z")

        def show(channel, name, start, genres=("komedia",), length=7200, **more):
            return dict({"Id": name, "ChannelId": channel, "Name": name, "StartDate": iso(start),
                         "EndDate": iso(start + length), "Genres": list(genres)}, **more)

        self.jelly.live = [{"Id": "c1", "Name": "TVP 1 HD", "ImageTags": {"Primary": "a1"}},
                           {"Id": "c2", "Name": "TVP2", "ImageTags": {}},
                           {"Id": "c3", "Name": "Nowy Kanał", "ImageTags": {"Primary": "a3"}}]
        self.jelly.shows = [
            show("c1", "Jeden Film", self.now + 3600, ProductionYear=2013, Overview="Streszczenie."),
            show("c2", "Drugi Film (2007)", self.now + 9000, ["film obyczajowy"]),
            show("c3", "Trzeci", self.now - 7200, ["komediodramat"], Overview="comedy (Poland, 1999) rest"),
            show("c1", "Serial", self.now + 20000, ["serial komediowy"]), show("c1", "Odcinek", self.now + 30000, IsSeries=True),
            show("c1", "Sezon", self.now + 40000, ParentIndexNumber=2), show("c1", "Przyroda", self.now + 50000, ["film dokumentalny"]),
            show("c1", "Koncert", self.now + 60000, ["program muzyczny"]), show("c1", "Krótki", self.now + 70000, length=1800),
            *(show("c1", f"Cykl (odc. {n})", self.now + 80000 + 8000 * n) for n in (1, 2, 3)),
            show("c1", "Bez gatunku", self.now + 120000, []), show("c1", "Za daleko", self.now + 9 * 86400)]
        media = lambda start, **on: {"beginsAt": int(start), "endsAt": int(start + 7200), **on}
        self.plex.guides = {"tv.plex.providers.epg.cloud:13": (
            [{"id": "p-1", "gridKey": "g1", "title": "TVP 1 HD", "callSign": "TVP1HD", "vcn": "1",
              "thumb": "https://pictures.example/tvp1.png"},
             {"id": "p-2", "gridKey": "g2", "title": "TVP 2", "callSign": "TVP2", "vcn": "2"}],
            [{"title": "Film z Plexa", "year": 2011, "summary": "Opis.", "Genre": [{"tag": "Komedia"}],
              "Director": [{"tag": "Jan Kos"}], "Media": [media(self.now + 3600, channelID="p-1")]},
             {"title": "Miniony z Plexa", "Genre": [{"tag": "Dramat"}], "Media": [media(self.now - 9000, channelID="g1")]},
             {"title": "Drugi z Plexa", "Genre": [{"tag": "Dramat"}],
              "Media": [media(self.now + 2 * 86400, channelCallSign="TVP2"), media(self.now + 99 * 86400, channelID="p-2")]},
             {"title": "Dokument", "Genre": [{"tag": "Dokumentalny"}], "Media": [media(self.now + 17000, channelID="p-1")]},
             {"title": "Obcy kanał", "Media": [media(self.now + 27000, channelID="zz")]}])}
        cfg = config.load()
        cfg["channels"] = ["tvp1.pl", "tvp2.pl"]
        config.save(cfg)
        self.assertEqual(self.engine.run()["errors"], [])
        self.login()

    def pick(self, guide, **fields):
        fields.setdefault("epg_url", self.tv.url + "/tv.xml")
        fields.setdefault("channel", config.load()["channels"])
        return self.save("tv", guide=guide, **fields)

    def read_again(self):
        config.save_json("epg.json", dict(config.load_json("epg.json", {}), checked=0))
        return self.engine.run()

    def titles(self, channel="TVP 1"):
        return sorted(f["title"] for f in epg.films(config.load()["channels"]) if f["ch"] == channel)

    def pictures(self):
        return config.load_json("logos.json", {})

    def test_films_of_jellyfin(self):
        self.jelly.most = 4  # the server may give less than asked for
        self.assertEqual(self.pick("jellyfin").status, 303)
        self.jelly.seen.clear()
        self.assertEqual(self.engine.run()["errors"], [])
        self.assertEqual(epg.names(), {"tvp1.pl": "TVP 1", "tvp2.pl": "TVP 2", "Nowy Kanał": "Nowy Kanał"})
        films = {f["title"]: f for f in epg.films(["tvp1.pl", "tvp2.pl", "Nowy Kanał"])}
        self.assertEqual(sorted(films), ["Drugi Film", "Jeden Film", "Trzeci", "Z linku"])
        self.assertEqual([films[t]["year"] for t in ("Jeden Film", "Drugi Film", "Trzeci")], [2013, 2007, 1999])
        self.assertEqual((films["Jeden Film"]["text"], films["Jeden Film"]["cat"]), ("Streszczenie.", "komedia"))
        self.assertEqual({method for method, path, _ in self.jelly.seen if "LiveTv" in path}, {"GET"})
        self.jelly.seen.clear()
        self.engine.run()
        self.assertEqual([p for _, p, _ in self.jelly.seen if "LiveTv" in p], [])  # not before 3 hours
        self.jelly.shows = [p for p in self.jelly.shows if p["Name"] == "Jeden Film"]  # what has been on is gone
        self.assertEqual(self.read_again()["errors"], [])
        self.assertEqual(self.titles(), ["Jeden Film", "Z linku"])
        cfg = config.load()
        cfg["channels"] = ["Nowy Kanał"]
        config.save(cfg)
        self.assertEqual(self.titles("Nowy Kanał"), ["Trzeci"])

    def test_films_of_plex(self):
        self.assertEqual(self.pick("plex").status, 303)
        self.plex.seen.clear()
        self.assertEqual(self.engine.run()["errors"], [])
        films = {f["title"]: f for f in epg.films(["tvp1.pl", "tvp2.pl"])}
        self.assertEqual(sorted(films), ["Drugi z Plexa", "Film z Plexa", "Miniony z Plexa", "Z linku"])
        first = films["Film z Plexa"]
        self.assertEqual((first["ch"], first["year"], first["dir"], first["text"], first["cat"]),
                         ("TVP 1", 2011, ["Jan Kos"], "Opis.", "Komedia"))
        self.assertEqual(films["Drugi z Plexa"]["ch"], "TVP 2")
        self.assertEqual({method for method, path, _ in self.plex.seen if "livetv" in path or "epg" in path}, {"GET"})
        guides, _ = self.plex.guides["tv.plex.providers.epg.cloud:13"]
        self.plex.guides = {"tv.plex.providers.epg.cloud:13": (guides, [  # Plex forgets what has been on
            {"title": "Film z Plexa", "Media": [{"beginsAt": int(self.now + 3600), "endsAt": int(self.now + 10800),
                                                 "channelID": "p-1"}]}])}
        self.assertEqual(self.read_again()["errors"], [])
        self.assertEqual(self.titles(), ["Film z Plexa", "Miniony z Plexa", "Z linku"])

    def test_logos_of_the_source_and_back(self):
        linked = dict(self.pictures())
        self.assertEqual(sorted(linked), ["TVP 1", "TVP 2"])
        self.pick("jellyfin")
        self.jelly.seen.clear()
        self.engine.run()
        jellyfin = dict(self.pictures())
        self.assertNotEqual(jellyfin["TVP 1"], linked["TVP 1"])  # the logo of Jellyfin
        self.assertEqual(jellyfin["TVP 2"], linked["TVP 2"])  # none there: as before
        self.assertIn("/Items/c1/Images/Primary", " ".join(p for _, p, _ in self.jelly.seen))
        self.assertEqual(self.ask("GET", "/logo/" + jellyfin["TVP 1"]).data, self.jelly.poster[1])
        self.pick("plex")
        self.plex.seen.clear()
        self.engine.run()
        self.assertNotIn(self.pictures()["TVP 1"], (linked["TVP 1"], jellyfin["TVP 1"]))
        asked = [urllib.parse.parse_qs(urllib.parse.urlsplit(p).query) for _, p, _ in self.plex.seen if "transcode" in p]
        self.assertEqual([q["url"] for q in asked], [["https://pictures.example/tvp1.png"]])  # through Plex
        self.files.clear()  # even with the site of the old logos down
        self.pick("own")
        self.engine.run()
        self.assertEqual(self.pictures(), linked)

    def test_logo_of_the_source_fails(self):
        linked = dict(self.pictures())
        self.pick("jellyfin")
        self.jelly.fail = [("GET", "/Images/Primary", 500)]
        self.assertEqual(self.engine.run()["errors"], [])
        self.assertEqual(self.pictures(), linked)

    def test_past_days_of_the_guide_before(self):
        self.pick("jellyfin")
        self.engine.run()
        self.pick("plex")
        self.engine.run()
        self.assertEqual(self.titles(), ["Film z Plexa", "Miniony z Plexa", "Z linku"])  # not what is still ahead
        self.assertEqual(self.titles("TVP 2"), ["Drugi z Plexa"])

    def test_a_channel_the_new_guide_lacks_is_told_despite_its_past_films(self):
        lineup, shown = self.plex.guides["tv.plex.providers.epg.cloud:13"]
        shown.append({"title": "Stary z Plexa", "Genre": [{"tag": "Dramat"}],
                      "Media": [{"beginsAt": int(self.now - 9000), "endsAt": int(self.now - 1800), "channelID": "p-2"}]})
        self.pick("plex")
        self.assertEqual(self.engine.run()["errors"], [])
        self.plex.guides = {"tv.plex.providers.epg.cloud:15": (lineup[:1], shown)}  # set up again, with fewer channels
        self.assertIn("1 wybrany kanał zniknął z programu TV: TVP 2.", " ".join(self.read_again()["errors"]))
        self.assertEqual(self.titles("TVP 2"), ["Stary z Plexa"])
        self.assertIn("1 zaznaczonego kanału nie ma w tym programie TV, więc jest pomijany: TVP 2.",
                      self.ask("GET", "/settings/tv").text)

    def shrink(self):
        """Plex with the first channel of the lineup only. Returns how to put it back."""
        before = dict(self.plex.guides)
        self.plex.guides = {g: (channels[:1], shown) for g, (channels, shown) in before.items()}
        return lambda: setattr(self.plex, "guides", before)

    def test_a_channel_the_guide_never_had_is_skipped_quietly(self):
        self.shrink()
        self.pick("plex")
        self.assertEqual(self.engine.run()["errors"], [])
        self.assertEqual(self.read_again()["errors"], [])
        self.assertEqual(config.load()["channels"], ["tvp1.pl", "tvp2.pl"])  # the tick stays
        page = self.ask("GET", "/settings/tv").text
        self.assertIn('id="lacking"><p class="note">1 zaznaczonego kanału nie ma w tym programie TV, więc jest pomijany: TVP 2.', page)
        self.assertRegex(page, r'value="tvp2\.pl" checked')
        self.pick("own")
        self.assertEqual(self.engine.run()["errors"], [])
        self.assertNotIn('id="lacking"', self.ask("GET", "/settings/tv").text)

    def test_a_channel_that_disappears_is_told_until_unticked_or_back(self):
        self.pick("plex")
        self.assertEqual(self.engine.run()["errors"], [])
        restore = self.shrink()
        told = "1 wybrany kanał zniknął z programu TV: TVP 2."
        for _ in range(2):
            self.assertIn(told, " ".join(self.read_again()["errors"]))
        restore()
        self.assertEqual(self.read_again()["errors"], [])
        self.shrink()
        self.assertIn(told, " ".join(self.read_again()["errors"]))
        self.pick("plex", channel=["tvp1.pl"])
        self.assertEqual(self.engine.run()["errors"], [])
        self.pick("plex", channel=["tvp1.pl", "tvp2.pl"])
        self.assertIn(told, " ".join(self.engine.run()["errors"]))
        self.pick("jellyfin")
        self.assertEqual(self.engine.run()["errors"], [])
        self.pick("plex")  # chosen anew without it: Settings tells, the start page does not
        self.assertEqual(self.engine.run()["errors"], [])

    def check(self, guide, **fields):
        fields.setdefault("epg_url", self.tv.url + "/tv.xml")
        fields.setdefault("channel", config.load()["channels"])
        r = self.ask("POST", "/guide-check", self.form(guide=guide, **fields))
        self.assertEqual(r.status, 200)
        return json.loads(r.text)

    def test_check_before_a_guide_is_chosen(self):
        self.shrink()
        before = (config.load(), read("epg.gz"), read("epg.json"), sorted(os.listdir(config.STATE_DIR)))
        self.plex.seen.clear()
        self.assertEqual(self.check("plex"), {"ok": False, "gone": ["tvp2.pl"], "left": 1, "channels": [["tvp1.pl", "TVP 1"]],
                                              "text": "1 zaznaczonego kanału nie ma w tym programie: TVP 2. "
                                                      "Wybierz, co z nim zrobić."})
        self.assertEqual({method for method, _, _ in self.plex.seen}, {"GET"})
        self.assertNotIn("/grid", " ".join(path for _, path, _ in self.plex.seen))  # the channels only
        self.jelly.seen.clear()
        self.assertEqual(self.check("jellyfin"), {"ok": True, "text": "Ten program ma wszystkie zaznaczone kanały."})
        self.assertNotIn("Programs", " ".join(path for _, path, _ in self.jelly.seen))
        self.files["/other.xml"] = b'<tv><channel id="tvp1.pl"><display-name>TVP 1</display-name></channel></tv>'
        self.assertIn("nie ma w tym programie: TVP 2.", self.check("own", epg_url=self.tv.url + "/other.xml")["text"])
        self.files["/other.xml"] = b"<tv></tv>"
        self.assertIn("Nie udało się sprawdzić kanałów", self.check("own", epg_url=self.tv.url + "/other.xml")["text"])
        self.assertIn("Nie udało się sprawdzić kanałów", self.check("own", epg_url=self.tv.url + "/none.xml")["text"])
        self.assertIn("musi zaczynać się od http", self.check("own", epg_url="file:///etc/passwd")["text"])
        self.assertIn("po zapisaniu serwera albo dekodera", self.check("receiver")["text"])
        self.plex.fail = [("GET", "/livetv/dvrs", 401)]
        self.assertIn("Plex: serwer odrzucił token lub klucz (HTTP 401)", self.check("plex")["text"])
        self.assertEqual((config.load(), read("epg.gz"), read("epg.json"), sorted(os.listdir(config.STATE_DIR))), before)
        token, self.token = self.token, "other"
        self.assertEqual(self.ask("POST", "/guide-check", self.form(guide="plex")).status, 303)
        self.token = token

    def test_check_on_the_way_back(self):
        self.pick("plex")
        self.engine.run()
        self.pick("plex", channel=["tvp1.pl"])
        answer = self.check("own", channel=["tvp1.pl"])
        self.assertEqual(answer, {"ok": True, "text": "Wróci zaznaczenie z czasu, gdy ten program był wybrany. "
                                                     "Ten program ma wszystkie zaznaczone kanały."})

    def test_untick_the_missing_ones_when_the_guide_is_picked(self):
        self.shrink()
        before = self.ask("GET", "/settings/tv").text
        self.assertRegex(before, r'id="gone"[^>]* hidden>')
        self.assertRegex(before, r'name="gone" value="drop" data-hint="[^"]+" checked disabled')
        self.pick("plex", gone="drop", lacked=["tvp2.pl"])
        self.assertEqual(config.load()["channels"], ["tvp1.pl"])
        self.assertEqual(self.engine.run()["errors"], [])
        self.assertNotIn('id="lacking"', self.ask("GET", "/settings/tv").text)
        self.pick("own")  # the guide left has all its ticks back
        self.assertEqual(config.load()["channels"], ["tvp1.pl", "tvp2.pl"])

    def test_choose_the_channels_anew(self):
        self.shrink()
        r = self.pick("plex", gone="fresh", channel=None)
        self.assertIn("Wybierz choć jeden kanał.", r.text)  # never an empty list
        self.assertEqual((config.load()["guide"], config.load()["channels"]), ("", ["tvp1.pl", "tvp2.pl"]))
        self.assertRegex(r.text, r'value="tvp2\.pl" checked')  # the list is back for another choice
        self.pick("plex", gone="fresh", channel=["tvp1.pl"])
        self.assertEqual(config.load()["channels"], ["tvp1.pl"])
        self.pick("own", gone="fresh", channel=["tvp2.pl"])  # not replaced by the ticks of the earlier time
        self.assertEqual(config.load()["channels"], ["tvp2.pl"])
        self.pick("plex")
        self.assertEqual(config.load()["channels"], ["tvp1.pl"])

    def test_unticking_all_is_refused_and_the_choice_needs_another_guide(self):
        r = self.pick("plex", gone="drop", lacked=["tvp1.pl", "tvp2.pl"])
        self.assertIn("Wybierz choć jeden kanał.", r.text)
        self.assertEqual(config.load()["channels"], ["tvp1.pl", "tvp2.pl"])
        self.pick("own", gone="drop", lacked=["tvp2.pl"])  # the same guide: nothing to choose
        self.assertEqual(config.load()["channels"], ["tvp1.pl", "tvp2.pl"])
        self.files["/other.xml"] = b'<tv><channel id="x.pl"><display-name>X</display-name></channel></tv>'
        answer = self.check("own", epg_url=self.tv.url + "/other.xml")
        self.assertEqual((answer["gone"], answer["left"], answer["channels"]), (["tvp1.pl", "tvp2.pl"], 0, [["x.pl", "X"]]))
        self.assertNotIn("gone", self.check("jellyfin"))

    def test_untick_the_missing_ones_of_the_chosen_guide(self):
        self.shrink()
        self.pick("plex")
        self.engine.run()
        page = self.ask("GET", "/settings/tv").text
        self.assertIn('<button class="btn sm" form="untick">Odznacz brakujące</button>', page)
        self.assertIn('<form id="untick" method="post" action="/untick" hidden>', page)
        before = config.load()
        token, self.token = self.token, "other"
        self.ask("POST", "/untick", {"token": self.token})
        self.assertEqual(config.load(), before)
        self.token = token
        r = self.ask("POST", "/untick", {"token": self.token})
        self.assertEqual((r.status, r.getheader("Location")), (303, "/settings/tv"))
        self.assertEqual(config.load(), dict(before, channels=["tvp1.pl"]))  # nothing else changes
        self.assertNotIn('id="lacking"', self.ask("GET", "/settings/tv").text)
        config.save(before)
        self.ask("POST", "/untick", {"token": self.token, "channel": ["tvp2.pl"]})  # all of the list would go
        self.assertEqual(config.load(), before)
        config.save(dict(before, channels=["tvp2.pl"]))
        self.assertNotIn('form="untick"', self.ask("GET", "/settings/tv").text)
        config.save(before)
        self.ask("POST", "/untick", {"token": self.token, "channel": ["tvp1.pl", "tvp2.pl", "new"]})
        self.assertEqual(config.load()["channels"], ["tvp1.pl", "new"])  # a tick not saved yet stays

    def test_the_message_about_a_channel_that_disappeared_links_to_unticking(self):
        self.pick("plex")
        self.engine.run()
        self.assertNotIn("/settings/tv#lacking", self.ask("GET", "/").text)
        self.shrink()
        self.read_again()
        self.assertIn('<a href="/settings/tv#lacking">Odznacz brakujące</a>', self.ask("GET", "/").text)
        self.ask("POST", "/untick", {"token": self.token})
        self.assertEqual(self.engine.run()["errors"], [])
        self.assertNotIn("/settings/tv#lacking", self.ask("GET", "/").text)

    def test_without_a_guide_there(self):
        self.pick("plex")
        self.engine.run()
        good = read("epg.gz")
        guides, self.plex.guides = self.plex.guides, {}
        self.assertIn("Plex nie ma programu TV", self.read_again()["errors"][0])
        self.plex.guides = {g: (c, []) for g, (c, _) in guides.items()}
        self.assertIn("Plex nie pobrał jeszcze swojego programu TV", self.read_again()["errors"][0])
        self.plex.fail = [("GET", "/livetv/dvrs", 401)]
        self.assertIn("Plex: serwer odrzucił token lub klucz (HTTP 401)", self.read_again()["errors"][0])
        self.assertEqual(read("epg.gz"), good)
        self.jelly.live = []
        self.pick("jellyfin")
        self.assertIn("Jellyfin nie ma kanałów TV", self.engine.run()["errors"][0])

    def test_settings_of_a_server_guide(self):
        page = self.ask("GET", "/settings/tv").text
        for kind in ("plex", "jellyfin"):
            self.assertRegex(page, rf'name="guide" value="{kind}"[^>]*>')
        saved = config.load()["plex"]["key"]
        self.change(plex_key="")
        r = self.pick("plex")
        self.assertIn("Plex: aby brać z niego program TV", r.text)
        self.assertEqual(config.load()["guide"], "")
        self.change(plex_key=saved)
        self.assertEqual(self.save("plex", plex_on=None).status, 303)  # rows off, the guide all the same
        self.assertEqual(self.pick("plex").status, 303)
        self.engine.run()
        self.assertRegex(self.ask("GET", "/settings/tv").text, r'value="plex" checked>')
        before = config.load()
        r = self.save("plex", plex_url="", plex_on=None, plex_lib=None)  # the guide would be left without its server
        self.assertIn("Plex: z tego serwera bierze się program TV", r.text)
        self.assertEqual(config.load(), before)
        self.pick("own")
        cfg = config.load()
        self.assertEqual(cfg["guide"], "")
        self.assertEqual(sorted(cfg["kept_channels"]), sorted(["plex", epg.source(self.tv.url + "/tv.xml")]))


class LibraryTest(Base):
    """A library fetched piece by piece."""

    def films(self, cut):
        """cut(list, start, how many) -> (part, total count)"""
        every = [{"ratingKey": str(i), "title": f"F{i}", "year": 2000} for i in range(7)]
        asked = []

        def answer(h, path, q, body):
            start, size = q.get("X-Plex-Container-Start"), q.get("X-Plex-Container-Size")
            asked.append(start)
            part, total = cut(every, int(start), int(size)) if size else (every, None)
            h.send({"MediaContainer": {"Metadata": part, **({"totalSize": total} if total is not None else {})}})

        s = start(answer)
        self.addCleanup(s.server_close), self.addCleanup(s.shutdown)
        with mock.patch.object(servers, "PART", 3):
            found = servers.Plex({"url": s.url, "key": "x"}).films("1")
        return [m["id"] for m in found], asked

    def test_parts(self):
        ids = [str(i) for i in range(7)]
        self.assertEqual(self.films(lambda all, start, n: (all[start:start + n], 7)), (ids, ["0", "3", "6"]))
        self.assertEqual(self.films(lambda all, start, n: (all, 7)), (ids, ["0"]))  # the server does not split
        self.assertEqual(self.films(lambda all, start, n: (all[:n], None)), (ids, ["0", None]))  # does not give a count
        self.assertEqual(self.films(lambda all, start, n: (all[start:start + n] if start < 3 else [], 7)), (ids, ["0", "3", None]))
        self.assertEqual(self.films(lambda all, start, n: (all[max(0, start - 1):start + n], 7))[0], ids)  # repeats
        self.assertEqual(self.films(lambda all, start, n: ([], 0)), ([], ["0"]))


class LanguageTest(Base):
    """English is the default, Polish a catalog; an install of the Polish-only version is updated once."""

    def titles(self):
        return ({cid: c["title"] for cid, c in self.plex.colls.items()}, {cid: c["Name"] for cid, c in self.jelly.colls.items()})

    def new_install(self):
        os.remove(config.path("config.json"))

    def test_catalog_is_complete(self):
        fields = lambda text: {name for _, name, _, _ in string.Formatter().parse(text) if name}
        used = 0
        for path in glob.glob(os.path.join(os.path.dirname(web.__file__), "*.py")):
            if path.endswith("i18n.py"):
                continue
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                f = node.func
                name = (f.id if isinstance(f, ast.Name) else
                        f.attr if isinstance(f, ast.Attribute) and getattr(f.value, "id", "") == "i18n" else "")
                args = node.args[:1] if name in ("t", "mark") else node.args[1:3] if name == "n" else []
                if not args or not all(isinstance(a, ast.Constant) for a in args):
                    continue  # a constant marked earlier
                used += 1
                key, english = args[0].value, args[-1].value
                self.assertIn(key, i18n.PL, path)
                value = i18n.PL[key]
                self.assertEqual(isinstance(value, tuple), name == "n", key)
                for polish in value if isinstance(value, tuple) else [value]:
                    self.assertTrue(fields(polish) <= fields(english) | ({"count"} if name == "n" else set()), key)
                    self.assertTrue(name == "n" or fields(polish) == fields(english), key)
        self.assertGreater(used, 200)

    def test_plural_forms(self):
        forms = lambda: [i18n.n(n, "{count} film", "{count} films") for n in (1, 2, 5, 12, 22)]
        with i18n.using("en"):
            self.assertEqual(forms(), ["1 film", "2 films", "5 films", "12 films", "22 films"])
        with i18n.using("pl"):
            self.assertEqual(forms(), ["1 film", "2 filmy", "5 filmów", "12 filmów", "22 filmy"])

    def test_english_panel_has_no_polish(self):
        data = programme(self.now)
        for polish, english in (("Pierwszy Film", "First Film"), ("Drugi", "Second"), ("Nieobecny", "Absent"), ("Ktoś Inny", "Someone Else")):
            data = data.replace(polish.encode(), english.encode())
        self.tv.data = data
        self.plex.films[0]["title"] = self.jelly.films[0]["Name"] = "First Film"
        self.plex.films[1]["title"], self.plex.films[2]["title"] = "Second <Film>", "Private"
        rad = start(fake_radarr, app="Radarr", movies={}, polish={}, added=[], refuse="", found={})
        self.addCleanup(rad.server_close)
        self.addCleanup(rad.shutdown)
        cfg = config.load()
        cfg["language"] = "en"
        cfg["radarr"].update(on=True, url=rad.url, key=KEY["radarr"])
        config.save(cfg)
        self.engine.run()
        pages = [self.ask("GET", "/").text]  # the sign-in page
        self.login()
        today = date.today().isoformat()
        screens = [f"/settings/{topic}" for topic in prefs.SCREENS]
        for path in ("/", "/missing", "/missing?order=rating", "/settings", *screens, "/setup", "/setup?step=guide", "/then",
                     f"/then?ch=K0&day={today}&at=23:59", "/?hidden=x", "/program", "/program?q=a", "/program?q=zzz", "/mine",
                     "/setup?step=channels", "/setup?step=radarr", "/setup?step=done", "/nothing-here", "/manifest.webmanifest"):
            pages.append(self.ask("GET", path).text)
        bad = dict(plex_url="x", jellyfin_url="x", radarr_url="x", enigma2_url="a b", epg_url="x", channel=None, days="x")
        pages += [self.save(topic, **bad).text for topic in prefs.SAVERS]
        pages.append(self.ask("POST", "/settings", self.form()).text)
        pages.append(self.ask("GET", "/settings/tv?saved=1").text)
        self.assertIn("Now on TV", pages[1])
        self.assertIn('<html lang="en">', pages[1])
        parts = lambda texts: {part.strip(" .,:;()") for text in texts for part in re.split(r"\{\w+\}", text)}
        values = [v for value in i18n.PL.values() for v in (value if isinstance(value, tuple) else [value])]
        english = " ".join(parts(i18n.PL))
        polish = sorted(x for x in parts(values) if len(x) >= 4 and x not in english)
        self.assertGreater(len(polish), 150)
        polish.remove("Filmy")  # the name of a library on the fake servers
        for page in pages:
            page = json.dumps(json.loads(page), ensure_ascii=False) if page.startswith("{") else page
            self.assertNotRegex(page, "[ąćęłńśźżĄĆĘŁŃŚŹŻ„]")
            for text in polish:
                self.assertNotRegex(page, rf"(?<!\w){re.escape(text)}(?!\w)")

    def test_switching_the_language_renames_the_rows(self):
        self.row("today", name="Moje dzisiejsze")
        self.engine.run()
        before = self.titles()
        self.assertIn("Teraz w TV", before[0].values())
        self.login()
        cfg = config.load()
        rows = {f"row_{key}_{part}": value for key in config.ROWS[:4]
                for part, value in (("on", 1), ("name", config.row_name(cfg, key)))}
        self.assertEqual(self.save("collections", **rows).status, 303)
        self.assertEqual(self.save("view", language="en").status, 303)
        cfg = config.load()
        self.assertEqual((cfg["language"], cfg["rows"]["now"]["name"], cfg["rows"]["today"]["name"]), ("en", "", "Moje dzisiejsze"))
        self.engine.run()
        for old, new in zip(before, self.titles()):
            self.assertEqual(set(old), set(new))  # the same collections, renamed
            self.assertIn("Now on TV", new.values())
            self.assertIn("Moje dzisiejsze", new.values())
            self.assertNotIn("Teraz w TV", new.values())

    def test_first_password_page_follows_the_browser(self):
        self.new_install()
        page = self.ask("GET", "/", Accept_Language="pl-PL,pl;q=0.9,en;q=0.8").text
        for text in ('<html lang="pl">', "Ustaw hasło do panelu", '<option value="pl" selected'):
            self.assertIn(text, page)
        for header in ({"Accept_Language": "de-DE,de;q=0.9,en;q=0.5,pl;q=0.1"}, {}):
            page = self.ask("GET", "/", **header).text
            for text in ('<html lang="en">', "Set a panel password", '<option value="en" selected'):
                self.assertIn(text, page)
        self.assertIn("Hasło jest za krótkie.", self.first("x", language="pl").text)
        self.assertEqual(self.first(PASSWORD, language="pl").status, 303)
        cfg = config.load()
        self.assertEqual((cfg["language"], cfg["epg_url"]), ("pl", config.POLISH_GUIDE["epg_url"]))
        self.assertIn("Podaj hasło do panelu.", self.ask("GET", "/", Accept_Language="en").text)

    def test_new_english_install_without_a_tv_guide(self):
        self.new_install()
        self.assertEqual(self.first(PASSWORD, language="en").status, 303)
        self.login()
        cfg = config.load()
        self.assertEqual((cfg["language"], cfg["epg_url"], cfg["channels"]), ("en", "", []))
        self.assertIn("No TV guide yet", self.engine.run()["errors"][0])
        self.assertIn("Choose a TV guide or type your own link", self.ask("GET", "/settings/tv").text)
        form = {"token": self.token, "shown": "channels", "epg_url": self.tv.url, "day_start": 5, "interval_min": 5}
        self.assertEqual(self.ask("POST", "/settings/tv", form).status, 303)  # no channels to choose from yet
        self.assertIn("No channels selected", self.engine.run()["errors"][0])
        self.assertIn('name="channel" value="K0"', self.ask("GET", "/settings/tv").text)
        self.assertIn("Choose at least one channel.", self.ask("POST", "/settings/tv", form).text)

    def test_ready_guides_by_country(self):
        self.login()
        picked = lambda page: re.findall(r'name="guide" value="([^"]*)"[^>]* checked>', page)
        chosen = lambda page: re.findall(r'<option value="([A-Z]*)" selected>', page)
        field = lambda page: re.search(r'name="epg_url" value="([^"]*)"', page)[1]
        page = self.ask("GET", "/settings/tv").text  # an address of one's own
        self.assertEqual((picked(page), chosen(page)[:1], field(page)), (["own"], ["PL"], config.load()["epg_url"]))
        for code, name, items in guides.COUNTRIES:
            self.assertIn(f'data-country="{code}"', page)
            for guide in items:
                self.assertTrue(guide.url.startswith("https://") and "?" not in guide.url, guide.url)
                self.assertIn(f'value="{guide.url}"', page)
        self.assertRegex(page, r'id="switched"[^>]* hidden>')  # shown by the script when another guide is picked
        self.assertIn("8 minionych dni", page)
        french = "https://xmltvfr.fr/xmltv/xmltv.xz"  # listed under more than one country
        for country, expected in (("BE", "BE"), ("", "BE"), ("PL", "FR")):
            form = self.form(shown="channels", guide=french, guide_country=country, epg_url="https://typed.example/other.xml")
            if not country:
                del form["guide_country"]  # the saved one stays
            self.assertEqual(self.ask("POST", "/settings/tv", form).status, 303)
            cfg = config.load()
            self.assertEqual((cfg["epg_url"], cfg["guide_country"], cfg["channels"]), (french, expected, ["K0", "K1"]))
        config.save(dict(config.load(), guide_country="BE"))
        page = self.ask("GET", "/settings/tv").text
        self.assertEqual((picked(page), chosen(page), field(page)), ([french], ["BE"], ""))
        self.assertIn("jeszcze nie jest pobrana", page)  # not downloaded yet: no list of another guide
        for typed, country in (("https://epg.ovh/plar.gz", "PL"), ("https://example.org/tv.xml", "")):
            form = self.form(shown="channels", guide="own", guide_country="BE", epg_url=typed)
            self.assertEqual(self.ask("POST", "/settings/tv", form).status, 303)
            self.assertEqual((config.load()["epg_url"], config.load()["guide_country"]), (typed, country))
        r = self.save("tv", guide="own", epg_url="")
        self.assertIn("musi zaczynać się od http", r.text)
        self.assertEqual(config.load()["epg_url"], "https://example.org/tv.xml")
        r = self.save("tv", guide=french, guide_country="CH", interval_min="x")  # a form with an error
        self.assertEqual((picked(r.text), chosen(r.text)), ([french], ["CH"]))
        self.assertIn('id="switched"', r.text)
        self.assertNotRegex(r.text, r'id="switched"[^>]* hidden>')

    def test_english_guide_categories(self):
        for kind in ("movie", "movies", "feature film", "drama movie", "film / thriller", "western"):
            self.assertTrue(epg.is_film(kind), kind)
        for kind in ("series", "drama series", "documentary film", "film, soap", "sitcom", "short film", "news"):
            self.assertFalse(epg.is_film(kind), kind)

    def test_guide_categories_of_other_countries(self):
        for kind in ("komedie", "komedija", "filmy", "elokuvat", "filme | drama", "movies | action", "филм"):
            self.assertTrue(epg.is_film(kind), kind)
        for kind in ("erotiek | film", "filme | documentário", "filme, documentár", "filmy, seriál", "film magazín",
                     "филм, сериал", "документален филм"):
            self.assertFalse(epg.is_film(kind), kind)

    def old_install(self):
        """Files as the Polish-only version wrote them."""
        row = lambda on, name, own=True, shared=True, recommended=True: {
            "on": on, "name": name, "own": own, "shared": shared, "recommended": recommended}
        rows = {"teraz": row(True, "Teraz w TV", shared=False, recommended=False), "dzis": row(True, "Dziś w TV"),
                "wczoraj": row(False, "Wczoraj w TV", shared=False), "przedwczoraj": row(False, "Przedwczoraj w TV", shared=False),
                "ostatnie": row(True, "Z ostatnich 3 dni w TV")}
        config.save_json("config.json", {
            "epg_url": "https://epg.ovh/plar.gz", "channels": ["TVP 1"], "days": 3, "day_start": 5, "rows": rows,
            "record": {"before": 5, "after": 15, "jellyfin": False, "enigma2": True}, "password": "salt$hash",
            "home": {"telewizor": False, "na-zywo": False, "liczby": True, "teraz": True, "dzis": True, "wczoraj": False,
                     "przedwczoraj": False, "ostatnie": True}})
        config.save_json("state.json", {"plex": {"1": {"teraz": "30", "dzis": "20", "ostatnie": "27"}},
                                        "jellyfin": {"8f01": {"dzis": "32f6", "teraz": "a41a"}}})
        config.save_json("shown.json", {"plex-1": {"teraz": [True, False, False], "dzis": [True, True, True]},
                                        "jellyfin-8f01": [True, False], "new": {"plex-1": ["30"]}})
        config.save_json("status.json", {"rows": {"teraz": [], "ostatnie": []}, "servers": {
            "plex": {"name": "p", "libraries": {"1": {"films": 2, "rows": {"teraz": 1, "dzis": 2}}}}}})
        config.save_json("radarr.json", {"url": "u", "films": {"a|1": {"items": [
            {"info": {"genres": ["komedia", "kryminał", "nieznany"]}}, {"tmdb": 1}]}}})

    def test_update_of_a_polish_install(self):
        self.old_install()
        self.assertTrue(migrate.run())
        cfg = config.load()
        self.assertEqual((cfg["language"], cfg["password"], cfg["epg_url"]), ("pl", "salt$hash", "https://epg.ovh/plar.gz"))
        self.assertEqual({key: (row["on"], row["name"], row["shared"]) for key, row in cfg["rows"].items()},
                         {"now": (True, "", False), "today": (True, "", True), "yesterday": (False, "", False),
                          "two_days_ago": (False, "", False), "recent": (True, "Z ostatnich 3 dni w TV", True)})
        self.assertEqual([config.row_name(cfg, key) for key in ("now", "recent")], ["Teraz w TV", "Z ostatnich 3 dni w TV"])
        self.assertEqual(cfg["home"], {"tv": False, "live": False, "tiles": True, "now": True, "today": True, "yesterday": False,
                                       "two_days_ago": False, "recent": True})
        self.assertEqual(config.load_json("state.json", {}), {"plex": {"1": {"now": "30", "today": "20", "recent": "27"}},
                                                              "jellyfin": {"8f01": {"today": "32f6", "now": "a41a"}}})
        self.assertEqual(config.load_json("shown.json", {}), {"plex-1": {"now": [True, False, False], "today": [True, True, True]},
                                                              "jellyfin-8f01": [True, False], "new": {"plex-1": ["30"]}})
        status = config.load_json("status.json", {})
        self.assertEqual((list(status["rows"]), list(status["servers"]["plex"]["libraries"]["1"]["rows"])),
                         (["now", "recent"], ["now", "today"]))
        self.assertEqual(config.load_json("radarr.json", {})["films"]["a|1"]["items"][0]["info"]["genres"],
                         ["Comedy", "Crime", "nieznany"])
        self.assertFalse(migrate.run())  # only once

    def test_update_keeps_the_collections(self):
        self.row("today", name="Moje dzisiejsze")
        self.engine.run()
        before, ids = self.titles(), config.load_json("state.json", {})
        back = {new: old for old, new in migrate.ROWS.items()}
        cfg = config.load_json("config.json", {})
        del cfg["language"]
        cfg["rows"] = {back[key]: dict(row, name=row["name"] or (config.default_name(key, 3) if key != "recent" else ""))
                       for key, row in cfg["rows"].items()}
        config.save_json("config.json", cfg)
        config.save_json("state.json", {kind: {lib: migrate.renamed(rows, back) for lib, rows in libs.items()}
                                        for kind, libs in ids.items()})
        self.assertTrue(migrate.run())
        Engine().run()
        self.assertEqual((self.titles(), config.load_json("state.json", {})), (before, ids))

    def test_update_stops_at_a_damaged_state(self):
        self.old_install()
        config.save_bytes("state.json", b"{")
        before = read("config.json")
        self.assertRaises(RuntimeError, migrate.run)
        self.assertEqual(read("config.json"), before)


class SecurityTest(Base):
    """One test per finding of the security review, and what must keep working next to it."""

    def client(self, kind, server):
        cls = radarr.Radarr if kind == "radarr" else servers.KINDS[kind]
        return cls({"url": server.url, "key": KEY[kind]})

    def test_key_is_not_sent_to_another_port(self):
        other = self.other()  # the same computer, another port
        config.load()  # Polish messages
        for kind in ("plex", "jellyfin", "radarr"):
            server = self.other()
            server.redirect = other.url
            client = self.client(kind, server)
            for request in (lambda: client.call("/x"), lambda: client.image("/x.png"), lambda: client.call("/x", "POST", {})):
                self.assertRaisesRegex(RuntimeError, "przekierowuje", request)
        self.assertEqual(other.seen, [])

    def test_redirect_within_the_server_is_followed(self):
        def answer(h, path, q, body):
            if path == "/old":
                return h.send(b"", status=302, Location="/new")
            h.send({"path": path, "key": h.headers.get("X-Plex-Token")})
        self.assertEqual(self.client("plex", self.other(answer)).call("/old"), {"path": "/new", "key": KEY["plex"]})

    def test_redirect_with_a_name_in_the_address_is_refused(self):
        server = self.other()
        server.redirect = server.url.replace("//", "//user@")
        self.assertRaises(RuntimeError, self.client("plex", server).call, "/x")
        self.assertEqual(len(server.seen), 1)

    def test_addresses_at_home_are_not_on_the_internet(self):
        for address in ("8.8.8.8", "185.199.108.133", "2606:4700::1111"):
            net.internet(address)
        for address in ("127.0.0.1", "10.0.0.1", "172.16.5.5", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0",
                        "224.0.0.1", "::1", "::", "fe80::1%eth0", "fd00::1", "::ffff:10.0.0.1"):
            self.assertRaises(RuntimeError, net.internet, address)

    def test_guide_and_logo_may_not_be_redirected_into_the_home_network(self):
        other = self.other(lambda h, *a: h.send(PNG, "image/png"))
        self.tv.redirect = other.url
        for fetch in (lambda: epg.download(self.tv.url + "/tv.xml"), lambda: logos.fetch(self.tv.url + "/a.png")):
            self.assertRaisesRegex(RuntimeError, "not followed|nie przechodzi", fetch)
        self.assertEqual(other.seen, [])

    def test_guide_redirects_that_are_followed(self):
        guide = programme(self.now)

        def moved(h, path, q, body):
            if path == "/tv.xml":
                return h.send(b"", status=301, Location="/real.xml")
            h.send(guide, "application/xml")
        self.assertTrue(epg.download(self.other(moved).url + "/tv.xml"))  # the same address, even at home
        config.save_json("epg.json", {})
        other = self.other(lambda h, *a: h.send(guide, "application/xml"))
        self.tv.redirect = other.url
        with mock.patch.object(net, "internet"):  # as if the other address were a public one
            self.assertTrue(epg.download(self.tv.url + "/tv.xml"))
        self.assertEqual(len(other.seen), 1)

    def test_redirects_by_protocol(self):
        def follow(old, new):
            return net.Elsewhere().redirect_request(urllib.request.Request(old), None, 302, "Found", {}, new)
        self.assertFalse(follow("http://a.example/g", "http://a.example/h").must_be_public)
        for old, new in (("http://a.example/g", "https://a.example/g"), ("https://a.example/g", "https://b.example/g")):
            self.assertTrue(follow(old, new).must_be_public)
        for old, new in (("https://a.example/g", "http://a.example/g"), ("http://a.example/g", "ftp://a.example/g")):
            self.assertRaises(RuntimeError, follow, old, new)

    def test_redirect_checked_behind_a_proxy(self):
        req = urllib.request.Request("http://inside.example/g")
        req.must_be_public = True
        req.set_proxy("proxy.example:3128", "http")
        found = lambda ip: [(2, 1, 6, "", (ip, 0))]
        with mock.patch.object(net.socket, "getaddrinfo", return_value=found("192.168.1.10")):
            self.assertRaises(RuntimeError, net.connection, req, http.client.HTTPConnection)
        with mock.patch.object(net.socket, "getaddrinfo", return_value=found("8.8.8.8")):
            self.assertIs(net.connection(req, http.client.HTTPConnection), http.client.HTTPConnection)

    def test_first_password_needs_the_setup_code(self):
        config.save(dict(config.load(), password=""))
        with self.assertLogs("antenarr", "INFO") as logs:
            page = self.ask("GET", "/").text
        code = config.setup_code()
        self.assertIn("?code=" + code, "\n".join(logs.output))  # how a Docker user learns it
        self.assertEqual(os.stat(config.path("setup-code")).st_mode & 0o777, 0o600)
        self.assertNotIn(code, page)
        self.assertIn('type="text" name="code"', page)
        self.assertIn(f'type="hidden" name="code" value="{code}"', self.ask("GET", "/?code=" + code).text)
        self.assertNotIn(code, self.ask("GET", "/?code=0123456789abcdef").text)
        with mock.patch.object(web, "hash_password") as hashed:
            for wrong in ({}, {"code": ""}, {"code": "0123456789abcdef"}, {"code": "ą"}):
                r = self.ask("POST", "/start", dict(wrong, password=PASSWORD))
                self.assertEqual((r.status, r.getheader("Set-Cookie")), (403, None))
            self.assertEqual(config.load()["password"], "")
            hashed.assert_not_called()
        r = self.ask("POST", "/start", {"password": "krotkie", "code": code})
        self.assertIn(f'type="hidden" name="code" value="{code}"', r.text)  # not typed again after a mistake
        self.assertEqual(self.ask("POST", "/start", {"password": PASSWORD, "code": code}).status, 303)
        self.assertFalse(os.path.exists(config.path("setup-code")))
        with mock.patch.object(web, "hash_password") as hashed:  # once set, /start does no work at all
            r = self.ask("POST", "/start", {"password": "inne haslo 1", "code": code})
            self.assertEqual((r.status, r.getheader("Location"), r.getheader("Set-Cookie")), (303, "/", None))
            hashed.assert_not_called()

    def test_setup_code_guessing_is_limited(self):
        config.save(dict(config.load(), password=""))
        codes = [self.ask("POST", "/start", {"password": PASSWORD, "code": str(i)}).status for i in range(web.TRY_LIMIT + 1)]
        self.assertEqual(codes, [403] * web.TRY_LIMIT + [429])
        self.assertEqual(self.first(PASSWORD).status, 429)

    def test_setup_code_for_the_installer(self):
        def printed():
            out = io.StringIO()
            with mock.patch.object(sys, "argv", ["antenarr", "--setup-code"]), contextlib.redirect_stdout(out):
                __main__.main()
            return out.getvalue().strip()
        self.assertEqual(printed(), "")  # a password is set: nothing to hand over
        config.save(dict(config.load(), password=""))
        code = printed()
        self.assertRegex(code, "^[0-9a-f]{16}$")
        self.assertEqual(printed(), code)

    def test_settings_without_a_password_field_do_not_open_the_panel(self):
        saved = config.load()
        for broken in (dict(saved, password=None), {k: v for k, v in saved.items() if k != "password"}, {}):
            config.save_json("config.json", broken)
            before = read("config.json")
            self.assertRaisesRegex(RuntimeError, "password|hasł", config.load)
            with self.assertLogs("antenarr"):
                for method, path, form in (("GET", "/", None), ("POST", "/start", {"password": PASSWORD, "code": "x"})):
                    self.assertEqual(self.ask(method, path, form).status, 500)
            self.assertEqual(read("config.json"), before)
        config.save_json("config.json", dict(saved, password=""))  # the way to set a new password
        self.assertEqual(self.first("nowe haslo 1").status, 303)
        self.assertEqual(config.load()["plex"], saved["plex"])

    def test_old_password_hash_is_upgraded_at_sign_in(self):
        old = web.hash_password(PASSWORD, p=1)
        self.assertEqual(old.count("$"), 1)  # as earlier versions saved it
        config.save(dict(config.load(), password=old))
        self.assertEqual(self.ask("POST", "/login", {"password": "zle haslo"}).status, 200)
        self.assertEqual(config.load()["password"], old)
        self.login()
        new = config.load()["password"]
        self.assertTrue(new.endswith("$5") and new != old)
        self.login()
        self.assertEqual(config.load()["password"], new)

    def test_sessions_end_when_unused_and_after_30_days(self):
        self.login()
        expiry = lambda: web.SESSIONS[self.cookie][0]
        self.assertAlmostEqual(expiry(), time.time() + 7 * 86400, delta=60)
        token, end = web.SESSIONS[self.cookie][1:]
        self.assertAlmostEqual(end, time.time() + 30 * 86400, delta=60)
        web.SESSIONS[self.cookie] = (time.time() + 100, token, end)
        self.assertNotIn('action="/login"', self.ask("GET", "/").text)
        self.assertAlmostEqual(expiry(), time.time() + 7 * 86400, delta=60)  # a visit keeps it
        web.SESSIONS[self.cookie] = (time.time() + 100, token, time.time() + 200)
        self.ask("GET", "/")
        self.assertLess(expiry(), time.time() + 201)  # but never past the end
        web.SESSIONS[self.cookie] = (time.time() - 1, token, end)
        self.assertIn('action="/login"', self.ask("GET", "/").text)

    def test_private_guide_address_is_not_shown_or_copied(self):
        url = self.tv.url + "/tv.xml?token=SEKRETNY"
        cfg = config.load()
        cfg["epg_url"] = url
        config.save(cfg)
        self.engine.run()
        self.assertNotIn(b"SEKRETNY", read("epg.json"))
        self.login()
        shown = self.tv.url + "/tv.xml?***"
        page = self.ask("GET", "/settings/tv").text
        self.assertNotIn("SEKRETNY", page)
        self.assertIn(f'value="{shown}"', page)
        self.assertEqual(self.save("tv", epg_url=shown).status, 303)  # left as shown
        self.assertEqual(config.load()["epg_url"], url)
        r = self.save("tv", epg_url=shown.replace("tv.xml", "inny.xml"))
        self.assertIn("cały adres", r.text)
        self.assertEqual(config.load()["epg_url"], url)
        self.assertEqual(web.masked("https://me:haslo@guide.example/a.xml?k=1"), "https://***@guide.example/a.xml?***")

    def test_error_texts_carry_no_secrets(self):
        text = "unknown url type: ftp://me:haslo@guide.example/a.xml?token=SEKRETNY&x=1 'dalej'"
        for found in (servers.scrub(text), servers.reason(ValueError(text)), servers.reason(urllib.error.URLError(text))):
            self.assertNotRegex(found, "haslo|SEKRETNY")
            self.assertIn("guide.example/a.xml", found)
        self.login()
        with mock.patch.object(web.Handler, "get", side_effect=ValueError(text)), self.assertLogs("antenarr") as logs:
            r = self.ask("GET", "/")
        self.assertEqual(r.status, 500)
        self.assertNotRegex(r.text + "\n".join(logs.output), "haslo@|SEKRETNY")

    def test_other_methods_are_not_accepted(self):
        self.assertEqual(self.ask("OPTIONS", "/settings").status, 501)  # so no other page can add its own headers

    def test_guide_that_unpacks_too_big(self):
        url = self.tv.url + "/tv.xml"
        epg.download(url)
        good = read("epg.gz")
        start, rest = programme(self.now).split(b"<programme", 1)
        huge = start + b"<programme channel='K0'><desc>" + b"a" * 300000 + b"</desc></programme><programme" + rest
        entries = start + b"<channel id='x'/>" * 20000 + b"<programme" + rest
        for name, data in (("MAX_ENTRY", gzip.compress(huge)), ("MAX_UNPACKED", gzip.compress(entries)),
                           ("MAX_UNPACKED", lzma.compress(entries)), ("MAX_BYTES", entries)):
            config.save_json("epg.json", {})
            self.tv.data = data
            with mock.patch.object(epg, name, 100000):
                self.assertRaisesRegex(ValueError, "too big|za duży", epg.download, url)
            self.assertEqual(read("epg.gz"), good)

    def test_guide_limits_on_channels_and_films(self):
        epg.download(self.tv.url)
        for name, read_it in (("MAX_CHANNELS", epg.names), ("MAX_FILMS", lambda: epg.films(["K0", "K1", "K2"]))):
            with mock.patch.object(epg, name, 2):
                self.assertRaisesRegex(ValueError, "too big|za duży", read_it)

    def test_guide_with_its_own_entities_is_not_read(self):
        url = self.tv.url + "/tv.xml"
        body = programme(self.now).decode()
        bomb = ('<?xml version="1.0"?><!DOCTYPE tv [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;">]>'
                + body.replace("<title>Pierwszy Film", "<title>&b;"))
        for data in (bomb.encode(), gzip.compress(bomb.encode())):
            self.tv.data = data
            self.assertRaisesRegex(ValueError, "XML", epg.download, url)
            self.assertFalse(os.path.exists(config.path("epg.gz")))
        # the usual XMLTV header only names a file of rules: such a guide is read
        self.tv.data = b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE tv SYSTEM "xmltv.dtd">\n' + body.encode()
        self.assertTrue(epg.download(url))
        self.assertEqual(len(epg.films(["K0", "K1", "K2"])), 3)

    def test_guide_packing_that_could_take_the_memory(self):
        url = self.tv.url + "/tv.xml"
        guide = programme(self.now)
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w", zipfile.ZIP_BZIP2) as z:
            z.writestr("tv.xml", guide)
        self.tv.data = packed.getvalue()
        self.assertRaisesRegex(ValueError, "packed|spakowany", epg.download, url)
        self.tv.data = lzma.compress(guide)
        with mock.patch.object(epg, "XZ_MEMORY", 1 << 20):
            self.assertRaises(lzma.LZMAError, epg.download, url)
        middle = len(guide) // 2  # an xz file can be made of several parts
        self.tv.data = lzma.compress(guide[:middle]) + b"\0" * 8 + lzma.compress(guide[middle:]) + b"\0" * 4
        self.assertTrue(epg.download(url))
        self.assertEqual(len(epg.films(["K0", "K1", "K2"])), 3)

    def test_too_big_library_keeps_collections(self):
        self.engine.run()
        cached, before = read("library-plex-1.json"), json.dumps(self.plex.colls, sort_keys=True)
        for limit, value in (("servers.MAX_LIBRARY", 2), ("servers.Plex.limit", 100)):
            self.plex.seen.clear()
            self.engine.reload = True
            owner, _, name = limit.rpartition(".")
            with mock.patch.object(servers.Plex if owner.endswith("Plex") else servers, name, value), \
                    self.assertLogs("antenarr"):
                st = self.engine.run()
            self.assertIn("zbyt duża odpowiedź", " ".join(st["errors"]))
            self.assertEqual(json.dumps(self.plex.colls, sort_keys=True), before)
            self.assertEqual(read("library-plex-1.json"), cached)
            self.assertEqual([m for m, _, _ in self.plex.seen if m != "GET"], [])

    def test_panel_limits_connections_and_their_time(self):
        def connect():
            s = socket.create_connection(("127.0.0.1", self.panel.server_port), timeout=10)
            self.addCleanup(s.close)
            return s

        def settle(count):
            for _ in range(200):
                if len(self.panel.open) == count:
                    return
                SLEEP(0.02)
            self.fail(f"{len(self.panel.open)} connections open, expected {count}")

        with mock.patch.object(web.Panel, "OPEN_PER_ADDRESS", 2), mock.patch.object(web.Panel, "SECONDS", 1):
            idle = [connect(), connect()]  # they send nothing
            settle(2)
            self.assertEqual(connect().recv(100), b"")  # the third is turned away at once
            for s in idle:
                self.assertEqual(s.recv(100), b"")  # and these are ended after their time
            settle(0)
        self.assertEqual(self.ask("GET", "/health").text, "ok")


if __name__ == "__main__":
    unittest.main()
