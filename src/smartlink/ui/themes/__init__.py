"""Qt stylesheet themes."""

from __future__ import annotations

from importlib import resources


def load_theme(name: str = "dark") -> str:
    filename = "dark.qss" if name != "light" else "light.qss"
    try:
        return resources.files("smartlink.ui.themes").joinpath(filename).read_text(encoding="utf-8")
    except Exception:
        # Fallback for editable installs / source runs
        from pathlib import Path

        path = Path(__file__).with_name(filename)
        return path.read_text(encoding="utf-8")
