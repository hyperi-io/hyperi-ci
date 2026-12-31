<!--
Project:   HyperI CI
File:      docs/dependency-licences.md
Purpose:   The dependency-licence gate: the table, the readers, overrides, output

License:   BUSL-1.1 -- HYPERI PTY LIMITED
Copyright: (c) 2026 HYPERI PTY LIMITED
-->

# Dependency licences

The gate answers one question: does anything we ship poison the licence we ship under? `src/hyperi_ci/config/licensing.yaml` holds the answer as lists, never anyone's memory.

| List | Verdict | Holds |
|---|---|---|
| `ok` | `allow-with-obligations` | permissive, public domain, MPL-2.0, BSD-4-Clause, a bare `BSD License` classifier |
| `ok_when_dynamic` | ok as an import, `ask` linked statically | LGPL, EPL-2.0 |
| `poisons` | `deny` | GPL, AGPL, SSPL |
| `human` | `ask` | third-party source-available and share-alike: BUSL-1.1, Elastic-2.0, CC-BY-SA |
| on no list | `ask` | anything else, and no licence at all |

- Link kind comes from the ecosystem. A Python or npm package is an `import`. A Rust crate and copied-in source are `static`.
- `A OR B` takes the better term, `A AND B` the worse, and AND binds tighter than OR.
- `A WITH <exception>` is ok when the exception is listed (GCC, LLVM and Classpath runtime exceptions) and A is on a list.
- Every ok verdict carries `notice`. `obligations` adds the rest by id prefix: LGPL ships its texts and stays replaceable, MPL-2.0 says where its source is, BSD-4-Clause carries the advertising acknowledgement.

Only what ships is judged, so a tool CI runs (reuse is GPL-3.0-or-later) is never in scope.

| Language | Tool | Shipped set |
|---|---|---|
| Python | pip-licenses, pinned in `versions.yaml` | `uv export --no-dev --all-extras`, without the project. A pin whose marker excludes this platform is named and skipped |
| Rust | `cargo tree -e normal,no-proc-macro --all-features --target <t>` for each `build.rust.targets` entry, `cargo metadata` for licences and files | what a build for those targets links |
| TypeScript | license-checker-rseidelsohn, pinned in `versions.yaml` | the installed `node_modules`, `--production`. A workspace root (npm or yarn `workspaces`) keeps what `npm ls --all --omit=dev --long` lists, because `--production` follows only the root's own `dependencies`. The workspace packages themselves are left out, and an alias is matched by its real name |

A Python licence is `License-Expression`, then an SPDX `License` field, then the classifiers. A licence license-checker guessed from file text (a trailing `*`) is ask. cargo deny's `list` is not used: it flattens `MIT OR Apache-2.0` to a bare list and counts build dependencies.

Copied-in source is listed under `quality.dep_licenses.vendored`. reuse reads every file's SPDX header, and each file is judged on its own. A file with no header takes the licence its entry gives, with a reason, or is ask.

Every finding goes to `.hyperi-ci/licenses.json` with the table's sha256, the tool versions and the writing hyperi-ci version. A held finding prints one line a citation can quote verbatim, then its evidence:

```text
licence: pypi pysigma-backend-clickhouse 1.1.1 unknown import -> ask (rule undeclared, source license-file)
```

Every run also writes `.hyperi-ci/THIRD-PARTY-NOTICES`: every shipped dependency with its licence file, else the bundled SPDX standard text, and any NOTICE file it ships. The texts a package keeps in a `LICENSES` folder, or deeper in a wheel's `licenses` folder, cover code it copied in, and each is listed under its path. A file there named after the package's SPDX id is its own licence when it ships no other. Code, a file over 10 MiB, one that isn't text and one that links outside the package are left out, each but the code with a warning. A Rust binary or binding lists the texts of the repo's own crates too. LGPL dependencies add the LGPL and GPL texts once. It is a release artefact, never a PR gate.

The Build copies it to `dist/THIRD-PARTY-NOTICES` for a Rust project, whose binaries link every crate, and for a Python project that builds an image. A Dockerfile ships it with `COPY dist/THIRD-PARTY-NOTICES`. A [Rust binding's wheel](languages/rust-python-bindings.md) links crates too, so it carries its own copy. A pure Python wheel or npm package redistributes no dependency, so it gets none.

## Answering an ask

`deny` and `ask` fail the gate, and `quality.dep_licenses` ships `warn`. A human answers one dependency in `.hyperi-ci.yaml`, with a reason, pinned to the version it was checked against so a new version is asked again. `license_file` supplies text for a package that ships none:

```yaml
quality:
  dep_licenses:
    mode: blocking
    overrides:
      - name: pysigma-backend-clickhouse
        version: "1.1.1"
        license: LGPL-3.0-only
        reason: "wheel dist-info/licenses/LICENSE.md is the LGPL-3.0 text; PyPI metadata is null"
    vendored:
      - path: third_party/miniz
        license: MIT
        reason: "third_party/miniz/LICENSE is the MIT text; the files carry no headers"
```

The older spellings `licence` and `licence_file` still read.

Our own packages (dfe-schemas and the like declare BUSL-1.1, which the table holds for a human) take `license: LicenseRef-HyperI` in an override. Package metadata claiming that id stays ask, so a squatted name cannot pass as ours. A Rust crate cargo fetched from a `hyperi-io` GitHub repo needs no override when it declares `LicenseRef-HyperI` or `LicenseRef-BUSL-1.1-HyperI`, because cargo records the source. The same licence on a crates.io crate stays ask, and a fork in the org is judged on the licence it carries. A per-repo `policy` block is no longer read and warns.

`hyperi-ci licenses judge <licence> --mode <mode> --json`, run in the repo, prints the verdict an override naming that licence gets: `{licence, spdx, mode, verdict, obligations, rule, override_only, policy}`. `policy` is the digest `licenses.json` carries. `override_only` is true for a first-party id. A malformed override or an unknown mode exits 2.

## The repo's own licence

Three commands bring a repo's licence files to the standard, and none of them changes its licence. The layout they check is [LAYOUT.md](https://github.com/hyperi-io/licensing/blob/main/LAYOUT.md).

| Command | What it does |
|---|---|
| `hyperi-ci licenses check [--json]` | Lists what differs and writes nothing |
| `hyperi-ci licenses align` | Fixes what `check` marks `[align fixes it]` |
| `hyperi-ci licenses add <component> --from <url or path>` | Adds a copied-in component's licence text and its NOTICE entry |

| Exit | Meaning |
|---|---|
| 0 | Aligned, or only reported. Notes don't count |
| 1 | Something differs, or `align` stopped on a licence text no commit has |
| 2 | The class, the licence or a template could not be read |
| 3 | The licence itself would have to change, which is a person's decision, so `align` wrote nothing |

### How it decides

- The licence a repo has is the one on GitHub's default branch, so an edit on a branch can't pass as the starting point. The repo is the one `origin` names. Where `origin` is a repo you've replaced, run `git config remote.pushDefault <remote>` to use the new one, which needs the same owner. With no remote, every version in the local history counts. Two root licence files that differ are unknown, and a repo that doesn't answer is an error, never "no licence".
- The class comes from `.hyperi-ci.yaml`, then `.hyperi-classification`, then the org property. No environment variable changes it. `align` writes a class found only on the org property into the repo.
- The licence it should have is the first one its class lists in `src/hyperi_ci/config/license-policy.yaml`, or the one it has when the class lists that too. `licensing.license` in `.hyperi-ci.yaml` picks another from the list.
- A text is known by a hash of its words and punctuation, so layout doesn't matter and one changed word does. The published licence matchers we tried still call Apache-2.0 with its warranty clause cut out "Apache-2.0".
- A text `align` fetches must have a hash the policy lists, checked before the first write.
- `align` writes nothing while a licence text it would replace has uncommitted changes, and names each file. Commit it or put it back first.
- A fork, a spike, a repo with no class and a LICENSE in another holder's name alone are reported, and `align` writes nothing. `add` writes nothing in the first three either, because a fork keeps its upstream's files, and exits 1. It asks GitHub whether the repo is a fork, and goes by the class in the repo when GitHub can't say. A repo is a fork when its files or the org property say so.

### What it checks

- LICENSE, and the files its licence has in the table below
- `License:` and `SPDX-License-Identifier:` headers under our copyright, manifest licence fields, image labels, README badges and `deny.toml`
- NOTICE and `LICENSES/`: each text is named, each path exists, and an MPL-2.0 entry says where the source is
- What each published crate, wheel and npm package leaves out. For an internal repo, only npm packages
- Other lines naming one of our licences the repo isn't under, as notes

| Licence | Kept at the template's words | Added when missing |
|---|---|---|
| BUSL-1.1 | COMMERCIAL.md, AI-TRAINING-POLICY.md | SECURITY.md, robots.txt |
| LicenseRef-HyperI-Proprietary | AI-TRAINING-POLICY.md | CONTRIBUTING.md, robots.txt |
| Apache-2.0 | | CONTRIBUTING.md, NOTICE |
| MIT | | CONTRIBUTING.md |

A header or manifest changes only from a licence we have used ourselves (`own` in the policy), so a file copied in under another one is listed and stays. A manifest that names no licence gets the repo's. `align` adds to a NOTICE and leaves every line already there as it was. A private internal repo fails on its LICENSE alone, and the rest are notes.

A folder with a LICENSE of its own is a copied-in component, and nothing in it changes. Nor does any path on a NOTICE entry's `Files:` line. It gets a NOTICE entry when that LICENSE is a known text word for word. `add` names a text the same way, and any other needs `--license`.

`check` lists an `x.LICENSE` as an error until NOTICE says what it's for, and a GPL, AGPL or SSPL text as an error unless another licence sits beside it. In a private internal repo both are notes. Where a repo's LICENSE is a known licence with some words changed, `check` prints each place that differs, and a person decides.

### Moving a repo to another licence

`hyperi-ci licenses change` moves repos to another licence, or gives them their first. It's a person's decision, so nothing else in hyperi-ci runs it.

```bash
hyperi-ci licenses change --from BUSL-1.1 --to Apache-2.0 --class general-oss ../one ../two
```

- `--from` is the licence `check` prints, or `none`. An unknown text goes by its whole `unknown:<hash>`.
- Every repo is checked before any is written. One that has another licence, has uncommitted changes, is a fork or a shallow clone, names another holder, has licence files its default branch doesn't, or can't have that licence in that class stops them all. A failure part way puts back every file written, in every repo.
- It runs only from a released hyperi-ci, and at a terminal it asks you to type each repo's name and the licence.
- It writes LICENSE, takes out the old licence's files, sets the class, and then does what `align` does. An edited copy in a folder stays, and the files the new licence comes with get its words.
- Leaving an open licence, a nested package with a LICENSE of its own keeps it, and the output names it. One with none stops the move unless its manifest names us or takes a value from the workspace.
- It prints what can't be undone, such as the versions already released under the old licence.
- It records the move under `licensing.moves` in `.hyperi-ci.yaml`, which is how `check` accepts the branch before it merges. Only the newest record counts, for that one move in that one repo. A repo with no `.hyperi-ci.yaml` exits 3 until the branch merges.

`hyperi-ci licenses outbound [--json]` prints the licence the repo's class ships under, with its template repo and manifest values. It reads the repo's files alone, so a repo with no class in them reads as `internal`.

`hyperi-ci licenses notices [-o FILE]` writes THIRD-PARTY-NOTICES for the shipped dependencies, held licences included. It fails only when the language's licence tool did not run.
