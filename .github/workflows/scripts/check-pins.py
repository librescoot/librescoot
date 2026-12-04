#!/usr/bin/env python3
"""Check the source pins in stable.env and nightly.env.

Every SRCREV pin is empty or a full commit hash, and a pin commented with a
bare release tag names the commit that tag points to. The build passes such a
tag to the recipe as the version, so a wrong comment mislabels the firmware.
"""
import argparse
import re
import subprocess
import sys

ASSIGNMENT = re.compile(r'^([A-Z]+(?:_[A-Za-z0-9]+)+)="([^"]*)"\s*(?:#\s*(.*?)\s*)?$')
COMMIT = re.compile(r'[0-9a-f]{40}')
REF = re.compile(r'[A-Za-z0-9._/-]+')
RELEASE_TAG = re.compile(r'v\d+\.\d+\.\d+')
# Pins whose repository is not librescoot/<name with dashes>.
REPOSITORIES = {
    'SRCREV_linux_imx_led': 'librescoot/kernel-module-imx-pwm-led',
    'SRCREV_radio_gaga': 'rescoot/radio-gaga',
}


def repository(name):
    if name in REPOSITORIES:
        return REPOSITORIES[name]
    if name.startswith('SRCREV_'):
        return 'librescoot/' + name[len('SRCREV_'):].replace('_', '-')
    if name == 'LAYER_VERSION_meta_librescoot':
        return 'librescoot/meta-librescoot'
    return None


def parse(text):
    """Return (pins, errors); a pin is (line number, name, value, comment)."""
    pins, errors = [], []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        match = ASSIGNMENT.match(line)
        if not match:
            errors.append(f'{number}: not a NAME="value" assignment: {line}')
            continue
        name, value, comment = match.groups()
        if name.startswith('SRCREV_') and value and not COMMIT.fullmatch(value):
            errors.append(f'{number}: {name} must be empty or a 40 character commit hash')
        elif name.startswith('LAYER_VERSION_') and value and not REF.fullmatch(value):
            errors.append(f'{number}: {name} is not a commit, branch or tag name')
        else:
            pins.append((number, name, value, comment or ''))
    return pins, errors


def tag_commit(repo, tag):
    """Commit a tag points to on GitHub, or None when the tag does not exist."""
    out = subprocess.run(
        ['git', 'ls-remote', f'https://github.com/{repo}', f'refs/tags/{tag}', f'refs/tags/{tag}^{{}}'],
        check=True, capture_output=True, text=True, timeout=60).stdout
    refs = {ref: sha for sha, ref in (line.split('\t') for line in out.splitlines())}
    # An annotated tag lists its own object and, peeled, the commit.
    return refs.get(f'refs/tags/{tag}^{{}}') or refs.get(f'refs/tags/{tag}')


def tag_errors(pins, resolve=tag_commit):
    errors = []
    for number, name, value, comment in pins:
        repo = repository(name)
        if not (repo and COMMIT.fullmatch(value) and RELEASE_TAG.fullmatch(comment)):
            continue
        actual = resolve(repo, comment)
        if actual is None:
            errors.append(f'{number}: {name} is commented {comment}, which is not a tag in {repo}')
        elif actual != value:
            errors.append(f'{number}: {name} is commented {comment}, but {repo} {comment} is {actual}')
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', nargs='+')
    parser.add_argument('--offline', action='store_true', help='skip resolving tags on GitHub')
    args = parser.parse_args()
    failed = False
    for path in args.files:
        with open(path) as f:
            pins, errors = parse(f.read())
        if not args.offline:
            errors += tag_errors(pins)
        for error in errors:
            print(f'{path}:{error}', file=sys.stderr)
        failed = failed or bool(errors)
        print(f'{path}: {len(pins)} assignments, {len(errors)} problems')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
