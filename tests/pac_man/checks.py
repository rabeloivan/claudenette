"""Static checks for Pac-Man: what the repository holds, read without running
anything."""
import ast
import io
from pathlib import Path
import re
import sys
import tarfile
from typing import Dict, Iterator, List, Optional, Set, Union
import zipfile

from tests.python_project import (
    ignored_part,
    missing_readme_sections,
    python_files,
)
from tests.python_tools import read_tree

LAUNCHER = 'pac-man.py'
# Graphics libraries the checks know by name; another one is accepted, but then
# the run entry cannot prepare its display and simply runs the program.
GRAPHICS = ('mlx', 'pygame')
STDLIB = set(getattr(sys, 'stdlib_module_names', ())) | {'__future__'}
# The packaging script or spec at the root: a root file naming a packaging
# tool.
PACKAGERS = re.compile(
    r'\b(pyinstaller|nuitka|cx_freeze|cxfreeze|py2app|py2exe|briefcase|'
    r'pygbag|butler|zipapp|shiv|pex|pynsist)\b',
    re.IGNORECASE,
)
# Project management lives in its own subdirectory: a directory with one of
# these words in its name, or one the README names.
MANAGEMENT = re.compile(
    r'manag|plan|kanban|gantt|roadmap|^pm$|^project', re.IGNORECASE
)
README_SECTIONS = (
    'Configuration',
    'Highscore',
    'Maze Generation',
    'Implementation',
    'General Software Architecture',
    'Project Management',
)
# pygame modules with no MiniLibX equivalent ("it is not allowed" at runtime).
NO_MLX_EQUIVALENT = ('transform', 'mixer', 'draw')


def _trees(root: Union[str, Path]) -> Iterator[tuple[Path, ast.Module]]:
    """(relative path, AST) of every Python file that parses."""
    for relative in python_files(root):
        try:
            yield relative, read_tree(Path(root) / relative)
        except (SyntaxError, UnicodeError, OSError):
            continue


def imported(root: Union[str, Path]) -> Dict[str, List[str]]:
    """Top-level module -> the files importing it (nested imports included)."""
    found: Dict[str, List[str]] = {}
    for relative, tree in _trees(root):
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module
                and not node.level
            ):
                names = [node.module]
            for name in names:
                files = found.setdefault(name.split('.')[0], [])
                if str(relative) not in files:
                    files.append(str(relative))
    return found


def local_modules(root: Union[str, Path]) -> Set[str]:
    """Names the repository itself provides: its .py files and their
    directories."""
    names = set()
    for relative in python_files(root):
        names.add(relative.stem)
        names.update(relative.parts[:-1])
    return names


def graphics_library(root: Union[str, Path]) -> Optional[str]:
    """Return the graphics library the project imports, if any."""
    names = imported(root)
    return next((library for library in GRAPHICS if library in names), None)


def _archives(root: Union[str, Path]) -> List[Path]:
    """Wheels and source archives shipped in the repository (caches
    excluded)."""
    found = []
    for path in sorted(Path(root).rglob('*')):
        parts = path.relative_to(root).parts
        if any(ignored_part(part) for part in parts):
            continue
        if path.is_file() and (
            path.name.endswith('.whl') or path.name.endswith('.tar.gz')
        ):
            found.append(path)
    return found


def _archive_modules(path: Path) -> Dict[str, str]:
    """{top-level module: its Python source} of a wheel or an sdist."""
    sources: Dict[str, str] = {}
    try:
        if path.name.endswith('.whl'):
            with zipfile.ZipFile(path) as archive:
                for name in archive.namelist():
                    top = name.split('/')[0]
                    if name.endswith('.py') and not top.endswith('.dist-info'):
                        top = top[:-3] if top.endswith('.py') else top
                        sources[top] = sources.get(top, '') + '\n' + \
                            archive.read(name).decode('utf-8', 'replace')
        else:
            with tarfile.open(path, 'r:gz') as archive:
                for member in archive.getmembers():
                    parts = member.name.split('/')
                    if (
                        not member.isfile()
                        or not member.name.endswith('.py')
                        or len(parts) < 2
                    ):
                        continue
                    inner = parts[1:]
                    if inner[0] in ('src',) and len(inner) > 1:
                        inner = inner[1:]
                    if inner[0] in ('setup.py', 'tests', 'test'):
                        continue
                    top = (
                        inner[0][:-3] if inner[0].endswith('.py') else inner[0]
                    )
                    data = archive.extractfile(member)
                    if data is not None:
                        sources[top] = sources.get(top, '') + '\n' + \
                            io.TextIOWrapper(data, 'utf-8', 'replace').read()
    except (OSError, zipfile.BadZipFile, tarfile.TarError, EOFError):
        return {}
    return sources


def _normal(name: str) -> str:
    """Normalise a distribution name for comparison."""
    return re.sub(r'[-_.]+', '', name.lower())


def _declared(root: Union[str, Path]) -> str:
    """The dependency declarations, normalised: pyproject.toml and requirements
    files."""
    texts = []
    for path in sorted(Path(root).iterdir()):
        if path.is_file() and (
            path.name == 'pyproject.toml'
            or path.name == 'setup.cfg'
            or (
                path.name.startswith('requirements')
                and path.suffix in ('.txt', '.in')
            )
        ):
            texts.append(path.read_text(errors='replace'))
    return _normal('\n'.join(texts))


def maze_package(
    root: Union[str, Path],
) -> tuple[Optional[str], str]:
    """(module, how it is provided) for the external maze package, or (None,
    reason).

    "You must not write your own generator ... use their package as-is": the
    maze comes from an imported module that is not part of the repository's own
    code, shipped as a wheel or sdist in the repository or declared as a
    dependency, and that names a maze (a MazeGenerator-like class, or "maze" in
    its name).
    """
    local = local_modules(root)
    external = [
        name
        for name in imported(root)
        if name not in local and name not in STDLIB and name not in GRAPHICS
    ]
    shipped: Dict[str, str] = {}
    for archive in _archives(root):
        for module, source in _archive_modules(archive).items():
            shipped.setdefault(module, archive.relative_to(root).as_posix())
            shipped[module + ':source'] = (
                shipped.get(module + ':source', '') + source
            )
    declared = _declared(root)
    for name in sorted(external):
        names_maze = 'maze' in name.lower()
        if name in shipped:
            source = shipped.get(name + ':source', '')
            if names_maze or re.search(r'^\s*class\s+\w*maze\w*', source,
                                       re.IGNORECASE | re.MULTILINE):
                return name, f'shipped as {shipped[name]}'
        if names_maze and _normal(name) in declared:
            return name, 'declared as a dependency'
    if not external:
        return None, 'your code imports no package from outside the repository'
    return None, (
        'none of the packages imported from outside the repository ('
        + ', '.join(sorted(external)[:6])
        + ') is a maze package shipped as a '
        'wheel or sdist in the repository or declared as a dependency'
    )


def packaging_files(root: Union[str, Path]) -> List[str]:
    """Root files that name a packaging tool (a PyInstaller spec counts by
    itself)."""
    found = []
    for path in sorted(Path(root).iterdir()):
        if not path.is_file() or path.name.startswith('.'):
            continue
        if path.suffix == '.spec':
            found.append(path.name)
            continue
        # Scripts and Makefiles only: a dependency list naming PyInstaller
        # builds nothing.
        if path.suffix in (
            '.sh',
            '.py',
            '.bat',
            '.ps1',
            '.cmd',
        ) or path.name in ('Makefile', 'makefile', 'GNUmakefile', 'justfile'):
            try:
                text = path.read_text(errors='replace')
            except OSError:
                continue
            if PACKAGERS.search(text):
                found.append(path.name)
    return found


def _has_file(directory: Path) -> bool:
    """Whether a directory holds a file at any depth."""
    return any(p.is_file() for p in directory.rglob('*'))


def _management_section(root: Union[str, Path]) -> str:
    """The README's Project Management section (it links to the directory)."""
    readme = Path(root) / 'README.md'
    if not readme.is_file():
        return ''
    section, level = [], 0
    for line in readme.read_text(errors='replace').splitlines():
        heading = re.match(r'(#+)\s*(.*)', line.strip())
        if heading:
            depth = len(heading.group(1))
            if level and depth <= level:
                break
            if not level and 'project management' in heading.group(2).lower():
                level = depth
                continue
        if level:
            section.append(line)
    return '\n'.join(section)


def management_directory(root: Union[str, Path]) -> Optional[str]:
    """The project-management subdirectory: named for it, or linked from the
    README's Project Management section."""
    root = Path(root)
    text = _management_section(root)
    for path in sorted(root.iterdir()):
        if (
            not path.is_dir()
            or path.name.startswith('.')
            or ignored_part(path.name)
        ):
            continue
        named = (
            re.search(
                r'(^|[\s(\[`"\'/.])'
                + re.escape(path.name)
                + r'(/|[\s)\]`"\'])',
                text,
            )
            is not None
        )
        if (MANAGEMENT.search(path.name) or named) and _has_file(path) \
                and not any(p.suffix == '.py' for p in path.rglob('*')):
            return path.name
    return None


def readme_section_notes(root: Union[str, Path] = '.') -> List[str]:
    """The project's extra README sections (advisory, like every README
    rule)."""
    return missing_readme_sections(README_SECTIONS, root)


def _module_file(root: Path, dotted: str) -> Optional[Path]:
    """The repository file of a dotted module name, if the repository provides
    it."""
    base = root.joinpath(*dotted.split('.')) if dotted else root
    for candidate in (base.with_suffix('.py'), base / '__init__.py'):
        if candidate.is_file():
            return candidate
    return None


def game_files(root: Union[str, Path] = '.') -> List[Path]:
    """The files the game loads: pac-man.py and the repository modules it
    imports, at any depth (imports inside functions included). Without
    pac-man.py, every file."""
    root = Path(root).resolve()
    start = root / LAUNCHER
    if not start.is_file():
        return list(python_files(root))
    seen, queue = set(), [start]
    while queue:
        path = queue.pop()
        if path in seen:
            continue
        seen.add(path)
        try:
            tree = read_tree(path)
        except (SyntaxError, UnicodeError, OSError):
            continue
        package = path.parent.relative_to(root).parts
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    keep = len(package) - (node.level - 1)
                    prefix = '.'.join(package[:max(keep, 0)])
                else:
                    prefix = ''
                module = '.'.join(
                    part for part in (prefix, node.module or '') if part
                )
                names = [module] + [f'{module}.{a.name}' if module else a.name
                                    for a in node.names]
            for name in names:
                parts = name.split('.')
                for depth in range(1, len(parts) + 1):
                    found = _module_file(root, '.'.join(parts[:depth]))
                    if found is not None and found not in seen:
                        queue.append(found)
    return sorted(path.relative_to(root) for path in seen)


def library_notes(root: Union[str, Path] = '.') -> List[str]:
    """pygame calls with no MiniLibX equivalent in the files the game loads (a
    build script that prepares images once is not the game), listed for the
    student to judge."""
    uses: Dict[str, List[str]] = {}
    for relative in game_files(root):
        try:
            tree = read_tree(Path(root) / relative)
        except (SyntaxError, UnicodeError, OSError):
            continue
        aliases = {'pygame'}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == 'pygame' and alias.asname:
                        aliases.add(alias.asname)
                    if alias.name.startswith('pygame.') and \
                            alias.name.split('.')[1] in NO_MLX_EQUIVALENT:
                        uses.setdefault(alias.name.split('.')[1], []).append(
                            str(relative)
                        )
            elif isinstance(node, ast.ImportFrom) and node.module and \
                    node.module.split('.')[0] == 'pygame':
                parts = node.module.split('.')
                names = (
                    [parts[1]]
                    if len(parts) > 1
                    else [a.name for a in node.names]
                )
                for name in names:
                    if name in NO_MLX_EQUIVALENT:
                        uses.setdefault(name, []).append(str(relative))
            elif (
                isinstance(node, ast.Attribute)
                and node.attr in NO_MLX_EQUIVALENT
                and isinstance(node.value, ast.Name)
                and node.value.id in aliases
            ):
                uses.setdefault(node.attr, []).append(str(relative))
    if not uses:
        return []
    listed = '; '.join(f'pygame.{name} in ' + ', '.join(sorted(set(files)))
                       for name, files in sorted(uses.items()))
    return [
        f'{listed}: the game uses these, and the subject allows only functions'
        ' with a MiniLibX equivalent; they have none.'
    ]
