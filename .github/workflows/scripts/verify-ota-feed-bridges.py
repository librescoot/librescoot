#!/usr/bin/env python3
"""Decide whether this release may ship zstd payloads.

Refuse zstd-only firmware until the live legacy feeds are pinned to bridges.
A channel without a published capability anchor stays gzip: its clients
cannot install zstd until they run an image that declares payload.zstd.
"""
import json
import os
import re
import sys
import time
import urllib.request

CHANNELS = ('stable', 'testing', 'nightly')
BASE = 'https://downloads.librescoot.org/releases'


def verify(legacy, v2, bridge, current_tag):
    if not isinstance(bridge, dict) or bridge.get('version') != 1:
        raise ValueError('missing versioned bridge manifest')
    bridges = bridge.get('bridges')
    if not isinstance(bridges, dict) or any(c not in bridges for c in CHANNELS):
        raise ValueError('all three bridge releases must be pinned')
    if not isinstance(legacy, dict) or not isinstance(v2, dict):
        raise ValueError('legacy and v2 latest manifests must be objects')
    tags = {}
    for channel in CHANNELS:
        item = bridges[channel]
        if not isinstance(item, dict) or legacy.get(channel) != item:
            raise ValueError(f'{channel}: legacy latest does not match the verified bridge')
        tag = item.get('tag_name', '')
        if channel == 'stable':
            if tag != 'v1.4.3':
                raise ValueError('stable bridge must be v1.4.3')
        elif not re.fullmatch(rf'{channel}-\d{{8}}T\d{{6}}', tag):
            raise ValueError(f'{channel}: invalid channel bridge tag')
        if not isinstance(v2.get(channel), dict) or not v2[channel].get('tag_name'):
            raise ValueError(f'{channel}: v2 latest is missing')
        for board in ('mdb', 'dbc'):
            expected = f'librescoot-unu-{board}-{tag}.mender'
            candidates = [a for a in item.get('assets', []) if a.get('name') == expected]
            if len(candidates) != 1 or not re.fullmatch(r'[a-f0-9]{64}', candidates[0].get('sha256') or ''):
                raise ValueError(f'{channel}: bridge lacks verified {board} artifact')
        tags[channel] = tag
    if current_tag in tags.values() or current_tag == 'v1.4.3':
        raise ValueError('the bridge itself must remain gzip-compressed')
    return tags


def channel_for(tag):
    if tag.startswith('v'):
        return 'stable'
    for channel in ('testing', 'nightly'):
        if re.fullmatch(rf'{channel}-\d{{8}}T\d{{6}}', tag):
            return channel
    return None


def capability_anchor(bridge, current_tag):
    """Return (anchor tag, None) when zstd is allowed, else (None, reason)."""
    channel = channel_for(current_tag)
    if channel is None:
        return None, f'{current_tag} is not published to a release feed channel'
    anchors = bridge.get('capability_anchors', {})
    if not isinstance(anchors, dict):
        raise ValueError('capability_anchors must be an object')
    item = anchors.get(channel)
    if item is None:
        return None, f'{channel} has no published capability anchor'
    tag = item.get('tag_name', '') if isinstance(item, dict) else ''
    pattern = r'v\d+\.\d+\.\d+' if channel == 'stable' else rf'{channel}-\d{{8}}T\d{{6}}'
    if not re.fullmatch(pattern, tag):
        raise ValueError(f'{channel}: invalid capability anchor tag')
    for board in ('mdb', 'dbc'):
        expected = f'librescoot-unu-{board}-{tag}.mender'
        candidates = [a for a in item.get('assets', []) if a.get('name') == expected]
        if len(candidates) != 1 or not re.fullmatch(r'[a-f0-9]{64}', candidates[0].get('sha256') or ''):
            raise ValueError(f'{channel}: capability anchor lacks verified {board} artifact')
    if current_tag == tag:
        return None, f'{tag} is the {channel} capability anchor and must remain gzip-compressed'
    return tag, None


def fetch(path):
    request = urllib.request.Request(f'{BASE}/{path}?build-check={time.time_ns()}',
        headers={'Cache-Control': 'no-cache', 'User-Agent': 'librescoot-firmware-release'})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def main():
    tag = os.environ.get('CURRENT_TAG', '')
    if not tag:
        raise ValueError('CURRENT_TAG is required')
    bridge = fetch('v2/bridge.json')
    tags = verify(fetch('latest.json'), fetch('v2/latest.json'), bridge, tag)
    print('Legacy feeds pinned to bridge releases:', tags)
    anchor, reason = capability_anchor(bridge, tag)
    if anchor:
        print(f'Capability anchor {anchor} is published; recompressing {tag} to zstd')
    else:
        print(f'Keeping gzip payloads: {reason}')
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
            output.write(f'zstd={"true" if anchor else "false"}\n')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f'OTA bridge verification failed: {error}', file=sys.stderr)
        sys.exit(1)
