"""Find and start programs on Windows, Linux and macOS."""
import os
import shutil
import subprocess
import sys
from pathlib import Path


def candidates(program):
    """Places where a KiCad program such as kicad or kicad-cli may be."""
    name = program + (".exe" if os.name == "nt" else "")
    dirs = [Path(sys.executable).parent] if sys.executable else []
    try:
        import pcbnew
        # Windows: <KiCad>/bin/Lib/site-packages/pcbnew.py
        dirs += list(Path(pcbnew.__file__).resolve().parents)[:5]
    except Exception:
        pass
    if sys.platform == "darwin":
        dirs.append(Path("/Applications/KiCad/KiCad.app/Contents/MacOS"))
    for d in dirs:
        yield d / name
        yield d / "bin" / name
    found = shutil.which(name)
    if found:
        yield Path(found)


def show_file(path):
    """Show a file in the file manager."""
    path = Path(path)
    try:
        if os.name == "nt":
            subprocess.Popen('explorer /select,"%s"' % path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path.parent)], start_new_session=True)
    except OSError:
        pass


def open_project(pro):
    """Open a project in a new KiCad window. Returns True if one was started."""
    pro = str(pro)
    try:
        if sys.platform == "darwin":
            return subprocess.call(["open", "-n", "-a", "KiCad", pro]) == 0
        for exe in candidates("kicad"):
            if exe.is_file():
                extra = {"creationflags": subprocess.DETACHED_PROCESS} if os.name == "nt" else {"start_new_session": True}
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
