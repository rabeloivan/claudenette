"""Grades each levelN.json by rebuilding the student's board and running its goals."""
import hashlib
import json
import os
from pathlib import Path
import re
import tarfile

from utils.reporting import function_report
from utils.runner import TestUnavailable
from utils.ui import (CasePresentation, home_path, print_command_execution, print_exercise_result,
                      print_test_fail, print_test_pass)

from .model import Board, LevelError, Simulation, describe_goal, parse_level

HERE = Path(__file__).resolve().parent
LEVELS = HERE / 'levels'
LEVEL_COUNT = 10
# js/levelN.js of net_practice.1.10.tgz, the training interface attached to the subject.
LEVEL_SHA256 = {
    1: '175a07fec25bcd47ebb1dc8b5399583dcb767b5427622e741740102a9c9692e9',
    2: 'f34923a4c7916dd21cb891180616aa1015a29b5345e0f97de78377c2ec92e001',
    3: 'f82ac67a397a79c9b1c2281a00d01031d9718ec1dc83849a7bc22b0eacbd9440',
    4: 'cae1a0a2aa4fa88fa5293f918d828a4f8348f51e963da8648eb27186c689a09d',
    5: '4ad0147585bcaa4c0add9e3bbdd34d9216ad74048482d93ec5b09f2d9b27761f',
    6: 'df2f21a949a962f4a2fe2553a2297a272777552983f20548f095743c2da74fcc',
    7: 'fe09321256012f64cceb739aab1be193e6960506e7f29408efb9650c6310f6de',
    8: '40d12950b7d7156d69611f268005994e941493ef80dabedf0a8f09d2f1d3e6fc',
    9: '066fae0ca9a8246bf586b45e4f749af972b7814bb5b1268e9d037ca40f0673a3',
    10: 'cc2aa4462f8913ebf18c4dd8cdebe31385f32efa3c4f1d2173596776b1a4a23d',
}
README_LINE = 'This project has been created as part of the 42 curriculum by'
LOG_LINES = 6
_cache = {}


# --- the subject's level files ---------------------------------------------------

def _wanted(name, data, found):
    match = re.fullmatch(r'level(\d+)\.js', name)
    if match and LEVEL_SHA256.get(int(match.group(1))) == hashlib.sha256(data).hexdigest():
        found[int(match.group(1))] = data.decode('utf-8')


def find_levels(folder=None):
    """{n: levelN.js text} from Claudenette's levels folder (files or the archive)."""
    folder = LEVELS if folder is None else folder
    found = {}
    if not folder.is_dir():
        return found
    for path in sorted(folder.rglob('*')):
        if not path.is_file():
            continue
        try:
            if path.name.endswith(('.tgz', '.tar.gz', '.tar')):
                with tarfile.open(path) as archive:
                    for member in archive.getmembers():
                        if member.isfile() and Path(member.name).name.startswith('level'):
                            extracted = archive.extractfile(member)
                            if extracted is not None:
                                _wanted(Path(member.name).name, extracted.read(), found)
            else:
                _wanted(path.name, path.read_bytes(), found)
        except (OSError, tarfile.TarError):
            continue
    return found


def levels():
    if 'levels' not in _cache:
        texts = find_levels()
        missing = [n for n in range(1, LEVEL_COUNT + 1) if n not in texts]
        if missing:
            _cache['levels'] = TestUnavailable(
                'Claudenette needs the level files of the training interface attached to the '
                f'subject. Copy net_practice.1.10.tgz (or its js/ folder) into {home_path(LEVELS)}. '
                'Missing: ' + ', '.join(f'level{n}.js' for n in missing))
        else:
            _cache['levels'] = {n: parse_level(text) for n, text in texts.items()}
    if isinstance(_cache['levels'], Exception):
        # The full explanation once; the levels after it point back to it.
        if _cache.get('levels_reported'):
            raise TestUnavailable('the level files are missing (see above)')
        _cache['levels_reported'] = True
        raise _cache['levels']
    return _cache['levels']


# --- the student's login -----------------------------------------------------------

def readme_logins(root):
    """The logins of the README's required first line, in order."""
    try:
        text = (root / 'README.md').read_text(errors='replace')
    except OSError:
        return []
    lines = text.lstrip().splitlines()
    first = lines[0] if lines else ''
    if README_LINE not in first:
        return []
    names = first.split(README_LINE, 1)[1]
    found = []
    for part in re.split(r',|\band\b|&', names):
        login = part.strip().strip('*_`. ')
        if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*', login) and login not in found:
            found.append(login)
    return found


def candidates(root):
    found = [(login, 'README.md') for login in readme_logins(root)]
    user = os.environ.get('USER') or os.environ.get('LOGNAME') or ''
    if user and user not in [login for login, _ in found]:
        found.append((user, '$USER'))
    return found


def load_config(path):
    """The exported config, or (None, why it is not one)."""
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return None, f'not valid JSON ({exc})'
    return data, ''


def shape_problem(board, data):
    """Why data is not a "Get my config" export of this board, or ''."""
    if not isinstance(data, dict) or set(data) != {'routes', 'ifs'}:
        return 'an object with exactly "routes" and "ifs"'
    want = board.editable()
    for kind, label in (('routes', 'route'), ('ifs', 'interface')):
        if not isinstance(data[kind], dict):
            return f'"{kind}" is not an object'
        extra = [k for k in data[kind] if k not in want[kind]]
        lacking = [k for k in want[kind] if k not in data[kind]]
        if extra or lacking:
            return (f'{label}s differ from level {board.number}\'s: '
                    + ', '.join([f'unknown {k}' for k in extra] + [f'no {k}' for k in lacking]))
        for key, fields in want[kind].items():
            entry = data[kind][key]
            if not isinstance(entry, dict) or set(entry) != set(fields):
                return (f'{label} {key}: expected the fields '
                        f'{", ".join(sorted(fields)) or "none"}, found {json.dumps(entry)}')
            bad = [f for f, value in entry.items() if not isinstance(value, str)]
            if bad:
                return f'{label} {key}: {", ".join(bad)} must be text, as the interface exports'
    return ''


def evaluate(level, login, data):
    """(board, shape problem, [(goal, passed, text, logs)]) for one login."""
    board = Board(level, login)
    problem = shape_problem(board, data)
    if problem:
        return board, problem, []
    results = []
    for goal in board.goals:
        sim = Simulation(board, data)
        passed, text = sim.goal(goal)
        results.append((goal, passed, text, sim.logs))
    return board, '', results


def choose_login(root):
    """(login, source, None) or (None, None, why): the candidate most levels pass with."""
    key = ('login', str(root))
    if key in _cache:
        return _cache[key]
    found = candidates(root)
    if not found:
        _cache[key] = (None, None, (
            'no login to rebuild the levels with: the README\'s first line names none '
            f'("{README_LINE} <login>") and $USER is not set'))
        return _cache[key]
    all_levels = levels()
    best, best_score = found[0], -1
    for login, source in found:
        score = 0
        for n, level in all_levels.items():
            data, _ = load_config(root / f'level{n}.json')
            if data is None:
                continue
            _, problem, results = evaluate(level, login, data)
            score += not problem and bool(results) and all(r[1] for r in results)
        if score > best_score:
            best, best_score = (login, source), score
    _cache[key] = (best[0], best[1], None)
    return _cache[key]


# --- one level ---------------------------------------------------------------------

def _check(counter, ok, description, expected, actual, title=None, value='', details=()):
    counter[1] += 1
    view = CasePresentation(title or description, value if ok else '',
                            expected=expected, actual=None if ok else actual,
                            details=() if ok else details)
    if ok:
        counter[0] += 1
        print_test_pass(counter[1], description, presentation=view)
    else:
        print_test_fail(counter[1], description, expected=expected, actual=actual,
                        presentation=view)
    return ok


def _grade(n, path, counter):
    level = levels()[n]
    root = Path(path).resolve().parent
    login, source, why = choose_login(root)
    if login is None:
        raise TestUnavailable(why)
    print_command_execution(f'level {n} rebuilt for the login {login} (from {source}), '
                            'then its goals checked as the interface does')
    data, error = load_config(path)
    if data is None:
        _check(counter, False, f'level{n}.json is a "Get my config" export',
               'the JSON the interface downloads', error)
        return
    try:
        board, problem, results = evaluate(level, login, data)
    except LevelError as exc:
        raise TestUnavailable(f'level{n}.js could not be read: {exc}') from exc
    if not _check(counter, not problem, f'level{n}.json is level {n}\'s "Get my config" export',
                  'every editable field of the level, as text', problem):
        return
    for goal, passed, text, logs in results:
        tail = [line for line in logs if line][-LOG_LINES:]
        _check(counter, passed, f"goal {goal['id']}: {describe_goal(goal)}",
               'OK - Congratulations!!', text, value=text,
               details=(('Log', ' | '.join(tail)),) if tail else ())


def run_level(n):
    def run(path):
        name = f'level{n}'
        with function_report(name) as group:
            counter = [0, 0]
            _grade(n, path, counter)
            print_exercise_result(name, counter[0], counter[1])
            success = counter[1] > 0 and counter[0] == counter[1]
            if group is not None:
                group.success = success
            return success
    return run
