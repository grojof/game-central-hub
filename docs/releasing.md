---
type: how-to
title: "Publishing a version"
description: "How the owner publishes a version of Game Central Hub from a tag, what the release workflow checks, and how to keep the account and tags that every panel trusts safe."
tags: [releases, updates, github, security]
audience: developer
related: [deploy.md, architecture.md, ../SECURITY.md]
---

# Publishing a version

A version is published by pushing a tag. Every installed panel then sees it: once a day it asks
GitHub for the latest version, shows a notice on every page, and installs it when someone presses
**Update** in **System** ([deploy.md](deploy.md#update-from-the-panel)).

## Steps

1. On `main`, move what is under `## [Unreleased]` in `CHANGELOG.md` to a new section for the
   version, and leave Unreleased empty:

   ```markdown
   ## [Unreleased]

   ## [1.1.0] - 2026-12-15

   ### Added
   ...
   ```

   Versions follow [Semantic Versioning](https://semver.org): a bug fix raises the last number, a
   new feature the middle one, a change that needs action from operators the first one. The first
   published version is **1.0.0**. Make the change through a pull request, like any other.
2. Once that pull request is merged, tag the commit on `main` and push the tag:

   ```powershell
   git checkout main
   git pull
   git tag v1.1.0
   git push origin v1.1.0
   ```
3. The **Release** workflow (`.github/workflows/release.yml`) runs and publishes **Game Central
   Hub 1.1.0**, with `game-central-hub-1.1.0.zip` and that CHANGELOG section as its notes. Check
   it in the repository's **Releases**.

## What the workflow checks

The workflow publishes nothing when one of these fails, and says why:
- the tag is `vX.Y.Z`;
- its commit is on `main`, so only code that passed the pull request checks can be published;
- the CHANGELOG has a non-empty section for `X.Y.Z`;
- the package carries no third-party binary.

The package is built by `setup\build-release.ps1`, with the same rules as the deploy package. It
holds the code and `setup\`, plus a `VERSION` file. It has no `config.yaml`, no tests and no
development files. You can build it locally to look at it:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File setup\build-release.ps1 -Version 1.1.0
```

It is written to `dist\` (ignored by git).

GitHub records the SHA256 of the package as its `digest`. A panel installs a package only if what
it downloaded matches that digest.

## Keep the source trustworthy

Every panel installs, as `SYSTEM`, what this repository publishes. The digest proves that a package
is the one GitHub published, not who published it. So:
- **Turn on two-factor authentication** for the GitHub account that owns the repository.
- **Protect the version tags.** Add a ruleset for the tags `v*` (**Settings → Rules → Rulesets**,
  target "Tags") that blocks updating and deleting them, so a published tag cannot be moved to
  another commit.
- **Turn on immutable releases** (**Settings → General → Releases**), if your plan offers it, so
  the files of a published release cannot be replaced.
- **Do not add collaborators with write access** unless you mean them to be able to publish.

## A version with a problem

Do not delete or move its tag: panels that installed it keep working, and the next version
replaces it. Publish a fix as the next version (for example 1.1.1). A panel that cannot start
after an update is put back by the updater itself. If that fails too, `deploy.bat` option 9
restores the copy made before the update ([deploy.md](deploy.md#update-from-the-panel)).
