"""Finds the deployed resources and connects to them.

The connection details are read from the settings of the function app with the
Azure CLI, so no password is stored in a file.
"""

import functools
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESOURCE_GROUP = os.environ.get("RESOURCE_GROUP", "course-registration")

sys.path.insert(0, str(ROOT / "function_app"))


def _az(*arguments):
    result = subprocess.run(["az", *arguments, "--output", "json"], check=True,
                            capture_output=True, text=True)
    return json.loads(result.stdout)


@functools.cache
def connect():
    """Load the settings, so that core.store works here as it does in Azure."""
    if "SQL_SERVER" not in os.environ:
        app = _az("functionapp", "list", "--resource-group", RESOURCE_GROUP)[0]["name"]
        settings = _az("functionapp", "config", "appsettings", "list",
                       "--resource-group", RESOURCE_GROUP, "--name", app)
        os.environ.update({s["name"]: s["value"] for s in settings
                           if s["name"].startswith(("SQL_", "STORAGE_"))})


def query(sql, *values):
    from core import store
    connect()
    with store.transaction() as cursor:
        return store.fetch_all(cursor, sql, *values)


def container(name):
    from azure.storage.blob import ContainerClient
    connect()
    return ContainerClient.from_connection_string(os.environ["STORAGE_CONNECTION"], name)
