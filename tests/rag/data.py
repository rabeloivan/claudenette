"""The subject's corpus and datasets, found by content and never published.

vllm-0.10.1.zip and datasets_public.zip are not distributed: Claudenette ships
only their digests. It looks in tests/rag/data/ first, then in the submission,
and accepts the zip files or their extracted contents when every byte matches.
"""
import hashlib
from pathlib import Path
import shutil
from typing import Any, Optional, Union
import zipfile

from utils.runner import TestUnavailable
from utils.ui import home_path

HERE = Path(__file__).resolve().parent
DATA = HERE / 'data'
CORPUS = 'vllm-0.10.1'
CORPUS_ZIP_SHA256 = (
    '0ae51b6ff42ea6f32f87001771a99354cc9b0a2993a404184c481fc927b852a7'
)
# SHA-256 of the sorted "path<TAB>sha256" lines of the 2874 files of the
# corpus.
CORPUS_TREE_SHA256 = (
    '0a706a321f7247704cebf6fe4679eea96446e2982646169a556f9f5526d47940'
)
DATASETS_ZIP_SHA256 = (
    '1d47571f465fb5df09d66ef6429df174f116f6df6a61078011a4396db37e744d'
)
DATASETS = {
    'AnsweredQuestions/dataset_code_public.json':
        'dfc00cd9707d23f9ebf8c604013222c1268bfcc672403d465d5246e7c6e0915c',
    'AnsweredQuestions/dataset_docs_public.json':
        'bbde6ed2efaf8966e8950568ee04e8ccaa3441569ba0b026642c9e6c45c2632c',
    'UnansweredQuestions/dataset_code_public.json':
        'c8a6ed4eb870baa12a132e9608f51a51943156d8a4c963c15c5b744dc14d27b1',
    'UnansweredQuestions/dataset_docs_public.json':
        '76a9a6c61dde14a91e7175bf671926ce42d637200a0f79003dd766bc60d5e071',
}
# Left behind by file managers and Python; never part of the corpus.
JUNK = ('.DS_Store', 'Thumbs.db', '__pycache__')
SKIPPED = {
    '.git',
    '.venv',
    'venv',
    '.mypy_cache',
    '__pycache__',
    'node_modules',
}


def _sha256(path: Path) -> str:
    """Return the SHA-256 of a file."""
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def _junk(relative: Path) -> bool:
    """Whether a path is archive junk, such as macOS metadata."""
    return (
        any(part in JUNK or part.startswith('._') for part in relative.parts)
        or relative.suffix == '.pyc'
    )


def _walk(root: Union[str, Path], pattern: str) -> list[Path]:
    """Files matching pattern under root, skipping VCS, environments and
    caches."""
    root = Path(root)
    if not root.is_dir():
        return []
    return sorted(
        path
        for path in root.rglob(pattern)
        if not any(part in SKIPPED for part in path.relative_to(root).parts)
    )


def tree_files(directory: Path) -> dict[str, Path]:
    """{relative posix path: file} of an extracted corpus, junk left out."""
    directory = Path(directory)
    return {path.relative_to(directory).as_posix(): path
            for path in sorted(directory.rglob('*'))
            if path.is_file() and not path.is_symlink()
            and not _junk(path.relative_to(directory))}


def tree_digest(directory: Path) -> str:
    """Return one digest of a directory's files and their contents."""
    files = tree_files(directory)
    rows = [
        f'{CORPUS}/{name}\t{_sha256(path)}' for name, path in files.items()
    ]
    return hashlib.sha256('\n'.join(sorted(rows)).encode()).hexdigest()


def find_corpus(root: Union[str, Path]) -> Optional[tuple[str, Path]]:
    """('zip', path) or ('tree', directory) holding the exact corpus, or
    None."""
    for base in (DATA, Path(root)):
        for path in _walk(base, f'{CORPUS}*.zip'):
            if _sha256(path) == CORPUS_ZIP_SHA256:
                return 'zip', path
        for path in _walk(base, CORPUS):
            if path.is_dir() and tree_digest(path) == CORPUS_TREE_SHA256:
                return 'tree', path
    return None


def find_datasets(root: Union[str, Path]) -> Optional[tuple[str, Any]]:
    """('zip', path) or ('files', {relative name: path}), or None."""
    for base in (DATA, Path(root)):
        for path in _walk(base, 'datasets_public*.zip'):
            if _sha256(path) == DATASETS_ZIP_SHA256:
                return 'zip', path
    found = {}
    wanted = {digest: name for name, digest in DATASETS.items()}
    for base in (DATA, Path(root)):
        for path in _walk(base, 'dataset_*_public.json'):
            name = wanted.get(_sha256(path))
            if name and name not in found:
                found[name] = path
    return ('files', found) if len(found) == len(DATASETS) else None


def missing_material(root: Union[str, Path]) -> str:
    """The 42 files Claudenette cannot find, as a message, or ''."""
    missing = []
    if find_corpus(root) is None:
        missing.append(f'{CORPUS}.zip')
    if find_datasets(root) is None:
        missing.append('datasets_public.zip')
    if not missing:
        return ''
    return (
        "Claudenette needs the subject's attachments to run your pipeline."
        " Copy "
        + ' and '.join(missing)
        + f' (unchanged) to {home_path(DATA)}, or keep '
        'them extracted in your data/ folder.'
    )


def install(root: Union[str, Path],
            project: Union[str, Path]) -> tuple[Path, Path]:
    """Write the corpus to project/data/raw and the datasets to
    project/data/datasets."""
    corpus = find_corpus(root)
    datasets = find_datasets(root)
    if corpus is None or datasets is None:
        raise TestUnavailable(missing_material(root))
    raw = Path(project) / 'data' / 'raw'
    raw.mkdir(parents=True, exist_ok=True)
    kind, source = corpus
    if kind == 'zip':
        with zipfile.ZipFile(source) as archive:
            archive.extractall(raw)
    else:
        for name, path in tree_files(source).items():
            target = raw / CORPUS / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    target_root = Path(project) / 'data' / 'datasets'
    kind, source = datasets
    if kind == 'zip':
        with zipfile.ZipFile(source) as archive:
            for name in DATASETS:
                target = target_root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(
                    archive.read('datasets_public/public/' + name)
                )
    else:
        for name, path in source.items():
            target = target_root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    return raw / CORPUS, target_root


def corpus_paths(raw: Path) -> set[str]:
    """Every corpus file as the subject spells it: data/raw/vllm-0.10.1/..."""
    return {'data/raw/' + CORPUS + '/' + name for name in tree_files(raw)}
