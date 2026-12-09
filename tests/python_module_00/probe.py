"""Private child-process driver; never import a submission into the grader."""
import contextlib
import inspect
import io
import json
from pathlib import Path
import runpy
import sys
from typing import Any


def main() -> None:
    """Import the student's file, call its function and write what happened."""
    source, name, arguments, metadata = sys.argv[1:]
    imported_output = io.StringIO()
    with contextlib.redirect_stdout(imported_output):
        namespace = runpy.run_path(
            source, run_name='__claudenette_submission__'
        )
    if imported_output.getvalue():
        raise RuntimeError('import must not print output')
    function = namespace[name]
    if not inspect.isfunction(function):
        raise TypeError(f'{name} must be a function')
    recursive = False

    def profile(frame: Any, event: str, arg: Any) -> None:
        """Note a recursive call to the student's function."""
        nonlocal recursive
        if event == 'call' and frame.f_code.co_filename == source:
            parent = frame.f_back
            while parent:
                if parent.f_code is frame.f_code:
                    recursive = True
                    break
                parent = parent.f_back

    sys.setprofile(profile)
    result = function(*json.loads(arguments))
    sys.setprofile(None)
    Path(metadata).write_text(json.dumps({
        'completed': True, 'returned_none': result is None,
        'recursive': recursive,
    }), encoding='utf-8')


if __name__ == '__main__':
    main()
