"""The subject's fish and aquarium binaries, found by content and never
published.

They are not distributed: Claudenette ships only their digests. It looks in
tests/treenity/data/ first, then in the submission, for the binaries themselves
or the subject's tree-nity-attachments.tar.gz, and uses them only when every
byte matches.
"""
import atexit
import hashlib
import os
from pathlib import Path
import shutil
import stat
import tarfile
import tempfile
from typing import Any

from utils.ui import home_path

HERE = Path(__file__).resolve().parent
DATA = HERE / 'data'
ARCHIVE = 'tree-nity-attachments.tar.gz'
ARCHIVE_SHA256 = (
    '8abea704b864b45ec75bd6a3467297b4892d14fca6e46991c28cb32ccf8f4eb2'
)
# (fish, aquarium) per build in the archive: jammy/ for Ubuntu, fedora44/ for
# Fedora.
BUILDS = {
    'jammy': (
        '1fdccb37fe220dcec4a4d8baf46fad71a3b2267b5712e8bf2b809e1d39a70ddf',
        '255352f202e164c274e249c4e40aa392acd522da0fc9eb95dd61ad9958bea2dd',
    ),
    'fedora44': (
        'a251342249ffcb5a2bf62b3911e1459c527c82412b5d620de43b100c3dc82723',
        'c9b4105ac0ba1d1726beb9818f2d0f2400fa46dcd5cb1b96b503427357de977c',
    ),
}
# Directories never searched in a submission: they hold no attachment and can
# be large.
SKIP = {'.git', 'build', 'node_modules', 'third_party', 'vendor'}


def _sha256(path: Path) -> Any:
    """Return the SHA-256 of a file."""
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def _candidates(base: Path, depth: Any = 3) -> Any:
    """Yield the files under base, a few directories deep."""
    base = Path(base)
    if not base.is_dir():
        return
    for directory, names, files in os.walk(base):
        level = len(Path(directory).relative_to(base).parts)
        names[:] = (
            [] if level >= depth else [n for n in names if n not in SKIP]
        )
        for name in files:
            path = Path(directory) / name
            if name.endswith('.tar.gz') or name in (
                'fish',
                'aquarium',
                'ft_fish',
                'ft_aquarium',
            ):
                yield path


def _preferred() -> Any:
    """The build that matches this system: fedora44 on Fedora, jammy
    elsewhere."""
    try:
        release = Path('/etc/os-release').read_text(errors='replace').lower()
    except OSError:
        release = ''
    first = 'fedora44' if 'id=fedora' in release else 'jammy'
    return [first] + [name for name in BUILDS if name != first]


def find(root: Path) -> Any:
    """(fish, aquarium) paths ready to run, or None when the attachments are
    absent."""
    by_digest: dict[str, Path] = {}
    for base in (DATA, Path(root)):
        for path in _candidates(base):
            try:
                digest = _sha256(path)
            except OSError:
                continue
            if digest == ARCHIVE_SHA256:
                return _extract(path)
            by_digest.setdefault(digest, path)
    for name in _preferred():
        fish, aquarium = (by_digest.get(digest) for digest in BUILDS[name])
        if fish and aquarium:
            return _runnable(fish), _runnable(aquarium)
    return None


def _scratch() -> Path:
    """A new directory for the binaries, removed when the run ends."""
    directory = tempfile.mkdtemp(prefix='claudenette-treenity-bin-')
    atexit.register(shutil.rmtree, directory, ignore_errors=True)
    return Path(directory)


def _runnable(path: Path) -> Any:
    """The binary itself when it is executable, else an executable copy."""
    if os.access(path, os.X_OK):
        return Path(path)
    copy = _scratch() / Path(path).name
    copy.write_bytes(Path(path).read_bytes())
    copy.chmod(copy.stat().st_mode | stat.S_IXUSR)
    return copy


def _extract(archive: Path) -> Any:
    """Extract the subject's binaries from its archive into a scratch
    directory.
    """
    target = _scratch()
    with tarfile.open(archive) as tar:
        for member in tar.getmembers():
            parts = Path(member.name).parts
            if (
                member.isfile()
                and len(parts) >= 2
                and parts[-1] in ('fish', 'aquarium')
            ):
                source = tar.extractfile(member)
                if source is None:  # a regular file always has content
                    continue
                destination = target / parts[-2] / parts[-1]
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(source.read())
                destination.chmod(0o755)
    for name in _preferred():
        fish, aquarium = target / name / 'fish', target / name / 'aquarium'
        if (
            fish.is_file()
            and aquarium.is_file()
            and _sha256(fish) == BUILDS[name][0]
            and _sha256(aquarium) == BUILDS[name][1]
        ):
            return fish, aquarium
    return None


def missing_message() -> Any:
    """Tell where to put the subject's fish and aquarium."""
    return (
        "Claudenette needs the subject's fish and aquarium to run this"
        f" scenario. Copy {ARCHIVE} (unchanged), or its fish and aquarium"
        f" binaries, to {home_path(DATA)}."
    )
