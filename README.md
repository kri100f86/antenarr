<p align="center">
  <img src="docs/logo.png" width="112" alt="Antenarr logo: an orange TV with a play button">
</p>

<h1 align="center">Antenarr</h1>

<p align="center"><strong>The ads just hijacked your film? Your own copy is waiting in Plex or Jellyfin.</strong></p>

> **This is a trial version (branch `beta`).** It adds a choice of ready TV guides by country, the TV guide of an Enigma2 receiver, Plex or Jellyfin with its channel logos, and the "Collected" page, and it may still change. To try it, get this branch: `git clone -b beta https://github.com/kri100f86/antenarr.git`, then follow [Installation](#installation).

**Scene one.** You are watching a film on TV. Right at the good part: ads. You open Plex or Jellyfin and there it is, in the **Now on TV** row, ready to play. No hunting through a thousand titles.

**Scene two.** It was late and you never saw how it ended. Next day you open Plex or Jellyfin and the films that were on TV are already lined up: **today**, **yesterday**, **two days ago**. Pick yours and watch the rest.

Antenarr reads the TV guide, checks it against your library and keeps those rows up to date on its own.

> **The small print, up front:** a film is ready to play when it is already in your library. The ones you do not have are listed in the panel, where you can add them to Radarr.

![Antenarr panel: films from your library that are on TV now and earlier today (sample data)](docs/screenshots/desktop.png)

## The rows

Antenarr builds collections in Plex and Jellyfin with films that:

- are on now,
- were on today, yesterday and the day before,
- were on in the last few days, today excluded (1 to 7 days; you switch this row on in the panel),

and that you already have on your server. It collects films only, not series or TV shows.

Every collection gets its own poster, with text in English whatever the language of the panel. The poster of the last-days row follows the number of days you set. Antenarr replaces only the server's automatic picture: a poster you choose yourself is left as it is.

<img src="docs/screenshots/plex-rows.jpg" width="800" alt="A Plex home screen with three rows of film posters: on TV now, on TV today, and on TV in the last 3 days">

*The rows on a Plex home screen, here with Polish names: now, today and the last 3 days. The badges on the posters come from that Plex server's own setup, not from Antenarr.*

The panel is available in **English** (default) and **Polish**.

## Screenshots

All films, channels and posters here are made up (sample data).

| Yesterday and two days ago | On a phone |
|---|---|
| <img src="docs/screenshots/desktop-earlier.png" width="600" alt="Rows of films that were on TV yesterday and two days ago"> | <img src="docs/screenshots/phone.png" width="240" alt="The panel on a phone: films on TV right now"> |

## Features

- **Plex:** collections shown as rows. For each row you choose separately: my home screen, everyone's home screen (including people you share with), recommended in the library. Places you change by hand in Plex stay until you change them in the panel.
- **Jellyfin:** collections (without their own rows on the home screen).
- **Web panel** (port 8484): what is on, what is missing from your library, settings, server status. Works on a phone too, also as a home screen icon.
- **Menu:** **Now** (what is on), **Guide** (this evening and tomorrow, each film with how to open it or get it, and a search of the whole guide), **Missing** and **Collected**. The gear at the top opens **Settings**.
- **Settings:** a short list of topics, each on its own screen with its own **Save**: Guide and channels, App view, Plex and Jellyfin collections, Connections, Account.
- **Not interested:** a button on a film card takes the film off the lists in the panel and out of the rows in Plex and Jellyfin, also its later broadcasts and on other channels. Nothing is deleted. You can undo it at once or restore it later in **Settings, App view**.
- **When is it on again:** each card shows the next broadcast (day, time, channel) and the other ones in the guide. **What was on?** finds the film a channel showed on a day and hour you pick, as far back as the guide reaches.
- **One Open button:** it opens the film in Plex or Jellyfin; with both, the other one is under **More**, and the device remembers your choice.
- **Setup wizard:** a new install is set up step by step, on a phone too, in English or Polish. It can be run again from **Settings**.
- **Appearance:** the default orange look, or turquoise, chosen in **Settings**.
- **Channel logos** next to films in the panel: those of your receiver, Plex or Jellyfin when the guide is theirs, else the ones named in the TV guide file (when the logo is on the same site as the guide).
- **Missing films:** each one comes with its description and genre from the TV guide and links to IMDb and TMDB (in Polish also Filmweb). With Radarr switched on you also get a poster, running time, original title, ratings (IMDb, TMDB, Trakt, Rotten Tomatoes, Metacritic), a trailer and sorting by rating. A match is certain when the title and year fit, or when the people agree: the guide's characters and actors are named in the film's description, or its director or cast is the same. For a film that is not in your Radarr, the director comes from [Radarr's metadata server](#radarrs-metadata-server) and confirms a film only when no other film found is by that person; another director means the match is not certain. When one film matches but it is not certain, the panel says so. When several or none match, you get search links only.
- **Radarr** (optional, off by default): an "Add to Radarr" button next to missing films, plus the state of the film in Radarr and, for a film that is already there, a "Show in Radarr" button that opens its page in a new tab. Nothing is added by itself, and when several films match, you pick the right one. Films you have under a different title are recognised by their TMDB number and shown in the rows.
- **Collected** ("Zebrane"): the films that are in your library because of Antenarr, which added them to Radarr when Radarr did not have them, once Radarr has their file: how many there are, when each was added, and buttons to Plex, Jellyfin and Radarr. Films still waiting to be downloaded are not shown there, nor are those whose file is gone again. Without Radarr connected, your Plex and Jellyfin libraries tell which are there. The record is kept for good and counts from the day this version was installed; nothing earlier is guessed.
- **Home page:** in **Settings, App view** you tick what the panel's front page shows: number tiles and each row. This changes only the Antenarr view, never the collections in Plex and Jellyfin.
- **Channels, rows and their names, number of days, refresh interval:** all set in the panel.
- **TV guide:** in **Settings, Guide and channels** choose your country and one of the ready free guides, or give your own link: any XMLTV address, a plain file or packed (`.gz`, `.xz`, `.zip`). In Polish the default is [EPG.ovh](https://epg.ovh). Each guide names channels its own way: when you pick another one, **Settings** shows right away which ticked channels it lacks, before you save, and lets you choose: untick the missing ones (preselected), choose the channels of the new guide anew, keep them ticked and skipped, or not change the guide. A kept tick works again with a guide that has the channel. For the guide already in use, **Untick the missing ones** is next to the channel list. The front page warns only when a channel disappears from a guide that had it. See [Tested TV guides](#tested-tv-guides). You can also take the programme from an Enigma2 receiver, or from the live television of your Plex or Jellyfin: see [The guide of your receiver](#the-guide-of-your-receiver) and [The guide of Plex or Jellyfin](#the-guide-of-plex-or-jellyfin).

Antenarr needs only Python 3, no extra libraries. It talks to Plex and Jellyfin through their APIs on your local network and never touches your film files.

## Works with

- **Enigma2 receivers with OpenWebif** (for example VU+, Dreambox, Zgemma or Octagon): their own TV guide, see [The guide of your receiver](#the-guide-of-your-receiver). Tried on one receiver only, a Zgemma H9 Twin with openATV.
- **Dispatcharr:** under **TV guide** give `http://<address>:9191/output/epg?tvg_id_source=tvg_id` as your own link. Without the ending, channels are identified by their number in Dispatcharr; with it, by their `tvg-id`. A guide by link matches your ticked channels by identifier only, not by name, so after switching to it you may have to tick your channels again. Films are found when the guides loaded into Dispatcharr have categories. Tried with one installation: its films had a year, a description and channel logos, but no director or cast.
- **Tvheadend** (not tried yet): `http://<address>:9981/xmltv/channels`. By default Tvheadend asks for a digest sign-in, which a link cannot carry: the address alone, or with a name and password in it, does not work. Going by its source code, a link with a persistent authentication code should work (`http://<address>:9981/xmltv/channels?auth=<code>`; the code also allows watching, so keep it to yourself), or access without a password for the computer Antenarr runs on.

## Tested TV guides

The ready guides in **Settings** are the ones below. The first table was tried on 28 December 2026, each with every channel ticked, on a container with 512 MB of memory and made-up Plex and Jellyfin libraries (memory use stayed under 130 MB). These guides are third-party services with their own terms: Antenarr is not a party to them, so check the terms before you use a guide. Addresses and terms can change.

| Country | Address | Films | Logos | Past days | Notes |
|---|---|---|---|---|---|
| Poland | `https://epg.ovh/plar.gz` | yes | yes | 8 | the default in Polish |
| USA, Pluto TV only | `https://i.mjh.nz/PlutoTV/us.xml.gz` | yes | no | none | about one day ahead, no directors |
| United Kingdom | `https://raw.githubusercontent.com/dp247/Freeview-EPG/master/epg.xml` | yes | yes | almost none | no year or director; offered for personal use |
| United Kingdom | `https://epgshare01.online/epgshare01/epg_ripper_UK1.xml.gz` | yes | no | 1 | no directors |
| France, free channels | `https://xmltvfr.fr/xmltv/xmltv_tnt.xml.gz` | yes | no | 1 | |
| France, all channels | `https://xmltvfr.fr/xmltv/xmltv.xz` | yes | no | 1 | |
| Germany | `https://epgshare01.online/epgshare01/epg_ripper_DE1.xml.gz` | yes | no | none | |
| USA | `https://epgshare01.online/epgshare01/epg_ripper_US2.xml.gz` | yes | no | 1 | added on 29 December 2026 |
| Belgium, Switzerland, Canada | `https://xmltvfr.fr/xmltv/xmltv.xz` | yes | no | 1 | their channels in French, in the same file as France, all channels |

More countries, tried on 29 December 2026 the same way but without the memory limit (memory use stayed under 120 MB). All but New Zealand are files of [epgshare01](https://epgshare01.online), which says it gives them for legal use only: `https://epgshare01.online/epgshare01/epg_ripper_<file>.xml.gz`. None of them has logos.

| Country | File | Past days | Year | Director |
|---|---|---|---|---|
| Albania | `AL1` | none | yes | no |
| Austria | `AT1` | 1 | no | yes |
| Brazil | `BR2` | 1 | no | no |
| Bulgaria | `BG1` | 1 | no | no |
| Czechia | `CZ1` | none | yes | yes |
| Denmark | `DK1` | none | no | yes |
| Finland | `FI1` | none | yes | no |
| Hong Kong | `HK1` | none | most | most |
| Ireland | `IE1` | none | yes | yes |
| Italy | `IT1` | 1 | most | most |
| Kenya | `KE1` | 1 | half | no |
| Luxembourg | `LU1` | 1 | yes | no |
| Malaysia | `MY1` | 1 | no | some |
| Netherlands | `NL1` | none | yes | yes |
| Nigeria | `NG1` | 1 | half | no |
| Romania | `RO1` | 1 | yes | yes |
| Serbia | `RS1` | none | few | no |
| Slovakia | `SK1` | none | yes | most |
| South Africa | `ZA1` | 1 | half | no |
| Sweden | `SE1` | none | yes | yes |
| Turkey | `TR3` | 1 | no | some |
| Uruguay | `UY1` | 1 | yes | yes |

New Zealand is `https://i.mjh.nz/nz/epg.xml.gz`: a small guide, with logos, no past days, the year but no director.

Some of these guides translate the titles, and nothing here was tried against a real library of those countries.

Not offered: the guides from `epg.pw` (USA, United Kingdom, Germany) have no categories, so no film can be recognised in them. Those of epgshare01 for Lithuania, the United Arab Emirates and India file series, documentaries or placeholders as films.

What to expect from a guide:

- **Categories are required.** A film is recognised by its category: the word for film or a film genre, in English, French, German, Polish and several other languages. Entries with a season number are treated as series; a few series without one may still slip in.
- **Titles.** A film is found when the title in the guide equals its title or original title in your library; year and director are checked when the guide has them. Without a year, a title that several of your films share is skipped. A guide with translated titles can miss films that your library knows only under another title (Radarr helps: it recognises them by TMDB number).
- **Past days.** With a guide by link, the rows for yesterday and earlier show only what the guide still lists.
- **Time zone.** Times are shown in the time zone of the machine Antenarr runs on, and by default the TV day starts at 05:00 there. Set the time zone correctly (Docker uses UTC unless you say otherwise).

## The guide of your receiver

An Enigma2 receiver (with OpenWebif) has its own TV guide. In **Settings, Guide and channels**, pick **Decoder (Enigma2)**, type the address of the receiver (a login only if it asks for one) and save. Antenarr only reads from the receiver: it sets no timers and changes nothing on it.

- **Channels** are those of the first channel list (bouquet) of the receiver, without radio and internet ones.
- **Films** are the programmes that the broadcaster marks as film or drama and that last at least an hour. Numbered episodes of series are left out, though a stray one may slip in. Year and director are there only when the broadcaster puts them in the description.
- **Ahead:** as far as the receiver has its guide, often about a week.
- **Past days:** the receiver forgets what has been on, so Antenarr remembers it itself. When you switch, the films that are already over are taken from the guide by link you used until then, if it had them; without one, the rows for the past days fill up day by day.
- **Logos** are the channel icons of the receiver (picons). A channel that has only the default icon gets the logo from the guide by link you used before, when it had one.
- **Going back:** pick the previous guide again and save. Your address and the channels you had ticked for it come back, with their logos.

## The guide of Plex or Jellyfin

With live television set up in your Plex or Jellyfin, the server has a TV guide of its own (Plex needs Plex Pass for live television). In **Settings, Guide and channels**, pick **Plex** or **Jellyfin** and save. The address and the token or key are the ones from **Settings, Connections**; the rows in that server do not have to be switched on. Antenarr only reads: it creates, changes and records nothing there.

- **Channels** are those of the server's live television (in Plex: the ones matched when you set it up, often fewer than a guide by link has). Your ticked channels are matched by name; the ones the server does not have are listed in **Settings**, where you can untick them or leave them ticked and skipped.
- **Films:** Plex lists films separately and those are taken. Jellyfin does not mark them, so they are recognised by genre and a length of at least an hour, without episodes of series; a stray one may slip in. Jellyfin names no director or actors, so films with the same title are harder to tell apart.
- **Ahead:** as far as the server has downloaded its guide, up to 7 days.
- **Past days:** as with the receiver, Antenarr remembers them itself.
- **Logos** are those of the server's channels, else the ones from your previous guide. Plex keeps many of them on its own site; your Plex server fetches them for Antenarr.

## Installation

Pick one of the three ways. Each one needs a copy of this repository:

```sh
git clone -b beta https://github.com/kri100f86/antenarr.git
cd antenarr
```

### Debian or Ubuntu

On a machine or container you already have (1 core and 512 MB of memory are enough), as root:

```sh
./install.sh
```

At the end it prints the link for your [first start](#first-start).

To update: `git pull`, then `./install.sh` again. Settings are kept.

### Docker

Set your time zone (the guide and the rows follow local time), then start:

```sh
echo "TZ=Europe/Warsaw" > .env
docker compose up -d --build
```

- The link for your [first start](#first-start) is in the log: `docker compose logs antenarr`.
- Settings, password and caches are kept in the `antenarr-data` volume, mounted at `/data`.
- In the panel, give your servers' network addresses (for example `http://192.168.1.10:32400`). `localhost` would mean the Antenarr container itself.
- To update: `git pull`, then `docker compose up -d --build`.
- Logs: `docker compose logs -f`.
- The panel listens on every address of the computer. To keep it on one, change the port line in `compose.yaml`, for example to `"192.168.1.10:8484:8484"`.

### LXC container on Proxmox VE

Run this on the Proxmox host, as root, from a copy of the repository (clone it there, or copy the folder over):

```sh
./proxmox-lxc.sh
```

The script creates an unprivileged Debian container under the next free ID, installs Antenarr in it and prints the link for your [first start](#first-start). Change the defaults with variables:

```sh
CTID=150 STORAGE=local-zfs IP=192.168.1.50/24 GATEWAY=192.168.1.1 ./proxmox-lxc.sh
```

| Variable | Default | Meaning |
|---|---|---|
| `CTID` | next free ID | container number |
| `STORAGE` | `local-lvm`, `local-zfs` or the first one available | where the container disk goes |
| `TEMPLATE_STORAGE` | `local` | where the Debian template is downloaded |
| `BRIDGE` | `vmbr0` | network bridge |
| `IP` | `dhcp` | `dhcp` or address with prefix |
| `GATEWAY` | none | gateway, used with a fixed address |
| `CT_HOSTNAME` | `antenarr` | container name |
| `CORES`, `MEMORY`, `DISK` | `1`, `512`, `4` | cores, memory in MB, disk in GB |

To update: `git pull`, then `./proxmox-lxc.sh update 150` (your container number).

## First start

1. Open the link the installer printed, `http://SERVER-ADDRESS:8484/?code=…`. With Docker it is in `docker compose logs antenarr`: put your computer's address in place of `SERVER-ADDRESS`.
2. Choose the language and set a password. The code in the link makes sure nobody else on your network can do this before you. Lost the link? It is in the log (`journalctl -u antenarr` or `docker compose logs antenarr`), or just open the panel and type the code from there.
3. A setup wizard opens and takes you through one step at a time: your server, the TV guide, your channels and, if you use it, Radarr (that step can be skipped). Have these at hand:

   | Server | Address | Key |
   |---|---|---|
   | Plex | `http://ADDRESS:32400` | the `X-Plex-Token` |
   | Jellyfin | `http://ADDRESS:8096` | an API key from the Dashboard (API Keys) |
   | Radarr | `http://ADDRESS:7878`, a path such as `/films` is fine | the API key from Radarr (Settings, General) |

4. At the end the wizard shows what it found, or says which step to correct.

Everything else is in **Settings**. **Run the setup wizard again**, under the list of topics, keeps your present settings.

After saving the Radarr address and key, also choose a quality profile and folder. "Show in Radarr" opens the address above in your browser; if the browser cannot open it (for example `localhost` or a container name), fill in the optional address for links. Radarr's search checks TV titles one by one, so the first time the list fills up over a dozen minutes or so. Answers are remembered for a week. Ratings and links come from Radarr, with no extra accounts. The panel downloads small posters from `image.tmdb.org`, keeps them in its state folder (`tmdb-…` files) and serves them to the browser only after sign-in.

### Radarr's metadata server

Radarr says who made only the films in your library. For other candidate films Antenarr asks `api.radarr.video`, the server Radarr itself gets film data from, who directed them. It does so only with Radarr switched on and only for films whose TV guide entry names a director. Only the TMDB numbers of the candidates are sent (and, as with any connection, your public IP address is visible to that server): no titles, nothing else from your guide or settings, no account or key. Answers are remembered for 30 days.

This is an internal, undocumented service of the Radarr project, so it may change or stop working at any time. Matching then goes on without it: fewer matches are certain, nothing else changes.

## Language

English (default) and Polish. Change it in **Settings**. The language also applies to the names and descriptions of the rows in Plex and Jellyfin; row names you typed yourself stay as they are. Existing collections are renamed, not duplicated. On the first visit the panel suggests your browser's language.

An installation from an earlier, Polish-only version stays in Polish after the update.

## Security

- The panel is meant for a home network and works over plain HTTP, so someone who can read your network traffic could see the password. Do not expose it to the internet. To use it from outside, go through a VPN or a reverse proxy with HTTPS.
- The first password needs the one-time code from the installer or the log.
- A token or key goes only to the address you typed: a redirect to another computer, port or protocol is not followed. `https://` addresses work too.
- TV guides and logos often redirect. A redirect to another address is followed only when that address is on the internet, not in your home network.
- A TV guide address with a key in it (the part after `?`) is shown as `***`. A key that is part of the path itself cannot be told apart and stays visible.
- Tokens, keys and the receiver's password are stored in `config.json` in the state folder (`/var/lib/antenarr`, or the Docker volume), readable only by the service. The panel never shows them.
- The panel fetches posters from your server itself, only for signed-in users, so the token never reaches the browser.
- After 10 wrong passwords from one address, the panel refuses further attempts for 5 minutes. A sign-in ends after 7 days without a visit, and after 30 days at the latest.
- If `config.json` gets damaged or loses its password, the panel shows an error instead of asking for a new one. Fix the file or delete it (then you set everything up again).
- Forgot the password? Set `"password": ""` in `config.json` and open the panel: the log gets a new link. Your other settings stay.
- Antenarr deletes only collections it has labelled `antenarr` itself.

## Handy commands

For the Debian, Ubuntu and LXC installs:

```sh
systemctl status antenarr
journalctl -u antenarr -f
cd /opt/antenarr && runuser -u antenarr -- python3 -m antenarr --dry-run   # one pass, no changes on the servers
```

For Docker: `docker compose exec antenarr python3 -m antenarr --dry-run`.

Tests (fake servers and a made-up TV guide, nothing real is changed): `python3 -m unittest discover -s tests`.

## License

Antenarr is free software under the [GNU General Public License, version 3](LICENSE).
