# Lockdown

A public repo can't call a private repo's reusable workflows. If hyperi-ci goes private, every public repo that calls it has to go private too, or its CI fails before any job starts. Runners follow visibility by themselves ([runners.md](runners.md)): private Linux x64 runs on ARC, and arm64, Windows and macOS on Namespace.

Visibility changes are made by a human, so an org admin runs:

```bash
hyperi-ci lockdown status                      # locked repos, public callers, non-public GHCR packages
hyperi-ci lockdown on [--repo R] [--dry-run]   # every public caller (or R) to private
hyperi-ci lockdown off [--repo R] [--dry-run]  # every locked repo (or R) back to public
```

- A caller is a public repo whose workflows name `hyperi-io/hyperi-ci/`. It's found at run time, so nothing keeps a list.
- `on` tags each repo with the `hyperi-lockdown` topic, then makes it private. `off` makes exactly the tagged repos public and removes the topic.
- The org's `.github` repo never moves, because private hides the org profile.
- hyperi-ci itself goes private and public by hand.
- A `product` repo that already has a release tag keeps publishing while private ([versioning.md](../versioning.md)).

GHCR packages stay public. A package keeps its visibility when its repo changes, and a public package can't be made private. One first pushed from a private repo starts private, though, so every lockdown command lists any container package that isn't public and exits 1.

While a repo is locked:

- GitHub release downloads from a locked repo need a token. R2, crates.io and PyPI don't change.
- Anything that clones a locked repo or reads its raw files without a token gets a 404.
- Stars and watchers on a repo are erased when it goes private.
