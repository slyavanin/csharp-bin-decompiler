from __future__ import annotations

import os
import signal
import subprocess
from collections.abc import Callable


def run_process(
    command: list[str],
    on_output: Callable[[str], None],
    on_process: Callable[[subprocess.Popen[str] | None], None] | None = None,
) -> int:
    options = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "bufsize": 1,
    }
    if os.name == "nt":
        options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        options["start_new_session"] = True

    process = subprocess.Popen(command, **options)
    if on_process is not None:
        on_process(process)
    try:
        assert process.stdout
        for line in process.stdout:
            on_output(line)
        return process.wait()
    finally:
        if on_process is not None:
            on_process(None)


def install_or_update_ilspy(
    formatter: Callable[[list[str]], str],
    on_output: Callable[[str], None],
    runner: Callable[[list[str]], int],
) -> int:
    update = ["dotnet", "tool", "update", "--global", "ilspycmd"]
    on_output("\n$ " + formatter(update) + "\n")
    if runner(update) == 0:
        return 0

    install = ["dotnet", "tool", "install", "--global", "ilspycmd"]
    on_output("\nПробую первичную установку.\n$ " + formatter(install) + "\n")
    return runner(install)


def cancel_process(process: subprocess.Popen[str] | None) -> None:
    if not process or process.poll() is not None:
        return
    try:
        if os.name == "nt":
            process.terminate()
        else:
            os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
