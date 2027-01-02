# Static librdkafka and OpenSSL

A Rust app that links librdkafka can carry it, OpenSSL, zstd and zlib inside its own binary instead of needing them in the runtime image. `hyperi-ci static-libs build` compiles those four, plus abseil and RE2, into one static-only prefix, and the Static libs workflow publishes that prefix per arch as a `static-libs-*` GitHub release on this repo.

## How a Rust build links it

rdkafka-sys's own static build bundles an older librdkafka (4.10.0 bundles 2.12.1), and its `static-linking` feature reaches no code: the build script checks a feature of a different name. So the app keeps rdkafka's `dynamic-linking` feature, and pkg-config finds the static prefix instead of a system library:

| Variable | Value |
|---|---|
| `PKG_CONFIG_PATH` | `<prefix>/lib/pkgconfig` |
| `RDKAFKA_STATIC` | `1`, so the pkg-config crate emits a static link for every library in the prefix |
| `OPENSSL_STATIC` | `1` |
| `OPENSSL_DIR` | `<prefix>` |

The resulting binary needs only libc, libm, libgcc_s and the loader. `readelf -d` shows no librdkafka, libssl, libsasl2 or libcurl.

An app turns it on in `.hyperi-ci.yaml`:

```yaml
build:
  rust:
    static_libs: true
```

The Build job then downloads the `static_libs_release` archive pinned in versions.yaml for its own target triple, checks its sha256, unpacks it, and sets the variables above for cargo. The prefix goes ahead of any `PKG_CONFIG_PATH` the runner already has. Packaging fails a binary that still needs librdkafka, libssl, libcrypto, libsasl2 or libcurl. Test, and `hyperi-ci check` on Linux, fetch the same prefix and set the same variables whenever `rdkafka-sys` is in Cargo.lock, with or without `static_libs: true`, so tests link the librdkafka and OpenSSL a release ships. A prefix that can't be fetched fails the stage. Quality only compiles, so it keeps the system librdkafka the runner image installs.

## What is built

librdkafka is configured with SSL, zstd and zlib, and without GSSAPI (libsasl2) or curl. SCRAM and the callback form of OAUTHBEARER are built in. The OIDC token fetch, which needs curl, is not. Its mklove `configure` runs with `--no-download`, so it fetches nothing the pins do not cover.

A pin may name a `patch` in `src/hyperi_ci/config/patches/`, with its `patch_sha256`. The build applies it with no fuzz and stops if a hunk no longer fits. librdkafka carries one, the `src/` half of [confluentinc/librdkafka#5614](https://github.com/confluentinc/librdkafka/pull/5614): without it a consumer's pause or resume that meets a partition's start can drop either one and report success, and the partition is never read. It goes when a librdkafka release holds the fix.

OpenSSL is built `no-shared` with `--openssldir=/etc/ssl`, so it reads the CA bundle from `/etc/ssl/cert.pem` and `/etc/ssl/certs`, where Debian and Ubuntu images keep `ca-certificates`.

abseil and RE2 are for google-re2's Python binding, which has no cp315 wheel and builds from source with only `-lre2`. Both build with CMake as static `-fPIC` archives at C++17, the noble g++ default, and RE2 finds abseil in the prefix. Every `libabsl_*.a` is then merged into `libre2.a`, so `-I<prefix>/include -L<prefix>/lib` builds an extension that needs neither library at runtime. The separate `libabsl_*.a` archives stay. A Python project that depends on google-re2 gets those flags from `install-native-deps`, through its native-deps entry's `static_libs: true` ([runner-image.md](../runtime/runner-image.md)).

Every `.pc` file names its prefix as `${pcfiledir}/../..`, so the archive works wherever it is unpacked. The build fails before downloading anything if `cmake`, `make`, `ar` or, for a pin with a patch, `patch` is not on PATH, and afterwards if a static archive is missing, the merge lost a member, or `rdkafka.pc` links sasl2 or curl.

## Pins, release and assets

The source versions and digests are `static_libs:` in `src/hyperi_ci/config/versions.yaml`, built in the order listed. Each digest is the source archive's, from the project's checksum file or GitHub's asset digest. librdkafka publishes neither, so its digest is of the tag archive, and `commit` records the tag's commit.

These pins take no release-age cooldown: each moves to the newest upstream release, OpenSSL on its current LTS line. They are mature, widely used libraries, so staying current outweighs the delay. Checksum verification, the LTS line and the recorded digests still apply.

Nobody edits these pins by hand. `scripts/update-versions.py --auto-update`, which the Versions audit workflow runs, reads each pin's `repo` releases (`tag_prefix` strips the tag down to the version and defaults to `v`, `""` for abseil's and RE2's bare tags, RE2's `YYYY-MM-DD` tags order as dates, `lts` keeps OpenSSL on its line) and writes the newest version with its digest and, for librdkafka, the tag's commit. Once that bump merges, the Static libs workflow publishes the new release, and the next audit run finds it and moves `static_libs_release` to it with the archive digests GitHub recorded. `repo` and `tag_prefix` stay out of the release tag's digest, because they change what the updater reads, not what is built.

The release tag names librdkafka and OpenSSL and ends in a digest of every pin, every build recipe and the archive merges, for example `static-libs-rdkafka2.16.0-openssl3.5.9-<digest>`. A changed pin or flag publishes a new release. An unchanged one publishes nothing, and an existing release is never re-uploaded, because a rebuild is not byte-identical. Releases are never marked latest.

Each release carries three assets per Rust target triple (`x86_64-unknown-linux-gnu`, `aarch64-unknown-linux-gnu`), each built natively on its own GitHub-hosted Ubuntu 24.04 runner:

- `hyperi-static-libs-<triple>.tar.gz`, one top directory `hyperi-static-libs`
- `hyperi-static-libs-<triple>.tar.gz.sha256`
- `hyperi-static-libs-<triple>.json`, the manifest of pins it was built from, also inside the archive

After publishing, the workflow runs `hyperi-ci static-libs mirror`, which copies the pinned release's assets, byte for byte, to R2 under `hyperi-ci/static-libs/<tag>/`. A Build downloads from `static_libs_release.base_url` in versions.yaml, `https://downloads.hyperi.io/hyperi-ci/static-libs`, so it needs no GitHub access while this repo is private. Delete that line and Builds fetch from this repo's GitHub releases again. The sha256 check is the same on either host.
