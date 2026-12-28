"""Plex and Jellyfin over their APIs. Only the app's own collections are ever changed or deleted."""
import base64, bisect, json, re, urllib.error, urllib.parse, urllib.request

from . import config, i18n, net
from .match import norm

LABEL = "antenarr"
IMAGES = ("image/jpeg", "image/png", "image/webp", "image/gif", "image/avif")  # no SVG: it may carry a script
MAX_IMAGE = 5 * 1024 * 1024
MAX_PICTURE = 20 * 1024 * 1024  # a collection's picture, which may be a large one somebody uploaded
MAX_ANSWER = 64 * 1024 * 1024  # 1000 films are about 3 MB
MAX_LIBRARY = 200_000  # films
CHUNK = 100  # ids per address: Jellyfin rejects a longer one (HTTP 414)
PART = 1000  # films per library request, so a big one does not take all the memory at once


def timed_out(ex):
    return isinstance(ex, TimeoutError) or isinstance(getattr(ex, "reason", None), TimeoutError)


def scrub(text):
    """Error texts can quote an address, and an address can carry a password or a token."""
    return re.sub(r"\?[^\s'\"<>]+", "?***", re.sub(r"//[^\s/'\"@]+@", "//***@", text))


def reason(ex):
    """The error in plain words. Never contains the token."""
    if isinstance(ex, urllib.error.HTTPError):
        return i18n.t("the server rejected the token or key (HTTP {code})", code=ex.code) if ex.code in (401, 403) else f"HTTP {ex.code}"
    if timed_out(ex):
        return i18n.t("the server does not answer")
    if isinstance(ex, urllib.error.URLError):
        return i18n.t("no connection ({reason})", reason=scrub(str(ex.reason)))
    if isinstance(ex, UnicodeError) or "header value" in str(ex):
        return i18n.t("the token or key has characters that are not allowed")
    if isinstance(ex, (KeyError, IndexError, TypeError, AttributeError)):
        return i18n.t("unexpected answer from the server")
    return scrub(str(ex)) or type(ex).__name__


class Gone(Exception):
    """The film with the remembered number is gone from the server: a replaced file gets a new number."""

    def __init__(self):
        super().__init__(i18n.t("a film disappeared from the server during the refresh"))


class Server:
    limit = MAX_ANSWER  # largest answer in bytes

    def __init__(self, cfg, timeout=180):
        self.cfg = cfg
        self.url = cfg["url"].rstrip("/")
        self.timeout = timeout

    def complete(self, library, films, known=()):
        """Fills in data needed for matching that the server did not give at once."""

    def films(self, lib):
        """The whole library, part by part. When the count is off (e.g. the server does not page), in one request."""
        found, start, total = {}, 0, 1
        while total and start < total:
            items, total = self.part(lib, start, PART)
            found.update((m["id"], m) for m in items)
            start += len(items)
            if max(total or 0, len(found), start) > MAX_LIBRARY:
                raise RuntimeError(i18n.t("the server's answer is too big"))
            if not items:
                break
        return list(found.values()) if len(found) == total else self.part(lib)[0]

    def check(self, ids):
        """Before changing a collection: one stale number and the server rejects the whole addition."""
        for i in range(0, len(ids), CHUNK):
            if set(ids[i:i + CHUNK]) - self.present(ids[i:i + CHUNK]):
                raise Gone

    def call(self, path, method="GET", body=None, **params):
        if params:
            path += ("&" if "?" in path else "?") + urllib.parse.urlencode(params)
        headers = dict(self.headers(), Accept="application/json")
        if body is not None:
            body = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.url + path, data=body, method=method, headers=headers)
        with net.SERVERS.open(req, timeout=self.timeout) as r:
            data = r.read(self.limit + 1)
        if len(data) > self.limit:
            raise RuntimeError(i18n.t("the server's answer is too big"))
        return json.loads(data) if data.strip()[:1] in (b"{", b"[") else {}

    def upload(self, path, data, kind):
        req = urllib.request.Request(self.url + path, data=data, method="POST",
                                     headers=dict(self.headers(), **{"Content-Type": kind}))
        with net.SERVERS.open(req, timeout=self.timeout) as r:
            r.read(self.limit)

    def image(self, path, most=MAX_IMAGE, **params):
        """(type, data) of the image."""
        req = urllib.request.Request(f"{self.url}{path}?{urllib.parse.urlencode(params)}",
                                     headers=dict(self.headers(), Accept="image/*"))
        with net.SERVERS.open(req, timeout=self.timeout) as r:
            kind, data = r.headers.get_content_type(), r.read(most + 1)
        if kind not in IMAGES or not data or len(data) > most:
            raise ValueError(i18n.t("this is not an image"))
        return kind, data


def image_type(data):
    """The type of a picture to upload, by its first bytes."""
    if data.startswith(b"\xff\xd8"):
        return "image/jpeg"
    return "image/webp" if data[8:12] == b"WEBP" else "image/png"


def in_order(have, want):
    """Items of have already in the order of want (longest increasing run): they are not moved."""
    rank = {item: i for i, item in enumerate(want)}
    ends, last, before = [], [], {}
    for item in (i for i in have if i in rank):
        n = bisect.bisect_left(ends, rank[item])
        before[item] = last[n - 1] if n else None
        ends[n:n + 1], last[n:n + 1] = [rank[item]], [item]
    kept, item = set(), last[-1] if last else None
    while item is not None:
        kept.add(item)
        item = before[item]
    return kept


class Plex(Server):
    FLAGS = ("promotedToOwnHome", "promotedToSharedHome", "promotedToRecommended")  # same order as config.PLACES

    def headers(self):
        return {"X-Plex-Token": self.cfg["key"]}

    def get(self, path, **kw):
        return self.call(path, **kw).get("MediaContainer", {})

    def info(self):
        root = self.get("/")
        if not root.get("machineIdentifier"):
            raise RuntimeError(i18n.t("no Plex answers at this address"))
        self.machine = root["machineIdentifier"]
        return f"{root.get('friendlyName', 'Plex')} {root.get('version', '').split('-')[0]}"

    def libraries(self):
        return [(d["key"], d["title"]) for d in self.get("/library/sections").get("Directory", [])
                if d.get("type") == "movie"]

    def part(self, lib, start=0, size=None):
        box = self.get(f"/library/sections/{lib}/all", type=1, includeGuids=1, **(
            {"X-Plex-Container-Start": start, "X-Plex-Container-Size": size} if size else {}))
        return [{"id": m["ratingKey"], "t": m.get("title"), "o": m.get("originalTitle"), "y": m.get("year"),
                 "d": [d["tag"] for d in m.get("Director", [])], "tmdb": self.tmdb(m),
                 "p": (m.get("thumb") or "").rpartition("/")[2]} for m in box.get("Metadata", [])], box.get("totalSize")

    @staticmethod
    def tmdb(m):
        """The film's TMDB number; "themoviedb" was written by the former Plex agent."""
        ids = " ".join([g.get("id") or "" for g in m.get("Guid", [])] + [m.get("guid") or ""])
        found = re.search(r"\b(?:tmdb|themoviedb)://(\d+)", ids)
        return int(found[1]) if found else None

    def poster(self, item, version):
        thumb = f"/library/metadata/{item}/thumb/{version}"
        try:
            return self.image("/photo/:/transcode", url=thumb, width=400, height=600, minSize=1, upscale=0)
        except (urllib.error.HTTPError, ValueError):  # without scaling down
            return self.image(thumb)

    def link(self, item):
        return (f"https://app.plex.tv/desktop/#!/server/{self.machine}/details?key="
                + urllib.parse.quote(f"/library/metadata/{item}", safe=""))

    def ours(self, cid):
        if not cid:
            return None
        try:
            m = self.get(f"/library/metadata/{cid}")["Metadata"][0]
        except (urllib.error.HTTPError, KeyError, IndexError) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code != 404:
                raise
            return None
        labels = {x["tag"].lower() for x in m.get("Label", [])}
        return m if m.get("type") == "collection" and LABEL in labels else None

    def picture(self, cid):
        """The name of the collection's picture, None while Plex shows its automatic collage."""
        found = self.get(f"/library/metadata/{cid}/posters").get("Metadata", [])
        key = next((p.get("ratingKey") or "" for p in found if p.get("selected")), "")
        return None if key.startswith("default://") else key or None

    def picture_file(self, cid):
        thumb = self.get(f"/library/metadata/{cid}")["Metadata"][0]["thumb"]
        return self.image(thumb.partition("?")[0], most=MAX_PICTURE)[1]

    def set_picture(self, cid, data):
        self.upload(f"/library/metadata/{cid}/posters", data, image_type(data))

    def edit(self, lib, cid, **fields):
        self.call(f"/library/sections/{lib}/all", "PUT", type=18, id=cid, **fields)

    def present(self, ids):
        """Which of these films are on the server. Plex skips the missing ones, and answers 404 when none is there."""
        try:
            return {m["ratingKey"] for m in self.get(f"/library/metadata/{','.join(ids)}").get("Metadata", [])}
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            return set()

    def children(self, cid):
        return [m["ratingKey"] for m in self.get(f"/library/collections/{cid}/children").get("Metadata", [])]

    def remove(self, cid):
        if self.ours(cid):
            self.call(f"/library/collections/{cid}", "DELETE")

    def sync(self, lib, cid, title, order, ids, summary, created):
        """Returns the collection id or None: an empty list of films removes the collection.
        created(id) records a new collection at once, so an error in a later step does not lose it."""
        coll = self.ours(cid)
        if not ids:
            if coll:
                self.call(f"/library/collections/{cid}", "DELETE")
            return None
        root = f"server://{self.machine}/com.plexapp.plugins.library/library/metadata/"
        new = coll is None
        if new:
            self.check(ids)
            data = self.get("/library/collections", method="POST", type=1, title=title, smart=0,
                            sectionId=lib, uri=root + ",".join(ids))
            cid = data["Metadata"][0]["ratingKey"]
            try:
                self.edit(lib, cid, **{"label[0].tag.tag": LABEL, "label.locked": 1})
                self.edit(lib, cid, **{"titleSort.value": f"!TV {order}", "titleSort.locked": 1})
                self.call(f"/library/metadata/{cid}/prefs", "PUT", collectionSort=2, collectionMode=0)
            except Exception:  # unfinished: removed, because without the label it would not be recognised as ours later
                self.call(f"/library/collections/{cid}", "DELETE")
                raise
            created(cid)
        elif coll.get("title") != title:
            self.edit(lib, cid, **{"title.value": title, "title.locked": 1})
        have = self.children(cid)
        add = [i for i in ids if i not in have]
        if not new:
            self.check(add)
        for item in [i for i in have if i not in ids]:
            self.call(f"/library/collections/{cid}/items/{item}", "DELETE")
        if add and not new:
            self.call(f"/library/collections/{cid}/items", "PUT", uri=root + ",".join(add))
        now = self.children(cid)
        if now != ids:  # every move is a separate slow request, so only items out of place
            kept, previous = in_order(now, ids), None
            for item in ids:
                if item not in kept:
                    self.call(f"/library/collections/{cid}/items/{item}/move", "PUT",
                              **({"after": previous} if previous else {}))
                previous = item
        if new or (coll.get("summary") or "") != summary:
            self.edit(lib, cid, **{"summary.value": summary, "summary.locked": 1})
        return cid

    def show(self, lib, cids, changed, new):
        """Where Plex shows the rows. cids: all our rows in order, changed: {id: [whether in each of PLACES]}."""
        listed = {h.get("identifier") for h in self.get(f"/hubs/sections/{lib}/manage").get("Hub", [])}
        for cid, places in changed.items():
            hub, where = f"custom.collection.{lib}.{cid}", dict(zip(self.FLAGS, map(int, places)))
            if hub in listed:
                self.call(f"/hubs/sections/{lib}/manage/{hub}", "PUT", **where)
            elif any(places):  # what Plex does not list needs no hiding
                self.call(f"/hubs/sections/{lib}/manage", "POST", metadataItemId=cid, **where)
                listed.add(hub)
        if new:  # our rows first, in a fixed order
            for hub in (f"custom.collection.{lib}.{cid}" for cid in reversed(cids)):
                if hub in listed:
                    self.call(f"/hubs/sections/{lib}/manage/{hub}/move", "PUT")


class Jellyfin(Server):
    def headers(self):
        return {"Authorization": f'MediaBrowser Token="{self.cfg["key"]}"'}

    def info(self):
        data = self.call("/System/Info")
        if not data.get("Version"):
            raise RuntimeError(i18n.t("no Jellyfin answers at this address"))
        public = data.get("LocalAddress") or ""
        self.public = public if public.startswith("http") else self.url
        self.admin = next((u["Id"] for u in self.call("/Users") if u["Policy"]["IsAdministrator"]), None)
        if not self.admin:
            raise RuntimeError(i18n.t("Jellyfin did not give an administrator account"))
        return f"{data.get('ServerName', 'Jellyfin')} {data.get('Version', '')}"

    def libraries(self):
        return [(v["ItemId"], v["Name"]) for v in self.call("/Library/VirtualFolders")
                if v.get("CollectionType") == "movies"]

    def part(self, lib, start=0, size=None):
        data = self.call("/Items", ParentId=lib, IncludeItemTypes="Movie", Recursive="true",
                         Fields="OriginalTitle,ProviderIds", EnableImageTypes="Primary", ImageTypeLimit=1,
                         EnableUserData="false", **(
                             {"SortBy": "SortName", "StartIndex": start, "Limit": size} if size else {}))
        return [{"id": m["Id"], "t": m.get("Name"), "o": m.get("OriginalTitle"), "y": m.get("ProductionYear"),
                 "d": [], "tmdb": self.tmdb(m), "p": (m.get("ImageTags") or {}).get("Primary")}
                for m in data.get("Items", [])], data.get("TotalRecordCount")

    @staticmethod
    def tmdb(m):
        found = (m.get("ProviderIds") or {}).get("Tmdb") or ""
        return int(found) if re.fullmatch(r"[0-9]{1,9}", found) else None

    def poster(self, item, version):
        return self.image(f"/Items/{item}/Images/Primary", maxWidth=400, quality=85, tag=version)

    def complete(self, library, films, known=()):
        """Cast lookups in Jellyfin are very slow (about 0.2 s per film), so directors are fetched only
        for films that may match the TV guide, and remembered for good. known: TMDB numbers of films in the guide."""
        titles, words = {}, {}
        for m in library:
            for t in {norm(m["t"]), norm(m["o"])} - {""}:
                titles.setdefault(t.replace(" ", ""), []).append(m["id"])
            for w in norm(m["t"]).split():
                if len(w) > 3:
                    words.setdefault((m["y"], w), []).append(m["id"])
        wanted = {m["id"] for m in library if m["tmdb"] in known} if known else set()
        for f in films:
            wanted.update(titles.get(norm(f["title"]).replace(" ", ""), []))
            for w in norm(f["title"]).split():
                if f["year"] and len(w) > 3:
                    wanted.update(words.get((f["year"], w), []))
        people = config.load_json("jellyfin-directors.json", {})
        missing = sorted(wanted - set(people))
        for i in range(0, len(missing), 50):
            batch = missing[i:i + 50]
            for m in self.call("/Items", Ids=",".join(batch), Fields="People", EnableImages="false").get("Items", []):
                people[m["Id"]] = [p["Name"] for p in m.get("People", []) if p.get("Type") == "Director"]
            config.save_json("jellyfin-directors.json", people)
        for m in library:
            m["d"] = people.get(m["id"], [])

    def link(self, item):
        return f"{self.public.rstrip('/')}/web/#/details?id={item}"

    def ours(self, cid):
        if not cid:
            return None
        try:
            item = self.call(f"/Items/{cid}", userId=self.admin)
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            return None
        return item if item.get("Type") == "BoxSet" and LABEL in item.get("Tags", []) else None

    def picture(self, cid):
        """The name of the collection's picture, None when it has none of its own."""
        return (self.call(f"/Items/{cid}", userId=self.admin).get("ImageTags") or {}).get("Primary")

    def picture_file(self, cid):
        return self.image(f"/Items/{cid}/Images/Primary", most=MAX_PICTURE)[1]

    def set_picture(self, cid, data):
        self.upload(f"/Items/{cid}/Images/Primary", base64.b64encode(data), image_type(data))

    def remove(self, cid):
        # DELETE /Items also deletes the files of ordinary items, so only after checking it is our collection
        if self.ours(cid):
            self.call(f"/Items/{cid}", "DELETE")

    def present(self, ids):
        return {m["Id"] for m in self.call("/Items", Ids=",".join(ids), EnableImages="false",
                                           EnableUserData="false").get("Items", [])}

    def children(self, cid):
        return [m["Id"] for m in self.call("/Items", ParentId=cid, userId=self.admin).get("Items", [])]

    def members(self, cid, method, ids):
        """Adds to a collection or takes out of it, part by part."""
        for i in range(0, len(ids), CHUNK):
            self.call(f"/Collections/{cid}/Items", method, ids=",".join(ids[i:i + CHUNK]))

    def sync(self, lib, cid, title, order, ids, summary, created):
        coll = self.ours(cid)
        if not ids:
            if coll:
                self.call(f"/Items/{cid}", "DELETE")
            return None
        want = {"Name": title, "Overview": summary, "ForcedSortName": f"!TV {order}"}
        own = {"Tags": [LABEL], "DisplayOrder": "Default", "LockData": True}
        if coll is None:
            self.check(ids)
            cid = self.call("/Collections", "POST", name=title, ids=",".join(ids[:CHUNK]), isLocked="true")["Id"]
            coll = self.call(f"/Items/{cid}", userId=self.admin)
            if coll.get("Type") != "BoxSet":
                raise RuntimeError(i18n.t("Jellyfin did not create the collection"))
            coll.update(want, **own)
            try:
                self.call(f"/Items/{cid}", "POST", body=coll)
            except Exception:  # without the label it would not be recognised as ours later; the type is checked above
                self.call(f"/Items/{cid}", "DELETE")
                raise
            created(cid)
            self.members(cid, "POST", ids[CHUNK:])
        else:
            have = self.children(cid)
            if set(have) != set(ids):
                self.check(ids)  # before taking films out, so an error does not leave the collection empty
                self.members(cid, "DELETE", have)
                self.members(cid, "POST", ids)
                coll = self.call(f"/Items/{cid}", userId=self.admin)
        if any((coll.get(k) or "") != v for k, v in want.items() if k != "ForcedSortName"):
            coll.update(want, **own)
            self.call(f"/Items/{cid}", "POST", body=coll)
        return cid

    def show(self, lib, cids, changed, new):
        """Jellyfin does not allow own rows on the home screen: collections remain."""


KINDS = {"plex": Plex, "jellyfin": Jellyfin}
