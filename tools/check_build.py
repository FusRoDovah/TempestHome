"""Starts the built program with empty data folders and checks that its window loads the interface.

    .venv\\Scripts\\python tools\\check_build.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PROGRAM = Path(__file__).resolve().parents[1] / "dist" / "TempestHome" / "TempestHome.exe"


def main() -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        env = {**os.environ, "TEMPESTHOME_HOME": str(Path(folder, "home")), "TEMPESTHOME_PROGRAMS": str(Path(folder, "programs")),
               "TEMPEST_DIR": str(Path(folder, "tempest"))}
        process = subprocess.Popen([str(PROGRAM)], env=env)
        log = Path(folder, "home", "tempesthome.log")
        text = ""
        try:
            for _ in range(90):
                text = log.read_text(encoding="utf-8") if log.exists() else ""
                if "Interface loaded" in text:
                    print("The window opened and loaded the interface")
                    return
                if process.poll() is not None:
                    break
                time.sleep(1)
            sys.exit(f"The program did not start properly:\n{text}")
        finally:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True, check=False)
            process.wait(10)
            time.sleep(1)


if __name__ == "__main__":
    main()
