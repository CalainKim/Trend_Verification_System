"""Export, verify and install the reviewed monitor DB snapshots, without credentials."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
FILES = ROOT / 'data/monitor-bundle-files.json'
RELEASE = ROOT / 'data/monitor-bundles.json'
SECRET = re.compile(rb'(?:sk-(?:proj-)?[A-Za-z0-9_-]{32,}|AIza[A-Za-z0-9_-]{30,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})')


def fingerprint(path):
    digest = hashlib.sha256()
    tail = b''
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            if SECRET.search(tail + chunk):
                raise ValueError('Credential-like content found; publication stopped: ' + str(path.name))
            digest.update(chunk)
            tail = chunk[-256:]
    return digest.hexdigest()


def destination(root, relative):
    root = Path(root).resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or path == root or '\\' in relative or ':' in relative:
        raise ValueError('Unsafe bundle path')
    return path


def export(group, output, shared_root=None):
    rules = json.loads(FILES.read_text(encoding='utf8'))[group]
    output = Path(output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    manifest = dict(format=1, group=group, files=[])
    with TemporaryDirectory(dir=output.parent) as temp:
        staging = Path(temp)
        for entry in rules:
            relative = entry['path']
            source = destination(shared_root if shared_root and entry.get('legacyShared') else ROOT, relative)
            target = destination(staging, relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            info = dict(path=relative)
            if source.suffix in ('.sqlite', '.sqlite3', '.db'):
                with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as src, closing(sqlite3.connect(target)) as dst:
                    src.backup(dst)
                    if dst.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                        raise ValueError('Invalid SQLite snapshot: ' + relative)
                    info['tables'] = {name: dst.execute('SELECT count(*) FROM "'+name.replace('"','""')+'"').fetchone()[0]
                                      for (name,) in dst.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            else:
                shutil.copyfile(source, target)
            info.update(size=target.stat().st_size, sha256=fingerprint(target))
            manifest['files'].append(info)
            print('verified', relative, flush=True)
        with ZipFile(output, 'w', ZIP_DEFLATED, compresslevel=3) as archive:
            archive.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))
            for info in manifest['files']:
                archive.write(staging / info['path'], info['path'])
    result = dict(name=output.name, size=output.stat().st_size, sha256=fingerprint(output), files=len(rules))
    output.with_suffix('.manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf8')
    output.with_suffix('.sha256').write_text(result['sha256'] + '  ' + output.name + '\n', encoding='ascii')
    print(json.dumps(result))
    return result


def install(archive_path, root=ROOT, force=False, expected_sha=None):
    archive_path, root = Path(archive_path), Path(root).resolve()
    if expected_sha and fingerprint(archive_path) != expected_sha:
        raise ValueError('Bundle SHA-256 mismatch')
    allowed = {e['path'] for group in json.loads(FILES.read_text(encoding='utf8')).values() for e in group}
    root.mkdir(parents=True, exist_ok=True)
    with ZipFile(archive_path) as archive, TemporaryDirectory(dir=root) as temp:
        manifest = json.loads(archive.read('manifest.json'))
        entries = manifest['files']
        names = [e['path'] for e in entries]
        if len(names) != len(set(names)) or not set(names) <= allowed:
            raise ValueError('Unexpected or duplicate data file')
        if sorted(archive.namelist()) != sorted(['manifest.json', *names]):
            raise ValueError('Unexpected archive entry')
        for entry in entries:
            relative = entry['path']
            dest = destination(root, relative)
            if dest.exists() and not force:
                raise FileExistsError('Existing data is preserved; use --force only for an intentional restore: ' + relative)
            pending = destination(temp, relative)
            pending.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(relative) as src, pending.open('wb') as dst:
                shutil.copyfileobj(src, dst)
            if pending.stat().st_size != entry['size'] or fingerprint(pending) != entry['sha256']:
                raise ValueError('Data verification failed: ' + relative)
        # No files are applied until every member passes validation.
        for entry in entries:
            dest = destination(root, entry['path'])
            dest.parent.mkdir(parents=True, exist_ok=True)
            (Path(temp) / entry['path']).replace(dest)
    print('Installed', len(entries), 'verified files into', root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    out = sub.add_parser('export')
    out.add_argument('group', choices=('runtime', 'archive'))
    out.add_argument('output', type=Path)
    out.add_argument('--shared-root', type=Path, help='Only for exporting the original split local workspace')
    ins = sub.add_parser('install')
    ins.add_argument('archive', type=Path, nargs='?')
    ins.add_argument('--download', choices=('runtime', 'archive'))
    ins.add_argument('--root', type=Path, default=ROOT)
    ins.add_argument('--force', action='store_true')
    args = parser.parse_args()
    if args.command == 'export':
        export(args.group, args.output, args.shared_root)
    elif args.download:
        spec = json.loads(RELEASE.read_text(encoding='utf8'))[args.download]
        with TemporaryDirectory() as temp:
            path = Path(temp) / spec['name']
            with urlopen(spec['url'], timeout=120) as src, path.open('wb') as dst:
                shutil.copyfileobj(src, dst)
            install(path, args.root, args.force, spec['sha256'])
    elif args.archive:
        install(args.archive, args.root, args.force)
    else:
        parser.error('Specify a local ZIP or --download runtime/archive')


if __name__ == '__main__':
    main()
