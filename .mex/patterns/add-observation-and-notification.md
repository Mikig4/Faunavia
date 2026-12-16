---
name: add-observation-and-notification
description: Add or change manual diary entries, photos, peculiar suggestions, or the daily local summary notification.
triggers:
  - "add observation"
  - "avvistamento"
  - "photo observation"
  - "daily notification"
  - "suggestion rule"
edges:
  - target: context/observations-notifications.md
    condition: always, because diary and notification semantics are the feature contract
  - target: context/android-local.md
    condition: when implementing Room, Photo Picker, WorkManager, alarms, or Android permissions
  - target: context/data-and-provenance.md
    condition: when distinguishing manual records from provider evidence
last_updated: 2026-12-16
---

# Add an observation or daily notification

## Steps

Run `OfflineRecognitionTest`, `MediaRecognitionTest`, `DigiscopingAnimalScoutTest`, `FieldWildlifeTest`, `FieldCallOverlapTest` and `OfflineRecognitionDeviceTest` for the [offline media flow](../../research/riconoscimento-offline-48.md#verifica-su-android). Confirm the six disconnected device cases by name in the XML. Discovery can create a log file even for an omitted case. A filtered Gradle success alone missed the gallery case once. Finish with unfiltered `verifyAll` and its omission check. Keep the licensed PCM excerpts in Android test assets only.

For environmental hints, verify every scientific name and taxonomic group against the packaged model. Test missing location, a different region, a repeated local date, winter across New Year and the antimeridian. When analyzing a saved memory, use its original position and date. Exclude its own label and future observations. A strong contextual match must never supply a missing visual candidate.

For overlapping calls, keep the same unfiltered model, window and threshold as the baseline. Require the candidate in the original result. Counting filtered passes as separate detections or combining every name increases the risk of false alerts. Check both isolated voices, the mixture as PCM and AAC, silence and annotated negative windows. Report natural recordings separately from synthetic pairs. Check that the viewfinder handoff still has five scalar extras per call, expires after 20 seconds and carries no audio.

Use the [paired local evaluation](../../research/riconoscimento-offline-48.md#ripetere-i-controlli-offline) with the same model on both sides. Count individual false labels as well as affected windows. A wrong second label in an already flagged window leaves the latter count unchanged. Compare onset-centered windows with a fixed three-second grid. Keep development recordings separate, group by original recording, verify source hashes and report the second species by annotated entry time independently from complete pairs. Recheck XC540844 and XC738784 on the disconnected emulator.

For recognition, use the committed private photo or video. Release camera and vision resources before running another analysis. Compare model labels by reviewed scientific name, never average scores from the two vocabularies. In a clip, revisit a small detected region on the next distinct frame and rerun the detector. Multiple crops of one timestamp give only one vote per subject. Distinguish same-species individuals and preserve audio-only events outside visual intervals. Include no audio, short tracks, 44.1 and 48 kHz audio, incomplete decoding, cancellation and rotation when checking the flow. When saving a frame, recheck restore generation, owner and video identity under the shared lock. Cover draft and identified owners, failed writes and rollback.

After a lock fails, passive focus can return in one frame. Delay only the return to the automatic label, cancel it when the focus attempt changes and keep sensor readiness current. Exercise the original JPEG, AF, burst, fusion and volume sequence as well as video.

For worldwide recognition, keep the full 10,000-logit denominator, including masked non-animal classes. Preserve label order and verify the checksums in both asset manifests. Use `scripts/export-world-species.py` with the pinned checkpoint and IOC archive for conversions. Run `WorldSpeciesTest`, `WorldSpeciesDeviceTest` and the scout, fusion and UI tests below. Check a subject with no detector support as well as a confirmed mammal box. The two independent readings must concern the same stable area, with a different timestamp. A private region must not extend the lifetime of a drawn box or move AF.

Compare on and off trials on identical scenes in [EyeBenchmark](../../research/eye-benchmark.kt). Check whether the name was actually suggested, since accepting an image classification can still leave it waiting for confirmation. Include cold start separately, compare tail latency and check that panning runs no detailed scan. See [build 44 experiments](../../research/digiscoping-fuoco-e-luce.md).

For viewfinder recognition, run `DigiscopingScanTileTest`, `DigiscopingAnimalScoutTest`, `DigiscopingVisualSpeciesTest`, `FieldSpeciesFusionTest` and the matching device tests. Exercise weak crops, vocalizations from a different species, aged results, rotation, wetland versus woodland, missing location and closing an active microphone. Confirm that replaying a small bird against the river yields a detection in the region of interest. In the [benchmark](../../research/eye-benchmark.kt) check confirmed regions and correct species as well as frame timing. A fast preview alone can mask discarded inferences. Use the same bench with an idle host after contention tests and compare both stationary scenes and pans.

For a volume press, verify an original before key release with eye priority on, even in a scene with no eye. Repeats and key up must not fire. Check that the first file survives optional expiry, cancellation and write failure of the second. Preserve JPEG bursts and fusion as single explicit sequences. Run `DigiscopingSecondShotTest`, `DigiscopingCaptureQueueTest`, `DigiscopingCaptureReceiptsTest` and `DigiscopingUiTest`. Verify sensor ownership independently of writer availability and prevent timeouts or stale callbacks from capturing a later scene.

For the optional follow-up, keep identity locked after initial acquisition and reject stale, substituted or unverified targets. Exercise a sharp subject, defocus, camera shake, loss, AF lock and HAL rejection. Run `DigiscopingEyeGateTest`, `DigiscopingEyeFocusTest`, `DigiscopingEyeQualityTest`, `DigiscopingEyeQualityDeviceTest`, `DigiscopingMovementCueTest` and `FusionRendererTest`. Use the [standalone benchmark](../../research/eye-benchmark.kt) on an idle emulator for timing and check confirmation counts as well as model hits. Rerun under contention to check stale-result rejection. Run `DigiscopingAnimalScoutTest` and `DigiscopingAnimalDetectorTest` with natural, reduced-contrast and empty scenes. Preserve the in-app separation between shape hints, metering and authorization to expose.

For acoustic guidance run `FieldCallBearingTest` and `FieldListenUiTest`. Check wraparound at 180 degrees, timestamps, stable holds, repeated calls, changes of audio route and abstention on conflicting, overlapping or clipped calls. In the field compare against a visible stationary singer and record missed directions alongside correct and incorrect sectors.

For local call suggestions, verify the three field-call assets against the manifest and keep the BirdNET credit in Android string resources. Keep recording, classification and UI separate. Run `FieldCallMonitorTest`, `FieldCallClassifierTest` and `FieldListenUiTest`. Check microphone permission, foreground exit, silence, buffer wraparound, disjoint confirmation, stale candidates and manual WAV save. Verify credit, non-commercial terms and label order before changing the model. An audio hypothesis must never become an observation automatically.

For scheduling tests, join the application's startup recovery before enqueuing a synthetic schedule. Running another reconciliation does not establish that the startup coroutine finished cleaning audio and restoring persisted reminder preferences. A late cancellation can otherwise race WorkManager after a successful enqueue.

For bird eye priority, check the pinned checkpoint and ONNX hashes against the asset manifest. Use `DigiscopingEyeInferenceTest` on API 36 with the real packaged model and the existing kingfisher cover. Check the upright and rotated views, the blank field, compact landmark matching and a new pair of motion samples. Run the eye worker tests with a blocked detector. Check that the viewfinder and manual selection keep working and that an old result cannot retarget an armed shot. Verify the switch survives recreation. Use the universal build for the emulator. Report target phone latency separately from host and emulator measurements.

For automatic targeting, test an off-centre ocular field, a small dark mark on textured background, partial occlusion, recovery and a deliberate pan. Keep selection and match confirmation separate. An automatic shot armed on one confirmed target must never carry over to another. The gesture-selected point takes priority. Use `DigiscopingAutoSubjectTest` and `DigiscopingAutoTargetTest`.

For adaptive exposure, test the three speeds, ISO and exposure bounds, stale or incomplete physical results and the focus gate. In a device check compare the time and ISO from original EXIF with the light and motion. The logical zoom option may change sensors. Do not retry a rejected manual series if any frame was already captured.

For JPEG fusion run `DigiscopingBurstFusionTest` and `DigiscopingUiTest`. Check subpixel alignment, lower error on a still patch, a moving detail preserved from the reference, EXIF rotation applied once, unchanged source files and rejection of unsuitable series. Exercise the volume key and saving from the review. Keep a single DNG for RAW. See the [research notes and comparison](../../research/digiscoping-fuoco-e-luce.md).

For Digiscoping, measure motion on the uncompensated camera texture. Keep the display transform outside that texture, ignore the dark ocular rim and require matching physical capture metadata when writing DNG. Exercise lost detail, a moving scene behind a stationary rim, timeout, retry and real JPEG publication. Verify third-party access to the telephoto and RAW on the target handset.

For lens changes, run `DigiscopingLensPreferenceTest` and `DigiscopingUiTest`. Exercise a logical main with only a separately exposed telephoto, missing metadata, and multiple rear lenses. Check physical selection at unit zoom, distinct zoom labels, and persistence only after a working preview. The [realme field-of-view comparison](../../research/digiscoping-fuoco-e-luce.md) explains why exact 3.5 equality is unreliable. Verify the active lens on the handset before mounting the adapter.

For Digiscoping AF/AE changes, run `DigiscopingOpticsTest` and `DigiscopingUiTest`. Check a lit but textureless tap separately from subject tracking. Map the untransformed point back through sensor rotation and preview aspect crop once; check the same region on preview and still requests. Scope AF triggers to a single request and ignore callbacks from superseded requests. Test the selected-subject timeout as well as free framing. Use the [field comparison](../../research/digiscoping-fuoco-e-luce.md) before claiming optical gains.

For temporal preview changes, feed a textured synthetic scene into the real EGL renderer and read back its displayed pixels. Check that stationary noise is averaged, independently moving detail appears on the same frame and a pan immediately drops the accumulated history. Include both resolution negotiation and a conservative session retry when testing additional lenses.

Exercise magnified jumps and a small decentered eyepiece separately. A short search can return zero on repeating texture even when the scene moves by a whole period. Require a distinct wide match and agreement across several separated patches. Check that the viewfinder holds the screen awake only in the foreground and that either volume key triggers on initial key down. Check held keys, cancelled releases and subsequent presses.

On a fresh emulator, dismiss the SystemUI fullscreen tutorial and wait for actual window focus before sending hardware keys. Compose controls can already receive test clicks while SystemUI receives the volume events.

For tap-to-hold, invert the displayed texture transform before sampling the touched detail. Keep the original template through uncertain matches and clear the pending shot on loss or retargeting. Exercise a moving subject against a still background, an intentional pan, and disappearance followed by reacquisition. Use a static textured emulator camera image and the instrumentation argument `staticCameraDetail=true` to exercise a screen tap, hardware volume capture and a second tap to release the selection. Run this timing check separately from other software-rendered emulators. If it fails, compare the age of matched frames and gaps between them before changing the matcher. On a busy emulator an exact match can arrive too late for safe capture. Test that a long JPEG/DNG write neither loses the template nor authorizes the next shot without new frames.

Exercise fractional-pixel motion as well as whole-pixel shifts. Apply the same small Gaussian filter to the selected template and each search region. On fine detail, sampling an unfiltered image at a half-pixel offset can produce weak matches even after the scene has stopped moving.

1. Keep the manual observation path independent from the suggestion list.
2. Resolve the animal through the catalogue by common/scientific name or synonym; save an accepted taxon ID.
3. Save the structured record first; attach a local photo reference separately.
4. Resolve the local date using the device timezone and test midnight/DST boundaries.
5. Schedule or update one idempotent daily local check; do not add FCM or a server for local data.
6. Show the summary only when at least one manual observation exists.

## Returning from the in-app camera

Open DigiscopingActivity explicitly from Trips and the saved gallery. Retain the open memory and let the user select the image after returning. Size the native preview children before FrameLayout measures them. Check the visible TextureView dimensions in portrait and landscape after switching lenses. A full-size Compose container can still contain a one-pixel camera surface. A document provider can label DNG as binary, and AndroidX ExifInterface can read orientation while omitting DNGVersion from its exposed attributes. Check the TIFF IFD0 version tag before applying the larger RAW input limit. Exercise both attachment and backup with a DNG larger than 32 MiB.

In device tests, wait for the diary row after a Room write and for the media action to be enabled after gallery loading. A stored row can precede its rendered entry, and tapping the video button during loading leaves the system picker closed.

## Species-first diary navigation

- Group identified records by accepted `taxonId`, never by display names. Preserve separate identities even when names match; per-observation personal names do not split or rename species cards.
- Open the species card before testing encounter actions/gallery. `diary-species-<taxonId>` opens history; `diary-new` adds an encounter there, while the root action starts catalogue selection. `diary-species-back` returns to all species. Filters/calendar/map live behind `diary-filters-toggle`.
- Prefill only the taxon and current trip/outing scope for a new encounter. Do not copy an earlier quantity, coordinates, notes, timestamp or personal name. Preserve existing rows/media, and delete only the explicitly confirmed encounter.
- Use the newest encounter with media as the species cover; history keeps every encounter, including unlocated or media-free entries. Keep unidentified drafts outside species groups.
- Verify grouping of repeated observations and distinct taxa with matching display names, offline add without catalogue calls, restored selection, independent edit/delete, filter scoping, gallery refresh and earlier-media fallback. Finish with the unfiltered cumulative gate.

## Verify

- [ ] An animal absent from suggestions can still be saved.
- [ ] Photo access is optional and the record works without a photo.
- [ ] No network is required to save, view, or summarize an observation.
- [ ] The notification is not emitted for an empty day.
- [ ] Android 13+ permission denial disables the reminder without disabling the diary.

## F9 curation and wishlist changes

1. Keep profile curation in `PilotSuggestionProfiles`, source every factual habitat/reason and version the set. The curator envelope is not an administrative boundary or species range; never infer a local habitat match from the generic profile.
2. Feed `PersonalSuggestionEngine` only original evidence candidates. Keep evidence objects/levels unchanged. Typical uses the editorial threshold and urban exclusion; other views must retain common species.
3. Never use occurrence count, distinctive appearance or habitat advice as a comparable ease score. Show unavailable estimates explicitly. Sorting needs scientific-name and ID tie breakers.
4. For never-observed, load the global identified diary and accepted catalogue taxa. Match identity across provider IDs via canonical scientific names where possible, without claiming synonym resolution. Recompute on re-entry after diary edits/deletes; drafts never count.
5. Wishlist writes require a selected accepted identity. Use repository transactions, protect wish identities at SQL level, preserve the initial add timestamp and ensure wish deletion cannot delete the diary or taxon.
6. When reusing saved trip evidence, filter by the exact current `tripAnalysisKey`, including stage/outing. Missing/obsolete evidence means relevance unassessed, never absence. Keep partial/stale labels.

F9 verification: pure profile/threshold/sort/identity/absence tests; Room populated migration and offline reopening; UI add/remove, restoration, errors, diary recomputation, preserved evidence and valid/outdated snapshot relevance. Use `verifyAll` for the cumulative final gate.

## F10 private photos

1. Save the text memory first. Open its gallery from the identified or draft row; attach copies separately through `MemoryPhotos`. Picker access is image-only, temporary and optional; no broad storage/camera permission and no upload.
2. `PrivatePhotoStore` owns bounded IO in Android: 32 MiB input, 100 MP header, sampled decoding, all eight EXIF orientations, fresh JPEG pixels up to 2048 and a 320 thumbnail. Keep originals unchanged and strip their metadata by re-encoding. Store copies in `noBackupFilesDir`, persist only private relative paths/hash/size/dimensions/normal orientation, and reject escaping paths.
3. Commit complete file pairs before metadata. On a metadata failure remove the new files. On deletion remove metadata first, return cleanup status visibly, and recover only unreferenced files older than 24 hours under the shared store mutex. Never delete referenced or recent files as crash recovery.
4. Room 8 adds photo dimensions/thumbnail defaults without changing legacy photo identities and adds draft photo foreign keys. Conversion captures draft metadata before cascade deletion and inserts observation/photos in the same transaction; any failure rolls back all owners. Planning deletion retains copies.
5. Keep `PhotoGalleryModel` jobs across Activity recreation and the open memory ID in saveable state. After process death reload committed Room metadata/private copies; unfinished import requires re-selection. Missing/corrupt copies show a fallback, never remove text or silently erase metadata. Backup work remains F12.

Verify with `F10PhotoTest`, `F10PhotoUiTest`, domain metadata constraints and the full `verifyAll` gate. Seed only synthetic images into MediaStore for the real UI Automator picker; delete those test media afterward. Capture the gallery and check actual rotated image colors, not only semantics. See `GUIDA-FASE-10.md`.

## Private memory video extension

For Digiscoping video, exercise `DigiscopingVideoProfilesTest` and `DigiscopingVideoTest` alongside the camera, video and field encounter suites. Keep the persistent input surface configured before creating the Camera2 session. Route recording frames directly to the encoder even on AF triggers. Finalize on the camera handler before releasing the surface and publish off that handler. Check silent volume capture without microphone permission, repeated AVC/AAC recordings, background stop, a decoded frame, gallery publication and return to photo mode. Verify the private copy and reject changed bytes or an occupied video slot. The document-tree path needs a separate API 26–28 check.

1. Keep the gallery's image picker and the single-video picker separate. Use `MemoryVideoSection`/`MemoryVideoModel` for staged source/range/preview/export; cancellation preserves the old attachment and the selected range. Retain the selection/jobs across real Activity recreation, not in a large saved-state bundle.
2. `PrivateVideoStore` owns source bounds, media parsing, frame-accurate Transformer export, metadata removal and private paths. Force video/audio encoding; do not approximate start times with previous-keyframe remuxing or preserve hidden pre-roll through MP4 edit lists. Keep Transformer callbacks/cancellation on its application looper and wait for cancellation before deleting output.
3. `MemoryVideos` shares the photo mutex/restore generation. Export outside the lock, recheck the staged generation inside it, save complete unique bytes before Room, and delete only new unpublished output on failure. Remove metadata before physical deletion; keep cleanup warnings visible and preserve referenced/recent files during recovery.
4. Evolve both owner tables and transfer metadata during draft conversion in the existing transaction. Include every durable video in the backup version, table inventory, reader compatibility, size/hash/media validation and restored path rewriting. Missing/corrupt files must block export rather than silently disappear.
5. Run `VideoModelsTest`, `MemoryVideoTest`, `MemoryVideoUiTest` and the full unfiltered `verifyAll`. Generate only original synthetic media: the fixture encodes color sections and an AAC tone locally. Check encoded first/last frames and audio, actual picker, cursors/preview/recreation, replacement/cancellation, migration and backup. Do not treat emulator codec evidence as coverage for every phone/HDR format.

## Diary list media previews

Diary list refinement: keep the inline species/count/personal-first summary removed. `MemoryMediaPreview` belongs inside each lazy identified/draft row, before its text; use the first photo in gallery order or a still at time zero of the saved video, without autoplay. Keep decode work off the main thread, refresh after gallery close, and preserve a clickable missing-media fallback. Verify actual preview pixels, photo removal/refresh and video-only drafts; diary filter tests should assert entries/calendar/map rather than the removed `diary-summary` tag.

## Personal common-name labels

Keep the optional `personalCommonName` on the identified observation/draft-to-observation input, never overwrite the selected taxon's name, aliases or provider provenance. The editor supports creation and later edits; trim outer whitespace, clear blank labels and clear pending labels when the species changes. Label personal names explicitly in the history/daily summary, retain the scientific identity and match the local diary filter. Persist in the same observation transaction, preserve photos/video and creation timestamps, and include the nullable field in backup compatibility. Test independent names for the same taxon, validation, edit/clear, reopening, identification/media, populated 11→12 migration, summary and schema-11 archives. Schema export and Android/Room checks passed on 2026-11-10; see report 38.

## F11 reminders

1. Use current-device local day boundaries, not the zone stored on each observation. Count identified records, not quantity, and exclude drafts/provider tables.
2. Keep one unique WorkManager periodic request with no network constraint. Delay the first check to the preferred time; use KEEP on ordinary reopening and realign on preference/timezone/system-clock changes. Complete preference persistence and scheduling together despite cancellation of the UI scope; test cancellation after persistence but before enqueue. Eligibility ends at midnight; never send a previous-day catch-up.
3. Request POST_NOTIFICATIONS only after explicit activation. Check runtime/global/channel permission at delivery too. Revocation must not affect diary writes; settings reconciliation cancels/disables the reminder. Time parsing must reject 24:00 and seconds, and disabling must remain available with invalid edited time.
4. Serialize snapshot/post/delivery ledger under a short Room transaction. Mark only successful sends. Key the ledger by date even across zone changes. Stable per-date notification tags and onlyAlertOnce reduce the hard-process-death gap; never claim a cross-system atomic transaction.
5. Preserve notification date/zone in the summary deep link and saveable navigation. Load only local catalogue/diary/photos; gallery recovery must include unidentified-photo references too.
6. Test fake clock, zero/N, quantities/drafts, midnight/DST/zone, concurrent repeats, reopen/migration, post/storage retry, unique scheduling, runtime grant/denial, actual notification tap and Activity recreation. Simulated reopen is not physical reboot/Doze verification.

Test gotcha: onNewIntent changes MainActivity's Intent, so ActivityScenario ignores lifecycle events whose signature no longer matches its launcher. In the notification test, restore only the original test launch signature after the link is consumed and invoke the actual Activity's recreate, then wait for a new instance. Do not remove recreation coverage or change production navigation to satisfy the harness. On Windows use a single class instrumentation filter; comma-separated Gradle arguments may silently select only the first class. The final verifyAll omission check remains mandatory.
