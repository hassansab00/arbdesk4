"""Run an existing entry point with verified private model I/O, read-only."""
import os
from pathlib import Path
import runpy
import sys
from contextlib import ExitStack

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE / 'tools'))


def main():
    from private_model_io import bind, unavailable
    from private_archive_read import PrivateArchiveUnavailable
    if len(sys.argv) < 2:
        raise ValueError('An existing model consumer entry point is required')
    entry = (SOURCE / sys.argv[1]).resolve()
    allowed = {'scripts/tick.py', 'scripts/probability_engine.py',
               'scripts/predictive_validation.py', 'tools/wxpredict/wxrd_live.py'}
    if not entry.is_relative_to(SOURCE) or entry.relative_to(SOURCE).as_posix() not in allowed:
        raise ValueError('Unexpected private model consumer')
    sys.argv = [str(entry), *sys.argv[2:]]
    with ExitStack() as stack:
        try:
            stack.enter_context(bind(os.environ['AD4_PRIVATE_MODEL_ROOT'], os.environ['AD4_PRIVATE_MODEL_COMMIT']))
        except (PrivateArchiveUnavailable, ValueError, KeyError, OSError):
            # Never read a stale source candidate after failed preparation.
            # Existing consumers retain their own incumbent/refusal behavior.
            stack.enter_context(unavailable())
            print('Private candidates unavailable; dynamic model reads refused')
        runpy.run_path(str(entry), run_name='__main__')


if __name__ == '__main__':
    main()
