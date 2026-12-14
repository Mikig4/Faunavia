---
name: patterns-index
description: Task-specific implementation and verification runbooks.
last_updated: 2026-12-14
---

# Pattern Index

Lookup table for all pattern files in this directory. Check here before starting any task — if a pattern exists, follow it.

<!-- This file is populated during setup (Pass 2) and updated whenever patterns are added.
     Each row maps a pattern file (or section) to its trigger — when should the agent load it?

     Format — simple (one task per file):
     | `filename.md` | One-line description of when to use this pattern |

     Format — anchored (multi-section file, one row per task):
     | `filename.md#task-first-task` | When doing the first task |
     | `filename.md#task-second-task` | When doing the second task |

     Example (from a Flask API project):
     | `add-api-client.md` | Adding a new external service integration |
     | `debug-pipeline.md` | Diagnosing failures in the request pipeline |
     | `crud-operations.md#task-add-endpoint` | Adding a new API route with validation |
     | `crud-operations.md#task-add-model` | Adding a new database model |

     Keep this table sorted alphabetically. One row per task (not per file).
     If you create a new pattern, add it here. If you delete one, remove it. -->

| Pattern | Use when |
|---------|----------|
| [add-data-provider.md](add-data-provider.md) | Adding or changing GBIF/iNaturalist or another biodiversity provider adapter |
| [Bird audio evaluation](../../research/bird-audio/README.md) | Repeating the paired species recognition benchmark on overlapping calls and environmental noise |
| [add-observation-and-notification.md](add-observation-and-notification.md) | Adding manual observations, private photos/videos with trimming, peculiar-species rules, or the daily summary notification |
| [add-plausibility-evidence.md](add-plausibility-evidence.md) | Changing range, habitat, season, Natura 2000 or observability evidence rules |
| [add-species-profile.md](add-species-profile.md) | Adding sourced species facts, photographs or a 2D fallback |
| [backup-and-restore.md](backup-and-restore.md) | Evolving ZIP archives, SAF export/import, staged validation or atomic database/photo restoration |
| [change-local-storage.md](change-local-storage.md) | Changing Room schemas, local repositories, migrations or diary integrity constraints |
| [check-android-artifacts.md](check-android-artifacts.md) | Preparing Android changes for Git or diagnosing a rejected APK in local commits |
| [debug-gradle-android-gates.md](debug-gradle-android-gates.md) | Diagnosing Gradle, JVM worker, managed-device, UTP or Compose UI gate failures |
| [discover-naturalist-outings.md](discover-naturalist-outings.md) | Explicit route-scoped online outing search, documented ranking, durable snapshots and backup |
| [explore-place-and-map.md](explore-place-and-map.md) | Changing F8A geographic search, period exploration, MapLibre rendering or fallback |
| [import-route-and-analyze.md](import-route-and-analyze.md) | Importing a route, sampling it, building a corridor, and querying evidence |
| [plan-trip-and-record-memory.md](plan-trip-and-record-memory.md) | Changing saved trips/outings, result snapshots, personal diary links or unidentified-draft conversion |
| [refactor-shared-code.md](refactor-shared-code.md) | Removing unused code or sharing transport, validation, serializers and Compose state |
| [search-taxon-with-preview.md](search-taxon-with-preview.md) | Searching the complete animal catalogue and showing a licensed photo preview before selection |
