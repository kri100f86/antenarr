# Antenarr: TO-DO

Ideas and things put off for later. Add new ones here.

## Radarr

Adding films works with a real Radarr. Rough edges:

- [ ] **More certain matches.** In one real run on Polish TV titles, 171 of 210 missing films had a certain match, 15 only possible ones (you pick) and 24 none. Directors of films outside your library come from Radarr's metadata server, which is internal to Radarr; TMDB with your own key would be the documented source.
- [ ] **Try other Radarr versions.** Only 6.4 has been tried.

## Web panel

- [ ] **URL Base.** A setting like "URL Base" in Radarr and Sonarr, so the app can run under a sub-path such as `http://IP:8484/antenarr`, also behind a reverse proxy. Empty by default, which works as today. Links, forms, redirects, sign-in and the app's own files all have to include the prefix.

## TV guide

- [ ] **TV guide from Plex.** Read the programme from the DVR set up in your own Plex (probably `/{epgIdentifier}/grid?type=1`), with the provider you chose there. Read only: nothing in Plex is created or changed. It needs Plex Pass and a saved DVR, and what Plex returns has to be checked first.
- [ ] **TV guide from Jellyfin.** Read the programme of the Live TV set up in your own Jellyfin (`/LiveTv/Programs`). Read only. In one try the genres came in the server's language, about 1 entry in 4 had no year and none was marked as a film (`IsMovie`), so films would be recognised by genre and length.
- [ ] **Keep past broadcasts.** The rows "yesterday", "two days ago" and "last days" show only what the downloaded guide still lists, and many guides keep one past day or none. The guide of an Enigma2 receiver is already remembered; guides by link are not.
- [ ] **Channel logos from another site.** They are used only when on the same site as the guide, so most guides show none.
- [ ] **Series listed as films.** Some guides give series episodes a film category without a season number; a few can slip into the rows.
