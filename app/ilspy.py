from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

MODES = {"Проект C#": "project", "Один файл C#": "csharp", "IL-код": "il"}
LANGUAGES = [
    "Latest",
    "Preview",
    "CSharp14_0",
    "CSharp13_0",
    "CSharp12_0",
    "CSharp11_0",
    "CSharp10_0",
    "CSharp9_0",
    "CSharp8_0",
]


@dataclass(slots=True)
class AppState:
    assembly: str
    output: str
    references: str
    tool: str
    mode: str
    language: str
    nested: bool
    use_pdb: bool
    baml: bool
    dead_code: bool
    dead_stores: bool


def detect_tool(current_tool: str) -> str | None:
    candidates = [
        current_tool.strip(),
        shutil.which("ilspycmd") or "",
        str(Path.home() / ".dotnet/tools/ilspycmd"),
        str(Path.home() / ".dotnet/tools/ilspycmd.exe"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    return None


def load_help(tool: str) -> str:
    try:
        result = subprocess.run(
            [tool, "--help"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout


def find_option(help_text: str, *names: str) -> str | None:
    for name in names:
        pattern = rf"(?<!\S){re.escape(name)}(?=[\s|,=<]|$)"
        if re.search(pattern, help_text):
            return name
    return None


def build_command(state: AppState, help_text: str, validate: bool = True) -> list[str]:
    tool = detect_tool(state.tool)
    source = Path(state.assembly.strip()).expanduser()
    output = Path(state.output.strip()).expanduser()
    references = state.references.strip()
    mode = MODES[state.mode]

    if validate:
        if not tool:
            raise ValueError("ilspycmd не найден. Установите его кнопкой в окне.")
        if not source.is_file() or source.suffix.lower() not in {".dll", ".exe"}:
            raise ValueError("Выберите существующую сборку DLL или EXE.")
        if not state.output.strip():
            raise ValueError("Выберите каталог результата.")
        if references and not Path(references).expanduser().is_dir():
            raise ValueError("Каталог зависимостей не существует.")

    command = [tool or "ilspycmd", "-o", str(output)]
    if mode == "project":
        command.append("-p")
    elif mode == "il":
        command.append("-il")

    optional_values = [
        (state.use_pdb, ("-usepdb", "--use-varnames-from-pdb")),
        (mode == "project" and state.nested, ("--nested-directories",)),
        (mode == "project" and state.baml, ("--decompile-baml",)),
        (state.dead_code, ("--no-dead-code",)),
        (state.dead_stores, ("--no-dead-stores",)),
    ]
    for enabled, aliases in optional_values:
        if enabled and (option := find_option(help_text, *aliases)):
            command.append(option)

    if option := find_option(help_text, "-lv", "--languageversion"):
        command.extend([option, state.language])

    if references:
        option = find_option(help_text, "-r", "--referencepath")
        if validate and not option:
            raise ValueError("Установленная версия ilspycmd не поддерживает каталог зависимостей.")
        if option:
            command.extend([option, str(Path(references).expanduser())])

    if option := find_option(help_text, "--disable-updatecheck"):
        command.append(option)

    command.append(str(source))
    return command


def format_command(command: list[str]) -> str:
    return subprocess.list2cmdline(command) if os.name == "nt" else shlex.join(command)
