# Antenarr: TO-DO

Ideas and things put off for later. Add new ones here.

## Radarr

Adding films works with a real Radarr. Rough edges:

- [ ] **More certain matches.** In one real run on Polish TV titles, 171 of 210 missing films had a certain match, 15 only possible ones (you pick) and 24 none. Directors of films outside your library come from Radarr's metadata server, which is internal to Radarr; TMDB with your own key would be the documented source.
- [ ] **Try other Radarr versions.** Only 6.4 has been tried.
- [ ] **A Radarr list from the TV guide.** Antenarr offers a list of films from the guide, which Radarr reads as a "Custom Lists" import list (JSON `[{"id": <TMDB number>}]`, read at most every 12 hours; automatic adding is switched on in Radarr). It looks doable from Radarr's source code; not tried live.
  - Choose the channels whose films go on the list. Optional: a minimum rating, the earliest year and a limit on the number of films.
  - Only certain matches (title, year, director). No series, no films hidden with "Not interested" (in the trial version so far), none already in the library.
  - The list address has its own secret key, because the panel is behind a password.
  - A film stays on the list longer than its broadcast. Warn not to switch on "Clean Library Level" in Radarr for this: it can unmonitor or delete films.

## TV series

A big feature, not started yet: films come first.

- [ ] **Series from your library that are on TV.** Show them in the panel and in the rows in Plex and Jellyfin: recognise the series and, when the guide gives them, the season and episode.
- [ ] **Add missing series and episodes to Sonarr**, the way films are added to Radarr.
- The hard part: TV guides often give no season or episode number, or number them differently from the series database. This is tied to "Series listed as films" under [TV guide](#tv-guide).

## Web panel

- [ ] **URL Base.** A setting like "URL Base" in Radarr and Sonarr, so the app can run under a sub-path such as `http://IP:8484/antenarr`, also behind a reverse proxy. Empty by default, which works as today. Links, forms, redirects, sign-in and the app's own files all have to include the prefix.
- [ ] **Films for later.** A button on the card of a film from TV adds it to your own list. The film stays on the list after it has left the guide, and the list shows when it is in your library. To decide when building it:
  - Whether to link the list with the Plex Watchlist.
  - Where it goes in the menu (not on "Collected" in the trial version, which shows only films that are in the library).

## TV guide

- [ ] **Keep past broadcasts.** The rows "yesterday", "two days ago" and "last days" show only what the downloaded guide still lists, and many guides keep one past day or none. The guides of an Enigma2 receiver, Plex and Jellyfin are already remembered; guides by link are not.
- [ ] **Channel logos from another site.** They are used only when on the same site as the guide, so most guides show none.
- [ ] **Series listed as films.** Some guides give series episodes a film category without a season number; a few can slip into the rows.
- [ ] **Tvheadend as a source.** Its TV guide as a choice in Settings, like the receiver, Plex and Jellyfin, with its sign-in. For now it can only be given as your own link (see [Works with](README.md#works-with)). For later, when someone asks for it.
- [ ] **Match ticked channels by name with a guide by link.** When you switch to a guide by link, your ticked channels are compared by their identifier only. A guide with other identifiers loses them even when the channel names are the same, and they have to be ticked again.
