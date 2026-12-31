"""Every toolchain version stated in this repository matches toolchain.json."""
import json
from pathlib import Path
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOLCHAIN = json.loads((ROOT / "toolchain.json").read_text())
MINIMUM, PIN = TOOLCHAIN["minimum"], TOOLCHAIN["pin"]
STATED = re.compile(r"\b(Python|Node|npm|Bun|Deno) (?:v?(\d+(?:\.\d+)*)(?:\+| or (?:later|newer))|>= ?v?(\d+(?:\.\d+)*))")
SETUP = re.compile(r"^ +(python|node|bun|go)-version: (.*)$", re.MULTILINE)
JOB = re.compile(r"^  [\w-]+:\n(?:(?:    .*)?\n)+", re.MULTILINE)
VERSION = r"(\d+(?:\.\d+)+)"
MAJOR, MINOR, _ = MINIMUM["node"].split(".")

# (file, pattern with one group, expected values). The file must hold exactly these values.
LOCATIONS = [
    ("workshop/app/package.json", rf'"node": ">={VERSION}"', {MINIMUM["node"]}),
    ("workshop/workshop.mjs", r"major < (\d+) ", {MAJOR}),
    ("workshop/workshop.mjs", r"major === (\d+) ", {MAJOR}),
    ("workshop/workshop.mjs", r"minor < (\d+)\)", {MINOR}),
    (".github/workflows/verify.yml", r"JAVA_HOME_(\d+)_X64", {PIN["java"]}),
    (".github/workflows/verify.yml", rf"/v{VERSION}/tla2tools", {PIN["tlc"]}),
    (".github/workflows/verify.yml", rf"ubuntu-{VERSION}", {PIN["ubuntu-runner"]}),
    ("tools/workshop/Dockerfile", rf"dist/v{VERSION}/", {PIN["node-release"]}),
    ("tools/workshop/Dockerfile.arm64", rf"dist/v{VERSION}/", {PIN["node-release"]}),
    ("tools/environment", rf'v{VERSION} 147|node="{VERSION}"', {PIN["node-release"]}),
    ("tools/environment", rf'ubuntu="{VERSION}"|"ubuntu", "{VERSION}"', {PIN["ubuntu-release"]}),
    ("tools/environment", r"version_info < \((.*?)\)", {MINIMUM["python"].replace(".", ", ")}),
    ("tools/rebuild", rf'baseline != "{VERSION}"', {PIN["ubuntu-release"]}),
    *((name, rf"Ubuntu {VERSION}", {PIN["ubuntu-release"]}) for name in (
        "ENVIRONMENT.md", "REBUILD.md", "WORKSHOP-LINUX-RELEASE.md", "tools/rebuild_workshop.md",
        "tools/workshop-linux-README.md", "tools/workshop-linux-arm64-README.md")),
    ("tools/installer", rf'== "v{VERSION}"', {PIN["node-release"]}),
    ("tools/rebuild_workshop.py", rf'^NODE_VERSION = "v{VERSION}"', {PIN["node-release"]}),
    ("tools/rebuild_workshop.py", rf'^PNPM_VERSION = "{VERSION}"', {PIN["pnpm"]}),
    ("tools/workshop.patch", rf"pnpm@{VERSION}", {PIN["pnpm"]}),
    ("tools/workshop-mac", rf'^NODE = "node-v{VERSION}', {PIN["node-release"]}),
    ("tools/workshop-release", rf"Node {VERSION}", {PIN["node-release"]}),
    ("tests/workshop/package.mjs", rf"'v{VERSION}'", {PIN["node-release"]}),
    ("tools/gatekeeper-release", rf'^GO = "go{VERSION}"', {PIN["go"]}),
    ("tools/gatekeeper-release", r'^PUBLISHED_GO = \{"0\.1\.0": "go(.*?)", "0\.1\.1": "go\1"\}$', {PIN["go-published"]}),
    ("GATEKEEPER-RELEASE.md", rf"[Gg]o ?`?{VERSION}", {PIN["go"], PIN["go-published"]}),
    ("GATE.md", rf"[Gg]o ?{VERSION}", {PIN["go-published"]}),
    ("tools/gate-rehearsal", rf'^GO = "go{VERSION}\.linux', {PIN["go-published"]}),
    ("WORKSHOP-RELEASE.md", rf"native Python {VERSION}", {PIN["python-release"]}),
    ("WORKSHOP-RELEASE.md", rf"npm {VERSION}", {PIN["npm-release"]}),
    ("WORKSHOP.md", rf"native Python {VERSION}", {PIN["python-release"]}),
    ("WORKSHOP.md", rf"TLC {VERSION}", {PIN["tlc"]}),
    *((name, rf"macOS {VERSION}", {PIN["macos-release"]}) for name in ("WORKSHOP-RELEASE.md", "WORKSHOP.md")),
    *((name, rf"(?:Node |node-v){VERSION}", {PIN["node-release"]}) for name in (
        "ENVIRONMENT.md", "INSTALLER.md", "REBUILD.md", "WORKSHOP-RELEASE.md", "WORKSHOP.md", "tools/rebuild_workshop.md",
        "tools/workshop/README.md", "tools/workshop-linux-README.md", "tools/workshop-linux-arm64-README.md")),
]


def tracked(*paths):
    names = subprocess.check_output(["git", "ls-files", "-z", *paths], cwd=ROOT, text=True).split("\0")
    return [name for name in names if name]


class Toolchain(unittest.TestCase):
    def test_listed_locations_match(self):
        for name, pattern, expected in LOCATIONS:
            with self.subTest(file=name, pattern=pattern):
                found = {next(filter(None, match.groups())) for match in
                         re.finditer(pattern, (ROOT / name).read_text(), re.MULTILINE)}
                self.assertEqual(found, expected, "Update LOCATIONS when a declaration moves.")

    def test_release_images_share_one_base(self):
        first, second = ((ROOT / "tools/workshop" / name).read_text().splitlines() for name in ("Dockerfile", "Dockerfile.arm64"))
        self.assertRegex(first[0], r"^FROM ubuntu@sha256:[0-9a-f]{64}$")
        self.assertEqual([line for line in first if "nodejs.org" not in line],
                         [line for line in second if "nodejs.org" not in line])

    def test_release_image_never_unpacks_with_gnu_tar(self):
        """GNU tar in Ubuntu 26.04 fails under x86-64 emulation on an Apple silicon Mac."""
        for name in ("tools/workshop/Dockerfile", "tools/workshop/Dockerfile.arm64", "GATEKEEPER-RELEASE.md",
                     "tools/gate-rehearsal", "tools/workshop-rehearsal"):
            with self.subTest(file=name):
                text = (ROOT / name).read_text()
                self.assertIn("bsdtar", text)
                self.assertNotRegex(text, r"(?m)(^|RUN|&&|;)\s*tar -x")

    def test_app_lock_repeats_the_minimum(self):
        lock = json.loads((ROOT / "workshop/app/package-lock.json").read_text())
        self.assertEqual(lock["packages"][""]["engines"], {"node": ">=" + MINIMUM["node"]})

    def test_stated_minimums_match(self):
        """Matt, 2026-12-31: "one number everywhere"."""
        stated = 0
        for name in tracked():
            if (ROOT / name).is_symlink() or not (ROOT / name).is_file():
                continue
            try:
                text = (ROOT / name).read_text()
            except UnicodeDecodeError:
                continue
            for tool, later, bounded in STATED.findall(text):
                stated += 1
                with self.subTest(file=name, tool=tool):
                    self.assertEqual(later or bounded, MINIMUM[tool.lower()])
        self.assertGreater(stated, 0)

    def test_workflows_pin_every_runtime_they_use(self):
        for name in tracked(".github/workflows"):
            text = (ROOT / name).read_text()
            for tool, value in SETUP.findall(text):
                with self.subTest(file=name, tool=tool):
                    self.assertEqual(value, f'"{MINIMUM[tool]}"')
            for tool in ("python", "node"):
                with self.subTest(file=name, tool=tool, check="each setup action names a version"):
                    self.assertEqual(text.count(f"/setup-{tool}@"), len(re.findall(rf"^ +{tool}-version: ", text, re.MULTILINE)))
            for job in JOB.findall(text.partition("\njobs:\n")[2]):
                for command, action in (("python3", "setup-python"), ("node|npm", "setup-node")):
                    if re.search(rf"(?:run: |^ {{10}})(?:{command}) ", job, re.MULTILINE):
                        with self.subTest(file=name, action=action):
                            self.assertIn(f"/{action}@", job)


if __name__ == "__main__":
    unittest.main()
