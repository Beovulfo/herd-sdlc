"""Shared helpers for the test suite."""

import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "tests", "data")


def cli(*args):
    """Run the routeopt command line from the project root."""
    return subprocess.run([sys.executable, "-m", "routeopt", *args],
                          cwd=ROOT, capture_output=True, text=True)


def write(directory, name, content):
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content if isinstance(content, str) else json.dumps(content))
    return path
