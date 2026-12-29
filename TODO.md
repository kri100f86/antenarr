# Antenarr: TO-DO

Ideas and things put off for later. Add new ones here.

## Radarr

Adding films works with a real Radarr. Rough edges:

- [ ] **More certain matches.** In one real run on Polish TV titles, 171 of 210 missing films had a certain match, 15 only possible ones (you pick) and 24 none. Directors of films outside your library come from Radarr's metadata server, which is internal to Radarr; TMDB with your own key would be the documented source.
- [ ] **Try other Radarr versions.** Only 6.4 has been tried.

## Web panel

- [ ] **URL Base.** A setting like "URL Base" in Radarr and Sonarr, so the app can run under a sub-path such as `http://IP:8484/antenarr`, also behind a reverse proxy. Empty by default, which works as today. Links, forms, redirects, sign-in and the app's own files all have to include the prefix.

## TV guide

- [ ] **Keep past broadcasts.** The rows "yesterday", "two days ago" and "last days" show only what the downloaded guide still lists, and many guides keep one past day or none. The guides of an Enigma2 receiver, Plex and Jellyfin are already remembered; guides by link are not.
- [ ] **Channel logos from another site.** They are used only when on the same site as the guide, so most guides show none.
- [ ] **Series listed as films.** Some guides give series episodes a film category without a season number; a few can slip into the rows.
- [ ] **Tvheadend as a source.** Its TV guide as a choice in Settings, like the receiver, Plex and Jellyfin, with its sign-in. For now it can only be given as your own link (see [Works with](README.md#works-with)). For later, when someone asks for it.
- [ ] **Match ticked channels by name with a guide by link.** When you switch to a guide by link, your ticked channels are compared by their identifier only. A guide with other identifiers loses them even when the channel names are the same, and they have to be ticked again.
