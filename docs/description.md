<!--
Project:   HyperI CI
File:      docs/description.md
Purpose:   Where the one-line project description comes from

License:   BUSL-1.1 -- HYPERI PTY LIMITED
Copyright: (c) 2026 HYPERI PTY LIMITED
-->

# Project description

The same sentence is asked for by PyPI, crates.io, npm, the OCI image label,
GHCR's package page and the GitHub repo blurb. Kept by hand it drifts. Ours
did worse: `org.opencontainers.image.description` shipped **empty** in every
image, because the only caller never passed one.

## The manifest is the source

Unless `.hyperi-ci.yaml` sets the hero text (below). `cargo publish` refuses without `[package] description`, and PyPI and npm render theirs from the manifest, so those files carry it either way. Where the hero text is set, `describe --check` holds the manifest to it, so the two can't drift apart unnoticed.

| Language | File | Key |
|---|---|---|
| Python | `pyproject.toml` | `[project] description`, else `[tool.poetry]` |
| Rust, single crate | `Cargo.toml` | `[package] description` |
| Rust, workspace | `Cargo.toml` | `[workspace.package] description` |
| TypeScript / JS | `package.json` | `description` |
| Go | none exists | pkg.go.dev renders the package doc comment |

Routing is by detected language, not a fixed file order: the manifest that owns
the published artefact is the one that describes it. A Rust binary with a
Python packaging wrapper takes the Cargo description.

## Cargo workspaces

A workspace has no repo-level description of its own. `[package]` lives in each
member and members legitimately differ - a core library and a CLI describe
different things, and flattening them would make crates.io worse.

`[workspace.package] description` is the repo-level answer. Cargo accepts it
whether or not any member inherits it with `description.workspace = true`, so
members keep their specific text:

```toml
[workspace.package]
description = "What the repo is, for the image label and the GitHub blurb"
version = "1.0.5"
```

A workspace with no such key resolves to nothing, and the container stage says
so rather than shipping a blank label.

## Resolution order

```text
.hyperi-ci.yaml  description:     the committed hero text, where set
  -> manifest top-level           the normal case
  -> GitHub repo description      what docker/metadata-action falls back to
  -> unresolved                   warned, never silently blank
```

## Hero text in `.hyperi-ci.yaml`

`description` holds the project's hero text: the one or two sentences a reader scanning a registry or catalogue sees first. Set it and it becomes the committed source that every surface is checked against. Leave it empty and the manifest stays the source.

```yaml
description:
  headline: "Fast CI for Rust, Python, Go and TypeScript."
  subline: "One CLI runs the same gates locally and in CI."
```

A plain string is accepted too. A one-line destination (the manifest field, the GitHub About, the image label) takes the headline and subline joined by a space. The README carries the same words within its first two paragraphs under the `#` title, on one line or split across two. Any other key, or a mapping with no headline, fails.

Tools outside hyperi-ci read the same key where the repo has a `.hyperi-ci.yaml` that sets it, and keep their own source otherwise.

## Commands

```bash
hyperi-ci describe                # the resolved description
hyperi-ci describe --source       # ... and which file it came from
hyperi-ci describe --check        # compare against the GitHub repo blurb
```

`--check` reports drift and prints the `gh repo edit` command to fix it. Where `description` is set it also compares the manifest and the README, and any drift exits 1. An About it can't read is warned and skipped. It never writes: the repo blurb is a repository setting.

## What consumes it

| Destination | Value |
|---|---|
| crates.io, PyPI, npm | that artefact's own manifest field, untouched by this tool |
| `org.opencontainers.image.description` | the resolved value, written at build time |
| GHCR package page | the same value - GHCR reads a multi-arch image's from the index annotation, a single-arch image's from the label |
| GitHub repo description | checked by `describe --check`, never written |
| Homebrew, apt, AUR, RPM | out of our hands; those live in someone else's repo |

Go is a check-only case throughout: `go.mod` has no description field, and
pkg.go.dev renders the package doc comment plus the README, neither of which a
config file can stamp.
