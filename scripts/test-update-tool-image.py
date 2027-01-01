#!/usr/bin/env python3
"""Offline regression tests for the updater, registry verifier and probe pin."""
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("update_tool_image", ROOT / "scripts/update-tool-image.py")
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)

FILES = (
    "Chart.yaml", "Chart.lock", "values.yaml", "values.schema.json", "README.md",
    "_docs.gotmpl", ".helmignore", ".github/pages/index.html", "UPGRADE-0.4.md",
    "TESTING.md", "tests/helm_test_pod_test.yaml", "scripts/generate-readme.sh",
    "scripts/update-tool-image.py", "scripts/verify-image-digests.sh",
    "scripts/monitoring-e2e.sh",
)
CHART = (ROOT / "Chart.yaml").read_text()
TAG, DIGEST = re.search(
    rf"image: docker.io/library/busybox:({helper.VERSION})@({helper.DIGEST})", CHART
).groups()
VERSION = re.search(r'^version: "([^"]+)"$', CHART, re.M)[1]
NEW_TAG = ".".join(TAG.split(".")[:-1] + [str(int(TAG.split(".")[-1]) + 1)])
NEW_DIGEST = "sha256:" + ("a" if DIGEST != "sha256:" + "a" * 64 else "b") * 64
NEW_VERSION = ".".join(VERSION.split(".")[:-1] + [str(int(VERSION.split(".")[-1]) + 1)])


def registry(tag=TAG, digest=NEW_DIGEST):
    return {"name": tag, "digest": digest, "images": [
        {"os": "linux", "architecture": "amd64", "digest": "sha256:" + "c" * 64},
        {"os": "linux", "architecture": "arm64", "digest": "sha256:" + "d" * 64},
    ]}


class UpdateTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        for name in FILES:
            dest = self.root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, dest)

    def read(self, name):
        return (self.root / name).read_text()

    def change(self, name, before, after):
        self.assertIn(before, self.read(name))
        (self.root / name).write_text(self.read(name).replace(before, after))

    def snapshot(self):
        return {name: (self.root / name).read_bytes() for name in FILES}

    def fake_docs(self, root, chart, values):
        # The real generator is covered by the opt-in integration test.
        tag = re.search(rf'    tag: "({helper.VERSION})"\n    digest: "{helper.DIGEST}"',
                        values[values.index("\ntests:\n"):])[1]
        digest = re.search(rf'    digest: "({helper.DIGEST})"', values[values.index("\ntests:\n"):])[1]
        version = re.search(r'^version: "([^"]+)"$', chart, re.M)[1]
        return (root / "README.md").read_text().replace(VERSION, version).replace(DIGEST, digest).replace(
            f'| tests.image.tag | string | `"{TAG}"`', f'| tests.image.tag | string | `"{tag}"`')

    def test_digest_only_bump_and_idempotence(self):
        before = self.snapshot()
        with patch.object(helper, "generate_readme", side_effect=self.fake_docs) as generator:
            self.assertEqual(helper.update(self.root, TAG, NEW_DIGEST), NEW_VERSION)
            updated = self.snapshot()
            self.assertIsNone(helper.update(self.root, TAG, NEW_DIGEST))
            self.assertEqual(updated, self.snapshot())
            generator.assert_called_once()
        expected_changes = {"Chart.yaml", "values.yaml", "README.md", "TESTING.md",
                            "UPGRADE-0.4.md", ".github/pages/index.html", "tests/helm_test_pod_test.yaml"}
        self.assertEqual({name for name in FILES if before[name] != updated[name]}, expected_changes)
        self.assertIn(f'docker.io/library/busybox:{TAG}@{NEW_DIGEST}', self.read("Chart.yaml"))
        self.assertIn(f'value: busybox:{TAG}@{NEW_DIGEST}', self.read("tests/helm_test_pod_test.yaml"))
        self.assertIn(f'--version {NEW_VERSION}</code>', self.read(".github/pages/index.html"))
        self.assertIn(f'# Upgrade to chart {NEW_VERSION}', self.read("UPGRADE-0.4.md"))
        self.assertIn(f'paperless-ngx-{NEW_VERSION}.tgz', self.read("TESTING.md"))
        self.assertIn('artifacthub.io/containsSecurityUpdates: "false"', self.read("Chart.yaml"))
        self.assertIn("- kind: fixed", self.read("Chart.yaml"))
        # App, dependencies and historical baselines must remain untouched.
        self.assertEqual(re.search(r'^appVersion: .*$', CHART, re.M)[0],
                         re.search(r'^appVersion: .*$', self.read("Chart.yaml"), re.M)[0])
        self.assertEqual(CHART.split("dependencies:")[1], self.read("Chart.yaml").split("dependencies:")[1])
        self.assertEqual(CHART.split("    - name: Helm test")[0].split("  artifacthub.io/images:")[1],
                         self.read("Chart.yaml").split("    - name: Helm test")[0].split("  artifacthub.io/images:")[1])
        for baseline in ("0.3.23", "0.4.0-experimental.1", "0.4.0", "0.4.3"):
            self.assertIn(baseline, self.read("TESTING.md"))
        self.assertEqual(before["scripts/monitoring-e2e.sh"], updated["scripts/monitoring-e2e.sh"])

    def test_tag_only_branch_and_security_classification(self):
        self.change("values.yaml", f'tag: "{TAG}"', f'tag: "{NEW_TAG}"')
        with patch.object(helper, "generate_readme", side_effect=self.fake_docs):
            self.assertEqual(helper.update(self.root, NEW_TAG, NEW_DIGEST, security=True), NEW_VERSION)
        self.assertIn(f'value: busybox:{NEW_TAG}\n', self.read("tests/helm_test_pod_test.yaml"))
        self.assertIn(f'docker.io/library/busybox:{NEW_TAG}@{NEW_DIGEST}', self.read("Chart.yaml"))
        self.assertIn('artifacthub.io/containsSecurityUpdates: "true"', self.read("Chart.yaml"))
        self.assertIn("- kind: security", self.read("Chart.yaml"))

    def test_new_tag_even_when_digest_unchanged(self):
        with patch.object(helper, "generate_readme", side_effect=self.fake_docs):
            self.assertEqual(helper.update(self.root, NEW_TAG, DIGEST), NEW_VERSION)
        self.assertIn(f'value: busybox:{NEW_TAG}@{DIGEST}', self.read("tests/helm_test_pod_test.yaml"))

    def test_current_pin_no_writes_or_generation(self):
        before = self.snapshot()
        with patch.object(helper, "generate_readme") as generator:
            self.assertIsNone(helper.update(self.root, TAG, DIGEST))
            generator.assert_not_called()
        self.assertEqual(before, self.snapshot())

    def test_conflicting_pin_and_stale_documentation_refused(self):
        cases = (
            ("values.yaml", f'digest: "{DIGEST}"', f'digest: "{NEW_DIGEST}"'),
            ("values.yaml", f'tag: "{TAG}"', 'tag: "99.99.99"'),
            ("Chart.yaml", "name: Helm test", "name: Wrong"),
            ("tests/helm_test_pod_test.yaml", f'value: busybox:{TAG}\n', 'value: busybox:99.99.99\n'),
            ("UPGRADE-0.4.md", f'# Upgrade to chart {VERSION}', '# Upgrade to chart 99.99.99'),
            (".github/pages/index.html", f'--version {VERSION}', '--version 99.99.99'),
        )
        for name, old, new in cases:
            with self.subTest(name=name, old=old):
                content = self.read(name)
                try:
                    self.change(name, old, new)
                    before = self.snapshot()
                    with self.assertRaises(ValueError):
                        helper.update(self.root, NEW_TAG, NEW_DIGEST)
                    self.assertEqual(before, self.snapshot())
                finally:
                    (self.root / name).write_text(content)

    def test_generation_failure_leaves_every_file_unchanged(self):
        before = self.snapshot()
        with patch.object(helper, "generate_readme", side_effect=subprocess.CalledProcessError(1, ["helm-docs"])):
            with self.assertRaises(subprocess.CalledProcessError):
                helper.update(self.root, TAG, NEW_DIGEST)
        self.assertEqual(before, self.snapshot())
        with patch.object(helper, "generate_readme", return_value="partial README"):
            with self.assertRaises(ValueError):
                helper.update(self.root, TAG, NEW_DIGEST)
        self.assertEqual(before, self.snapshot())

    def test_registry_validation(self):
        self.assertEqual(helper.validate_registry(registry(), TAG), NEW_DIGEST)
        for mutation in (
            lambda v: v.update(name="wrong"),
            lambda v: v.update(digest="sha256:bad"),
            lambda v: v.update(images=v["images"][:1]),
            lambda v: v["images"][0].update(digest=v["digest"]),
            lambda v: v["images"][1].update(os="windows"),
            lambda v: v["images"][0].pop("digest"),
        ):
            data = registry()
            mutation(data)
            with self.assertRaises(ValueError):
                helper.validate_registry(data, TAG)

    def test_registry_lookup_uses_requested_tag_and_propagates_errors(self):
        with patch.object(helper.subprocess, "check_output", return_value=json.dumps(registry()).encode()) as curl:
            self.assertEqual(helper.resolve(TAG), NEW_DIGEST)
            self.assertTrue(curl.call_args.args[0][-1].endswith(f"/library/busybox/tags/{TAG}"))
        with patch.object(helper.subprocess, "check_output", side_effect=subprocess.CalledProcessError(22, ["curl"])):
            with self.assertRaises(subprocess.CalledProcessError):
                helper.resolve(TAG)
        with patch.object(helper.subprocess, "check_output", return_value=b"not json"):
            with self.assertRaises(ValueError):
                helper.resolve(TAG)

    @unittest.skipUnless(os.environ.get("TOOL_IMAGE_REAL_DOCS") == "1", "requires real helm-docs")
    def test_real_documentation_generation(self):
        self.assertEqual(helper.update(self.root, TAG, NEW_DIGEST), NEW_VERSION)
        self.assertIn(NEW_DIGEST, self.read("README.md"))
        before = self.read("README.md")
        subprocess.run(["bash", str(self.root / "scripts/generate-readme.sh")],
                       env={**os.environ, "ROOT_DIR": str(self.root)}, check=True)
        self.assertEqual(before, self.read("README.md"))

    def test_registry_verifier_reports_metadata_and_same_tag_digest_drift(self):
        # Exercise the actual shell verifier without network or Helm. The
        # fixture follows the checked-in four pinned image references.
        app_version = re.search(r'^appVersion: "([^"]+)"$', CHART, re.M)[1]
        app = re.search(r'image: (ghcr.io/paperless-ngx/paperless-ngx)@(sha256:[0-9a-f]{64})', CHART)
        postgres = re.search(r'image: (docker.io/bitnamilegacy/postgresql)@(sha256:[0-9a-f]{64})', CHART)
        valkey = re.search(r'image: (docker.io/valkey/valkey):([^@]+)@(sha256:[0-9a-f]{64})', CHART)
        pinned = [app[0][7:], postgres[0][7:], valkey[0][7:], f"busybox:{TAG}@{DIGEST}"]
        tagged = [f"{app[1]}:{app_version}", f"{postgres[1]}:17.6.0-debian-12-r4",
                  f"{valkey[1]}:{valkey[2]}", f"busybox:{TAG}"]
        binaries = self.root / "bin"
        binaries.mkdir()
        helm = binaries / "helm"
        helm.write_text("#!/usr/bin/env python3\n"
                        "import sys\n"
                        f"images = {pinned!r} if '--set-string' not in sys.argv else {tagged!r}\n"
                        "for image in images: print('image: ' + image)\n")
        curl = binaries / "curl"
        curl.write_text("""#!/usr/bin/env python3
import json, os, sys
url = sys.argv[-1]
with open(os.environ["CURL_LOG"], "a") as log:
    print(url, file=log)
if "ghcr.io/token?" in url:
    print(json.dumps({"token": "test-token"}))
elif "ghcr.io/v2/" in url:
    with open(sys.argv[sys.argv.index("--dump-header") + 1], "w") as headers:
        print("docker-content-digest: " + os.environ["APP_DIGEST"], file=headers)
elif "/library/busybox/" in url:
    print(os.environ["BUSYBOX_RESPONSE"])
elif "/bitnamilegacy/postgresql/" in url:
    print(json.dumps({"digest": os.environ["POSTGRES_DIGEST"]}))
elif "/valkey/valkey/" in url:
    print(json.dumps({"digest": os.environ["VALKEY_DIGEST"]}))
else:
    sys.exit(22)
""")
        for path in (helm, curl):
            path.chmod(0o755)
        log = self.root / "curl.log"
        env = {**os.environ, "PATH": f"{binaries}:{os.environ['PATH']}",
               "CURL_LOG": str(log), "APP_DIGEST": app[2], "POSTGRES_DIGEST": postgres[2],
               "VALKEY_DIGEST": valkey[3], "BUSYBOX_RESPONSE": json.dumps(registry(TAG, DIGEST))}
        cmd = ["bash", str(self.root / "scripts/verify-image-digests.sh")]
        clean = subprocess.run(cmd, env=env, capture_output=True, text=True)
        self.assertEqual(clean.returncode, 0, clean.stdout + clean.stderr)
        self.assertIn("BusyBox", clean.stdout)
        # A stale/swapped annotation must not prevent the independent live
        # registry checks (including detection of same-tag republishing).
        self.change("Chart.yaml", "name: Helm test", "name: Stale Helm test")
        env["BUSYBOX_RESPONSE"] = json.dumps(registry(TAG, NEW_DIGEST))
        log.write_text("")
        bad = subprocess.run(cmd, env=env, capture_output=True, text=True)
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("Artifact Hub image metadata differs", bad.stderr)
        self.assertIn(f"BusyBox {TAG}: digest mismatch", bad.stderr)
        self.assertIn("ghcr.io/v2/", log.read_text())
        self.assertIn("/bitnamilegacy/postgresql/", log.read_text())
        self.assertIn("/valkey/valkey/", log.read_text())
        self.assertIn("/library/busybox/", log.read_text())

        self.change("Chart.yaml", "name: Stale Helm test", "name: Helm test")
        env["BUSYBOX_RESPONSE"] = json.dumps({"name": TAG, "digest": DIGEST, "images": []})
        invalid = subprocess.run(cmd, env=env, capture_output=True, text=True)
        self.assertNotEqual(invalid.returncode, 0)
        self.assertIn("registry digest lookup failed", invalid.stderr)

    def test_monitoring_uses_candidate_pin_and_rejects_unpinned_or_multiple_images(self):
        shell = r'''
set -euo pipefail
source "$1"
HELM_BIN=helm_stub
CANDIDATE_CHART=/tmp/exact-candidate.tgz
NAMESPACE=test-isolated
helm_stub() {
  [[ "$*" == "template metrics-probe /tmp/exact-candidate.tgz --namespace test-isolated --show-only templates/tests/test-connection.yaml" ]] || return 7
  printf '%s\n' "$RENDERED"
}
kube() {
  if [[ "$1" == apply ]]; then cat; else [[ "$1" == wait ]]; fi
}
create_metrics_probe probe allowed
'''
        candidate = f"busybox:{NEW_TAG}@{NEW_DIGEST}"
        cmd = ["bash", "-c", shell, "test", str(self.root / "scripts/monitoring-e2e.sh")]
        for rendered, success in ((f'  image: "{candidate}"', True),
                                  (f"  image: busybox:{NEW_TAG}", False),
                                  (f"  image: {candidate}\n  image: {candidate}", False)):
            with self.subTest(rendered=rendered):
                result = subprocess.run(cmd, env={**os.environ, "RENDERED": rendered}, capture_output=True, text=True)
                self.assertEqual(result.returncode == 0, success, result.stderr)
                if success:
                    pod = json.loads(result.stdout)
                    self.assertEqual(pod["spec"]["containers"][0]["image"], candidate)
                    self.assertFalse(pod["spec"]["automountServiceAccountToken"])
                else:
                    self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
