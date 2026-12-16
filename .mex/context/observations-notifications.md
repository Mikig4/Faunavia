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
last_updated: 2026-12-16
---

# Observations and notifications

## Natural call overlap in build 48

CallOverlap can recheck the same two names at 4.2 kHz if the 1.4 kHz decision is inconclusive. The primary still needs 0.55 and the runner-up must be present in the raw output, at least 0.15 and separated from the third returned candidate by 0.08. A supported pair must lead opposite bands, with corroboration from the lower cutoff and no competing third species at 0.32 or more in the filtered readings. Below 12 kHz sampling, only the previous check runs. Up to five inferences count as one vote. Confidence, direction calculations, expiry, explicit recording and the five-field handoff remain unchanged. See [measurements and thresholds](../../research/riconoscimento-offline-48.md).

### Build 48 review on 16 December 2026

1. **Pass by inspection. Provider boundary.** Ascolta, live identification and video analysis use the same local classifier. There is no new network path or permission.
2. **Pass. Provenance.** The evaluation verifies the source hashes, uses the annotated times and retains the original labels and scores. No observation or provider record is changed.
3. **Pass. Recovery.** Six instrumented cases ran with no active network. Failure of an extra pass returns the original hypotheses. Cancellation propagates.
4. **Pass. Observation semantics.** A second call remains a background hypothesis. Tests check one vote, no repeat alert, unchanged raw scores and expiry after 20 seconds.
5. **Pass. Licensing.** The [manifest](../../app/src/androidTest/assets/recognition/manifest.json) records author, source, edits, CC BY-NC-SA 4.0 and hashes for XC540844 and XC738784. Both application packages exclude all four PCM fixtures. The model assets match build 47.
6. **Pass. Ranking and edge cases.** Three new JVM tests cover bandwidth, conflicts, margins, agreement, the inference limit and cancellation. The new offline Android test exercises both original field recordings with the packaged model. Geometry is unchanged.

## Environmental context and calls in build 47

The viewfinder, private photos and videos can compare visual hypotheses with a manually selected habitat. The [local table](../../app/src/main/assets/field-wildlife.tsv) covers 18 exact worldwide labels across mammals, amphibians, reptiles and insects. Missing data are neutral. Regional season and altitude hints are limited to the documented pilot areas. Altitude requires a recent accurate fix in the viewfinder. A close match between two of roe, fallow and red deer can yield **Possibile cervide** with both alternatives. A video requires matching evidence on distinct frames.

The local history query reads only accepted Animalia records and projects scientific name, location, time and time zone. The 10 km check works beyond the 18 profiles. Seasonal support for a non-bird needs two distinct earlier local dates within one calendar month of the target month, including across New Year. Saved media use the memory's original position and date. Exclude the current record and later records. Changing **Ambiente del ricordo** reuses the same model readings. Room 13 and backup 4 are unchanged.

Ascolta, the viewfinder and videos share CallOverlap. A second species already present in the three-second BirdNET output can be flagged as possible background if two frequency bands independently favor the original pair. Additional analyses retain the original scores and count as one window. Correlation vectors are transient, bounded to six references per session or video and valid for 3 to 60 seconds. A handoff carries five scalar fields per call, with either score or backgroundScore. It expires after 20 seconds. There is no PCM in the Intent.

### Build 47 review on 16 December 2026

1. **Pass by inspection. Provider boundary.** Recognition uses the bundled models and tables, local repositories and Android codecs. No new provider or network call was added to the UI.
2. **Pass by inspection. Provenance.** The query reads local observation times and zones. It leaves source data, timestamps, quality, licenses and media untouched. Each environmental entry cites its source.
3. **Pass. Recovery.** Five API 36 tests checked for no active network before and after analysis. Missing location and short or absent sound work offline. A failed secondary inference retains the original candidates.
4. **Pass. Observation semantics.** Suggestions stay transient. A family match retains both alternatives. Audio outside a matching visual interval remains distinct. Saving a frame leaves the draft unidentified.
5. **Pass. Licensing.** The application manifest describes the original mapping and checksum. The [test manifest](../../app/src/androidTest/assets/recognition/manifest.json) records author, source, date, transformations, CC0 and hashes for XC1059081 and XC919293. Both recordings are confined to the test APK. The application APKs contain matching models, tables and labels.
6. **Pass. Geometry and ranking.** Nine new JVM cases cover distance, dates, family ambiguity, confirmation, frequency separation and interference. Two new Android cases check the real monarch, local history and mixed pigeon and lark calls before and after AAC encoding. The gallery test also checks the habitat control.

See the [measurements and limitations](../../research/riconoscimento-offline-47.md). The controlled mixtures improved by eight complete pairs out of 1,056. The second target count was unchanged on natural recordings. Keep the two evaluations separate.

## Offline recognition in build 46

Fauna mondiale runs the worldwide classifier first. For uncertain bird crops supported by an avian detector box and a worldwide bird winner, OfflineSpecies can also run the European classifier sequentially. Both models retain their original label order and normalization. Keep the veto on a non-animal winner or majority. Two clear conflicting answers cause abstention. Match exact binomials and reviewed genus changes only. See the [nomenclature and controls](../../GUIDA-FASE-10.md#scegliere-il-modello-in-viaggio). The separate European-only choice remains available.

The HD scan adds two finer turns per nine ordinary turns and a closer revisit on recent movement. A manual target confines classification to the selected area. A result cannot retarget autofocus or release the shutter. A pan, target change or stale match invalidates the track. Live specialist-only suggestions need another matching reading or a strong repeated call. A single still photo has a stricter threshold and is labelled as a hypothesis.

The camera review and gallery both analyze a committed private attachment on request. For video, sample up to four distinct timestamps per three-second group, at most 40 groups distributed over the clip. Match detections by location, dimensions and luminance without reusing a subject twice per frame. Require multiple clear votes for video and keep the best frame time. Decode the first audio track in three-second windows after closing the vision models. Join BirdNET evidence only for a matching species and overlapping time. Calls can originate off screen. Results remain transient. Explicit frame saving checks the current video, hash and restore generation under the media lock before linking a private JPEG to the same observation or draft. Room 13 and backup 4 are unchanged.

### Build 46 review on 16 December 2026

1. **Pass by inspection. Provider boundary.** Recognition uses private files, Android codecs and bundled models. The UI starts local work through a ViewModel.
2. **Pass by inspection. Provenance.** Original media and observation records are unchanged. Labels are reconciled during recognition. Saved frames use the private photo encoding and hash path. No imported provider record is rewritten.
3. **Pass. Recovery.** Three Android tests ran with no active network. Missing and short audio were reported without inventing calls. A stale restore generation could not attach another frame.
4. **Pass. Observation semantics.** The gallery test kept a visible kingfisher separate from a wood pigeon heard on the soundtrack. Saving and reanalyzing a frame left the draft unidentified and the video unchanged.
5. **Pass. Licensing.** The only new media asset is an Android test excerpt of CC0 recording XC919293. The [fixture manifest](../../app/src/androidTest/assets/recognition/manifest.json) records author, source, date, transformations and checksums. The test sound is absent from both application APKs. Packaged models and labels matched across ABIs.
6. **Pass. Geometry and ranking.** Twelve new JVM cases cover model disagreement, manual selection, movement priority, tile coverage, frame timing, blur, separate tracks, resampling and audio agreement. Three instrumented tests include actual inference, a controlled video, a draft and private photo readback.

Unfiltered offline `verifyAll` passed in 36m38s with 13 F0, 310 JVM and 221 Android API 36 tests, zero failures, errors, skips or omissions and four visual checks. Both lint reports were clean. The ARM64 APK certificate matches build 45. The emulator used x86_64. No physical-device run. See the [test report and limits](../../research/riconoscimento-offline-46.md).

## Digiscoping video in build 45

The viewfinder starts in photo mode. Switching to video replaces the still reader with a persistent recorder surface on the same Camera2 device and physical output selection. Match preview and video sizes up to 1920 × 1080 with a smaller retry. RECORD requests include the recorder target only during a take, including focus and metering changes. Prefer supported video stabilization, with optical stabilization as fallback. Viewfinder corrections, fusion and annotations stay on screen. Hardware volume and the red button share the same state. Leaving the foreground finishes a take.

The optional microphone starts off. Switching modes stops identification listening. Camera2 supplies video directly to the AVC encoder. A separate writer validates the temporary MP4 and publishes to Movies/Faunavia on API 29+ or the selected document tree on older devices. The app adds no location tag to the movie. Observer position at the start is optional evidence only when saving to a memory.

The public original and an explicitly requested private copy have separate lifetimes. Accept an unchanged recording up to 100 MiB, rechecking the SHA-256 from before publication. Publish field evidence, an optional draft and the video row in one transaction. Existing attachments remain intact. Use the gallery for deliberate replacement, imported videos and shorter excerpts. Room 13 and backup format 4 are unchanged.

### Build 45 verification on 14 December 2026

1. **Pass. Provider boundary.** Capture, preview and attachment use local Android services. The static check found no direct UI calls to providers.
2. **Pass. Provenance.** The private copy matches the original hash. The encounter retains its capture time and optional observer position. External data ingestion is unchanged.
3. **Pass. Recovery.** No network is required. Video failures leave photo mode accessible. An occupied video slot and a changed file were rejected without replacing the private copy or creating another encounter.
4. **Pass. Observation semantics.** Public recording creates no observation. Explicit saving from the overview creates an unidentified draft. Classification remains advisory.
5. **Pass. Licensing.** No external assets were added. Instrumentation recorded the emulator camera, including optional AAC audio.
6. **Pass. Geometry and ranking.** Deterministic tests check stream dimensions, slow-stream ranking, smaller retries and timer boundaries. Existing geometry and ranking tests passed.

The final unfiltered `verifyAll` passed 13 F0, 298 JVM and 218 API 36 Android tests with no skips, plus lint, static checks and visual signatures. The original AF test passed after keeping the failed-lock indication readable for 1.5 seconds on passive recovery. A new focus attempt supersedes the pending label. The realme, physical telephoto, video stabilization and API 26–28 folder path still need field verification.

## Worldwide viewfinder suggestions in build 44

Build 44 used one species classifier at a time. `worldwide` defaults to true in the digiscoping preferences. The alternate mode retains the 705-name European bird model. WorldSpecies covers 5,388 distinct animal binomials from iNaturalist 2021, including 246 mammals and 1,486 birds. Its 4,612 non-animal outputs still compete. Prefer a scientific name when there is no matched Italian label. World coverage varies by country and by group.

AnimalScout can now hand off a colour crop from the centre of a wide check or a priority zone if no detector box is available. Inspect only a steady view. Repeat the check on a scheduled scan turn and require strong matching evidence across separate frames. Keep the identification reference private, continuously check scene continuity and local pixel agreement, and invalidate on pan, selection, model change or shutter. No region alone becomes an amber animal box. The European model keeps its original bird-only gate. Habitat and geographic season evidence apply to birds only. Diary evidence is keyed by binomial, as are optional recent calls. The audio and eye models are unchanged.

### Build 44 verification on 14 December 2026

1. **Pass. Provider boundary.** Preview classification runs locally through an isolated worker. The UI never calls a network provider.
2. **Pass. Provenance.** The app manifest and the instrumentation-only manifest preserve origins, dates, licenses and SHA-256 values. The model revision, transforms and limited coverage are documented.
3. **Pass. Recovery.** No network is needed. A failed classifier reports its state, leaves the viewfinder usable and permits switching models.
4. **Pass. Observation semantics.** The UI marks candidates as possible. No diary entry, shutter or autofocus request is created by a classification.
5. **Pass. Licensing.** Checked both Birder models, IOC metadata, the packaged attribution files and all three public-domain or CC0 fixtures. All 14 listed app assets matched the packaged copies and the three test images were absent.
6. **Pass. Geometry and ranking.** Tests cover centre crops, movement priority, unrelated audio, out-of-frame changes, wrong groups, rejection of non-animal classes and repeat gating. The volume key test waits for both the idle description and an enabled control before exercising key repeat.

Unfiltered `verifyAll` passed 13 F0, 295 JVM and 216 Android tests on API 36 with software rendering, plus lint and the visual gate. The ARM64 debug APK matches build 43's signing certificate. Real-device timing and field performance remain unmeasured.

## Viewfinder bird suggestions in build 43

The free preview shares its readback with one pre-fusion colour window at a time after a 180 ms hold. ScanPath interleaves six overlapping regions with wide checks. Prioritize a recent movement, eye or unconfirmed box. Drop work on motion and scene changes. After 350 ms a positive detection requires local pixel agreement to be used, with an 850 ms outer limit. Keep a single fading, scene-compensated movement cue for up to 2.5 seconds. A manual selection takes precedence.

After two compatible detections, SpeciesWorker can analyze one original crop on a background thread. Birder covers 705 distinct scientific names. Audio, habitat, a BirdNET location and week estimate and recent local diary species within 10 km are optional. These adjust visual candidates only. A matching name is not proof of the same individual. The range and habitat tables have independent neutral fallbacks. Suggestions have no authority over the diary, focus or volume shutter. Model attribution and checksums live in [the asset manifest](../../app/src/main/assets/asset-manifest.json).

Scansione HD and Suggerisci specie default on within Cerca animali. The optional Ascolta nel mirino microphone is scoped to the foreground preview and starts off each new session. The handoff from Ascolta can carry up to three recent names, scores, repetition and monotonic timestamps. The 20-second lifetime runs from detection. No PCM or new file is passed. See the [guide](../../GUIDA-FASE-10.md) and [experiments](../../research/digiscoping-fuoco-e-luce.md).

### Verification of build 43 on 14 December 2026

1. **Pass. Provider boundary.** Preview recognition uses packaged models. The local observation projection goes through LocalRepositories.
2. **Pass. Provenance.** The manifest records sources, revisions, retrieval dates, licenses, transformations and checksums. Image and call suggestions expose their evidence.
3. **Pass. Recovery.** No network is needed for recognition. Visual, sound and detector failures have independent fallback paths. Optional missing range or habitat evidence contributes nothing.
4. **Pass. Observation semantics.** A call alone remains a call. A possible name never creates a diary record or initiates a capture.
5. **Pass. Asset licenses.** Verified all 12 packaged manifest assets against the checkout and their available SHA-256 values. Preserve the BirdNET noncommercial license and attribution.
6. **Pass. Geometry and ranking.** Deterministic tests cover window edges, motion, stale work, rotations, ambiguity and weak or conflicting calls. The renderer test checks isolated pixels with one level of rounding per channel.

Unfiltered `verifyAll` passed 13 F0, 286 JVM and 213 Android tests on API 36 with software rendering, including the visual gate. The ARM64 debug package matches the build 42 signing certificate. Real-device timing, thermal behavior and wildlife accuracy are still unmeasured.

## Wildlife search and volume shutter in build 42

This supersedes the shutter behavior described for build 41 below. The first volume key down submits the selected single, burst or fusion sequence immediately when the sensor and storage slots are available. Key repeat and key up cannot start another capture. The screen control retains its stability wait. For one JPEG or DNG with eye priority, allow at most one more exposure within two seconds of the press. Retain the original eye template across a brief jolt or capture stall. Require fresh eye clarity, subject and scene stability and AF/AE readiness before submitting. Cancel on retargeting or pan. A single writer can save the first image as the sensor acquires the second. Keep both originals with independent timestamps and rank only comparable eye crops in JPEGs. A missing second never revokes the first.

Cerca animali is a separate, persistent option. One background worker runs NanoDet on pre-fusion thumbnails using the existing GL readback. A miss can trigger local contrast enhancement on a private copy. Two compatible boxes are required. Amber corners indicate a possible animal shape. The amber interrupted circle still shows local movement. These are exploratory hints. Ascolta lets a user select a BirdNET candidate and compare three sectors in both directions. The game rotation vector tracks the phone back relative to the starting pose. Require six disjoint audio windows, one dominant species and the same sector ahead by at least 3 dB on each pass. Record no inferred bearing in the diary. Stop measuring when the input changes or the listen screen closes.

The [emulator benchmark](../../research/digiscoping-fuoco-e-luce.md) measured about 28.9 fps with both models and 29.0 fps without at 640 × 480. Under host contention some detections expired before confirmation. Confirm sustained frame pacing, exposure timing, actual DNG support and microphone directionality on the realme.

### Verification checklist for build 42

1. UI uses local camera, audio and model adapters without direct provider calls.
2. The asset manifest retains provenance, checksums and licensing. Captures retain individual timestamps and the chosen file remains a manual decision.
3. No network is needed for either detector. Missing sensors, incompatible inputs or detector failure leave the general capture and recording paths available.
4. Movement, shapes and call directions remain hypotheses. No sighting or location is inferred automatically.
5. The OpenCV Zoo NanoDet ONNX and Apache 2.0 text are packaged with source and license information. BirdNET and bird eye assets retain their existing terms.
6. Deterministic tests cover queue order, frame age, target continuity, blur, camera motion, box overlap, rotation and ambiguous or inconsistent sound direction. The managed device tests add real model files and camera controls.

Unfiltered `verifyAll` passed 13 F0, 256 JVM and 205 Android tests with no Android skips. The ARM64 APK matches the build 41 signing certificate. Packaged model files and license text were verified against the manifest.

## Finding wildlife and the volume shutter in build 41

Volume with eye priority on arms a six-second, single-identity request. It can acquire the first eye after arming. An independent native preview crop and two recent clarity readings are required. The sensor-side eye and scene must both settle and AF/AE must be ready before dispatch. The crop shares a GL readback and timestamp with the motion thumbnail. A late capture request or a fallback to another focus position requires new evidence. There is no volume override after a strict timeout. The screen control and the volume keys with priority off preserve the general shutter. The check applies to the start of a burst.

The optional lens sweep uses the camera worker, matched sensor timestamps and stationary lens results. Explicit user focus locks take precedence. Logical zoom, unsupported controls or inconclusive feedback leave AF in charge. The green eye square indicates measured local clarity. The amber cue indicates compact movement across multiple images. It has no influence on subject selection, metering, species evidence or shutter decisions.

From the trip list under Sul campo, within a trip or from a memory, Ascolta runs a single local BirdNET v2.4 model while the recorder is in the foreground. PCM stays in the existing eight-second ring until the user saves. Classification uses only the latest three complete seconds. Repetition requires non-overlapping windows and optional haptic feedback is throttled. Suggestions age out, use no location prior and never populate diary species. See the [field guide](../../GUIDA-FASE-10.md), [camera benchmark](../../research/digiscoping-fuoco-e-luce.md) and [model evidence](../../research/bird-audio/field-call-model.json).

The first run reproduced the build 38 F11ScheduleTest race. Its extra reconciliation could overtake application startup while audio cleanup was pending. Test setup now joins the actual startup recovery job before installing the test schedule. No reminder policy or assertions changed. Unfiltered `verifyAll` then passed in 15m21s with 13 F0, 228 JVM and 201 Android API 36 tests, zero Android skips and the visual gate. The ARM64 APK matches the build 40 signer. The 640 × 480 emulator benchmark averaged 28.99 fps with eye analysis and 28.91 fps without it. Real optics, handset latency and field accuracy remain unverified.

1. Provider boundary passed. Only local camera and microphone samples are processed. The credit in Android resources is display text.
2. Provenance passed. The manifest includes upstream revisions, authors, licences, modifications and hashes. The research record documents dates, test clips and false suggestions.
3. Network recovery passed. Both models run offline. Unavailable eye detection leaves the general shutter accessible. Microphone errors permit retry and model failure leaves audio saving available.
4. Observed versus plausible passed. Motion cues and call hypotheses are transient. Only an explicit save creates an encounter.
5. Asset traceability passed. BirdNET credit is displayed and the licence notice is packaged. The new model and labels are CC BY-NC-SA 4.0. The earlier eye model is AGPL-3.0. Review both before redistribution.
6. Geometry and ranking passed. Tests cover native crop alignment, defocus and noise, focus sweeps, identity, hand motion, timeout, audio windows, repeated calls, stale suggestions and packaged models.

## Bird eye priority in build 40

The illuminated centre is the starting point for the automatic tracker. Priority is on by default and persisted in the optical profile menu. The manual point wins. A turquoise square means a plausible eye was localised and followed. The green circle still means visual detail only. No species prediction is generated.

The pinned [synthet/eye-pose-v0](https://huggingface.co/synthet/eye-pose-v0/tree/3025db2b961e2e0c611bcb7d13f179a5d5d085f2) export runs offline with ONNX Runtime. One low-priority worker consumes a copy of the pre-stabilisation luma up to four times per second. It drops busy and expired frames, and closes the session asynchronously when switched off or disposed. The model receives an upright 256-pixel square with padding. The tracker verifies the source patch on fresh frames before using the eye for metering, motion and local sharpness ranking. Manual selection, pans, rotation and shutter arming prevent a delayed upgrade. The export recipe, limitations and handset checks are in the [research notes](../../research/digiscoping-fuoco-e-luce.md).

Unfiltered `verifyAll` passed 13 F0, 204 JVM and 198 Android API 36 tests with no skips, including four visual checks. The ARM64 APK signature matches build 39. Handset frame rate and real optical conditions remain unverified.

1. Provider boundary passed. Inference uses only a bundled asset and local camera frames.
2. Provenance passed. Existing imports are unchanged. The model source, revision, licence and hashes are recorded in the asset manifest.
3. Network recovery passed. The detector requires no connection and unavailable inference leaves ordinary tracking active.
4. Observed versus plausible passed. No change to species evidence or diary semantics.
5. Licensing passed for asset traceability. The AGPL-3.0 model and MIT runtime notices are included. Review the model terms before redistribution. No training or validation photographs were added.
6. Geometry and ranking passed. Tests cover rotation, eye visibility, competing birds, occlusion, stale proposals, shutter arming, queue backpressure and the packaged model.

## Digiscoping in build 39

Automatic selection searches near the centre of the illuminated field. A small ring indicates a confirmed detail. This is a contrast-based visual target and may be background. A manual tap overrides it. On a pan the viewfinder releases the automatic point and searches again after motion settles. A waiting request tied to one automatic target cannot fire on a different one. A small dark detail needs its own match even if neighbouring background patches still agree.

Still exposure uses recent motion before display stabilisation. Devices with suitable Camera2 controls aim at 1/250, 1/500 or 1/1500 s subject to the selected sensor, light and ISO constraints. Preview stays automatic. Missing or stale measurements leave automatic exposure in place. Retry a rejected adaptive burst only when the device returned no images.

The JPEG control cycles through single, three originals with local ranking, and five originals with an optional additional merged JPEG. The sharpest reference supplies the diary timestamp for a merged image. The merge requires at least two useful contributors, consistent geometry and sufficient memory. It runs locally on a separate worker. A refused merge leaves the original selection available. A DNG still needs matching physical metadata. Technical references and field checks are in the [research notes](../../research/digiscoping-fuoco-e-luce.md).

The unfiltered `verifyAll` passed 13 F0, 191 JVM and 197 API 36 tests with no Android skips, including four visual checks. The emulator exercised the original-only fallback, volume controls and DNG. Synthetic JPEG tests covered a successful merge including subpixel shifts, preserved moving detail, unchanged originals and a greater than 20% decrease in squared error in the static test patch. Optical quality and the realme telephoto controls were not measured.

1. Provider boundary passed. The UI gained no provider calls.
2. Provenance passed. Imported source, time, licence and quality handling are unchanged. The merge leaves originals intact.
3. Network recovery passed for this change. Tracking, exposure and merging run offline, with automatic exposure or originals available on unsupported configurations.
4. Observed versus plausible passed. The tracker supplies no species or presence predictions.
5. Asset licensing passed. No models or media assets were added.
6. Geometry and ranking passed. Deterministic tests cover occlusion, panning, shutter limits, alignment, reference detail and orientation.

## Digiscoping lens choice in build 38

A working explicit lens choice is stored locally once the preview receives frames. Without a matching saved key the initial choice is a non-logical rear camera near 3.5×, otherwise the main 1× camera. Compare equivalent focal lengths, not camera IDs or raw focal lengths. The reference prefers a physical main in the 18–35 mm band; a logical main in that band outranks a bare telephoto. The 3.2–3.8 ratio window is a heuristic, not handset identification. The selected native lens uses its own stream at zoom 1, with no second magnification. When supported, the separately labelled 3.5× zoom option asks Android for zoom, may crop or switch sensors and remains JPEG-only. A rejected camera configuration leaves the other lens buttons available.

Build 38 passed `verifyFast` (177 JVM tests). Both unfiltered `verifyAll` runs passed 13 F0 and 194/195 API 36 tests, including all seven Digiscoping tests and four visual cases. The overall gate failed both times: WorkManager logged the new daily reminder job being cancelled before `active().single()` at `F11ScheduleTest.kt:38`. The reminder code and its tests were not changed for this lens update. No physical realme was connected.

1. Provider boundary: passed. Lens discovery is local and the architecture check passed.
2. Provenance: passed. Imported source, time, licence and quality handling are unchanged.
3. Network recovery: passed. Existing fallback tests passed; the lens picker does not require network access.
4. Observed versus plausible: passed. No changes to species evidence or diary semantics.
5. Asset licensing: passed. No new bundled assets.
6. Geometry and ranking: passed. The four lens tests cover reported fields, multiple telephotos, a logical main, missing metadata and non-matching optics.

## Digiscoping verification in build 37

`verifyAll` passed in 15m56s: 13 F0, 173 JVM, 195 API 36 tests including seven camera tests and four visual signatures. No Android tests failed, errored, were skipped or omitted. An additional [static eyepiece trial](../../research/digiscoping-fuoco-e-luce.md) passed four consecutive runs on a dedicated emulator. Parallel software emulators produced intermittent tracking and shutter timeouts. Physical performance is unverified.

1. Provider boundary: passed. AF, AE and tracking use Camera2 and local preview frames.
2. Provenance: passed. Import and round-trip tests retain the existing data contract.
3. Recovery: passed. Provider retry and camera write-failure tests preserve existing data.
4. Observed versus plausible: passed. Domain tests and draft conversion keep personal and provider evidence distinct.
5. Assets: passed. The test target was generated locally; no media assets were added to the APK.
6. Geometry and ranking: passed. Tests cover rotation, preview crops, dark rims, delayed matches, reacquisition and local sharpness despite stronger edges elsewhere.

## Field encounters in build 36

Opening the camera from a trip carries the selected trip and outing. Opening from a gallery carries the exact memory. Saving from the overview creates an unlinked diary draft. The phone confirms AF lock through Camera2. JPEG bursts retain three original files and rank a small region of the full-resolution JPEG, using the confirmed subject or the frame centre. RAW uses single capture. Foreground listening retains eight seconds of mono PCM in RAM and publishes a WAV only after an explicit save. Each encounter carries an editable seen/heard/unidentified label, its own time and optional recent observer coordinates. Identifying the parent draft preserves this evidence and its original time.

Build 36 passed `verifyAll` with 166 JVM tests, 193 Android API 36 tests and the visual gate. The digiscoping tests cover single JPEG, a three-frame burst, best-frame saving and hardware shutter input. The field encounter tests cover local sharpness, microphone capture, playback, migration, conversion and WAV backup. Actual cadence and AF confirmation through the realme and the mounted eyepiece still require a handset trial.

| Verification item | Build 36 outcome |
|---|---|
| Direct provider calls | Architectural boundary check passed. Capture, ranking and audio persistence execute locally. |
| Imported data provenance | Existing provider fixtures and round-trip tests passed. Field samples keep their own capture times. |
| Network failure recovery | Existing provider fallback tests passed. The new field flow works offline. |
| Evidence and personal observations | Conversion and diary tests passed. Unidentified encounters stay in drafts. |
| Asset licences | No new bundled media assets in build 36. |
| Geometry and ranking | The image-coordinate rotation and local-detail regression test passed. |

## Observation contract

Digiscoping is an optional Camera2 activity in Trips and each saved memory gallery. CAMERA is requested inside that mode. The visible viewfinder keeps the display awake. In free framing, image motion and the available gyroscope allow deliberate pans through. A tap inside the illuminated field selects a metering point even without texture. When a textured detail is available, the camera matches it locally on each incoming frame and uses the preview crop to hold its position. The green marker confirms tracking, not AF lock. Another tap on the marker releases it. Initial acquisition and reacquisition after a still or burst allow 2.5 seconds for the first fresh match. The shutter needs a new pair of fresh frames; a pause while saving is not evidence of stillness. Switching subjects, losing an established match for 450 ms, or sustained movement beyond the crop cancels a pending assisted shot. Preview compensation uses a 1.12× crop for the main lens and 1.25× at lens or zoom ratios of 1.5× and above.

Build 37 remembers the optical profile, not the exposure offset. Binocolo restarts continuous AF at the tap where available. Cannocchiale requests a scan and lock there; a manual lock stays pinned while exposure follows the selected point. Only FOCUSED_LOCKED confirms a lock. ScopeRequests applies compatible AF and AE regions to preview and still requests, with automatic exposure and white balance, flash off, OIS when supported and optional hardware-step EV adjustment. With no tap, a sustained off-centre illuminated circle moves the default metering and burst-ranking point; otherwise both use the frame centre.

Releasing either volume key requests the selected shot or burst. Reported focus scans, unsuccessful focus or adjusting exposure interrupt the quiet interval. Free framing measures scene motion; a tracked selection measures the selected detail. Require at least 200 ms of quiet with Binocolo and 400 ms with Cannocchiale. Offer retry or forced capture after two seconds, four with a tracked selection; loss cancels a pending assisted shot. Camera2 output capabilities govern lens and DNG choices. Originals are published under Pictures/Faunavia on Android 10 and later or in a user-selected folder on Android 8–9. The existing diary picker imports only explicitly selected shots.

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

The Trips shortcut and each saved memory gallery open Faunavia’s full-screen camera. Its lens strip directly selects exposed rear cameras. Supported Camera2 zoom presets are labelled as zoom and saved in JPEG. The round shutter arms the stability gate. Returning to the gallery lets the user select shots with Photo Picker or choose a DNG through Files. Faunavia stores a newly encoded JPEG at the decoded source dimensions and a 320-pixel companion for archive compatibility. Diary and gallery previews read the verified main JPEG in native-resolution tiles. The gallery can display one source pixel per screen pixel. Video covers read the native opening frame. The import applies orientation and discards original EXIF/GPS. Ordinary inputs are limited to 32 MiB and DNG to 128 MiB. Both use a 100 MP pixel limit. If the device decoder cannot read a DNG, the importer tries its embedded JPEG. Backup format 3 includes the private copies.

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

### Build 35 diary and gallery checks

The unfiltered `verifyAll` gate passed on an isolated copy of the build sources. The checkout’s format scan also includes two pre-existing generated research XML files with tabs.

1. Provider boundary passed the static architecture check.
2. Imported data retained its source, timestamp, licence and quality in the repository and provenance tests.
3. Network, offline and missing-media fallback cases passed in the catalogue, species photo and gallery tests.
4. Existing evidence tests passed for the distinction between historical observations and inferred presence.
5. The generated kingfisher cover has provenance, generation prompt, repository licence information and a SHA-256 digest in the app asset manifest.
6. Existing geometry and ranking tests passed. Additional regressions cover trip ordering and ties after reopening, a misleading legacy thumbnail and native detail from a rotated 4800 × 2400 input.
