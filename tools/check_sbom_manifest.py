#!/usr/bin/env python3
"""Anti-drift check for document/sbom/manifest.json.

The SBOM is built from the hand-written manifest, so it silently goes stale
when a submodule is bumped without updating the manifest (this happened for
LVGL 9.5.0 -> 9.6.0). This check fails CI in that case:

1. Every submodule in .gitmodules must have a manifest component whose
   "paths" contains the submodule path.
2. Every submodule pin (gitlink SHA in HEAD) and manifest version must match
   EXPECTED_PINS below. Bumping a submodule therefore requires updating both
   the manifest and this table in the same commit.
3. Where .gitmodules branch carries a version (refs/tags/Vx.y.z or
   release/vX.Y), the manifest version must agree with it.

Runs without submodule checkout (pins are read from the git index/tree),
so it works in CI as-is. Usage: python3 tools/check_sbom_manifest.py
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = os.path.join(ROOT, "document", "sbom", "manifest.json")

# path -> (pinned commit prefix, manifest version)
EXPECTED_PINS = {
    "bsp/m031": ("edcc774a8cf9", "3.09.000"),
    "bsp/m2354": ("e7f206dfcfd3", "3.00.006"),
    "bsp/m2l31": ("13ebd7c8d055", "3.02.000"),
    "bsp/m3331": ("a524a9da9849", "3.00.002"),
    "bsp/m3351": ("aff7e32c9c6a", "3.00.000"),
    "bsp/m460": ("94a4182a001e", "3.00.005"),
    "bsp/m480": ("983f569b3cb2", "3.07.000"),
    "bsp/m5531": ("6f19ea81fc8f", "3.01.004"),
    "bsp/m55m1": ("32e777f7ccb8", "3.01.004"),
    "bsp/ma35d1": ("50ea002a2404", "1.4"),
    "bsp/ma35h0": ("06592fe0e432", "1.4"),
    "bsp/n9h20": ("4cde57f8f45b", "1.03.000"),
    "bsp/n9h26": ("4fe6a57537da", "1.02.000"),
    "bsp/n9h30": ("f4b216b8a943", "1.08.000"),
    "bsp/n9h31": ("cba0413cc2f8", "1.01.000"),
    "bsp/nuc980": ("47d049832b77", "1.07.000"),
    "lvgl": ("8df3de9c4c5e", "9.6.0"),
    "thirdparty/CherryUSB": ("323ade2f49a1", "1.6.1"),
    "thirdparty/FatFs": ("dbd6192332fb", "0.16-patch2"),
    "thirdparty/FreeRTOS": ("89592801dd8b", "11.3.3"),
    "thirdparty/arm2d": ("3dd16b28b2d8", "1.2.5"),
}


def git(*args):
    return subprocess.check_output(["git", "-C", ROOT, *args], text=True)


def submodules():
    """Return {path: branch-or-None} from .gitmodules."""
    out = git("config", "-f", ".gitmodules", "--get-regexp",
              r"^submodule\..*\.(path|branch)$")
    paths, branches = {}, {}
    for line in out.splitlines():
        key, value = line.split(None, 1)
        name = key[len("submodule."):-len(".path")] \
            if key.endswith(".path") else key[len("submodule."):-len(".branch")]
        if key.endswith(".path"):
            paths[name] = value
        else:
            branches[name] = value
    return {path: branches.get(name) for name, path in paths.items()}


def pins():
    """Return {path: pinned SHA} for gitlinks in HEAD (no checkout needed)."""
    result = {}
    for line in git("ls-tree", "-r", "HEAD").splitlines():
        meta, path = line.split("\t", 1)
        _mode, typ, sha = meta.split()
        if typ == "commit":
            result[path] = sha
    return result


def main():
    errors = []
    with open(MANIFEST) as f:
        manifest = json.load(f)
    by_path = {}
    for comp in manifest.get("components", []):
        for p in comp.get("paths", []):
            by_path[p] = comp

    subs = submodules()
    pin_map = pins()

    for path, branch in sorted(subs.items()):
        comp = by_path.get(path)
        if comp is None:
            errors.append(f"{path}: submodule missing from SBOM manifest")
            continue
        version = comp.get("version", "")

        expected = EXPECTED_PINS.get(path)
        if expected is None:
            errors.append(f"{path}: not in EXPECTED_PINS of "
                          "tools/check_sbom_manifest.py; add pin + version")
        else:
            exp_sha, exp_version = expected
            actual_sha = pin_map.get(path, "")
            if not actual_sha.startswith(exp_sha):
                errors.append(
                    f"{path}: pin {actual_sha[:12]} != expected {exp_sha}; "
                    "submodule bumped without updating SBOM manifest and "
                    "EXPECTED_PINS")
            if version != exp_version:
                errors.append(
                    f"{path}: manifest version {version!r} != expected "
                    f"{exp_version!r}")

        if branch:
            m = re.fullmatch(r"refs/tags/[Vv]?(.+)", branch)
            if m and version.lstrip("vV") != m.group(1).lstrip("vV"):
                errors.append(
                    f"{path}: manifest version {version!r} disagrees with "
                    f".gitmodules branch {branch!r}")
            m = re.fullmatch(r"release/v(\d+\.\d+)", branch)
            if m and not (version == m.group(1)
                          or version.startswith(m.group(1) + ".")):
                errors.append(
                    f"{path}: manifest version {version!r} disagrees with "
                    f".gitmodules branch {branch!r}")

    for path in EXPECTED_PINS:
        if path not in subs:
            errors.append(f"{path}: in EXPECTED_PINS but not a submodule; "
                          "remove stale entry")

    if errors:
        print("SBOM manifest drift check FAILED:")
        for e in errors:
            print(f"  - {e}")
        return 1
    print(f"SBOM manifest OK: {len(subs)} submodules covered, "
          "pins and versions consistent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
