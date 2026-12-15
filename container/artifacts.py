#!/usr/bin/env python3
"""Identical host and container path from release ingredients to a Gradle checkout."""
import gzip
from hashlib import file_digest, sha256
import json
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import tomllib


def checksum(path):
    with path.open('rb') as source:
        return file_digest(source, 'sha256').hexdigest()


def build(*args):
    subprocess.run(['bash', 'scripts/spatial-build.sh', *args], check=True)


def producer_digest():
    # Protect binary/native ABI, generated catalogues and tool locks without invalidating
    # the overlay for an ordinary Kotlin UI edit. Gitlinks contribute their pinned SHA.
    config = tomllib.loads(Path('spatial-build.toml').read_text())
    paths = config['producer_inputs']
    if not paths:
        raise SystemExit('Declare the producer inputs in spatial-build.toml')
    changed = subprocess.check_output(['git', 'status', '--porcelain', '--ignore-submodules=dirty',
                                       '--untracked-files=normal', '--', *paths], text=True)
    if changed:
        raise SystemExit(f'Commit the producer inputs before preparing a release:\n{changed}')
    tree = subprocess.check_output(['git', 'ls-files', '--stage', '-z', '--', *paths])
    if not tree:
        raise SystemExit('No tracked producer inputs')
    digest = sha256(tree)
    for asset in config.get('asset', []):
        digest.update(asset['name'].encode() + b'\0' + bytes.fromhex(asset['sha256']))
    return digest.hexdigest()


def prepare(output, project):
    with tempfile.TemporaryDirectory(dir=output) as stage:
        items = Path(stage) / 'overlay'
        fingerprint = producer_digest()
        commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
        build('prepare', items)
        if fingerprint != producer_digest():
            raise SystemExit('Producer inputs changed during the build')
        name = 'prebuilt.tar.gz'
        # A fresh checkout has different owners and mtimes. Neither is an input.
        with gzip.GzipFile(Path(stage) / name, 'wb', compresslevel=3, mtime=0) as stream, \
                tarfile.open(fileobj=stream, mode='w|') as archive:
            for path in sorted(items.rglob('*')):
                metadata = path.lstat()
                if stat.S_ISLNK(metadata.st_mode):
                    raise SystemExit(f'Prebuilt inputs must be portable: {path}')
                if stat.S_ISREG(metadata.st_mode):
                    info = tarfile.TarInfo(path.relative_to(items).as_posix())
                    info.size = metadata.st_size
                    info.mode = 0o755 if metadata.st_mode & 0o111 else 0o644
                    with path.open('rb') as source:
                        archive.addfile(info, source)
        (Path(stage) / name).replace(output / name)
        record = dict(project=project, sourceCommit=commit, inputs=fingerprint, sha256=checksum(output / name))
        (output / 'prebuilt.json').write_text(json.dumps(record, indent=2) + '\n')
        print(f'{name}  {record["sha256"]}')


def snapshot(output, project, source):
    record = json.loads((source / 'prebuilt.json').read_text())
    bundle = source / 'prebuilt.tar.gz'
    if record['inputs'] != producer_digest():
        raise SystemExit('The prebuilt components do not match the current producer inputs. Rebuild with sbk prepare.')
    if record['project'] != project or record['sha256'] != checksum(bundle):
        raise SystemExit('Prebuilt project or SHA-256 mismatch')
    with tempfile.TemporaryDirectory(dir=output) as stage:
        overlay = Path(stage) / 'overlay'
        with tarfile.open(bundle) as archive:
            for member in archive:
                if not member.isfile():
                    raise SystemExit(f'Unexpected archive entry {member.name}')
                archive.extract(member, overlay, filter='data')
        tree = Path(stage) / 'snapshot'
        build('snapshot', overlay, tree)
        (tree / 'gradlew').chmod(0o755)
        for item in tree.rglob('*'):
            if item.is_symlink() or item.name in {'.git', '.gradle', 'local.properties', '.env', 'build'}:
                raise SystemExit(f'Unexpected snapshot path: {item}')
            if item.is_file():
                if item.suffix in {'.apk', '.aab', '.keystore', '.jks', '.p12', '.key'} or item.stat().st_size > 100_000_000:
                    raise SystemExit(f'Not a portable source input: {item}')
                with item.open('rb') as stream:
                    if stream.read(43).startswith(b'version https://git-lfs.github.com/spec/'):
                        raise SystemExit(f'LFS pointer in snapshot: {item}')
        dest = output / 'snapshot'
        if dest.exists():
            shutil.rmtree(dest)
        tree.rename(dest)
    print(f'Snapshot: {dest} (prebuilt from {record["sourceCommit"]})')


if __name__ == '__main__':
    action, directory, repo, *inputs = sys.argv[1:]
    out = Path(directory).absolute()
    out.mkdir(parents=True, exist_ok=True)
    if action == 'prepare':
        prepare(out, repo)
    elif action == 'snapshot':
        snapshot(out, repo, Path(inputs[0]).absolute())
    else:
        raise SystemExit(f'Unknown artifact action: {action}')
