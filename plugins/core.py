"""The naming scheme, and copying a project into a new revision.

No KiCad or GUI imports, so it can be tested on its own and reused when KiCad 11
replaces today's plugin interface.

Layout:  PCB-0001 - Name / rev0 / "PCB-0001 - Name rev0.kicad_pro"

A revision is a change to the PCB itself. Different parts on the same PCB are
KiCad design variants inside the project.
"""
import datetime
import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path

from . import kicad_files as kf
from .kicad_files import STAMP_DIR, STAMPS, BoardManagerError

VERSION = "1.2.0"
RECORD_FILE = "board_manager.json"

# The optional letter is read only to recognise folders made by versions before
# 0.3, such as rev0A.
_REV = r"rev[ ._-]?(\d+)([A-Za-z]{0,2})"
FOLDER_RE = re.compile(r"^" + _REV + r"$", re.I)
SUFFIX_RE = re.compile(r"^(.*?)[ _-]+" + _REV + r"$", re.I)
BOARD_RE = re.compile(r"^PCB-\d{4,}( - \S.*)?$")
ILLEGAL_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

SKIP_DIRS = {"production", "export", "__pycache__", ".history", ".git"}
SKIP_FILE_RE = re.compile(
    r"^(_autosave-.*|~.*\.lck|.*\.lck|.*-bak|.*\.bak|fp-info-cache|\.DS_Store|Thumbs\.db)$", re.I)


# ---------------------------------------------------------------- naming

def folder_name(rev):
    return "rev%d" % rev


def _unique(values):
    out = []
    for v in values:
        if v and v not in out:
            out.append(v)
    return out


class Detected:
    """What the folder and file names say about the open project."""

    def __init__(self, project_dir, stem):
        self.project_dir = Path(project_dir)
        self.stem = stem
        in_rev = FOLDER_RE.match(self.project_dir.name)
        self.complete = bool(in_rev and not in_rev.group(2))
        # Normally projects sit in <board>/revN. If they sit directly in the
        # board folder, revisions are created inside that folder.
        in_board = in_rev or BOARD_RE.match(self.project_dir.parent.name)
        self.board_dir = self.project_dir.parent if in_board else self.project_dir
        in_file = SUFFIX_RE.match(stem)

        # In each list the folder's answer comes first, then the file's.
        file_board = in_file.group(1).strip() if in_file else stem.strip()
        self.boards = _unique(b for b in (self.board_dir.name, file_board) if BOARD_RE.match(b))
        found = [m.groups()[-2:] for m in (in_rev, in_file) if m]
        self.revs = _unique(str(int(r)) for r, _ in found) or ["0"]
        self.rev_missing = not found
        self.has_stamp = (self.project_dir / STAMPS[0][1]).exists()

    @property
    def conflicts(self):
        return ["%s: folder says '%s', file says '%s'" % (what, vals[0], vals[1])
                for what, vals in (("board name", self.boards), ("revision", self.revs))
                if len(vals) > 1]


def detect(path):
    """path: any .kicad_pcb / .kicad_pro / .kicad_sch of the open project."""
    path = Path(path)
    pro = path.with_suffix(".kicad_pro")
    if not pro.is_file():
        raise BoardManagerError(
            "No project file was found next to:\n%s\n\nOpen the board from its KiCad project "
            "and save it first." % path)
    return Detected(pro.parent, pro.stem)


def next_rev(det, rev):
    """Always one past the highest in use, so a number is never handed out twice."""
    found = (FOLDER_RE.match(p.name) for p in det.board_dir.iterdir() if p.is_dir())
    return max([rev] + [int(m.group(1)) for m in found if m]) + 1


def existing_first(det, rev):
    """Project file of the revision an incomplete project already became, if any."""
    if det.complete:
        return None
    files = sorted((det.board_dir / folder_name(rev)).glob("*.kicad_pro"))
    named = [f for f in files if f.stem.lower().endswith(" " + folder_name(rev))]
    return (named or files or [None])[0]


# ---------------------------------------------------------------- creating revisions

class Plan:
    """Everything that will happen, worked out before anything is written."""

    def __init__(self, det, board, rev):
        board = board.strip()
        if ILLEGAL_RE.search(board) or board.endswith("."):
            raise BoardManagerError("The board name contains characters Windows doesn't allow "
                                    "in file names.")
        if not BOARD_RE.match(board):
            raise BoardManagerError("The board name must look like:\nPCB-0001 - Stepper driver")
        if not re.match(r"^\d+$", str(rev).strip()):
            raise BoardManagerError("The revision must be a number, such as 0.")
        self.det, self.board = det, board
        # A project that isn't in a revN folder yet can only become that
        # revision. Further revisions are always created from there.
        self.first = not det.complete
        self.target = int(rev) if self.first else next_rev(det, int(rev))

        self.sheets, self.outside, self.missing = kf.sheet_files(det.project_dir, det.stem)
        self.stem = "%s %s" % (board, folder_name(self.target))
        self.folder = det.board_dir / folder_name(self.target)
        self.project_file = self.folder / (self.stem + ".kicad_pro")
        if self.folder.exists():
            raise BoardManagerError("%s already exists. Nothing was changed." % self.folder)


def unsaved_files(project_dir):
    """KiCad keeps an _autosave- copy next to a file while it has unsaved changes."""
    out = []
    for a in Path(project_dir).rglob("_autosave-*"):
        orig = a.with_name(a.name[len("_autosave-"):])
        try:
            if not orig.exists() or a.stat().st_mtime > orig.stat().st_mtime:
                out.append(orig.name)
        except OSError:
            pass
    return sorted(out)


def _ignore(det):
    src = os.path.normcase(str(det.project_dir))

    def ignore(folder, names):
        skip = set()
        top = os.path.normcase(str(folder)) == src
        for n in names:
            if os.path.isdir(os.path.join(folder, n)):
                if (n.lower() in SKIP_DIRS or n.lower().endswith("-backups")
                        or n.startswith(".bm-tmp-")
                        or (top and det.board_dir == det.project_dir and FOLDER_RE.match(n))):
                    skip.add(n)
            elif SKIP_FILE_RE.match(n) or n == RECORD_FILE:
                skip.add(n)
        return skip
    return ignore


def _edit(path, func, *args):
    try:
        kf.write_text(path, func(kf.read_text(path), *args))
    except (BoardManagerError, ValueError) as e:
        raise BoardManagerError("%s could not be updated: %s" % (path.name, e))


def _build(plan, tmp, notes):
    """Fill tmp with the finished copy."""
    det, old, new, rev = plan.det, plan.det.stem, plan.stem, str(plan.target)
    shutil.copytree(det.project_dir, tmp, ignore=_ignore(det), dirs_exist_ok=True)

    for sheet in plan.sheets:
        _edit(tmp / sheet.relative_to(det.project_dir.resolve()), kf.update_schematic,
              old, new, plan.board, rev)
    pcb = tmp / (old + ".kicad_pcb")
    if pcb.exists():
        _edit(pcb, kf.update_board, old, new, plan.board, rev)
        for label in kf.fixed_labels(kf.read_text(pcb), plan.board):
            notes.append("The PCB has fixed text that may need updating by hand: \"%s\"" % label)
    else:
        notes.append("This project has no PCB file, so only the schematic was updated.")
    for ext in (".kicad_prl", ".kicad_jobset"):
        if (tmp / (old + ext)).exists():
            _edit(tmp / (old + ext), kf.update_json, old, new)
    _update_project(plan, tmp, notes)

    for p in list(tmp.iterdir()):
        if p.is_file() and p.name.startswith(old + ".kicad_"):
            p.rename(p.with_name(new + p.name[len(old):]))
    kf.write_text(tmp / RECORD_FILE, json.dumps({
        "board": plan.board, "revision": plan.target,
        "created_from": det.project_dir.name, "created_from_project": old,
        "created": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "board_manager": VERSION}, indent=2, ensure_ascii=False) + "\n")


def _update_project(plan, tmp, notes):
    pro = tmp / (plan.det.stem + ".kicad_pro")
    try:
        text, stamps = kf.update_project(kf.read_text(pro), plan.det.stem, plan.stem, plan.board,
                                         str(plan.target))
    except (ValueError, AttributeError) as e:
        raise BoardManagerError("%s could not be updated: %s" % (pro.name, e))
    kf.write_text(pro, text)
    for stamp in stamps:
        shutil.copyfile(STAMP_DIR / stamp, tmp / stamp)
    if len(stamps) < len(STAMPS):
        notes.append("Your own drawing sheet was kept. To show the board and rev on new pages, "
                     "use ${%s} and ${%s} in it." % (kf.BOARD_VAR, kf.REV_VAR))


def _check(plan, tmp, notes):
    """Check the copy before it gets its final name."""
    det, expected = plan.det, (plan.board, str(plan.target))
    if not (tmp / (plan.stem + ".kicad_pro")).exists():
        raise BoardManagerError("the project file is missing from the copy")
    files = [sheet.relative_to(det.project_dir.resolve()) for sheet in plan.sheets]
    files = [Path(plan.stem + ".kicad_sch") if str(f) == det.stem + ".kicad_sch" else f for f in files]
    pcb = Path(plan.stem + ".kicad_pcb")
    for f in files + ([pcb] if (tmp / pcb).exists() else []):
        if kf.title_block(kf.read_text(tmp / f)) != expected:
            raise BoardManagerError("the title block check failed for %s" % f)

    old_paths = {str(det.project_dir), det.project_dir.as_posix()}
    for p in tmp.rglob("*"):
        if p.is_file() and (p.suffix.startswith(".kicad_") or p.name.endswith("-lib-table")):
            text = p.read_text(encoding="utf-8", errors="replace")
            if any(s in text or s.replace("\\", "\\\\") in text for s in old_paths):
                notes.append("%s still points to a file in the old folder." % p.name)


def _move(src, dst):
    # Antivirus and sync tools on Windows can hold a new folder for a moment.
    for wait in (0.2, 0.5, 1, 2, None):
        try:
            os.rename(src, dst)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def execute(plan):
    """Create the planned folder. Returns notes for the user."""
    notes = []
    # Not tempfile.mkdtemp: on Windows it gives the folder private permissions.
    tmp = plan.det.board_dir / (".bm-tmp-" + uuid.uuid4().hex[:12])
    final = plan.folder
    try:
        tmp.mkdir()
        _build(plan, tmp, notes)
        _check(plan, tmp, notes)
        shutil.copystat(plan.det.project_dir, tmp)
        if final.exists():
            raise BoardManagerError("%s already exists." % final)
        _move(tmp, final)
    except (BoardManagerError, OSError, UnicodeError, shutil.Error) as e:
        shutil.rmtree(tmp, ignore_errors=True)
        raise BoardManagerError("The copy was not created: %s\n\nYour original project was not "
                                "changed." % e)
    for p in plan.outside:
        notes.append("Sheet outside the project folder, shared and left as is: %s" % p)
    for p in plan.missing:
        notes.append("Sheet file not found: %s" % p.name)
    return _unique(notes)
