#!/usr/bin/env python3
"""Mirror only Git inputs. Keep the toolchain, submodules and generated files in volumes."""
import os
from pathlib import Path
import subprocess

SOURCE = Path('/source')
WORK = Path('/work')
PREVIOUS = Path('/state/tracked')


def git(*args, cwd=WORK):
    return subprocess.check_output(['git', *args], cwd=cwd)


def main():
    # Never borrow the developer's index, credentials, hooks or remotes. Only transfer HEAD objects.
    head = git('rev-parse', 'HEAD', cwd=SOURCE).strip()
    if not (WORK / '.git').is_dir():
        git('init', '-q')
    if (WORK / '.git/HEAD').read_bytes().strip() != head:
        git('fetch', '-q', '--no-tags', '--depth=1', str(SOURCE), head.decode())
        # The producer replays tracked patches in /work. Discard those generated
        # checkouts only when their gitlinks change, before replacing .gitmodules.
        links = {entry.split(b'\t', 1)[1] for entry in git('ls-files', '--stage', '-z').split(b'\0')
                 if entry.startswith(b'160000 ')}
        if links:
            changed = links.intersection(git('diff-index', '--cached', '--name-only', '-z', head).split(b'\0'))
            for name in sorted(changed):
                checkout = WORK / os.fsdecode(name)
                if (checkout / '.git').exists():
                    git('submodule', 'deinit', '--force', '--', name)
                if checkout.is_dir():
                    checkout.rmdir()  # An uninitialized gitlink has no module config.
        git('update-ref', '--no-deref', 'HEAD', head.decode())
        git('read-tree', 'HEAD')

    # Gitlinks belong to the in-container native producer, not to the host checkout.
    entries = git('ls-files', '-z', '--cached', '--others', '--exclude-standard', cwd=SOURCE)
    files = {name for name in entries.split(b'\0') if name and not (SOURCE / os.fsdecode(name)).is_dir()}
    if (WORK / '.gitmodules').exists() or b'.gitmodules' in files:
        # read-tree populates the index, not the empty gitlink directories that
        # a normal checkout creates. Missing directories look like deletions to
        # the producer's clean-tree check, before the first submodule update.
        for entry in git('ls-files', '--stage', '-z').split(b'\0'):
            if entry.startswith(b'160000 '):
                name = entry.split(b'\t', 1)[1]
                files.discard(name)
                (WORK / os.fsdecode(name)).mkdir(parents=True, exist_ok=True)
    if PREVIOUS.exists():
        for name in set(PREVIOUS.read_bytes().split(b'\0')) - files - {b''}:
            path = WORK / os.fsdecode(name)
            if path.is_file() or path.is_symlink():
                path.unlink()
    listing = b'\0'.join(sorted(files))
    filemode = git('config', '--default=true', '--get', 'core.filemode', cwd=SOURCE).strip() != b'false'
    subprocess.run(['rsync', '-ltp' if filemode else '-lt', '--from0', '--files-from=-', '--delete-missing-args',
                    '--safe-links', '/source/', '/work/'], input=listing, check=True)
    PREVIOUS.write_bytes(listing)
    # A Windows checkout can have core.filemode=false and no POSIX executable bits.
    if not filemode:
        for item in git('ls-files', '-sz').split(b'\0'):
            if item.startswith((b'100644 ', b'100755 ')):
                path = WORK / os.fsdecode(item.split(b'\t', 1)[1])
                mode = int(item[3:6], 8)
                if path.is_file() and not path.is_symlink() and path.stat().st_mode & 0o777 != mode:
                    path.chmod(mode)


if __name__ == '__main__':
    main()
