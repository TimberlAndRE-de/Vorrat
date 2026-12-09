"""Fail-closed release policy shared by CI and publishing. No registry writes."""
import json
import os
import re
import subprocess
import tomllib
from pathlib import Path

REPOSITORY = "TimberlAndRE-de/Vorrat"
IMAGE = "ghcr.io/timberlandre-de/vorrat"


def version(root):
    backend = tomllib.loads((root / 'backend/pyproject.toml').read_text())['project']['version']
    lock = tomllib.loads((root / 'backend/uv.lock').read_text())
    locked = next(p['version'] for p in lock['package'] if p['name'] == 'vorrat-backend')
    flutter = re.search(r'^version: (.+)$', (root / 'frontend/pubspec.yaml').read_text(), re.M)[1]
    source = re.search(r'__version__ = "([^"]+)"', (root / 'backend/app/__init__.py').read_text())[1]
    docker = re.search(r'^ARG APP_VERSION=(.+)$', (root / 'vorrat/Dockerfile').read_text(), re.M)[1]
    if len({backend, locked, flutter, source, docker}) != 1:
        raise ValueError('Application versions do not match')
    return backend


def approve(event, environment, actual_version, commit, on_main):
    release = event.get('release', {})
    tag = release.get('tag_name', '')
    if environment.get('GITHUB_EVENT_NAME') != 'release' or event.get('action') != 'published':
        raise ValueError('Only a published release may publish images')
    if environment.get('GITHUB_REPOSITORY') != REPOSITORY or event.get('repository', {}).get('full_name') != REPOSITORY:
        raise ValueError('Wrong repository')
    if release.get('draft', True) or release.get('prerelease', True) or release.get('target_commitish') != 'main' or not on_main:
        raise ValueError('Only stable releases targeting main are allowed')
    if not re.fullmatch(r'v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)', tag):
        raise ValueError('Expected stable vMAJOR.MINOR.PATCH')
    if tuple(map(int, tag[1:].split('.'))) < (1, 3, 0) or tag[1:] != actual_version:
        raise ValueError('Development version or mismatched release tag')
    if not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise ValueError('Invalid release commit')
    if environment.get('APPROVED_RELEASE_TAG') != tag or environment.get('APPROVED_RELEASE_SHA') != commit:
        raise ValueError('Explicit per-tag and per-commit approval is required')
    if environment.get('GITHUB_REF') != 'refs/tags/' + tag:
        raise ValueError('Not running from the release tag')
    return tag


def main():
    root = Path(__file__).resolve().parents[2]
    event = json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_text())
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    tag = event.get('release', {}).get('tag_name', '')
    # Validate the tag text before passing it to Git (no option/ref injection).
    if not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', tag):
        raise SystemExit('Invalid release tag')
    tagged = subprocess.check_output(['git', 'rev-parse', '--verify', f'refs/tags/{tag}^{{commit}}'], text=True).strip()
    on_main = subprocess.run(['git', 'merge-base', '--is-ancestor', commit, 'origin/main']).returncode == 0
    if tagged != commit:
        raise SystemExit('Tag does not identify this checkout')
    approved = approve(event, os.environ, version(root), commit, on_main)
    with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
        output.write(f'tag={approved}\nversion={approved[1:]}\ncommit={commit}\n')
    print(f'Approved stable release {approved} at {commit}; no image published')


if __name__ == '__main__':
    main()
