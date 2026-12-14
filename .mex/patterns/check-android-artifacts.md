---
name: check-android-artifacts
description: Check Android build inputs and generated outputs before sharing Faunavia changes.
triggers:
  - "APK"
  - "GH001"
edges:
  - target: context/android-local.md
    condition: when generating a phone build
grounds_to: []
last_updated: 2026-12-14
---

# Check Android artifacts

## Steps

1. Follow the [build instructions](../../README.md#generare-lapk-su-windows). Keep APKs and raw reports local. Stage the source, ONNX models, labels, manifests, licenses and test fixtures used by the build.
2. Check `git diff --cached --stat` and `git ls-files -ci --exclude-standard`. Inspect any tracked file that now matches an ignore rule before removing it from the index.
3. Check all new objects against the verified upstream branch. For `main` in PowerShell, look for packages or files at least 100 MiB in size.

```powershell
git rev-list --objects origin/main..HEAD |
    git cat-file --batch-check='%(objecttype) %(objectsize) %(rest)' |
    Where-Object { $_ -match '^blob (\d+) (.+)$' -and ([long]$Matches[1] -ge 100MB -or $Matches[2] -match '\.(apk|aab|apks|idsig)$') }
```

## Verify and recover

Expect no output from the size and package check. Compare asset hashes with the manifests. The ONNX binary rules and LF endings for checksummed text in `.gitattributes` protect Windows checkouts.

An APK in an earlier outgoing commit still travels with a later deletion. If a push fails, identify its introducing commit, verify the remote tip and preserve a local recovery reference before correcting unpublished history. Keep local APK copies. Commit and push are separate actions.
