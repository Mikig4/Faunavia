---
name: router
description: Session bootstrap and navigation hub. Read at the start of every session before any task. Contains project state, routing table, and behavioural contract.
edges:
  - target: context/architecture.md
    condition: when working on system design, integrations, or understanding how components connect
  - target: context/stack.md
    condition: when working with specific technologies, libraries, or making tech decisions
  - target: context/conventions.md
    condition: when writing new code, reviewing code, or unsure about project patterns
  - target: context/decisions.md
    condition: when making architectural choices or understanding why something is built a certain way
  - target: context/setup.md
    condition: when setting up the dev environment or running the project for the first time
  - target: patterns/INDEX.md
    condition: when starting a task — check the pattern index for a matching pattern file
  - target: patterns/add-data-provider.md
    condition: when adding a provider adapter
  - target: patterns/import-route-and-analyze.md
    condition: when importing a route and running analysis
  - target: patterns/search-taxon-with-preview.md
    condition: when searching and selecting a taxon
  - target: patterns/add-observation-and-notification.md
    condition: when changing Digiscoping, an observation or notification
  - target: patterns/add-species-profile.md
    condition: when adding a species profile, sourced photograph or 2D fallback
  - target: patterns/change-local-storage.md
    condition: when changing Room schemas, repositories, migrations or diary integrity
  - target: patterns/backup-and-restore.md
    condition: when evolving SAF export/import, ZIP archives or staged database/photo restoration
  - target: patterns/debug-gradle-android-gates.md
    condition: when Gradle, JVM workers, managed devices, UTP or Compose UI gates fail
  - target: patterns/explore-place-and-map.md
    condition: when changing the F8A geographic search, exploration screen or MapLibre adapter
  - target: patterns/plan-trip-and-record-memory.md
    condition: when changing saved trips, outings, result snapshots, diary links or unidentified drafts
  - target: patterns/discover-naturalist-outings.md
    condition: when changing F17 outing discovery, public catalogue or saved proposal details
last_updated: 2026-12-16
---

# Session Bootstrap

If you haven't already read `AGENTS.md`, read it now — it contains the project identity, non-negotiables, and commands.

Then read this file fully before doing anything else in this session.

## Current Project State

- Build 48 (0.29.0-richiami) adds a conditional 4.2 kHz check for overlapping calls. CEB second-species hits rose from 61 to 64 of 256 with onset centering and from 54 to 55 on a fixed grid. Other field panels were unchanged. The two negative panels had no added false names. Offline `verifyAll` passed 13 F0, 322 JVM and 224 Android tests, including six disconnected cases. The ARM64 APK matches the build 47 signer. See the [measurements](../research/riconoscimento-offline-48.md) and [recognition contract](context/observations-notifications.md#natural-call-overlap-in-build-48).

- Build 47 (0.28.0-ambiente) adds offline habitat clues for 18 non-bird species, seasonal comparisons with earlier local diary entries, cautious deer identification and a second check for quieter bird calls in Ascolta, the viewfinder and videos. Unfiltered offline `verifyAll` passed 13 F0, 319 JVM and 223 Android API 36 tests with no omissions, including five cases with the emulator disconnected from networks. The ARM64 APK uses the build 46 signer. Field recordings showed no gain on the designated second species. See the [recognition contract](context/observations-notifications.md#environmental-context-and-calls-in-build-47), [evidence and limits](../research/riconoscimento-offline-47.md) and [operating guide](../GUIDA-FASE-10.md#come-leggere-gli-indizi-ambientali).

- Build 46 (0.27.0-riconoscimento) adds conditional European bird review, finer and tap-directed viewfinder scans and offline analysis of private photos and videos. The user can save a selected frame in the same memory. ARM64 debug assembled offline with the build 45 signer. On 16 December 2026 unfiltered `verifyAll` passed 13 F0, 310 JVM and 221 Android tests, including three disconnected API 36 checks. Phone accuracy and performance remain unmeasured. See the [test report](../research/riconoscimento-offline-46.md), [recognition contract](context/observations-notifications.md#offline-recognition-in-build-46), [viewfinder](../GUIDA-FASE-10.md) and [video guide](../GUIDA-VIDEO.md).

- Build 45 (0.26.0-video) adds local MP4 recording in Digiscoping. Video uses the chosen lens, an explicit microphone control and either volume key for start and stop. An optional private attachment uses the existing memory video tables. See the [video guide](../GUIDA-VIDEO.md) and [camera contract](context/observations-notifications.md).

- Android packages and raw Gradle reports stay local. Keep offline models, licenses, test fixtures and verification summaries in Git. See [APK build instructions](../README.md#generare-lapk-su-windows) and [checks before committing](patterns/check-android-artifacts.md).

- Build 44 (0.25.0-world) defaults to a worldwide offline visual model with 5,388 animal binomials. Ricerca e specie offers the previous European bird specialist as an alternative. Confirmed boxes and stationary centre or priority crops share the existing scan budget. A classification area never requests autofocus or a shutter release. See [measurements](../research/digiscoping-fuoco-e-luce.md) and [operating guide](../GUIDA-FASE-10.md).

- Build 43 (0.24.0-habitat) examines overlapping preview regions at rest and remembers localized movement for up to 2.5 seconds. Offline bird suggestions combine an animal crop with optional call, place, season, diary and habitat evidence. The viewfinder microphone starts off. Volume exposure behavior remains as in build 42. See [field test and references](../research/digiscoping-fuoco-e-luce.md) and [operating guide](../GUIDA-FASE-10.md).

- Build 42 (0.23.0-wildlife) captures on volume key down. Eye priority may add one verified exposure in the next two seconds for single JPEG and RAW. Ascolta compares call contrast in three directions. Cerca animali marks repeated local detections of visible birds and selected mammals. See the [field guide](../GUIDA-FASE-10.md) and [measurements](../research/digiscoping-fuoco-e-luce.md). The realme still needs a field check for camera timing, input directionality and sustained performance. Unfiltered `verifyAll` passed 13 F0, 256 JVM and 205 Android tests with no Android skips. The ARM64 APK matches the build 41 signing certificate. Packaged model files and license text were verified against the manifest.
- Build 41 (0.22.0-field) gates volume on a sharp eye and a steady frame when priority is enabled. It adds compatible lens refinement, an amber motion cue and offline BirdNET call suggestions in Ascolta. See [field guide](../GUIDA-FASE-10.md), [camera benchmark](../research/digiscoping-fuoco-e-luce.md) and [audio evidence and licensing](../research/bird-audio/field-call-model.json). The reminder schedule test now waits for startup recovery. Unfiltered `verifyAll` passed 13 F0, 228 JVM and 201 Android tests. The ARM64 APK signature matches build 40. Confirm realme lens capabilities and performance in the field.

- Build 40 (0.21.0-eye) adds offline bird eye priority with a persistent switch under Binocolo or Cannocchiale. See the [field guide](../GUIDA-FASE-10.md) and [model, licence and test notes](../research/digiscoping-fuoco-e-luce.md). The optional Gradle property `-PfaunaviaArm64=true` packages the compact phone build. Unfiltered `verifyAll` passed 13 F0, 204 JVM and 198 Android API 36 tests with no skips, including four visual checks. The ARM64 APK signature matches build 39.

- Build 39 (0.20.0-digiscoping) adds motion-aware still exposure, automatic detail tracking and optional five-shot JPEG fusion. RAW remains single-frame. The unfiltered `verifyAll` passed 13 F0, 191 JVM and 197 API 36 tests with no Android skips, including four visual checks. See the [field guide](../GUIDA-FASE-10.md) and [research notes](../research/digiscoping-fuoco-e-luce.md). On-device exposure and optical quality still need a realme check.

- Build 38 (0.19.2-tele) passed `verifyFast` and all seven camera tests. Both full `verifyAll` runs had one failure out of 195 Android tests, `F11ScheduleTest.kt:38`. Digiscoping prefers the independently addressable telephoto closest to the realme 16 Pro+ nominal 3.5×. A working manual lens choice takes precedence on subsequent opens. The separate 3.5× zoom request does not guarantee a specific sensor. See the [lens selection notes](../research/digiscoping-fuoco-e-luce.md) and [field guide](../GUIDA-FASE-10.md). Physical access still needs a handset check.

- Build 37 (0.19.1-ottica) passed `verifyAll` with 13 F0, 173 JVM and 195 Android API 36 tests, including four visual checks. It adds remembered binocular and spotting-scope profiles. Digiscoping targets focus and exposure at the tap or illuminated field when supported, waits for reported camera adjustments and bounds both shutter waits. See the [camera contract](context/observations-notifications.md), [field guide](../GUIDA-FASE-10.md) and [optical test plan](../research/digiscoping-fuoco-e-luce.md). Physical performance remains unmeasured.

- Build 36 (0.19.0-campo) adds focus lock, three-frame JPEG capture and local detail ranking. A travel or gallery capture can save the selected photo or the last eight seconds of foreground listening into its memory with optional observer coordinates. See the [field guide](../GUIDA-FASE-10.md), [camera contract](context/observations-notifications.md) and [storage contract](context/android-local.md).

- Build 35 (0.18.0-atlante) opens on a photographic trip journal. Saved trips and diary trip selectors use descending departure dates, then creation time. The diary and gallery render the private image at its available resolution, and the gallery has a 1:1 view. The APK passed `verifyAll` with 166 JVM tests, 189 API 36 instrumentation tests and four visual signatures. See the [photo guide](../GUIDA-FASE-10.md).

- Trips and saved memory galleries open Faunavia’s Digiscoping camera. Build 34 (0.17.12-digiscoping) requests a higher-resolution live preview and automatically merges aligned frames in a steady scene. Panning returns to the current frame. The optional tap holds a visible detail and either volume key requests a photo when steady. See the [camera and diary contract](context/observations-notifications.md) and [photo guide](../GUIDA-FASE-10.md).

The [bioacoustics reading list](../research/bird-audio/papers/README.md) indexes 30 papers with local PDFs and primary sources. The [critical review of overlapping calls](../research/bird-audio/papers/SECONDA-SPECIE.md) prioritizes event-level detection and classification of individual calls with their acoustic context. The new methods still need a held-out phone comparison.

The [BirdCODE phone comparison](../research/bird-audio/BIRDCODE-39.md) replays 39 historical phone recordings. At 0.50 BirdCODE recovers 2 of 9 BirdNET misses during the annotated overlap and retains 15 of 30 historical detections. In the shared 5-second window it detects 23/39 versus 30/39 for BirdNET and both local heads. On 400 bird-absent phone recordings it gives 185 false events versus 96 for BirdNET and 95 for the guarded head on the same grid. Native BirdNET remains the reference.

The [BirdBox phone comparison](../research/bird-audio/BIRDBOX-39.md) uses the same 39 recordings and 400 negatives. Of the 9 BirdNET misses, Just-Bird localizes 4 at time–frequency IoU ≥ 0.50 and Birds-With-Labels correctly localizes and names 1 (Garden Warbler). On the negatives Birds-With-Labels produces 355 false species events versus 96 for BirdNET. Accepting either model produces 435. Retain BirdNET for species alerts.

The [segmented BirdNET head](../research/bird-audio/TESTA-SEGMENTATA.md) used 138,157 windows from 14,958 development originals and five author/site-grouped folds. The sealed one-pass test on 2,064 other originals found the secondary in 95/151 annotated overlaps versus 93/151 for native BirdNET, with 5 gains and 3 losses. False species events fell from 42 to 33 on 606 bird-absent files. The 151 timed overlaps had no documented phone. The 604 phone recordings supported file-level comparison. This holdout is consumed.

On the [39 historical phone recordings](../research/bird-audio/TESTA-SEGMENTATA-39.md), the segmented head retains all 30 BirdNET detections and adds Garden Warbler on the intact window. That species remains detectable outside the overlap alone. Coal Tit is recovered only with the annotated overlap isolated. None of the nine misses passes both checks. Warblr false events change from 96 to 95 across the same 400 files, with 82 versus 80 files flagged.

The [deterministic spectrogram map trial](../research/bird-audio/MAPPE-ACUSTICHE-39.md) scanned those 39 whole originals with 419 templates from 210 different reference recordings. The maps recover 0 of 9 misses and lose all 30 detections. On the same 400 Warblr controls they produce 106 false events versus 96 for BirdNET. The Coal Tit maximum at 4.99 s falls outside the annotated overlap.

The [DRASDIC query-by-example trial](../research/bird-audio/DRASDIC-39.md) scanned the same 39 whole recordings and 400 Warblr controls with three external recordings for each of 25 species. At 0.50 it recovered 0 of 9 misses during overlap and retained 6 of 30 historical detections. Warblr false events reached 828 versus 96 for BirdNET, or 29 for BirdNET restricted to the same 25 species. The Coal Tit exceeded threshold for 40 ms during overlap, below the 500 ms minimum for its prompt.

The [bird-audio collection](../research/bird-audio/RACCOLTA-TELEFONI-10K.md) links species references to individually verified phone recordings and their media licences. File-level background tags, recordists' timing notes and overlapping expert intervals have separate fields for training and held-out evaluation.

The [one-pass phone benchmark](../research/bird-audio/TEST-TESTA-TELEFONI.md) keeps native BirdNET+ 3.0. All fitted heads tied its 50/67 focal and 29/44 file-level background detections, and its 2/4 secondary detections during verified overlap. The embedding head raised false events from 81 to 100 on 60.05 minutes of UK phone audio labelled bird-absent. The frozen test is consumed.

The [expanded phone benchmark](../research/bird-audio/TEST-TESTA-DATI-ESTESI.md) added 2,099 development windows and extended the fitted head from 38 to 110 species. On its fresh test, the embedding head detected 60/80 file-level secondary species against BirdNET’s 58/80, with 39 versus 34 false events in 30.04 minutes of UK phone audio. Native BirdNET remains the default. This second test has also been used.

The [phone onset benchmark](../research/bird-audio/TEST-INGRESSI-TELEFONI.md) collected 171 original phone recordings with species references, 1,101 timing labels and 1,115 bird-absent clips. On its held-out test BirdNET and the calibrated head found the same 8/19 second species at their annotated times. False events fell from 96 to 95 over 67.06 minutes. Keep native BirdNET as the recognition baseline. This third test has been used.

The offline [species recognition experiment](../research/bird-audio/README.md) compares BirdNET and Perch on paired CEB and WABAD clips. Its [follow-up](../research/bird-audio/ADATTAMENTO.md) tests filtering and supervised adaptation on earlier WABAD dates. The [preprocessing experiment](../research/bird-audio/SOLO-VERSO.md) tests separated sources. The [phone study](../research/bird-audio/TELEFONI.md) checks recovery of a second, simultaneously vocalizing species on documented phones, including Italian recordings.

**Working:**

- Historical camera verification: build 27 used an external camera shortcut. Build 28 introduced in-app Digiscoping and passed `verifyAll` with 156 JVM and 183 Android tests, including JPEG and DNG capture on the emulator.

- The [cross-domain recognition review](../research/bird-audio/METODI-TRASVERSALI.md) identifies six of the 16 missed phone targets with an annotated BirdNET detection elsewhere in the same recording. It proposes local acoustic verification and an independent test on new phones.
- The [same-recording motif test](../research/bird-audio/RICHIAMI-RIPETUTI.md) gains one secondary species with two extra unmatched suggestions on the 48 historical phone recordings. On 34 new sessions it ties the original on both metrics. BirdNET on the mixture remains the baseline.
- The [phone score-cap test](../research/bird-audio/MIXIT-TELEFONI.md) calibrates Bird-MixIT on four LG devices. On six other devices it recovers 33/48 secondary species versus 32/48 on the original, with 273 versus 263 unannotated suggestions. Both detect the full pair in 24/48 cases.
- The [separation audit](../research/bird-audio/AUDIT-SEPARAZIONE.md) finds that an ideal Wiener mask improves recovery in controlled mixtures. On 39 overlapping phone recordings, Bird-MixIT plus the original recovers 34 secondary species versus 30 at threshold 0.25, with 20 versus 11 unannotated bird suggestions. The original remains the recognition baseline.
- The [BirdNET+ 12K native-head fine-tuning study](../research/bird-audio/FINE-TUNING.md) uses 859 distinct post-release recordings. On 41 additional LG recordings from previously unused deployments, both models recovered 22 secondary species and unmatched suggestions increased from 235 to 237.
- The [trained temporal extractor](../research/bird-audio/ESTRATTORE-TEMPORALE.md) was calibrated on four LG phones and evaluated on six others. Across 48 held-out minutes it detected 31 secondary species versus BirdNET's 32, with 267 versus 263 unmatched species suggestions.
- The offline [species-guided extraction experiment](../research/bird-audio/ESTRAZIONE.md) tests a 54-species reference bank on overlapping phone calls, controlled mixtures and CEB/WABAD field recordings. The report includes the extraction CLI and the original-audio comparison.
- The diary now opens on species cards grouped by stored taxon identity. Each card opens newest-first encounters and adds another observation with only the taxon/current planning scope prefilled; quantities, dates, locations, personal labels and media remain independent. Covers use the latest encounter with media, drafts remain separate, and filters/calendar/map are disclosed on demand. No migration: Room 12/backup 3. Unfiltered verifyAll passed on 2026-11-10 in 15m24s: 13 F0, 152 JVM, 177 Android, zero failures/errors/skips/omissions and four visual signatures. APK artifacts/Faunavia-specie-debug.apk, 0.17.5-species-diary (27), previous signer. See `39 - Diario per specie.md`; no physical-device check.
- A personal common-name field is implemented for individual identified memories, including later edits and draft identification. It is optional, bounded to 160 characters, labelled personal, filterable in the diary and used in the daily summary without changing accepted taxonomy, provider names/provenance or other memories. Room 12 adds one nullable observation column; the format-3 backup writer targets schema 12 and accepts schemas 8–11 with a NULL default. Added domain, CRUD/reopen, migration, UI, summary and archive regressions. Verified on 2026-11-10: unfiltered verifyAll passed in 17m37s, with 13 F0, 152 JVM and 174 Android tests, zero failures/errors/skips/omissions and four visual signatures. Room compiler output matches exported schema 12. APK artifacts/Faunavia-verificata-debug.apk retains the previous signer and declared version 0.17.4-diary (26). See artifacts/pending-verification.json; no physical-device check. See `38 - Nome comune personale negli avvistamenti.md`.
- Trip creation/editing now accepts a confirmed destination and valid dates without a departure or selected route. A failed route calculation or unselected alternatives do not block saving; changing an endpoint discards obsolete geometry. Existing point-area analysis is reused without inventing a trace, and dated-stage route invariants remain unchanged. Added two Android regressions, updated the changed-endpoint test and added one domain regression. Verified by the 2026-11-10 cumulative gate above, including all 21 TripScreenUiTest cases and the domain regression. The portable toolchain is available. A fresh external build root avoided an old output deletion failure; regenerating a backed-up managed-device boot snapshot resolved a reproducible Launcher3 ANR without changing tests. See `37 - Viaggi senza itinerario.md`.
- The 2026-10-29 diary refinement removes the inline observation/species/personal-first summary and opens identified/draft list rows with the first gallery photo, or an opening video frame when no photos exist. Private lazy IO, tap-to-gallery, refresh on gallery close and a missing-media fallback reuse the existing stores without a schema change. Final `verifyAll` passed in 24m44s: 13 F0, 150 JVM, 165 Android, zero failures/errors/skips/omissions and four visual signatures. APK `artifacts/Faunavia-diario-debug.apk`, 0.17.4-diary (26), 59,505,397 bytes, same signer. Actual photo/video cover pixels and refresh after deletion are covered; no physical-device or API-26 runtime test. See `artifacts/diary-media-verification.json`.
- The 3D feature was removed on explicit user request (2026-10-26): UI/importer/parser, Filament, bundled GLB, Blender/Khronos tooling and dedicated tests/golden are gone. Only inert Room/backup compatibility remains to preserve older attachments. Missing or damaged legacy files are omitted only from exports, with a visible count carried through the restore preview; local data remains intact. Current result and APK: 36 - Rimozione modelli 3D.md. Older F14/video build results below are historical; no human F14 gate remains.
- Final removal/backup-recovery `verifyAll` passed on 2026-10-27 in 13m38s: 13 F0, 150 JVM, 163 Android, zero failures/errors/skips/omissions and four visual signatures. Includes nine video tests, old-backup preservation/omission checks and the corrected real notification-permission test. APK `artifacts/Faunavia-no3d-debug.apk`, 0.17.3-no3d (25), 60,353,351 bytes, same signer. No physical-phone test; see `36 - Rimozione modelli 3D.md` and `artifacts/no3d-verification.json`.
- The 2026-10-26 memory extension adds one private video alongside photos to identified/unidentified diary memories, with in-app range selection, preview, local MP4 export, cancellation/replacement/removal and retained selection across Activity recreation. Room 11 adds owner-keyed video tables and atomic draft conversion; backup format 3 includes verified videos and retains earlier readers. Media3 Transformer 1.10.1 is the only new library. Current verification, APK and limits are recorded in `35 - Video privati e taglio.md` and `GUIDA-VIDEO.md`; no physical-device coverage is claimed.
- Final video-extension `verifyAll` passed in 14m49s: 13 F0, 150 JVM, 174 Android, zero failures/errors/skips/omissions, lint/boundaries/format and five existing visual signatures. Actual preview pixels, range restoration, player return focus, exact selected video frames/audio, populated migration and video backup are covered. APK `artifacts/Faunavia-video-debug.apk`, 0.17.2-video (24), 90,064,608 bytes, signing identity unchanged. Physical-device, maximum-size source and complete HDR/codec coverage remain unverified.
- Obsidian project folder and Git repository created.
- MEX 0.8.2 scaffold initialized with Codex skills and a fresh code graph.
- Product brief, architecture proposal, data plan, asset plan and roadmap are documented in the vault.
- F0 is complete: Lombardia pilot, five synthetic routes, versioned provider fixtures, normalized data contracts, source ADR and a green offline test gate under `f0/`.
- F1 is complete: installable Compose APK, six placeholder destinations, pure Kotlin domain boundary, shared deterministic fakes and four automated Gradle verification gates.
- F2 is complete: nine domain models, Room schema v2 with v1 migration, local repositories, accepted-Animalia diary constraints, transactional writes and file-backed reopening tests.
- F3 is complete: the GBIF Species adapter resolves synonyms to accepted Animalia taxa; the Catalogo UI debounces queries, shows loading/empty/error states and preserves selections offline without requiring a photo preview.
- F4 is complete: the offline Diary creates, edits and deletes manual observations with a mandatory selected taxon, local date/time, quantity, notes and optional coordinates; Room schema v4 preserves legacy rows with quantity one.
- F5 is complete: `:core:route` parses GPX/GeoJSON or a point, preserves segments, samples by distance and emits EPSG:3035 corridor portions, 1 km cells, 5 km chunks and deterministic fingerprints. The Percorsi UI imports locally and stores only normalized geometry.
- F6 is complete: `:core:occurrence` queries GBIF polygons or fallback bounding boxes and NNB WFS bounding boxes behind one gateway, deduplicates provider records and returns bounded retry/failure or explicit stale-cache states. Room schema v5 persists normalized records and complete provenance, never raw payloads.
- F7 is complete in `:core:plausibility`: Article 12/17, MAES and bounded CLCplus adapters normalize provenance; direct evidence, range, habitat, season and positive Natura 2000 context produce a deterministic trace. Range and habitat remain jointly mandatory for `plausible`.
- F8A is implemented: the Risultati screen accepts confirmed names, coordinates, GPX/GeoJSON and saved local routes, then period/radius → F5/F6/F7 analysis → explained cards, filters and MapLibre map with list fallback. Country/region queries explicitly cover a bounded sample, not the entire administrative area.
- The F8A cumulative gate is green: 13 F0 tests, 66 Gradle JVM tests, 32 managed-device tests, formatting, boundaries, lint, omission detection and home/exploration visual goldens. The live GBIF and NNB WFS smoke checks returned HTTP 200 during F6 verification.
- F8B is complete: saved trips/outings, confirmed destinations, dates/radius/interests, chosen place/result snapshots, shared essential cards, confirmed personal-sighting prefills, linked diary filters/calendar/map/global personal firsts and persistent unidentified drafts. Room v6 migrates additively; conversion is atomic and planning deletion only unlinks memories.
- The cumulative F8B gate is green: 13 F0, 71 JVM and 54 managed-device tests, build, lint, formatting, boundaries, omission detection and three visual golden tests. Recovery and limits are in `GUIDA-FASE-8B.md` and `20 - Rapporto Fase 8B.md`.
- The first F8B usability refinement was verified: trips-first navigation, destination/date-only creation, external point Maps links and diary catalogue search with local fallback. Its gate passed 13 F0, 73 JVM and 60 Android tests, lint, boundaries, omission detection and three goldens. This is the historical 0.8.1 baseline in `21 - Rifinitura Viaggi e Diario.md`, superseded functionally by the clarified route requirement below; F9/F13 scope is unchanged.
- The clarified F8B extension is verified: departure/destination/dates, explicit full-route selection on the internal map via authorized endpoint-only OSRM calculation, persisted trace, Maps directions and corrected real GBIF common-name lookup. Its full gate passed 13 F0, 82 JVM and 66 Android tests, lint, boundaries, omission detection and three visual goldens. Live API 36 checks confirmed Italian “merlo” search and Milano–Como route persistence. APK `artifacts/Faunavia-f8b-viaggi-debug.apk` is 0.8.2-f8b (11); see `22 - Tracciato viaggio e Catalogo.md`. The physical phone remains untested; F9/F13 scope is unchanged.

- The 2026-10-02 F8B extension for freely ordered dated stages is verified: per-leg route selection, full-trip/stage views, stage-day evidence and Maps directions, with backward-compatible Trip payload v3 and Room schema 6. The cumulative gate passed 13 F0, 84 JVM and 70 Android tests, lint, boundaries, omission detection and three visual goldens. APK `artifacts/Faunavia-f8b-tappe-debug.apk` is 0.8.3-f8b (12); see `23 - Tappe e giorni del viaggio.md`. The new Android tests use deterministic providers/maps; no new live or physical-device test was performed.
- F9 is complete: four versioned pilot profiles, typical/easier/never-personally-observed/wishlist views, explicit unavailable comparable ease estimates, global identified-diary filtering, current-scope evidence relevance and offline accepted-Animalia wishes. Room schema 7 migrates existing profiles as readable legacy v0 without inventing habitats. The final cumulative gate passed 13 F0, 93 JVM and 82 Android tests with zero failures/skips, lint, formatting, boundaries, omission detection and three visual signatures. APK `artifacts/Faunavia-f9-debug.apk` is 0.9.0-f9 (13), signed with the same identity as F8B. See `24 - Rapporto Fase 9.md` and `GUIDA-FASE-9.md`; no new live-provider or physical-phone check.

- The F9 refinement approved on 2026-10-02 is verified: research defaults to typical animals in both exploration and trip contexts, twelve curated pilot profiles, compact names/habitat/season cards and reviewed Commons distribution links opened externally on click. Full evidence and personal saved snapshots remain accessible. Gate: 13 F0, 96 JVM, 87 Android, zero failures/skips/omissions and three visual signatures. APK `artifacts/Faunavia-f9-tipici-debug.apk`, 0.9.1-f9 (14), same signing identity. See `25 - Animali tipici e schede compatte.md`; clickable curiosities are explicitly planned in F13, with primary natural-history sources and complementary Wikimedia references, not implemented yet.

The 2026-10-02 F9 correction is verified: readable species titles (green Scaffold inherited white text), exact Italian-name metadata without implicit Room selection, and exploration/trip analysis jobs/results retained through Activity recreation. Distribution opens inside the app for every taxon, with attributed reusable Commons illustrations via exact Wikidata P225/P181 association and a separately labelled native GBIF historical-observation layer. No IUCN feed or F7 range promotion is introduced. Final gate: 13 F0, 102 JVM, 94 Android, zero failures/skips/omissions, lint, boundaries, formatting and three visual signatures. APK `artifacts/Faunavia-f9-mappe-debug.apk`, 0.9.2-f9 (15), same signing identity, Room 7. See `26 - Nomi, rotazione e mappe interne.md`; physical-phone testing remains unperformed, curiosities remain clickable F13.

- F10 is complete: private Photo Picker galleries for identified observations and unidentified drafts, controlled JPEG/thumbnail copies with all EXIF orientations applied and sensitive metadata omitted, recorded hash/size/dimensions, offline reopening, independent photo deletion, transactional conversion preserving photos and visible recovery/cleanup errors. Room 8 migrates 7→8 additively. Final `verifyAll` passed 13 F0, 103 JVM and 109 Android tests with zero failures/skips/omissions, lint, boundaries, formatting and three existing visual signatures; a real API 36 picker and Activity recreation are tested with synthetic photos. APK `artifacts/Faunavia-f10-debug.apk` is 0.10.0-f10 (16), same signing identity as F9. See `27 - Rapporto Fase 10.md` and `GUIDA-FASE-10.md`; no physical-phone check, export/import remains F12.

- Post-F10 refactoring is verified: unused F1 ports/fakes removed; shared diary parsing, catalogue/diary lookup lifecycle, headers/colors, JSON provenance and six-client HTTP transport in `:core:network`. Room stays 8, existing payloads and provider policies are preserved; drafts now trim quantity whitespace consistently. `verifyAll`: 13 F0, 111 JVM, 110 Android, zero failures/skips/omissions, lint/boundaries/format and three visual signatures. APK `artifacts/Faunavia-f10-refactor-debug.apk`, `0.10.1-f10` (17), same signing identity; 67 fewer production Kotlin lines. See `28 - Semplificazione del codice.md` and `patterns/refactor-shared-code.md`. No new live-provider or physical-phone test.

- F11 is complete: local flexible reminders, permission/settings, current-day identified record counts, persistent daily delivery markers and summary deep links with private photos. Room 9 and WorkManager 2.12.0; final `verifyAll` passed 13 F0, 115 JVM, 123 Android with zero failures/skips/omissions, lint/boundaries/format and three existing visual signatures. Includes real permission denial, notification tap, Activity recreation, unique work, populated migration and cancellation between preferences/save scheduling. APK `artifacts/Faunavia-f11-debug.apk`, 0.11.0-f11 (18), same signing identity. Reboot is simulated through persistence reopening, no physical-phone or prolonged Doze check. See `29 - Rapporto Fase 11.md` and `GUIDA-FASE-11.md`; backup remains F12.

- F12 is complete: SAF ZIP export/import with versioned manifest, SHA-256 inventory and all 19 durable tables/private images; staged Room/domain/image validation, preview/cancel, transactional replacement and rollback. Unique photo publication and repository/photo generations protect prior references and queued edits; reminders are rescheduled against receiving-device permissions/timezone. Post-commit cleanup warnings survive the fresh Activity task. Final `verifyAll`: 13 F0, 115 JVM, 136 Android, zero failures/skips/omissions, lint/boundaries/format and three existing visual signatures. Real SAF, rotation and cleanup permission denial are covered. APK `artifacts/Faunavia-f12-debug.apk`, 0.12.0-f12 (19), Room remains 9, same signing identity. Schema 8 compatibility uses a synthetic fixture; no earlier released backup, physical-phone transfer or maximum-volume test. See `30 - Rapporto Fase 12.md`, `GUIDA-FASE-12.md` and `patterns/backup-and-restore.md`. F13 is next; F14–F17 numbering is unchanged.

- F13 is complete: readable shared species details, twelve versioned natural-history profiles, per-fact/name provenance, clickable sourced curiosities and explicit unavailable fields. Original generic 2D vector/procedural recovery is accessible and offline; a bounded 64-profile presentation cache stays separate from Room/backup. General biology does not classify local evidence or select taxa. Final `verifyAll`: 13 F0, 123 JVM, 144 Android, zero failures/skips/omissions, lint/boundaries/format and four visual signatures. Includes measured rendered font scale 1.8, source-open failures, recreation, result→profile→distribution→result/map and unchanged diary/backup snapshots. APK `artifacts/Faunavia-f13-debug.apk`, 0.13.0-f13 (20), 56,935,930 bytes, Room 9/backup format 1, same signing identity. A pre-existing F11 Back/IME timing dependency was corrected without disabling its real permission test. No physical-phone, nonlinear OS font-scaler or actual TalkBack session. See `31 - Rapporto Fase 13.md`, `GUIDA-FASE-13.md` and `patterns/add-species-profile.md`. F14 is next; F15–F17 unchanged.

- Historical F14 implementation and tests were removed on 2026-10-26. The old report remains only as historical evidence; no model review or physical-render gate remains active.

- F17 now uses explicit live route/stage discovery through Overpass after Richiedi aiuto; selection, restoration and filters never trigger a request. No predefined outing catalogue ships. F5 aggregate boxes, bounded queries, OSM provenance/access facts, partial coverage/429 cooldown and external Google public-label search preserve the privacy/no-paid-service boundary. Saved immutable outing snapshots, legacy payload readers, diary links, Room 10 and backup 2 remain compatible; exact-identity Wikipedia photos retain credits/fallback. Final verifyAll: 13 F0, 148 JVM, 165 Android, zero failures/errors/skips/omissions, lint/boundaries/format and five visual signatures; real Activity recreation tested. APK artifacts/Faunavia-f17-online-debug.apk, 0.17.1-f17 (23), 86,056,242 bytes, same signing identity. Live public-area Overpass smoke: HTTP 200, 178 objects. No physical-phone check; public instance is a personal prototype boundary. See 34 - Ricerca online delle uscite.md, GUIDA-FASE-17.md and patterns/discover-naturalist-outings.md. The earlier included-pilot report 33 is historical.
**Not yet built:**
- F15 regional offline maps/gazetteer and the F16 optional synchronization assessment remain open. F17 was prioritized explicitly on 2026-10-03 using existing local planning/backup, now with explicit online route discovery; this does not close F15 or F16.
- Device current-location adapter and true regional offline maps; manual coordinates are already supported in F8A.
- Broader curated-species coverage and sourced comparable ease estimates; the F9 pilot does not invent them.
- Reviewed natural-history profiles beyond the twelve F13 pilot entries; other selectable taxa retain local data or explicit fallback.
- Regional map packages and physical-device checks for the current app.

**Known issues:**
- Offline map source and any Firebase sync boundary are still open decisions; Android build versions are pinned by F1.
- NNB GeoAPI returned HTTP 503 during F0; WFS is live as the F6 fallback, but its dataset-specific reuse permission remains unresolved and is retained in every record's license field.
- CLCplus Backbone 2023 is publicly released, but a bounded sampling endpoint and a scientifically curated CLCplus-to-MAES crosswalk are still required before live land-cover data can support `plausible`; F7 therefore keeps non-equivalent 2021 input and uncurated mappings `insufficient`.
- MEX population was completed manually because the interactive Codex TUI was unavailable in this terminal.
- AGP 9.4 still prints an advisory about the managed-device ABI even though `testedAbi = "x86_64"` is explicit; re-check on the next AGP upgrade.
- Gradle outputs are redirected to the portable toolchain directory because OneDrive locks incremental build files in the checkout.
- The Windows Gradle launcher and project JVM arguments are aligned so `--no-daemon` can run in-process. Test workers inherit a JDK option that activates the built-in TCP fallback instead of the restricted Unix-domain socket; recovery is recorded in `GUIDA-GRADLE-LOOPBACK.md`.
- F5 deliberately supports the European EPSG:3035 area. Extra-European and antimeridian routes fail explicitly until a separate global projection strategy is designed.
- F8A uses public Nominatim only on explicit submit (not autocomplete), with one-request-per-second process limit and 30-day place cache; the public service is not a production-scale/offline geocoder. MapLibre uses online OSM raster tiles with attribution and HTTP cache, not an offline map package.
- F8A live search has no institutional range/habitat feed yet; without direct usable occurrences the F7 level remains `insufficient`, never invented `plausible`.
- F8B animal interests are persisted preferences; occurrence records lack complete group classification, so result choice is explicitly manual rather than an invented taxonomic filter. Saved evidence snapshots remain distinct from the expiring provider cache and personal observations.

## Routing Table

Load the relevant file based on the current task. Always load `context/architecture.md` first if not already in context this session.

| Task type | Load |
|-----------|------|
| Understanding how the system works | `context/architecture.md` |
| Working with a specific technology | `context/stack.md` |
| Writing or reviewing code | `context/conventions.md` |
| Making a design decision | `context/decisions.md` |
| Setting up or running the project | `context/setup.md` |
| Any specific task | Check `patterns/INDEX.md` for a matching pattern |
| Adding a provider adapter | `patterns/add-data-provider.md` |
| Importing a route and running analysis | `patterns/import-route-and-analyze.md` |
| Searching and selecting a taxon | `patterns/search-taxon-with-preview.md` |
| Changing Digiscoping, an observation or notification | `patterns/add-observation-and-notification.md` |
| Adding species facts, photographs or a 2D fallback | `patterns/add-species-profile.md` |
| Backup ZIP, SAF export/import, staging or restoration | `patterns/backup-and-restore.md` |
| Debugging Gradle, JVM tests, managed devices or Compose UI gates | `patterns/debug-gradle-android-gates.md` |
| Changing place search, F8A exploration or MapLibre | `patterns/explore-place-and-map.md` |
| Saved trips/outings, evidence snapshots, linked diary or unidentified drafts | `patterns/plan-trip-and-record-memory.md` |
| F17 public sites/trails, outing ranking or saved proposal documentation | `patterns/discover-naturalist-outings.md` |
| Route import, sampling, or corridor analysis | `context/route-analysis.md` |
| Provider, occurrence, licensing, or privacy work | `context/data-and-provenance.md` |
| Historical 3D retirement and archive compatibility | `context/assets-3d.md` |
| Cache, offline, Android, or device constraints | `context/offline-first.md` |
| Manual observations, photos/videos, suggestions, or notifications | `context/observations-notifications.md` |
| Android, Room, MapLibre, APK, or offline map packages | `context/android-local.md` |

## Behavioural Contract

For every task, follow this loop:

1. **CONTEXT** — Load the relevant context file(s) from the routing table above. Check `patterns/INDEX.md` for a matching pattern. If one exists, follow it.
2. **BUILD** — Do the work. If a pattern exists, follow its Steps. If you are about to deviate from an established pattern, say so before writing any code — state the deviation and why.
3. **VERIFY** — Load `context/conventions.md` and run the Verify Checklist item by item. State each item and whether the output passes. Do not summarise — enumerate explicitly.
4. **DEBUG** — If verification fails or something breaks, check `patterns/INDEX.md` for a debug pattern. Follow it. Fix the issue and re-run VERIFY.
5. **GROW** — After meaningful work, run this binary checklist:
   - **Ground:** What changed in reality? Name the changed behavior, system, command, dependency, or workflow.
   - **Record:** If project state changed, update the "Current Project State" section above. If documented facts changed, update the relevant `context/` file surgically.
   - **Orient:** If this task can recur and no pattern exists, create one in `patterns/` using `patterns/README.md`, then add it to `patterns/INDEX.md`. If a pattern exists but you learned a gotcha, update it.
   - **Write:** Bump `last_updated` in every scaffold file you changed. Read `mex logging --json` before optional `mex log` notes: `significant` records material rationale, `checkpoints` batches useful notes at task/session boundaries, and `manual` avoids unsolicited notes. Honor explicit user log requests in every mode; mandatory workflow Activity and recovery audits remain required.
