"""Upload one sample request, which starts the registration workflow.

    python scripts/submit.py T01-valid
"""

import sys

import run_tests

if len(sys.argv) != 2:
    raise SystemExit(__doc__)
print("Uploaded", run_tests.upload(sys.argv[1], "manual"))
