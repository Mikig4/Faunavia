---
name: observations-notifications
description: Manual observation diary, local photos, peculiar-species suggestions, timezone-aware daily summaries, and Android notifications.
triggers:
  - "observation"
  - "avvistamento"
  - "photo"
  - "diary"
  - "notification"
  - "daily summary"
  - "suggestion"
edges:
  - target: context/architecture.md
    condition: when observation or notification behavior changes the application flow
  - target: context/data-and-provenance.md
    condition: when distinguishing manual diary data from provider occurrences
  - target: context/android-local.md
    condition: when implementing Room, Photo Picker, alarms, or notification permission
  - target: context/offline-first.md
    condition: when storing photos and diary data without network access
last_updated: 2026-12-04
---

# Observations and notifications

## Observation contract

Digiscoping is an optional Camera2 activity in Trips and each saved memory gallery. CAMERA is requested inside that mode. The viewfinder tracks several textured patches in the central image and applies a bounded translation with a 1.12× preview crop. The shutter uses the uncompensated displacement and measured exposure, requires 200 ms of agreement and offers retry or immediate capture at two seconds. Camera2 output capabilities govern lens and DNG choices. Originals are published under Pictures/Faunavia on Android 10 and later or in a user-selected folder on Android 8–9. The existing diary picker imports only explicitly selected shots.

The diary opens on species cards grouped by stored accepted taxon ID, not by common/personal names or individual-animal identity. Opening a card shows its encounters newest first and an add action that prefills only the taxon and current planning scope. New date/time uses the current clock; quantity starts at one, location/notes/personal name start empty. Existing observation IDs and media ownership stay unchanged (Room 12/backup 3). The cover uses the newest encounter with a photo or video; opening it navigates to the species history, where each encounter retains its own gallery and edit/delete actions. Drafts stay separate. Filters/calendar/map are disclosed on demand and apply to the selected species when its card is open. Selected species survives saved-state restoration; deleting the last encounter returns to the species list.

The F8B usability refinement searches the general catalogue directly in the diary instead of requiring a previous Catalogo selection. Debounced online search returns local selections on provider failure; errors expose retry. Selection saves the accepted taxon and aliases first, while diary save/edit/delete remain offline. “Aggiungi avvistamento” from a trip prefills optional planning links without requiring a result or coordinates.

An observation must point to a selected taxon from the adopted animal catalogue. The user may search by common/scientific name or synonym, but the saved record uses the accepted taxon ID. It may include local date/time, optional coordinates, count, notes, and one or more local photo references. Manual records remain distinct from imported provider records.

`Observation.personalCommonName` is an optional private label for one identified memory, not a taxonomy correction. The editor accepts it when a taxon is selected, including later edits and draft identification; trims outer whitespace, maps empty input to null, and rejects over 160 characters or embedded control characters. Switching species clears the pending label. Lists and the daily summary label it personal; diary filtering matches it as well as catalogue/scientific names. Clearing it restores the catalogue fallback. Taxon identity, common name, aliases, provenance, counts and other observations remain unchanged. Room 12 adds the nullable column with migration 11→12; format-3/schema-12 backups preserve it and older schema 8–11 imports default it to null. Kotlin/Android regressions and the compiler-exported schema 12 were verified by the unfiltered 2026-11-10 verifyAll gate; see `38 - Nome comune personale negli avvistamenti.md`.

## Suggestion contract

Suggestions are a curated discovery layer, not the set of all possible animals. A `SuggestionProfile` needs area/habitat, distinctiveness, an urban-common exclusion flag, a source or curator note, and an explanation that can be shown to the user. The diary must never reject an animal because it is not suggested.

## Implemented F8B memories

The 2026-10-29 diary refinement removes the inline observation/species counts and personal-first summary from the diary list. Calendar, map, filters and the separate daily notification summary remain available. Each identified or draft row opens with its first gallery photo, or the saved video's opening frame when no photo exists. `MemoryMediaPreview` reads private media only for composed rows on IO; tapping opens the existing gallery. Closing the gallery refreshes the cover, and unreadable media exposes a clickable fallback without hiding the memory. Existing metadata defines gallery order; it does not record chronological attachment order across photos and video.

Persistent unidentified drafts now preserve date, optional location, notes, quantity and trip/outing links in a separate table. Conversion requires an accepted Animalia taxon, retains identity/creation time and is atomic; failed or concurrent conversion cannot lose or duplicate the memory. Drafts never enter identified species counts.

Trips/outings group observations and drafts. Deleting planning only unlinks memories, preserving diary/photo metadata. Calendar and lists retain unlocated observations; the map draws only personally entered coordinates. Species/first-observation summaries use the global identified diary and recompute after edit/delete. “L'ho visto” from evidence prefills taxon/context only after verified selection, requires actual date/location confirmation and never copies an external point.

F10 now attaches private photos to both memory types and preserves them during identification. Notifications F11 must exclude drafts, and F12 backup must preserve planning, photos and all relationships, including F9 wishlists. Details and gates live in `09 - Piano di sviluppo dettagliato.md`.

## Implemented F9 suggestions

`PersonalSuggestionEngine` in the pure exploration module selects from existing live evidence or saved trip snapshots with the current analysis key. Curation never creates a presence level or changes an assessment. Four versioned original profiles (kingfisher, black woodpecker, ibex, urban-control blackbird) include habitat, source, date, license/redistribution limits, reason and editorial distinctiveness. Their coverage is an explicit pilot rectangle, not an administrative border or range; habitat compatibility is not inferred.

Typical uses threshold 0.6 and excludes urban-common profiles only in that view. Never-observed uses all identified diary taxa, matching accepted identity or scientific name with authority stripped; unidentified drafts and external occurrences cannot count as personal sightings. Reopening the screen after diary edits/deletes recomputes it. Easier-to-observe explicitly declares missing comparable ease estimates and uses stable alphabetical order; sourced F7 guidance can still be displayed separately.

Room schema 7 persists accepted-Animalia wishlist identities, with idempotent adds retaining their first timestamp. Wishes survive trip/diary deletion and taxon upserts; removal deletes only the wish. Catalogue explicit selection and trip cards expose add/remove; unresolved external identities must first resolve through taxonomy selection. Wishlist relevance is based only on the available current area/period results; missing or outdated evidence is unassessed, never absence. Offline desires and valid saved results work without providers; tile/new-analysis limitations remain F8.

Usage and migration notes: `GUIDA-FASE-9.md`. Automated F9 coverage: `PersonalSuggestionsTest`, `F9PersistenceTest`, `F9UiTest`.

## Implemented F11 daily summary

Settings starts disabled and stores a minute-precision local time. Explicit activation requests POST_NOTIFICATIONS on Android 13+. Permission/channel denial leaves the diary available; startup/resume reconciliation disables a previously enabled reminder when permission is revoked. Disabling cancels the unique work and pending summary notifications. Settings also opens today's summary without a notification or network.

WorkManager 2.12.0 owns one unique periodic 15-minute check, initially delayed to the chosen time. The worker reads the current device zone, allows only the window from preferred time through that local day's end, and counts identified observation records, excluding drafts, quantities and provider evidence. Empty/before-time/disabled runs do not post. Delayed work after midnight evaluates the new day. KEEP preserves persisted scheduling on normal reopening; changing time/zone/system clock realigns via CANCEL_AND_REENQUEUE. Preference persistence plus scheduling runs in a short NonCancellable section under a mutex, so leaving Settings cannot interrupt between the two. WorkManager restores work after boot; a force-stop waits for the next app opening.

Room 9 adds an additive delivery ledger keyed by local date, deliberately not by zone. A short serialized transaction reads settings/day, posts through the local Android sink, and marks only successful sends. NonCancellable protects post-to-marker ordering from coroutine cancellation. Concurrent/repeated workers and returning to an already delivered date stay silent. A date-specific Android tag plus onlyAlertOnce replaces the same card on crash retry but alerts for a new day. SQLite and NotificationManager have no shared transaction; abrupt process death between post and commit cannot promise strict exactly-once effects.

Notification tap preserves date and zone, showing local catalogue names, count, time, quantity, notes and private photo gallery. A current-day shortcut and empty/error/retry states are available. Summary/gallery navigation survives Activity recreation; all photo recovery includes both identified and draft references. No GBIF, NNB, Firebase, exact alarm or network constraint is introduced. See `GUIDA-FASE-11.md` and `29 - Rapporto Fase 11.md` for evidence and limits.

## Photos

Video extension 2026-10-26: **Foto e video** also accepts one private video per identified or unidentified memory. The editor selects start/end and previews only that interval before saving; replacement keeps the previous attachment until the new complete MP4 and metadata commit. Identification retains video atomically; deleting a memory cascades metadata and attempts private-file cleanup. Video copies are independent from image normalization, included in format-3 backup and never treated as taxonomy/evidence input. Original staging is limited to 2 GiB; final MP4 to 100 MiB, export to five minutes, orphan recovery to unreferenced files older than 24 hours. See `GUIDA-VIDEO.md`.

The Trips shortcut and each saved memory gallery open Faunavia’s full-screen camera. Its lens strip directly selects exposed rear cameras. Supported Camera2 zoom presets are labelled as zoom and saved in JPEG. The round shutter arms the stability gate. Returning to the gallery lets the user select shots with Photo Picker or choose a DNG through Files. Faunavia stores a newly encoded JPEG up to 2048 pixels and a 320-pixel thumbnail. The import applies orientation and discards original EXIF/GPS. Ordinary inputs are limited to 32 MiB and DNG to 128 MiB. Both use sampled decoding with a 100 MP pixel limit. If the device decoder cannot read a DNG, the importer tries its embedded JPEG. Backup format 3 includes the private copies.

Room 8 stores normalized dimensions, orientation 1, hash/byte size/MIME/private paths and draft-photo relationships; original picker URIs are not retained. File pairs precede metadata, failed attachment cleans the pair, and deletion removes metadata before private files. Recovery under a shared mutex removes only unreferenced files older than 24 hours. Conversion captures draft photos before cascade deletion, then reinserts them under the same identified memory ID atomically; rollback preserves the draft and its files.

The saveable gallery ID and ViewModel survive Activity recreation. Completed images reopen after process death without the original. A terminated unfinished import requires re-selection. Missing/corrupt images are visible fallback states; their text and metadata remain until explicit removal. See `GUIDA-FASE-10.md` for capture and attachment.

### Compact camera verification

Build 30 passed `verifyAll` with 156 JVM tests, 184 Android tests and four visual signatures. The API 36 emulator published both JPEG and DNG. The available physical lenses on the realme 16 Pro+ still require a handset check.

1. Provider boundary passed. Both camera buttons launch a local activity.
2. Imported data provenance passed the existing import and backup tests.
3. Failure handling passed. A failed image write discards the partial original, and camera errors offer a retry.
4. The distinction between observed and plausible species passed the existing domain tests.
5. Asset licensing check passed. The new camera controls use text and drawn shapes.
6. Geometry passed the motion tests and native preview size checks in both orientations after lens selection.
