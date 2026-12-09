"""Protected-main version policy. Read-only; no release/tag/approval-variable dependency."""
import json
import os
import re
import subprocess
import tomllib
from pathlib import Path

REPOSITORY = 'TimberlAndRE-de/Vorrat'
IMAGE = 'ghcr.io/timberlandre-de/vorrat'
STABLE = r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)'


def stable(value):
    if not isinstance(value, str) or not re.fullmatch(STABLE, value):
        raise ValueError('Expected canonical stable MAJOR.MINOR.PATCH')
    return tuple(map(int, value.split('.')))


def version(root, ref=None):
    if ref is not None and not re.fullmatch(r'[a-f0-9]{40}', ref):
        raise ValueError('Invalid source reference')
    def read(path):
        return subprocess.check_output(['git', 'show', ref + ':' + path], cwd=root, text=True) if ref else (root / path).read_text()
    backend = tomllib.loads(read('backend/pyproject.toml'))['project']['version']
    lock = tomllib.loads(read('backend/uv.lock'))
    locked = next(p['version'] for p in lock['package'] if p['name'] == 'vorrat-backend')
    flutter = re.search(r'^version: (.+)$', read('frontend/pubspec.yaml'), re.M)[1]
    source = re.search(r'__version__ = "([^"]+)"', read('backend/app/__init__.py'))[1]
    docker = re.search(r'^ARG APP_VERSION=(.+)$', read('vorrat/Dockerfile'), re.M)[1]
    if len({backend, locked, flutter, source, docker}) != 1:
        raise ValueError('Application versions do not match')
    stable(backend)
    return backend


def plan(event, environment, actual_version, previous_version, commit, on_main):
    result = {'publish': 'false', 'version': actual_version, 'commit': commit}
    if environment.get('GITHUB_EVENT_NAME') != 'push' or environment.get('GITHUB_REF') != 'refs/heads/main':
        return result | {'reason': 'Build-only event; only main pushes can publish'}
    if environment.get('GITHUB_REPOSITORY') != REPOSITORY or event.get('repository', {}).get('full_name') != REPOSITORY:
        raise ValueError('Wrong repository')
    if event.get('ref') != 'refs/heads/main' or event.get('deleted') or event.get('forced') or not on_main:
        raise ValueError('Expected non-forced main history')
    if not re.fullmatch(r'[a-f0-9]{40}', commit) or event.get('after') != commit or environment.get('GITHUB_SHA') != commit:
        raise ValueError('Push source does not identify this checkout')
    current, previous = stable(actual_version), stable(previous_version)
    if current < previous:
        raise ValueError('Application version must not decrease')
    if current == previous:
        return result | {'reason': 'Unchanged application version; no registry writes'}
    if current <= (1, 3, 0):
        raise ValueError('Historical versions through v1.3.0 are immutable')
    return result | {'publish': 'true', 'reason': 'New stable version on protected main'}


def evaluate(root, environment=None):
    environment = os.environ if environment is None else environment
    event = json.loads(Path(environment['GITHUB_EVENT_PATH']).read_text())
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    previous, on_main = None, False
    if environment.get('GITHUB_EVENT_NAME') == 'push' and environment.get('GITHUB_REF') == 'refs/heads/main':
        before = event.get('before', '')
        if not re.fullmatch(r'[a-f0-9]{40}', before) or before == '0' * 40:
            raise ValueError('Missing previous main commit; refusing publication')
        on_main = all(subprocess.run(['git', 'merge-base', '--is-ancestor', ref, target], cwd=root).returncode == 0
                      for ref, target in ((before, commit), (commit, 'origin/main')))
        previous = version(root, before)
    return plan(event, environment, version(root), previous, commit, on_main)


def main():
    result = evaluate(Path(__file__).resolve().parents[2])
    with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
        for key in ('publish', 'version', 'commit'):
            output.write(f'{key}={result[key]}\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
