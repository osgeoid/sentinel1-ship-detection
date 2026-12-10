"""Read the logins of the tutorial from a .env file in the root of the repository.

The file holds lines of the form NAME=value (see .env.example). It is listed in .gitignore and never committed.
A variable that is already set in the environment is not replaced, so on GitHub Actions the repository secrets are
used and no .env file is needed. Values are never printed.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_env(path: Path = ROOT / ".env") -> list[str]:
    """Put the variables of the file into os.environ where they are not set yet; return the names that were taken."""
    if not path.is_file():
        return []
    taken = []
    for n, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        name, sep, value = line.partition("=")
        name, value = name.strip(), value.strip()
        if not sep or not name.isidentifier():
            raise SystemExit(f"{path.name}, line {n}: expected NAME=value")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        if value and not os.environ.get(name):
            os.environ[name] = value
            taken.append(name)
    return taken
