"""Repository mode: signature.txt holds the SHA-1 of the VM's virtual disk."""
import hashlib
import os
from pathlib import Path
import re
from typing import Any
import xml.etree.ElementTree as ET

from utils.reporting import function_report
from utils.runner import TestUnavailable
from utils.ui import (
    CasePresentation,
    console,
    print_command_execution,
    print_test_fail,
    print_test_pass,
)
from utils.result_lines import print_exercise_result

DISK_SUFFIXES = ('.vdi', '.qcow2')
VM_SUFFIXES = (
    '.vdi',
    '.qcow2',
    '.vmdk',
    '.vhd',
    '.vbox',
    '.vbox-prev',
    '.utm',
)
CHUNK = 8 << 20
WALK_DEPTH = 5


def _registry_files(home: Any) -> Any:
    """Return the VirtualBox registry files a home may hold."""
    return [home / 'Library/VirtualBox/VirtualBox.xml',       # macOS
            home / '.config/VirtualBox/VirtualBox.xml',        # Linux
            # older VirtualBox
            home / '.VirtualBox/VirtualBox.xml']


def _xml(path: Any) -> Any:
    """Parse an XML file; return None when it cannot be read."""
    try:
        return ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return None


def _local(tag: Any) -> Any:
    """Return an XML tag without its namespace."""
    return tag.rsplit('}', 1)[-1]


def virtualbox_disks(home: Any) -> Any:
    """(disks of every registered VM, VirtualBox's default machine folders)."""
    disks, folders = [], []
    for registry in _registry_files(home):
        root = _xml(registry)
        if root is None:
            continue
        for element in root.iter():
            name = _local(element.tag)
            if name == 'SystemProperties' and element.get(
                'defaultMachineFolder'
            ):
                folders.append(
                    Path(element.get('defaultMachineFolder')).expanduser()
                )
            if name == 'MachineEntry' and element.get('src'):
                vbox = Path(element.get('src')).expanduser()
                if not vbox.is_absolute():
                    vbox = registry.parent / vbox
                machine = _xml(vbox)
                if machine is None:
                    continue
                for disk in machine.iter():
                    if _local(disk.tag) == 'HardDisk' and disk.get('location'):
                        location = Path(disk.get('location')).expanduser()
                        disks.append(location if location.is_absolute()
                                     else vbox.parent / location)
    return disks, folders


def search_folders(home: Any, user: Any) -> Any:
    """The subject's default VM folders, then the campus goinfre/sgoinfre."""
    return [home / 'VirtualBox VMs',
            home / 'Library/Containers/com.utmapp.UTM/Data/Documents',
            home / 'goinfre', home / 'sgoinfre',
            Path('/goinfre') / user, Path('/sgoinfre/goinfre/Perso') / user,
            Path('/sgoinfre') / user]


def _walk(folder: Any, problems: Any) -> Any:
    """Virtual disks under folder, a few levels deep, not following links."""
    found = []

    def on_error(error: Any) -> None:
        """Note a directory the walk could not read."""
        if isinstance(error, PermissionError) and error.filename:
            problems.append(f'{error.filename}: permission denied')

    base = len(folder.parts)
    for current, dirs, files in os.walk(folder, onerror=on_error):
        if len(Path(current).parts) - base >= WALK_DEPTH:
            dirs[:] = []
        dirs[:] = [d for d in dirs if not d.startswith('.')]
        found += [
            Path(current) / f
            for f in files
            if f.lower().endswith(DISK_SUFFIXES)
        ]
    return found


def candidate_disks(home: Any = None, user: Any = None) -> Any:
    """(disks to hash in order, folders searched, problems such as permission
    denials)."""
    home = Path.home() if home is None else home
    user = user or os.environ.get('USER') or os.environ.get('LOGNAME') or ''
    registered, default_folders = virtualbox_disks(home)
    folders = list(dict.fromkeys(default_folders + search_folders(home, user)))
    problems: list[str] = []
    disks = [d for d in registered if d.suffix.lower() in DISK_SUFFIXES]
    for folder in folders:
        try:
            if folder.is_dir():
                disks += _walk(folder, problems)
        except PermissionError:
            problems.append(f'{folder}: permission denied')
    seen, ordered = set(), []
    for disk in disks:
        try:
            key = disk.resolve()
            if key in seen or not disk.is_file():
                continue
        except OSError:
            continue
        seen.add(key)
        ordered.append(disk)
    return ordered, folders, problems


def shown(path: Any) -> Any:
    """The path with the home folder as ~."""
    try:
        return '~/' + Path(path).relative_to(Path.home()).as_posix()
    except ValueError:
        return str(path)


def size_text(size: Any) -> Any:
    """Return a size in bytes as GB or MB."""
    return (
        f'{size / (1 << 30):.1f} GB'
        if size >= 1 << 30
        else f'{size / (1 << 20):.0f} MB'
    )


def sha1(path: Any) -> Any:
    """Return the SHA-1 of a file."""
    digest = hashlib.sha1()
    with open(path, 'rb') as handle:
        while True:
            block = handle.read(CHUNK)
            if not block:
                return digest.hexdigest()
            digest.update(block)


def signature_problem(text: str) -> Any:
    """'' when the text is one SHA-1 alone, as the subject's example shows."""
    stripped = text.strip()
    if re.fullmatch(r'[0-9a-fA-F]{40}', stripped):
        return ''
    found = re.findall(r'\b[0-9a-fA-F]{40}\b', text)
    if len(found) == 1:
        return f'the SHA-1 plus other text: {stripped[:80]!r}'
    if found:
        return f'{len(found)} SHA-1 values'
    return f'no SHA-1 (40 hexadecimal characters): {stripped[:80]!r}'


def vm_files(root: Any) -> Any:
    """Return the virtual disk files committed under root."""
    return sorted(p.relative_to(root).as_posix() for p in root.rglob('*')
                  if p.suffix.lower() in VM_SUFFIXES and '.git' not in p.parts)


def _check(
    counter: Any,
    ok: Any,
    description: str,
    expected: Any,
    actual: Any,
    value: Any = '',
) -> Any:
    """Count and print one signature case."""
    counter[1] += 1
    view = CasePresentation(
        description,
        value if ok else '',
        expected=expected,
        actual=None if ok else actual,
    )
    if ok:
        counter[0] += 1
        print_test_pass(counter[1], description, presentation=view)
    else:
        print_test_fail(
            counter[1],
            description,
            expected=expected,
            actual=actual,
            presentation=view,
        )
    return ok


def _grade(path: Any, counter: Any) -> Any:
    """Check signature.txt against the virtual disks found."""
    root = Path(path).resolve().parent
    print_command_execution(
        'cat signature.txt; shasum of each virtual disk found'
    )
    text = Path(path).read_text(errors='replace')
    problem = signature_problem(text)
    _check(
        counter,
        not problem,
        'signature.txt holds only the disk\'s SHA-1',
        'one SHA-1, as in the subject\'s example',
        problem,
        value=text.strip()[:12] + '…',
    )
    inside = vm_files(root)
    _check(counter, not inside, 'No virtual machine in the repository',
           'none (the subject forbids it)', ', '.join(inside[:5]))
    if problem:
        return None
    want = text.strip().lower()
    disks, folders, problems = candidate_disks()
    hashed = []
    for disk in disks:
        try:
            size = disk.stat().st_size
            console.print(
                f'  shasum {shown(disk)} ({size_text(size)})',
                style='bright_black',
                markup=False,
                highlight=False,
            )
            value = sha1(disk)
        except OSError as exc:
            problems.append(f'{disk}: {exc.strerror or exc}')
            continue
        hashed.append((disk, value))
        if value == want:
            _check(
                counter,
                True,
                'The signature matches a virtual disk',
                want,
                '',
                value=shown(disk),
            )
            return None
    if not hashed:
        where = (
            ', '.join(shown(f) for f in folders if f.exists())
            or 'none of the usual folders'
        )
        return (
            'no virtual disk (.vdi or .qcow2) was found to compare with:'
            f' VirtualBox\'s registered machines and {where} were searched'
            + (f'; {"; ".join(problems[:3])}' if problems else '')
        )
    listing = '; '.join(
        f'{shown(disk)}: {value}' for disk, value in hashed[:6]
    )
    return (
        'the signature matches none of the disks found ('
        + listing
        + '). The disk changes as soon as the VM starts: sign it again, or'
        ' keep the signed copy (a duplicate or a snapshot) where Claudenette'
        ' can find it'
    )


def run_signature(path: Any) -> Any:
    """Grade the signature entry."""
    with function_report('signature') as group:
        counter = [0, 0]
        unavailable = _grade(path, counter)
        print_exercise_result('signature', counter[0], counter[1])
        success = counter[1] > 0 and counter[0] == counter[1]
        if group is not None:
            group.success = success
        if success and unavailable:
            raise TestUnavailable(unavailable)
        return success
