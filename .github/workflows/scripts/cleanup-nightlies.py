#!/usr/bin/env python3
"""Keep the qualified Nightly bridge and capability anchor when pruning old prereleases."""
import json
import os
import re
import subprocess
import sys
from urllib.parse import quote

# Release targets are commit SHAs, so the tag is what marks a scheduled Nightly.
NIGHTLY_TAG = re.compile(r"^nightly-\d{8}T\d{6}$")


def validate_retained(release, tag, role, variable):
    if not NIGHTLY_TAG.fullmatch(tag or ""):
        raise ValueError(f"{variable} must name the qualified Nightly {role}")
    if (not isinstance(release, dict) or release.get("tag_name") != tag or
            release.get("draft") is not False or release.get("prerelease") is not True):
        raise ValueError(f"Nightly {role} pin does not resolve to a published prerelease")
    assets = release.get("assets")
    if not isinstance(assets, list):
        raise ValueError(f"Nightly {role} has no assets")
    for board in ("mdb", "dbc"):
        name = f"librescoot-unu-{board}-{tag}.mender"
        matches = [a for a in assets if isinstance(a, dict) and a.get("name") == name]
        if (len(matches) != 1 or not isinstance(matches[0].get("digest"), str) or
                not re.fullmatch(r"sha256:[0-9a-f]{64}", matches[0]["digest"]) or
                not isinstance(matches[0].get("size"), int) or matches[0]["size"] <= 0):
            raise ValueError(f"Nightly {role} is missing a digested {board} image")


def plan(releases, bridge, bridge_tag, keep_latest=30, anchor=None, anchor_tag=""):
    validate_retained(bridge, bridge_tag, "bridge", "OTA_NIGHTLY_BRIDGE_TAG")
    retained = {bridge_tag}
    # The capability anchor is optional, but once pinned it must outlive the window.
    if anchor_tag:
        validate_retained(anchor, anchor_tag, "capability anchor", "OTA_NIGHTLY_CAPABILITY_TAG")
        retained.add(anchor_tag)
    if not isinstance(releases, list) or keep_latest < 0:
        raise ValueError("invalid release list or retention count")
    candidates = []
    seen = set()
    for release in releases:
        if not isinstance(release, dict):
            raise ValueError("invalid release entry")
        tag = release.get("tag_name")
        if (release.get("draft") is False and release.get("prerelease") is True and
                isinstance(tag, str) and NIGHTLY_TAG.fullmatch(tag)):
            if tag in seen:
                raise ValueError("duplicate Nightly tag")
            seen.add(tag)
            candidates.append(tag)
    return [tag for tag in candidates[keep_latest:] if tag not in retained]


def gh(*args):
    return subprocess.run(["gh", *args], check=True, text=True, capture_output=True).stdout


def fetch_releases(repo):
    releases = []
    page = 1
    while True:
        batch = json.loads(gh("api", f"repos/{repo}/releases?per_page=100&page={page}"))
        releases.extend(batch)
        if len(batch) < 100:
            return releases
        page += 1


def main():
    dry_run = sys.argv[1:] == ["--dry-run"]
    repo = os.environ["GITHUB_REPOSITORY"]
    bridge_tag = os.environ.get("OTA_NIGHTLY_BRIDGE_TAG", "")
    if not NIGHTLY_TAG.fullmatch(bridge_tag):
        raise ValueError("OTA_NIGHTLY_BRIDGE_TAG must name the qualified Nightly bridge")
    bridge = json.loads(gh("api", f"repos/{repo}/releases/tags/{quote(bridge_tag, safe='')}"))
    anchor_tag = os.environ.get("OTA_NIGHTLY_CAPABILITY_TAG", "")
    anchor = None
    if anchor_tag:
        if not NIGHTLY_TAG.fullmatch(anchor_tag):
            raise ValueError("OTA_NIGHTLY_CAPABILITY_TAG must name the qualified Nightly capability anchor")
        anchor = json.loads(gh("api", f"repos/{repo}/releases/tags/{quote(anchor_tag, safe='')}"))
    deletions = plan(fetch_releases(repo), bridge, bridge_tag, anchor=anchor, anchor_tag=anchor_tag)
    kept = " and ".join(filter(None, (bridge_tag, anchor_tag)))
    print(f"Keeping {kept}; deleting {len(deletions)} old Nightly releases", flush=True)
    for tag in deletions:
        if dry_run:
            print(f"would delete {tag}")
            continue
        subprocess.run(["gh", "release", "delete", tag, "--repo", repo, "--yes", "--cleanup-tag"], check=True)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Nightly cleanup refused: {error}", file=sys.stderr)
        sys.exit(1)
