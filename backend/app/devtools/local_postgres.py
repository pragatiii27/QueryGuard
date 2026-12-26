"""Run a private PostgreSQL for this project, using the programs already installed.

It has its own data folder and port, so it never touches your other databases.
Usage: python -m app.devtools.local_postgres start|stop
"""

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

from app.core.config import REPO_ROOT, AdminSettings, get_admin_settings

LOCAL_DIR = REPO_ROOT / ".local"
DATA_DIR = LOCAL_DIR / "pgdata"
LOG_FILE = LOCAL_DIR / "postgres.log"
OLDEST_SUPPORTED = 16
EXE = ".exe" if os.name == "nt" else ""
# A hidden console of its own, so closing the start window does not kill the database.
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def newest_supported(version_folders: Iterable[Path]) -> Path | None:
    """Pick the newest `.../PostgreSQL/<version>` folder that we support."""
    found = [
        (int(folder.name), folder)
        for folder in version_folders
        if re.fullmatch(r"\d+", folder.name)
        and int(folder.name) >= OLDEST_SUPPORTED
        and (folder / "bin" / f"initdb{EXE}").is_file()
    ]
    return max(found)[1] if found else None


def find_bin() -> Path:
    if override := os.environ.get("PG_BIN"):
        return Path(override)
    roots = [
        Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "PostgreSQL",
        Path("/usr/lib/postgresql"),
    ]
    for root in roots:
        if root.is_dir() and (folder := newest_supported(root.iterdir())):
            return folder / "bin"
    if on_path := shutil.which("pg_ctl"):
        return Path(on_path).parent
    sys.exit(f"PostgreSQL {OLDEST_SUPPORTED} or newer was not found. Install it, or set PG_BIN.")


def _run(program: Path, *args: str) -> int:
    # Output is not captured: the database would keep the pipe open and we would wait forever.
    return subprocess.run(  # noqa: S603 - fixed programs and arguments, no shell
        [str(program), *args],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=HIDDEN,
        check=False,
    ).returncode


def _create(bin_dir: Path, settings: AdminSettings) -> None:
    LOCAL_DIR.mkdir(exist_ok=True)
    password_file = LOCAL_DIR / "initdb-password"
    password_file.write_text(settings.postgres_password.get_secret_value(), encoding="utf-8")
    try:
        code = _run(
            bin_dir / f"initdb{EXE}",
            f"--pgdata={DATA_DIR}",
            f"--username={settings.postgres_user}",
            f"--pwfile={password_file}",
            "--auth=scram-sha-256",
            "--encoding=UTF8",
            "--locale=C",
        )
    finally:
        password_file.unlink()
    if code:
        sys.exit(f"Could not create the database folder {DATA_DIR} (initdb exit code {code}).")


def _is_running(pg_ctl: Path) -> bool:
    return _run(pg_ctl, "status", "-D", str(DATA_DIR)) == 0


def start(settings: AdminSettings) -> None:
    bin_dir = find_bin()
    pg_ctl = bin_dir / f"pg_ctl{EXE}"
    if not (DATA_DIR / "PG_VERSION").is_file():
        print(f"Creating a private database in {DATA_DIR}")
        _create(bin_dir, settings)
    if _is_running(pg_ctl):
        print("The database is already running.")
        return
    code = _run(
        pg_ctl, "start", "-w", "-t", "60",
        "-D", str(DATA_DIR), "-l", str(LOG_FILE), "-o", f"-p {settings.db_port}",
    )  # fmt: skip
    if code:
        sys.exit(f"PostgreSQL did not start. Is port {settings.db_port} in use? See {LOG_FILE}")
    print(f"The database is running on port {settings.db_port}.")


def stop() -> None:
    pg_ctl = find_bin() / f"pg_ctl{EXE}"
    if not _is_running(pg_ctl):
        print("The database is not running.")
        return
    if _run(pg_ctl, "stop", "-w", "-m", "fast", "-D", str(DATA_DIR)):
        sys.exit(f"PostgreSQL did not stop. See {LOG_FILE}")
    print("The database has stopped.")


def main() -> None:
    match sys.argv[1:]:
        case ["start"]:
            start(get_admin_settings())
        case ["stop"]:
            stop()
        case _:
            sys.exit("Usage: python -m app.devtools.local_postgres start|stop")


if __name__ == "__main__":
    main()
