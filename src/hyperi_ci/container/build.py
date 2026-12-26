# Project:   HyperI CI
# File:      src/hyperi_ci/container/build.py
# Purpose:   Docker buildx build and push execution
#
# License:   BUSL-1.1
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Execute docker buildx build with optional multi-registry push."""

import functools
import json
import string
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from hyperi_ci.common import (
    echo_chunk,
    error,
    info,
    run_cmd,
    stream_cmd,
    success,
    warn,
)
from hyperi_ci.config import shipped_default
from hyperi_ci.container.labels import (
    labels_to_build_args,
    labels_to_index_annotation_args,
)
from hyperi_ci.release_branches import is_prerelease_version

_BUILD_ARG_PLACEHOLDERS = ("version", "sha")

# apt files these under errAuthErr (apt-pkg/acquire-worker.cc), which it never
# retries, so only a rebuild once the mirror has finished syncing clears them.
MIRROR_MARKERS = (
    "Mirror sync in progress",
    "Hash Sum mismatch",
    "File has unexpected size",
)


def mirror_marker(output: str) -> str | None:
    """Return the first :data:`MIRROR_MARKERS` entry found in ``output``, or None."""
    return next((m for m in MIRROR_MARKERS if m in output), None)


def _context_failed(output: str, build_contexts: Mapping[str, str]) -> bool:
    """Return True when buildx failed on a named context, not on the Dockerfile.

    Its last error line then names the context's image, or the flag itself where
    the Dockerfile's ``# syntax=`` line is older than 1.4.
    """
    errors = [ln for ln in output.splitlines() if ln.startswith("ERROR:")]
    if not errors:
        return False
    # The path without its registry is in both an image ref and a /v2/ URL.
    images = (
        source.removeprefix("docker-image://").partition("/")[2].partition(":")[0]
        for source in build_contexts.values()
    )
    return any(part in errors[-1] for part in ("--build-context", *images))


def retry_settings(container_cfg: Mapping[str, object]) -> tuple[int, float]:
    """Return ``(attempts, delay_seconds)`` from ``release.container``.

    A value that is not a number, or is below 1 attempt or 0 seconds, falls
    back to the default rather than failing the build.
    """
    shipped_attempts = shipped_default("release.container.build_attempts")
    shipped_delay = shipped_default("release.container.build_retry_delay_seconds")
    attempts = container_cfg.get("build_attempts", shipped_attempts)
    delay = container_cfg.get("build_retry_delay_seconds", shipped_delay)
    if isinstance(attempts, bool) or not isinstance(attempts, int) or attempts < 1:
        attempts = shipped_attempts
    if isinstance(delay, bool) or not isinstance(delay, int | float) or delay < 0:
        delay = shipped_delay
    return attempts, float(delay)


class BuildArgError(ValueError):
    """A ``release.container.build_args`` value cannot be rendered."""


def render_build_args(
    build_args: Mapping[str, object] | None, *, version: str, sha: str
) -> dict[str, str]:
    """Substitute ``{version}`` and ``{sha}`` into build-arg values.

    Values follow ``str.format`` brace rules: ``{{`` and ``}}`` are a literal
    brace. Keys are never substituted. Only the two bare placeholders are
    accepted, so a typo such as ``{verison}`` fails the build instead of
    shipping the literal text.

    Args:
        build_args: The ``release.container.build_args`` mapping, or None.
        version: The version the image's ``org.opencontainers.image.version``
            label carries.
        sha: The commit the image's ``org.opencontainers.image.revision``
            label carries.

    Returns:
        The mapping with every value rendered to a string.

    Raises:
        BuildArgError: ``build_args`` is not a mapping, or a value holds an
            unknown placeholder or an unbalanced brace.

    """
    if build_args is None:
        return {}
    if not isinstance(build_args, Mapping):
        raise BuildArgError(
            "release.container.build_args must be a mapping of ARG name to "
            f"value, got {type(build_args).__name__}"
        )

    known = {"version": version, "sha": sha}
    allowed = ", ".join(f"{{{name}}}" for name in _BUILD_ARG_PLACEHOLDERS)
    rendered: dict[str, str] = {}
    for key, raw in build_args.items():
        text = str(raw)
        where = f"release.container.build_args.{key} = {text!r}"
        try:
            parts = list(string.Formatter().parse(text))
        except ValueError as exc:
            raise BuildArgError(
                f"{where}: {exc}. Write a literal brace as {{{{ or }}}}."
            ) from exc

        pieces: list[str] = []
        for literal, field, spec, conversion in parts:
            pieces.append(literal)
            if field is None:
                continue
            if field not in known or spec or conversion:
                token = field
                if conversion:
                    token += f"!{conversion}"
                if spec:
                    token += f":{spec}"
                raise BuildArgError(
                    f"{where}: unknown placeholder {{{token}}}. Supported: "
                    f"{allowed}. Write a literal brace as {{{{ or }}}}."
                )
            pieces.append(known[field])
        rendered[str(key)] = "".join(pieces)
    return rendered


def buildx_command(
    *,
    dockerfile_path: Path,
    context: str = ".",
    tags: list[str],
    platforms: list[str],
    labels: dict[str, str],
    build_args: dict[str, str] | None = None,
    push: bool = True,
    metadata_file: Path | None = None,
    output: str | None = None,
    build_contexts: dict[str, str] | None = None,
) -> list[str]:
    """Return the ``docker buildx build`` argv :func:`build_and_push` runs.

    A multi-platform build also carries the ``org.opencontainers.image.*``
    labels as index annotations, which is where GHCR reads a multi-arch
    package's description from.

    Args:
        dockerfile_path: Path to the Dockerfile.
        context: Docker build context directory. Always the last argument.
        tags: Full image tags spanning all target registries.
        platforms: Target platforms (e.g. ``["linux/amd64", "linux/arm64"]``).
        labels: OCI labels dict.
        build_args: Additional ``--build-arg key=value`` pairs, already
            rendered by :func:`render_build_args`.
        push: When True, append ``--push``.
        metadata_file: Where buildx writes its result metadata, which
            carries the pushed image's digest.
        output: An ``--output`` exporter spec, such as
            :func:`push_by_digest_output`. It does its own pushing, so pass
            ``push`` False beside it.
        build_contexts: Named contexts, as
            :func:`hyperi_ci.mirror.build_contexts` returns them.

    Returns:
        The argv list.

    """
    cmd = [
        "docker",
        "buildx",
        "build",
        "--file",
        str(dockerfile_path),
        "--platform",
        ",".join(platforms),
    ]

    for tag in tags:
        cmd.extend(["--tag", tag])

    cmd.extend(labels_to_build_args(labels))

    # BuildKit refuses index annotations on a single-platform export.
    if len(platforms) > 1:
        cmd.extend(labels_to_index_annotation_args(labels))

    if build_args:
        for key, value in sorted(build_args.items()):
            cmd.extend(["--build-arg", f"{key}={value}"])

    for name, source in sorted((build_contexts or {}).items()):
        cmd.extend(["--build-context", f"{name}={source}"])

    if metadata_file is not None:
        cmd.extend(["--metadata-file", str(metadata_file)])

    if output is not None:
        cmd.extend(["--output", output])

    if push:
        cmd.append("--push")
    # Never --load: the local daemon takes one platform, and build-and-discard
    # still validates every layer.

    cmd.append(context)
    return cmd


def build_and_push(
    *,
    dockerfile_path: Path,
    context: str = ".",
    tags: list[str],
    platforms: list[str],
    labels: dict[str, str],
    build_args: dict[str, str] | None = None,
    push: bool = True,
    metadata_file: Path | None = None,
    attempts: int = 1,
    retry_delay: float = 0.0,
    sleep: Callable[[float], None] = time.sleep,
    output: str | None = None,
    build_contexts: dict[str, str] | None = None,
) -> int:
    """Build a container image with docker buildx and optionally push.

    With ``push`` False the image is built and discarded: every layer still
    runs, but nothing leaves the runner.

    A failed build whose output carries a :data:`MIRROR_MARKERS` entry is run
    again, up to ``attempts`` in all. BuildKit's layer cache means the re-run
    redoes only the failed layer. A build that failed on ``build_contexts`` is
    run once more without them. Any other failure returns at once.

    Args:
        dockerfile_path: Path to the Dockerfile.
        context: Docker build context directory.
        tags: Full image tags spanning all target registries.
        platforms: Target platforms (e.g. ``["linux/amd64", "linux/arm64"]``).
        labels: OCI labels dict.
        build_args: Additional ``--build-arg key=value`` pairs, already
            rendered by :func:`render_build_args`.
        push: Push to every tagged registry when True.
        metadata_file: Where buildx writes its result metadata; read it
            back with :func:`pushed_digest`.
        attempts: Total builds to try when an apt mirror is mid-sync.
        retry_delay: Seconds to wait before each rebuild.
        sleep: The wait, injectable so a test does not block.
        output: An ``--output`` exporter spec, passed to
            :func:`buildx_command`.
        build_contexts: Named contexts, passed to :func:`buildx_command`.

    Returns:
        Exit code (0 = success).

    """
    command = functools.partial(
        buildx_command,
        dockerfile_path=dockerfile_path,
        context=context,
        tags=tags,
        platforms=platforms,
        labels=labels,
        build_args=build_args,
        push=push,
        metadata_file=metadata_file,
        output=output,
    )

    if output is not None:
        info(f"Output: {output}")
    else:
        action = "Pushing" if push else "Validating (no push)"
        info(f"{action}: {', '.join(tags) if tags else '<no tags>'}")
    info(f"Platforms: {', '.join(platforms)}")
    for name, source in sorted((build_contexts or {}).items()):
        info(f"Base image {name} comes from {source.removeprefix('docker-image://')}")

    attempt = 1
    while True:
        returncode, tail = stream_cmd(
            command(build_contexts=build_contexts), on_line=None, on_chunk=echo_chunk
        )
        if returncode == 0:
            break
        if build_contexts and _context_failed(tail, build_contexts):
            warn("the image mirror could not serve a base, rebuilding from Docker Hub")
            build_contexts = None
            continue
        marker = mirror_marker(tail)
        if marker is None or attempt >= attempts:
            break
        warn(
            f"apt mirror looks mid-sync ('{marker}' in the build output), "
            f"rebuilding in {retry_delay:g}s (attempt {attempt + 1} of {attempts})"
        )
        sleep(retry_delay)
        attempt += 1

    if returncode != 0:
        error("docker buildx build failed")
        return returncode

    action = "pushed" if push or output is not None else "validated"
    if tags:
        success(f"Built and {action}: {tags[0]}")
    else:
        success(f"Built and {action}")
    return 0


def push_by_digest_output(repo: str) -> str:
    """Return the ``--output`` spec that pushes ``repo`` by digest, untagged.

    One per-arch build pushes this way, and
    :func:`imagetools_create_command` later names every digest under the
    release tags.
    """
    return f"type=image,name={repo},push-by-digest=true,name-canonical=true,push=true"


def imagetools_create_command(
    *, tags: list[str], sources: list[str], annotations: list[str] | None = None
) -> list[str]:
    """Return the ``docker buildx imagetools create`` argv.

    Args:
        tags: Every reference the new image is pushed under.
        sources: ``<repo>@<digest>`` images or indexes to combine, in order.
        annotations: ``--annotation`` argv pairs, from
            :func:`labels_to_index_annotation_args`.

    Returns:
        The argv list, sources last.

    """
    cmd = ["docker", "buildx", "imagetools", "create"]
    for tag in tags:
        cmd.extend(["--tag", tag])
    cmd.extend(annotations or [])
    cmd.extend(sources)
    return cmd


def pushed_digest(metadata_file: Path) -> str | None:
    """Return the ``sha256:`` digest buildx recorded for the pushed image.

    A multi-platform push records the index digest, which is the one a
    ``<image>@<digest>`` reference has to name.
    """
    try:
        metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    digest = (
        metadata.get("containerimage.digest") if isinstance(metadata, dict) else None
    )
    return digest if isinstance(digest, str) and digest.startswith("sha256:") else None


@dataclass(frozen=True)
class PublishedImage:
    """An image the registry already holds at a tag.

    Attributes:
        digest: The tag's manifest or index digest.
        revision: The commit it was built from, None when unrecorded.
        platforms: The ``os/arch`` of each image it holds.
        native: The platforms its SLSA provenance says were built on their own
            arch. None when provenance was not read.

    """

    digest: str
    revision: str | None
    platforms: frozenset[str]
    native: frozenset[str] | None = None


def _os_arch(platform: str) -> str:
    """Return ``os/arch`` from a platform that may carry a variant."""
    return "/".join(platform.split("/")[:2])


def native_platforms(provenance: object, platforms: frozenset[str]) -> frozenset[str]:
    """Return the platforms whose provenance ``builderPlatform`` is their own.

    ``imagetools inspect --format '{{json .Provenance}}'`` keys an index by
    platform, and gives a single image's provenance unkeyed.
    """
    if not isinstance(provenance, dict):
        return frozenset()
    entries = provenance
    if "SLSA" in provenance and len(platforms) == 1:
        entries = {next(iter(platforms)): provenance}
    native: set[str] = set()
    for platform, entry in entries.items():
        builder = entry
        for key in ("SLSA", "buildDefinition", "internalParameters", "builderPlatform"):
            builder = builder.get(key) if isinstance(builder, dict) else None
        if isinstance(builder, str) and _os_arch(builder) == _os_arch(platform):
            native.add(platform)
    return frozenset(native)


def _inspect_json(ref: str, template: str) -> dict[str, object] | None:
    """Return ``imagetools inspect`` output for ``ref`` as a dict, else None."""
    cmd = ["docker", "buildx", "imagetools", "inspect", ref]
    try:
        result = run_cmd([*cmd, "--format", template], check=False, capture=True)
    except OSError as exc:
        warn(f"Could not ask the registry for {ref}, so building it: {exc}")
        return None
    if result.returncode != 0:
        if "not found" in (result.stderr or ""):
            info(f"{ref} is not in the registry yet, so building it")
        else:
            warn(f"Could not ask the registry for {ref}, so building it:")
            warn(result.stderr or "")
        return None
    try:
        parsed = json.loads(result.stdout or "")
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _config_revision(image: Mapping[str, object]) -> str | None:
    """Return the revision label from an image config, else None."""
    config = image.get("config")
    labels = config.get("Labels") if isinstance(config, dict) else None
    revision = (
        labels.get("org.opencontainers.image.revision")
        if isinstance(labels, dict)
        else None
    )
    return revision if isinstance(revision, str) else None


def _sole_child_digest(manifests: object) -> str | None:
    """Return the digest of an index's only real image, else None."""
    if not isinstance(manifests, list):
        return None
    digests = [
        entry.get("digest")
        for entry in manifests
        if isinstance(entry, dict) and _index_platforms([entry])
    ]
    only = digests[0] if len(digests) == 1 else None
    return only if isinstance(only, str) else None


def built_natively(ref: str, platform: str) -> bool:
    """Return True when ``ref``'s provenance shows ``platform`` built on its own arch.

    No provenance, or a registry that cannot be asked, is False.
    """
    provenance = _inspect_json(ref, "{{json .Provenance}}")
    return platform in native_platforms(provenance, frozenset({platform}))


def published_image(ref: str) -> PublishedImage | None:
    """Return the image the registry already holds at ``ref``, else None.

    A multi-platform push carries the revision as an index annotation. A
    single-platform push has none, so the revision comes from the image's own
    config labels, and the platform from its os and architecture.

    None also covers a registry that could not be asked, so the caller builds
    as it would have with no lookup at all.
    """
    manifest = _inspect_json(ref, "{{json .Manifest}}")
    if manifest is None:
        return None
    digest = manifest.get("digest")
    if not (isinstance(digest, str) and digest.startswith("sha256:")):
        return None
    annotations = manifest.get("annotations")
    revision = (
        annotations.get("org.opencontainers.image.revision")
        if isinstance(annotations, dict)
        else None
    )
    revision = revision if isinstance(revision, str) else None
    platforms = _index_platforms(manifest.get("manifests"))
    if "manifests" not in manifest:
        image = _inspect_json(ref, "{{json .Image}}")
        if image is not None:
            revision = _config_revision(image)
            os_name, arch = image.get("os"), image.get("architecture")
            if isinstance(os_name, str) and isinstance(arch, str):
                platforms = frozenset({f"{os_name}/{arch}"})
    elif revision is None and (child := _sole_child_digest(manifest["manifests"])):
        # A single-platform push with an attestation is an index with no annotations.
        image = _inspect_json(f"{ref.rpartition(':')[0]}@{child}", "{{json .Image}}")
        if image is not None:
            revision = _config_revision(image)
    provenance = _inspect_json(ref, "{{json .Provenance}}")
    return PublishedImage(
        digest=digest,
        revision=revision,
        platforms=platforms,
        native=native_platforms(provenance, platforms),
    )


def _index_platforms(manifests: object) -> frozenset[str]:
    """Return the ``os/arch`` of each image in an index, skipping attestations."""
    if not isinstance(manifests, list):
        return frozenset()
    found: set[str] = set()
    for entry in manifests:
        platform = entry.get("platform") if isinstance(entry, dict) else None
        if not isinstance(platform, dict):
            continue
        os_name, arch = platform.get("os"), platform.get("architecture")
        if (
            isinstance(os_name, str)
            and isinstance(arch, str)
            and "unknown" not in (os_name, arch)
        ):
            found.add(f"{os_name}/{arch}")
    return frozenset(found)


def resolve_tags(
    *,
    registry_base: str,
    image_name: str,
    version: str,
    sha: str,
    channel: str = "release",
    mode: str = "release",
    branch_slug: str = "",
    move_latest: bool = True,
) -> list[str]:
    """Generate the image tags for one registry base.

    Tags by push mode (:mod:`hyperi_ci.release_mode`):

    * ``validate`` -> none.
    * ``dev`` -> ``:branch-<slug>`` and ``:branch-<slug>-sha-<short>``. Never
      a version, ``latest`` or bare ``sha-<short>``: the ``branch-*`` and
      ``dev-sha-*`` prefixes let ``_ghcr-prune.yml`` glob dev tags without
      touching GA pins.
    * ``release``, release channel -> ``:vX.Y.Z``, ``:latest``, ``:sha-<short>``
    * ``release``, pre-GA channel  -> ``:vX.Y.Z-{channel}``, ``:sha-<short>``
    * ``release``, prerelease version -> ``:vX.Y.Z-beta.N``, ``:sha-<short>``
    * ``release`` with ``move_latest`` False -> no ``:latest``.

    Args:
        registry_base: Registry base URL, ``ghcr.io/<org>``.
        image_name: Image name (typically the repo name, e.g. ``dfe-loader``).
        version: Semantic version with no leading ``v``
            (e.g. ``"1.13.5"``).
        sha: Short git SHA.
        channel: Release channel (``alpha`` | ``beta`` | ``release``).
        mode: Push mode -- ``release`` | ``dev`` | ``validate``.
        branch_slug: Docker-tag-safe branch slug for dev mode
            (:func:`hyperi_ci.release_mode.dev_branch_slug`). Empty ->
            the dev image gets a ``dev-sha-<short>`` tag only.
        move_latest: False when a newer stable release owns ``:latest``
            (:func:`hyperi_ci.common.holds_latest`).

    Returns:
        Flat list of fully-qualified image tags. Empty for ``validate``.

    """
    if mode == "validate":
        return []

    if mode == "dev":
        if branch_slug:
            suffixes = [
                f"branch-{branch_slug}",
                f"branch-{branch_slug}-sha-{sha}",
            ]
        else:
            suffixes = [f"dev-sha-{sha}"]
    else:
        suffixes = _tag_suffixes(
            version=version, sha=sha, channel=channel, move_latest=move_latest
        )

    return [f"{registry_base}/{image_name}:{s}" for s in suffixes]


def _tag_suffixes(
    *, version: str, sha: str, channel: str, move_latest: bool = True
) -> list[str]:
    # A prerelease version discriminates itself: `latest` belongs to the stable
    # sequence, and a channel suffix would render `v1.2.0-beta.1-beta`.
    if is_prerelease_version(version):
        return [f"v{version}", f"sha-{sha}"]
    if channel == "release":
        if not move_latest:
            return [f"v{version}", f"sha-{sha}"]
        return [f"v{version}", "latest", f"sha-{sha}"]
    return [f"v{version}-{channel}", f"sha-{sha}"]
