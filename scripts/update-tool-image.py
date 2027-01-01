#!/usr/bin/env python3
"""Complete a reviewed BusyBox update (including a same-tag registry republish)."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
DIGEST = r"sha256:[0-9a-f]{64}"
BUSYBOX = "busybox"
HUB_IMAGE = "docker.io/library/busybox"


def one(pattern, text, label):
    matches = list(re.finditer(pattern, text, re.M))
    if len(matches) != 1:
        raise ValueError(f"{label}: expected exactly one match, found {len(matches)}")
    return matches[0]


def replace(text, before, after, label, count=1):
    if text.count(before) != count:
        raise ValueError(f"{label}: expected {count} occurrences of {before!r}")
    return text.replace(before, after)


def validate_registry(data, tag):
    """Docker Hub must report an index, not an individual platform digest."""
    if not isinstance(data, dict) or data.get("name") != tag:
        raise ValueError("Docker Hub response does not match the requested tag")
    digest = data.get("digest")
    images = data.get("images")
    if not isinstance(digest, str) or not re.fullmatch(DIGEST, digest):
        raise ValueError("Invalid Docker Hub index digest")
    if not isinstance(images, list) or not images or any(
        not isinstance(p, dict) or not isinstance(p.get("digest"), str)
        or not re.fullmatch(DIGEST, p["digest"]) or p["digest"] == digest
        for p in images
    ):
        raise ValueError("Expected a multi-platform index with distinct child digests")
    platforms = {p.get("architecture") for p in images if p.get("os") == "linux" and isinstance(p.get("architecture"), str)}
    if not {"amd64", "arm64"} <= platforms:
        raise ValueError("Expected Linux amd64 and arm64")
    return digest


def resolve(tag):
    api = os.environ.get("DOCKER_HUB_API", "https://hub.docker.com/v2/repositories")
    data = json.loads(subprocess.check_output([
        "curl", "--fail", "--silent", "--show-error", "--location", "--retry", "3",
        "--connect-timeout", "10", "--max-time", "60",
        f"{api.rstrip('/')}/library/busybox/tags/{tag}",
    ]))
    return validate_registry(data, tag)


def generate_readme(root, chart, values):
    # Generate in an isolated chart, before writing any planned changes to the
    # working tree. Reuse the repository's version/checksum-pinned generator.
    with tempfile.TemporaryDirectory(prefix="paperless-tool-image-") as directory:
        stage = Path(directory)
        for name in ("_docs.gotmpl", "Chart.lock", "values.schema.json", ".helmignore"):
            shutil.copyfile(root / name, stage / name)
        (stage / "Chart.yaml").write_text(chart)
        (stage / "values.yaml").write_text(values)
        subprocess.run(["bash", str(root / "scripts/generate-readme.sh")],
                       env={**os.environ, "ROOT_DIR": str(stage)}, check=True)
        return (stage / "README.md").read_text()


def update(root, tag, digest, security=False):
    if not re.fullmatch(VERSION, tag) or not re.fullmatch(DIGEST, digest):
        raise ValueError("Expected a stable x.y.z tag and a SHA-256 index digest")
    paths = ("Chart.yaml", "values.yaml", "tests/helm_test_pod_test.yaml",
             ".github/pages/index.html", "UPGRADE-0.4.md", "TESTING.md", "README.md")
    original = {name: (root / name).read_text() for name in paths}
    chart, values, tests, pages, upgrade, testing, readme = (original[p] for p in paths)

    version = one(rf'^version: "({VERSION})"$', chart, "stable chart version")[1]
    if one(r'^  artifacthub\.io/prerelease: "(true|false)"$', chart, "prerelease")[1] != "false":
        raise ValueError("This helper only prepares stable chart patch releases")

    # Read the prior release's named annotation, not just the tag in values:
    # this allows a tag-only bot PR, while rejecting conflicting pin changes.
    old = one(rf"^    - name: Helm test\n      image: {re.escape(HUB_IMAGE)}:({VERSION})@({DIGEST})$",
              chart, "Artifact Hub Helm test image")
    old_tag, old_digest = old.groups()
    block = one(r"^tests:\n(?:[ \t].*\n|\n)*", values, "tests values")
    image = one(r"^  image:\n(?:    .+\n)+", block[0], "tests.image block")
    if one(r"^    repository: (\S+)$", image[0], "test repository")[1] != BUSYBOX:
        raise ValueError("Unsupported test image repository")
    value_tag = one(rf'^    tag: "({VERSION})"$', image[0], "test tag")[1]
    value_digest = one(rf'^    digest: "({DIGEST})"$', image[0], "test digest")[1]
    if value_tag not in (old_tag, tag) or value_digest != old_digest:
        raise ValueError("Conflicting tag or digest in values.yaml; start from a coherent release or tag-only branch")
    if tuple(map(int, tag.split("."))) < tuple(map(int, old_tag.split("."))):
        raise ValueError("Downgrades require a manual review")
    old_ref = f"{BUSYBOX}:{old_tag}@{old_digest}"
    new_ref = f"{BUSYBOX}:{tag}@{digest}"
    # Verify both assertions even in the no-op case.
    pinned = f"          value: {old_ref}\n"
    fallback = f"          value: {BUSYBOX}:{old_tag}\n"
    tests = replace(tests, pinned, f"          value: {new_ref}\n", "pinned Helm test")
    tests = replace(tests, fallback, f"          value: {BUSYBOX}:{tag}\n", "tag-only Helm test")
    if old_tag == tag and old_digest == digest:
        return None

    major, minor, patch = map(int, version.split("."))
    new_version = f"{major}.{minor}.{patch + 1}"
    new_image = replace(image[0], f'tag: "{value_tag}"', f'tag: "{tag}"', "test tag")
    new_image = replace(new_image, old_digest, digest, "test digest")
    values = values[:block.start()] + replace(block[0], image[0], new_image, "tests.image") + values[block.end():]
    chart = replace(chart, f'version: "{version}"', f'version: "{new_version}"', "chart version")
    chart = replace(chart, old[0], f"    - name: Helm test\n      image: docker.io/library/{new_ref}",
                    "Artifact Hub Helm test image")
    flag = one(r'^  artifacthub\.io/containsSecurityUpdates: "(true|false)"$', chart, "security flag")
    chart = replace(chart, flag[0], f'  artifacthub.io/containsSecurityUpdates: "{str(security).lower()}"',
                    "security flag")
    changes = one(r"^  artifacthub\.io/changes: \|\n(?:    .+\n)+", chart, "release changelog")
    description = (f"Refresh the BusyBox {tag} multi-platform digest used by Helm and monitoring tests"
                   if old_tag == tag else f"Update BusyBox to {tag} for Helm and monitoring tests")
    kind = "security" if security else ("fixed" if old_tag == tag else "changed")
    chart = replace(chart, changes[0],
                    f"  artifacthub.io/changes: |\n    - kind: {kind}\n      description: {description}\n",
                    "release changelog")
    pages = replace(pages, f"--version {version}</code>", f"--version {new_version}</code>", "Pages install", 2)
    pages = replace(pages, f"Chart <code>{version}</code> is the stable default",
                    f"Chart <code>{new_version}</code> is the stable default", "Pages current release")

    # Only current target examples, never baseline versions, hashes, or
    # historical migration facts. Abort for a stale/changed guide.
    for pattern in (
        "# Upgrade to chart {v} and Paperless-ngx",
        "Chart `{v}` deploys Paperless-ngx",
        "Chart `{v}` pins the official Paperless",
        "The `{v}` values schema",
        "from the `{v}` defaults",
        "| Chart 0.3.x | Chart {v} |",
        "--version {v} ",
    ):
        upgrade = replace(upgrade, pattern.format(v=version), pattern.format(v=new_version), "upgrade guide")
    upgrade = replace(upgrade, f"/tmp/paperless-ngx-{version}.tgz",
                      f"/tmp/paperless-ngx-{new_version}.tgz", "upgrade package", 2)
    testing = replace(testing, f"/tmp/paperless-ngx-{version}-candidate",
                      f"/tmp/paperless-ngx-{new_version}-candidate", "candidate directory", 3)
    testing = replace(testing, f"/paperless-ngx-{version}.tgz",
                      f"/paperless-ngx-{new_version}.tgz", "candidate archive", 2)
    readme = generate_readme(root, chart, values)
    for expected in (f"Chart `{new_version}` deploys", f'| tests.image.digest | string | `"{digest}"`',
                     f'| tests.image.tag | string | `"{tag}"`'):
        if expected not in readme:
            raise ValueError(f"Generated README missing {expected!r}")

    planned = dict(zip(paths, (chart, values, tests, pages, upgrade, testing, readme)))
    # All transformations and documentation generation succeeded. Do not mix
    # with parallel edits; no git/gh operations are performed.
    for name in paths:
        if (root / name).read_text() != original[name]:
            raise ValueError(f"{name} changed during update; retry on a stable working tree")
    for name in paths:
        if planned[name] != original[name]:
            (root / name).write_text(planned[name])
    return new_version


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", choices=[BUSYBOX])
    parser.add_argument("tag", help="reviewed stable x.y.z release")
    parser.add_argument("--security-update", action="store_true", help="classify as a security update")
    parser.add_argument("--resolve-only", action="store_true", help="print validated index digest; write nothing")
    args = parser.parse_args()
    try:
        if not re.fullmatch(VERSION, args.tag):
            raise ValueError("Expected a stable x.y.z release tag")
        digest = resolve(args.tag)
        if args.resolve_only:
            print(digest)
            return
        version = update(ROOT, args.tag, digest, args.security_update)
        print(f"Chart {version}: busybox:{args.tag}@{digest}" if version else "Already up to date")
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
