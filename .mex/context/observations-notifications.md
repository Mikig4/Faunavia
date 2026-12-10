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
last_updated: 2026-12-10
---

# Observations and notifications

## Observation contract

Digiscoping is an optional Camera2 activity in Trips and each saved memory gallery. CAMERA is requested inside that mode. The visible viewfinder keeps the display awake. In free framing, image motion and the available gyroscope allow deliberate pans through. A tap selects a textured detail in the displayed frame. The camera matches that original detail locally on each incoming frame and uses the preview crop to hold its position. Another tap on the marker releases it. Switching subjects, losing the match for 450 ms, or sustained movement beyond the crop cancels a pending assisted shot. Preview compensation uses a 1.12× crop for the main lens and 1.25× at lens or zoom ratios of 1.5× and above.

Releasing either volume key requests one exposure. The shutter requires at least 200 ms of sufficiently small uncompensated displacement for the measured exposure. With a selection it measures the selected detail and waits while the detail remains trackable. In free framing it measures the illuminated scene and offers immediate capture after the two-second timeout. Camera2 output capabilities govern lens and DNG choices. Originals are published under Pictures/Faunavia on Android 10 and later or in a user-selected folder on Android 8–9. The existing diary picker imports only explicitly selected shots.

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

The digiscoping viewfinder selects a camera-advertised preview close to the existing aspect ratio, up to 1920 × 1440, with a conservative retry for incompatible still/preview combinations. A local GPU pass blends registered frames after 120 ms of reliable quiet motion, gradually reaching its maximum weight. The gyro, image motion, long frame gaps and lost registration discard history. Changed details downweight older pixels. The volume shutter and optional subject tracker use measurements from the camera input. JPEG and DNG remain camera captures. The design adapts burst alignment and local motion rejection to a causal preview. [Wronski et al., 2019](https://research.google/pubs/handheld-multi-frame-super-resolution/) and [Hasinoff et al., 2016](https://research.google/pubs/burst-photography-for-high-dynamic-range-and-low-light-imaging-on-mobile-cameras/).

Build 34 passed `verifyAll` with 13 F0 tests, 166 JVM tests, 188 Android tests and four visual checks. All Android tests ran on API 36 with zero skips, failures or errors. The dedicated software-rendered emulator resolved the input-focus failures seen in the initial full run on the default profile.

1. Provider boundary passed the host architecture check. The viewfinder uses Camera2, sensors and local OpenGL ES.
2. Imported data provenance passed the existing data tests. Preview frames are transient.
3. Failure handling passed code inspection. An incompatible session retries the conservative size. A renderer failure reports direct preview in the viewfinder. Camera errors retain their retry action.
4. Observed and plausible species remain distinct in the domain tests.
5. Asset check passed. The shaders are project source and the renderer test generates its own texture.
6. Geometry and timing passed JVM tests and API 36 pixel checks. A stationary sequence blends small brightness variations, an independently changing patch updates immediately and either visual pan or gyro motion drops history. Separate Android tests exercise real camera output, both volume keys, orientation and lens switching. Physical performance through an eyepiece is still unmeasured.

Video extension 2026-10-26: **Foto e video** also accepts one private video per identified or unidentified memory. The editor selects start/end and previews only that interval before saving; replacement keeps the previous attachment until the new complete MP4 and metadata commit. Identification retains video atomically; deleting a memory cascades metadata and attempts private-file cleanup. Video copies are independent from image normalization, included in format-3 backup and never treated as taxonomy/evidence input. Original staging is limited to 2 GiB; final MP4 to 100 MiB, export to five minutes, orphan recovery to unreferenced files older than 24 hours. See `GUIDA-VIDEO.md`.

The Trips shortcut and each saved memory gallery open Faunavia’s full-screen camera. Its lens strip directly selects exposed rear cameras. Supported Camera2 zoom presets are labelled as zoom and saved in JPEG. The round shutter arms the stability gate. Returning to the gallery lets the user select shots with Photo Picker or choose a DNG through Files. Faunavia stores a newly encoded JPEG up to 2048 pixels and a 320-pixel thumbnail. The import applies orientation and discards original EXIF/GPS. Ordinary inputs are limited to 32 MiB and DNG to 128 MiB. Both use sampled decoding with a 100 MP pixel limit. If the device decoder cannot read a DNG, the importer tries its embedded JPEG. Backup format 3 includes the private copies.

Room 8 stores normalized dimensions, orientation 1, hash/byte size/MIME/private paths and draft-photo relationships; original picker URIs are not retained. File pairs precede metadata, failed attachment cleans the pair, and deletion removes metadata before private files. Recovery under a shared mutex removes only unreferenced files older than 24 hours. Conversion captures draft photos before cascade deletion, then reinserts them under the same identified memory ID atomically; rollback preserves the draft and its files.

The saveable gallery ID and ViewModel survive Activity recreation. Completed images reopen after process death without the original. A terminated unfinished import requires re-selection. Missing/corrupt images are visible fallback states; their text and metadata remain until explicit removal. See `GUIDA-FASE-10.md` for capture and attachment.

### Compact camera verification

Build 30 passed `verifyAll` with 156 JVM tests, 184 Android tests and four visual signatures. The API 36 emulator published both JPEG and DNG. The available physical lenses on the realme 16 Pro+ still require a handset check.

Build 31 was compared with build 30 using the local scikit-learn sample photos `china.jpg` and `flower.jpg`. Each replay used 120 frame pairs at 144 × 108 analysis pixels. With a shifting, feathered eyepiece and magnified motion, accepted matches increased from 14 to 120 per sequence. RMS displacement after preview compensation fell from 8.21 to 0.90 analysis pixels on each image. The full-field small-motion control had 120 matches in both builds and residual displacement of 0.22 pixels in build 30 and 0.23–0.24 in build 31. These are software replays. The realme and binocular combination still needs a field comparison.

Build 31 passed the unfiltered `verifyAll` with 13 F0, 160 JVM and 185 Android tests, four visual signatures and zero failed or skipped Android tests. On API 36 the Android window manager identified DigiscopingActivity as the window keeping the screen awake. Real volume key events published a JPEG and a DNG. The view released its screen-on request when paused.

The build 33 subject tracker was replayed on the local scikit-learn samples `china.jpg` and `flower.jpg` at 256 × 192 pixels. Each sequence included 80 frames of fractional jitter, a drifting feathered eyepiece and a small illumination change, followed by 15 stationary frames. A textured point near the centre of each eyepiece was selected once. At the same two tap positions, the unfiltered build 32 template matched 66/80 and 39/80 frames and did not release the shutter during either stationary interval. Build 33 matched 80/80 on both. RMS display displacement at the selected point fell from 5.83 input pixels to 0.61 and 0.12 pixels. Both sequences first qualified for capture on frame 88 after settling began on frame 81. These replay numbers describe the preview transform and timing. Optical alignment and image sharpness on a physical realme with binoculars still require field testing.

Build 33 passed the unfiltered `verifyAll` with 13 F0 tests, 163 JVM tests, 186 Android tests and four visual signatures. The Android results include all five digiscoping tests and report zero skips, failures or errors. A separate API 36 run with a static textured camera image exercised the confirmed subject and volume capture path.

1. Provider boundary passed. The native view handles the touch, the optional gyroscope feeds the local preview, and Camera2 receives the capture request.
2. Imported data provenance passed the existing import and backup tests.
3. Failure handling passed. Lost or ambiguous subject motion resets the stability interval. Losing the selection cancels an armed shot and restores free framing. A failed write discards the partial original, and camera errors offer a retry.
4. The distinction between observed and plausible species passed the existing domain tests.
5. Asset licensing check passed. The emulator scene is generated for the test. The photographic replays read local test inputs. Neither adds media to the APK.
6. Geometry passed the first-frame pan, sustained pan without a gyro, independently moving subject, fractional-pixel settling, crop limit, dark field, repeated pattern and decentered-eyepiece tests. An API 36 emulator with a textured camera image accepted an actual touch, saved one selected-subject photo on a volume-key event and released the selection on a second touch.
