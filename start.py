"""Local demo launcher. Run with Python 3.10+ from the extracted project."""

import argparse
import os
import socket
import sqlite3
import subprocess
import sys
import time
import venv
import webbrowser
from pathlib import Path
from threading import Thread

from upgrade import copy_previous

ADDRESS = ("127.0.0.1", 8000)
URL = "http://127.0.0.1:8000/"


def open_when_ready():
    for _ in range(80):
        try:
            with socket.create_connection(ADDRESS, timeout=0.25):
                break
        except OSError:
            time.sleep(0.25)
    else:
        return
    webbrowser.open(URL)


def main():
    if sys.version_info < (3, 10):
        raise SystemExit("Use Python 3.10 or newer. Python 3.12 is recommended.")
    parser = argparse.ArgumentParser(description="Start Daymark locally")
    parser.add_argument(
        "--import-from",
        type=Path,
        help="Old Daymark folder or database (first run only)",
    )
    parser.add_argument(
        "--upgrade", action="store_true", help="Prompt for the old folder"
    )
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--setup-only", action="store_true")
    args = parser.parse_args()
    previous = args.import_from
    if args.upgrade:
        path = (
            input("Paste the path to your OLD Daymark folder and press Enter: ")
            .strip()
            .strip('"')
        )
        if not path:
            raise SystemExit("No folder selected.")
        previous = Path(path)
    if previous:
        previous = previous.resolve()
    os.chdir(Path(__file__).resolve().parent)
    python = Path(".venv") / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        print("Creating the local Python environment...", flush=True)
        venv.create(".venv", with_pip=True)
    requirements = Path("requirements.txt").read_bytes()
    installed = Path(".venv/daymark-requirements.txt")
    if not installed.exists() or installed.read_bytes() != requirements:
        print(
            "Installing dependencies. The first run requires internet access.",
            flush=True,
        )
        subprocess.run(
            [
                python,
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "-r",
                "requirements.txt",
            ],
            check=True,
        )
        installed.write_bytes(requirements)
    if previous:
        try:
            copy_previous(previous, "db.sqlite3")
        except (ValueError, OSError, sqlite3.Error) as exc:
            raise SystemExit(f"Import stopped. {exc}") from exc
        print("Database copied. The original folder is unchanged.", flush=True)
    commands = ["migrate"] if previous else ["migrate", "seed_demo"]
    for command in commands:
        subprocess.run([python, "manage.py", command], check=True)
    if args.setup_only:
        return
    print(f"Open {URL}  |  Stop with Ctrl+C", flush=True)
    if not args.no_browser:
        Thread(target=open_when_ready, daemon=True).start()
    subprocess.run(
        [python, "manage.py", "runserver", "127.0.0.1:8000", "--noreload"], check=True
    )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
