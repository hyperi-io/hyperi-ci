# Rust Python Bindings

A Rust repo can ship a Python package of its own crate, built by maturin and PyO3. hyperi-ci finds the binding, tests it, builds its wheels on every build leg, and uploads them to PyPI when you say so.

A binding is a directory one level below the repo root with a `pyproject.toml` whose build backend is maturin:

```toml
[build-system]
requires = ["maturin>=1.16.0,<2"]
build-backend = "maturin"
```

Give the binding its own `[workspace]` table in its Cargo.toml, so a plain `cargo` build of the root crate never links libpython. Set `dynamic = ["version"]` in `[project]`: maturin takes the wheel version from the binding's Cargo.toml, and hyperi-ci stamps that with the release version.

What runs:

- Test builds a debug wheel per binding and runs `pytest <binding>/tests` against it, in a throwaway environment holding pytest, pytest-xdist, the wheel and the binding's `test` dependency group (below). It runs on xdist workers sized like a Python project's, unless the binding's pytest config sets `-n` or `-p no:xdist`, or `test.python.parallel` is `false`. The Windows and macOS test legs run it too.
- Each build leg adds release wheels to `dist/wheels/`. A Linux leg builds a manylinux_2_28 and a musllinux_1_2 wheel for its own arch with `maturin build --zig`. Windows and macOS legs build natively. Wheels build without the [CPU floor](rust.md#cpu-floor), because no manylinux tag can say x86-64-v3. A binding with its own `Cargo.lock` builds `--locked`. After a release stamp, cargo writes the new local crate versions into that lock first. Any other change it would make fails the build and leaves the committed lock in place.
- Each release wheel carries `THIRD-PARTY-NOTICES` in its `licenses/` folder, for the crates the binding links on that leg. hyperi-ci adds it to `[project] license-files` while maturin runs, then puts pyproject.toml back. A pyproject.toml with no `[project]` table fails the build.
- The release uploads `dist/wheels/*.whl` to PyPI with `PYPI_TOKEN`, only with `publish: true`, and only when every wheel carries the release version.

Wheels never reach GitHub Releases or R2, because the binary publisher reads only the top level of `dist/`. maturin is pinned in `src/hyperi_ci/config/versions.yaml` and runs through `uvx`, so it never joins your project's dependencies.

## Config

```yaml
build:
  rust:
    # Windows and macOS wheels come from these legs. Listing targets limits
    # the Linux legs to the ones listed, so name both Linux arches too.
    targets:
      - x86_64-unknown-linux-gnu
      - aarch64-unknown-linux-gnu
      - aarch64-apple-darwin
      - x86_64-pc-windows-msvc
  python_bindings:
    enabled: true   # false skips the tests and the wheels
    paths: []       # e.g. [grippo-py]. Empty finds them one level down
    publish: false  # true uploads the wheels on a release
    test_pythons: []  # e.g. ["3.14", "3.15", "3.14t"]. Empty tests once, on requires-python
    x86_64_baseline: false      # true adds a build for older x86-64 CPUs (below)
    x86_64_baseline_call: ""    # Python the tests run on that build
```

Each `test_pythons` entry installs that Python through uv, builds the debug wheel for it with `maturin --interpreter`, and runs the tests on it. A free-threaded entry such as `3.14t` gets its own non-abi3 wheel.

Packages the tests need beyond pytest go in the binding's own `pyproject.toml`, as a PEP 735 dependency group named `test`. `{include-group = "..."}` entries are followed:

```toml
[dependency-groups]
test = ["hypothesis==6.170.17", "mypy==2.4.1"]
```

`publish` is off by default. A PyPI project name is taken by its first upload and can't be given back, and an `oss` repo publishes while it's still private.

## A second build for older x86-64 CPUs

A binding whose cargo config sets a `target-cpu` such as `x86-64-v3` ships a glibc wheel that crashes on older CPUs. With `x86_64_baseline: true`, the module is built a second time with `target-cpu=x86-64` and added to that wheel as `<package>/<module>.base.abi3.so` (or the free-threaded suffix), with `RECORD` rewritten. The wheel roughly doubles. Musl, arm64, macOS and Windows wheels don't change.

Your package picks at import: load the `.base` file under the module's own name (`importlib.machinery.ExtensionFileLoader`) where the CPU needs it. Linux lists the CPU's features in `/sys/devices/system/cpu/modalias`. qemu-user shows the host's list there, so take an environment variable that forces the `.base` file too, and set it in the call before the import.

The second build sets `RUSTFLAGS`, so cargo reads no `rustflags` from its config files for it. It drops any `target-cpu` or `target-feature` your environment's flags carry, and uses its own target directory.

On x86_64 Linux the test stage adds the second build to each debug wheel. It then installs the wheel and runs `x86_64_baseline_call` under `qemu-x86_64 -cpu qemu64`, and fails unless the `.base` module is what loaded. Without qemu that check is skipped outside CI. A binding with no `tests/` directory is checked too, on the Python `requires-python` selects.

```yaml
build:
  python_bindings:
    x86_64_baseline: true
    x86_64_baseline_call: "import os; os.environ['MYPKG_X86_64_BASELINE'] = '1'; import mypkg; mypkg.version()"
```
