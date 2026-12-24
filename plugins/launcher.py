"""Open a project in a new KiCad window on Windows, Linux and macOS."""
import os
import shutil
import subprocess
import sys
from pathlib import Path


def _candidates():
    name = "kicad.exe" if os.name == "nt" else "kicad"
    dirs = [Path(sys.executable).parent] if sys.executable else []
    try:
        import pcbnew
        # Windows: <KiCad>/bin/Lib/site-packages/pcbnew.py
        dirs += list(Path(pcbnew.__file__).resolve().parents)[:5]
    except Exception:
        pass
    for d in dirs:
        yield d / name
        yield d / "bin" / name
    found = shutil.which(name)
    if found:
        yield Path(found)


def open_project(pro):
    """Returns True if a window was started."""
    pro = str(pro)
    try:
        if sys.platform == "darwin":
            return subprocess.call(["open", "-n", "-a", "KiCad", pro]) == 0
        for exe in _candidates():
            if exe.is_file():
                extra = {"creationflags": 0x00000008} if os.name == "nt" else {"start_new_session": True}
                subprocess.Popen([str(exe), pro], cwd=os.path.dirname(pro), close_fds=True, **extra)
                return True
        if os.name == "nt":
            os.startfile(pro)
            return True
        if shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", pro], start_new_session=True)
            return True
    except OSError:
        pass
    return False
