"""Run a SQL query and print the rows.

    python scripts/query.py "SELECT * FROM StepErrors"
"""

import sys

import azure_env

if len(sys.argv) != 2:
    sys.exit(__doc__)

rows = azure_env.query(sys.argv[1])
if rows:
    print(" | ".join(rows[0]))
for row in rows:
    print(" | ".join(str(value) for value in row.values()))
print(f"({len(rows)} rows)")
