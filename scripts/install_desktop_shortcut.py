"""Create Windows one-click PitchLine shortcuts on the Desktop and workspace."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pitchline.desktop_icon import ensure_desktop_icon


def resolve_pythonw_executable() -> Path:
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        return exe
    candidate = exe.with_name("pythonw.exe")
    return candidate if candidate.is_file() else exe


def install_shortcuts(project_root: Path | None = None) -> list[Path]:
    root = (project_root or Path(__file__).resolve().parent.parent).resolve()
    icon_path = ensure_desktop_icon(root / "pitchline" / "assets" / "pitchline.ico").resolve()
    pythonw = resolve_pythonw_executable().resolve()

    desktop_dir = Path.home() / "Desktop"
    targets = [
        desktop_dir / "PitchLine.lnk",
        root / "PitchLine.lnk",
    ]

    if os.name != "nt":
        raise RuntimeError("Windows shortcuts (.lnk) can only be created on Windows.")

    ps_lines = ["$WshShell = New-Object -ComObject WScript.Shell"]
    for lnk_path in targets:
        lnk_path.parent.mkdir(parents=True, exist_ok=True)
        escaped_lnk = str(lnk_path).replace("'", "''")
        escaped_target = str(pythonw).replace("'", "''")
        escaped_cwd = str(root).replace("'", "''")
        escaped_icon = str(icon_path).replace("'", "''")
        ps_lines.extend([
            f"$sc = $WshShell.CreateShortcut('{escaped_lnk}')",
            f"$sc.TargetPath = '{escaped_target}'",
            "$sc.Arguments = '-m pitchline.desktop'",
            f"$sc.WorkingDirectory = '{escaped_cwd}'",
            f"$sc.IconLocation = '{escaped_icon}'",
            "$sc.Description = 'PitchLine - Local Football Match Analysis'",
            "$sc.Save()",
        ])

    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", "; ".join(ps_lines)],
        check=True,
    )
    return targets


if __name__ == "__main__":
    created = install_shortcuts()
    for path in created:
        print(f"Installed shortcut: {path}")
