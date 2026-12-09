"""Run a root script and report the exceptions raised inside it, caught or not.

The Codex scripts that must "fail and raise an exception (you can choose to
catch it or not)" can exit cleanly; a clean exit only counts when the expected
exception was really raised on the way, not when the script never tried.
"""
import json

MARKER = 'CLAUDENETTE-RAISED '
# Run as: python -B -c WRAPPER <script>. The trace hook records every exception
# event of a Python frame; the marker line goes to stderr before any traceback.
WRAPPER = '''import json, runpy, sys
seen = []
def trace(frame, event, arg):
    if event == "exception":
        seen.append(arg[0].__name__ + ": " + str(arg[1]))
    return trace
script = sys.argv.pop(1)
sys.argv[0] = script
sys.settrace(trace)
try:
    runpy.run_path(script, run_name="__main__")
finally:
    sys.settrace(None)
    sys.stderr.write("\\n''' + MARKER + '''" + json.dumps(seen[-50:]) + "\\n")
    sys.stderr.flush()
'''


def split(errors: str) -> tuple[str, list]:
    """(the script's own stderr, the exceptions it raised) from a WRAPPER
    run."""
    before, found, after = errors.partition('\n' + MARKER)
    if not found:
        return errors, []
    line, _, rest = after.partition('\n')
    try:
        raised = json.loads(line)
    except ValueError:
        raised = []
    return before + rest, raised
