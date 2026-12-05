#!/usr/bin/env python3
"""Measure immutable Git snapshots; never read untracked or working-tree files."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from collections import Counter
from pathlib import PurePosixPath

CODE = set('.py .ts .tsx .js .jsx .css .scss .html .sh .ps1 .bat .sql .mjs .cjs .pyi .mts .cts .vue .svelte .rs .go .java .c .h .cpp .hpp .rb .php .lua .pl .kt .cs .swift .toml .yaml .yml'.split())
BASE_CODE = CODE - {'.toml', '.yaml', '.yml'}


def git(*args: str) -> bytes:
    return subprocess.check_output(['git', *args])


def category(path: str) -> str:
    p = PurePosixPath(path)
    parts = p.parts
    if p.name in {'package-lock.json', 'pnpm-lock.yaml', 'yarn.lock', 'uv.lock', 'poetry.lock'}:
        return 'lock'
    if parts[0] in {'docs', '_evidence', 'design-demos', 'assets'} and p.suffix.lower() not in BASE_CODE:
        return 'reference'
    if p.suffix.lower() in BASE_CODE:
        if parts[0] == 'tests' or (parts[0] == 'frontend' and (
            'e2e' in parts or 'fixtures' in parts or '.test.' in p.name or '.spec.' in p.name
            or p.name.startswith('playwright.')
        )):
            return 'test'
        if parts[0] == 'src' or (parts[0] == 'frontend' and parts[1:2] in {('src',), ('public',)}):
            return 'production'
        return 'support_code'
    if p.suffix.lower() in CODE or p.suffix.lower() in {'.json', '.jsonl', '.ini', '.cfg', '.csv', '.tsv', '.xml', '.j2', '.jinja', '.jinja2'} or parts[0] in {'config', 'roles', 'templates', 'infra', '.github'}:
        return 'declarative_or_data'
    return 'other'


def inventory(ref: str) -> dict:
    commit = git('rev-parse', '--verify', f'{ref}^{{commit}}').decode().strip()
    entries = git('ls-tree', '-r', '-z', '--full-tree', commit).split(b'\0')
    totals: dict[str, Counter] = {}
    rows = []
    with subprocess.Popen(['git', 'cat-file', '--batch'], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        assert proc.stdin is not None and proc.stdout is not None
        for entry in entries:
            if not entry:
                continue
            meta, raw_path = entry.split(b'\t', 1)
            mode, kind, sha = meta.split()
            path = raw_path.decode('utf-8', errors='surrogateescape')
            if kind != b'blob' or mode == b'120000':
                raise ValueError(f'Unclassified nonregular Git entry: {path} ({mode!r}, {kind!r})')
            proc.stdin.write(sha + b'\n')
            proc.stdin.flush()
            actual, typ, size = proc.stdout.readline().split()
            if actual != sha or typ != b'blob':
                raise ValueError(f'Unexpected object for {path}')
            data = proc.stdout.read(int(size))
            if len(data) != int(size) or proc.stdout.read(1) != b'\n':
                raise ValueError(f'Incomplete object for {path}')
            group = category(path)
            try:
                decoded = data.decode('utf-8-sig')
                if '\x00' in decoded:
                    raise UnicodeError('NUL in blob')
            except UnicodeError:
                if group in {'production', 'test', 'support_code'}:
                    raise ValueError(f'Non-UTF-8 source needs explicit classification: {path}')
                lines = nonblank = None
            else:
                lines = data.count(b'\n') + int(bool(data) and not data.endswith(b'\n'))
                nonblank = sum(bool(line.strip()) for line in decoded.split('\n'))
            stats = {'files': 1, 'bytes': len(data), 'physical_lines': lines or 0, 'nonblank_lines': nonblank or 0, 'binary_files': int(lines is None)}
            totals.setdefault(group, Counter()).update(stats)
            rows.append({'path': path, 'group': group, 'sha': sha.decode(), **stats})
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError('git cat-file failed')
    combined = sum((totals.get(group, Counter()) for group in ('production', 'test', 'support_code')), Counter())
    return {'schema': 1, 'commit': commit, 'classification_sha256': hashlib.sha256(json.dumps(sorted((r['path'], r['group']) for r in rows)).encode()).hexdigest(), 'groups': dict(totals), 'combined_code': dict(combined), 'files': rows}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ref', nargs='?', default='HEAD')
    parser.add_argument('--summary', action='store_true')
    args = parser.parse_args()
    result = inventory(args.ref)
    if args.summary:
        del result['files']
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
