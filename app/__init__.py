from __future__ import annotations

from pathlib import Path

import tomllib

APP_BASE_NAME = "ILSpy — декомпилятор C#"


def get_app_version() -> str:
    pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
    try:
        with pyproject.open("rb") as file:
            data = tomllib.load(file)
    except (OSError, tomllib.TOMLDecodeError):
        return ""
    return str(data.get("project", {}).get("version", "")).strip()


def get_app_title() -> str:
    if version := get_app_version():
        return f"{APP_BASE_NAME} v{version}"
    return APP_BASE_NAME
