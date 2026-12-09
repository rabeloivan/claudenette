"""The subject's Git Workflow Guidelines, with the rules of the provided
gitinette.

Violations (grade 0 in the guidelines, exit 1 in gitinette): a commit reachable
from main that is not a merge and does not follow Conventional Commits, or a
local branch other than main/master that is not named <type>/<name>. The merge
strategy is only reported, as gitinette does, since a script cannot tell a
"small non-breaking fix" from a feature.
"""
from pathlib import Path
import re
import subprocess
from typing import Any, Union

COMMIT_TYPES = (
    'feat',
    'fix',
    'chore',
    'refactor',
    'test',
    'docs',
    'style',
    'perf',
    'build',
    'ci',
    'revert',
)
COMMIT_RE = re.compile(
    r'^(' + '|'.join(COMMIT_TYPES) + r')(\([\w\-./]+\))?!?: .+'
)
BRANCH_RE = re.compile(r'^(' + '|'.join(COMMIT_TYPES) + r')/[\w\-./]+$')
BASE = 'main'


class GitError(RuntimeError):
    """A git command failed."""


def git(root: Union[str, Path], *args: str) -> str:
    """Run git in a repository and return its stripped output."""
    result = subprocess.run(
        ['git', '-C', str(root), *args],
        capture_output=True,
        timeout=60,
        check=False,
    )
    if result.returncode != 0:
        raise GitError(result.stderr.decode('utf-8', 'replace').strip())
    return result.stdout.decode('utf-8', 'replace').strip()


def is_repository(root: Union[str, Path]) -> bool:
    """Whether root is inside a git work tree."""
    try:
        return git(root, 'rev-parse', '--is-inside-work-tree') == 'true'
    except (GitError, OSError):
        return False


def commits(root: Union[str, Path], *extra: Any) -> Any:
    """[{hash, parents, subject}] reachable from main (newest first)."""
    log = git(root, 'log', BASE, *extra, '--pretty=format:%H%x01%P%x01%s')
    out = []
    for line in log.split('\n') if log else []:
        commit, parents, subject = line.split('\x01', 2)
        out.append(
            {'hash': commit, 'parents': parents.split(), 'subject': subject}
        )
    return out


def branches(root: Union[str, Path]) -> list[str]:
    """Return the local branch names."""
    out = git(root, 'for-each-ref', '--format=%(refname:short)', 'refs/heads/')
    return [name for name in out.split('\n') if name]


def has_main(root: Union[str, Path]) -> bool:
    """Whether the repository has a main branch."""
    try:
        git(root, 'rev-parse', '--verify', '--quiet', f'refs/heads/{BASE}')
        return True
    except GitError:
        return False


def bad_messages(history: list[dict[str, Any]]) -> Any:
    """Return the non-merge commits whose subject breaks the message rule."""
    return [
        c
        for c in history
        if len(c['parents']) <= 1 and not COMMIT_RE.match(c['subject'])
    ]


def bad_branches(names: list[str]) -> Any:
    """Return the branch names that break the naming rule."""
    return [name for name in names
            if name not in (BASE, 'master') and not BRANCH_RE.match(name)]


def merge_notes(root: Union[str, Path], history: list[dict[str, Any]]) -> Any:
    """What the guidelines ask a person to review: commits made directly on
    main, a linear history, and main merged into a feature branch."""
    notes = []
    merges = [c for c in history if len(c['parents']) > 1]
    if not merges and len(history) > 5:
        notes.append(
            f'git: {BASE} has no merge commit; the guidelines integrate every '
            'branch with git merge --no-ff (no fast-forward, no squash).'
        )
    direct = [c for c in commits(root, '--first-parent', '--no-merges')]
    if direct:
        listed = ', '.join(
            f'{c["hash"][:8]} "{c["subject"]}"' for c in direct[:5]
        )
        more = f' and {len(direct) - 5} more' if len(direct) > 5 else ''
        notes.append(
            f'git: {len(direct)} commit(s) made directly on {BASE}'
            f' ({listed}{more}); the guidelines allow only small non-breaking'
            ' fixes there.'
        )
    first_parent = {c['hash'] for c in commits(root, '--first-parent')}
    back_merges = [c for c in merges if c['hash'] not in first_parent]
    if back_merges:
        notes.append(
            f'git: {len(back_merges)} merge commit(s) inside feature branches;'
            f' the guidelines bring {BASE} into a branch with rebase, not a'
            ' merge.'
        )
    return notes
