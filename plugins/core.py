"""Board Manager core: naming scheme, project copying and title blocks.

Pure Python with no KiCad or GUI imports, so it can be tested on its own and
reused when KiCad 11 replaces today's plugin interface.

Layout:  PCB-0001 - Name / rev0A / "PCB-0001 - Name rev0A.kicad_pro"
"""
import datetime
import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path

VERSION = "0.2.0"
RECORD_FILE = "board_manager.json"

# The stamps show these project text variables, so sheets added later are
# filled in by KiCad itself.
BOARD_VAR, REV_VAR = "BOARD", "BOARD_REV"
STAMP_DIR = Path(__file__).resolve().parent / "stamps"
STAMPS = (("schematic", "board_manager_sch.kicad_wks"), ("pcbnew", "board_manager_pcb.kicad_wks"))

_REV = r"rev[ ._-]?(\d+)([A-Za-z]{0,2})"
FOLDER_RE = re.compile(r"^" + _REV + r"$", re.I)
SUFFIX_RE = re.compile(r"^(.*?)[ _-]+" + _REV + r"$", re.I)
BOARD_RE = re.compile(r"^PCB-\d{4,}( - \S.*)?$")
ILLEGAL_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

SKIP_DIRS = {"production", "__pycache__", ".history", ".git"}
SKIP_FILE_RE = re.compile(
    r"^(_autosave-.*|~.*\.lck|.*\.lck|.*-bak|.*\.bak|fp-info-cache|\.DS_Store|Thumbs\.db)$", re.I)


class BoardManagerError(Exception):
    """A problem to show to the user as is."""


# ---------------------------------------------------------------- naming

def label(rev, variant):
    return "%d%s" % (rev, variant)


def folder_name(rev, variant):
    return "rev" + label(rev, variant)


def next_variant(variant):
    """A -> B, Z -> AA, AZ -> BA."""
    n = 0
    for ch in variant.upper():
        n = n * 26 + ord(ch) - 64
    n += 1
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def _variant_key(v):
    return (len(v), v)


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
        # Normally projects sit in <board>/revXY. If they sit directly in the
        # board folder, new versions are created inside that folder.
        self.in_rev_folder = bool(in_rev)
        self.board_dir = self.project_dir.parent if in_rev else self.project_dir
        in_file = SUFFIX_RE.match(stem)

        # In each list the folder's answer comes first, then the file's.
        file_board = in_file.group(1).strip() if in_file else stem.strip()
        self.boards = _unique(b for b in (self.board_dir.name, file_board) if BOARD_RE.match(b))
        found = [m.groups()[-2:] for m in (in_rev, in_file) if m]
        self.revs = _unique(str(int(r)) for r, _ in found) or ["0"]
        self.variants = _unique(v.upper() for _, v in found) or ["A"]
        self.rev_missing = not found
        self.variant_missing = not any(v for _, v in found)

    @property
    def conflicts(self):
        out = []
        for what, vals in (("board name", self.boards), ("revision", self.revs),
                           ("variant", self.variants)):
            if len(vals) > 1:
                out.append("%s: folder says '%s', file says '%s'" % (what, vals[0], vals[1]))
        return out


def detect(path):
    """path: any .kicad_pcb / .kicad_pro / .kicad_sch of the open project."""
    path = Path(path)
    pro = path.with_suffix(".kicad_pro")
    if not pro.is_file():
        raise BoardManagerError(
            "No project file was found next to:\n%s\n\nOpen the board from its KiCad project "
            "and save it first." % path)
    return Detected(pro.parent, pro.stem)


def existing_versions(board_dir):
    out = set()
    for p in Path(board_dir).iterdir():
        m = FOLDER_RE.match(p.name) if p.is_dir() else None
        if m:
            out.add((int(m.group(1)), (m.group(2) or "A").upper()))
    return out


def next_version(kind, rev, variant, taken):
    """Always one past the highest in use, so a number is never handed out twice."""
    taken = set(taken) | {(rev, variant)}
    if kind == "rev":
        return max(r for r, _ in taken) + 1, "A"
    return rev, next_variant(max((v for r, v in taken if r == rev), key=_variant_key))


# ---------------------------------------------------------------- KiCad files

_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|[()]|[^\s()"]+', re.S)


class Node:
    __slots__ = ("start", "end", "items")

    def __init__(self, start):
        self.start, self.end, self.items = start, None, []

    @property
    def head(self):
        return self.items[0][2] if self.items and isinstance(self.items[0], tuple) else None

    def nodes(self, name):
        return [i for i in self.items if isinstance(i, Node) and i.head == name]

    def walk(self):
        todo = [self]
        while todo:
            n = todo.pop()
            yield n
            todo.extend(i for i in n.items if isinstance(i, Node))


def parse(text):
    root, stack = None, []
    for m in _TOKEN.finditer(text):
        t = m.group()
        if t == "(":
            n = Node(m.start())
            if stack:
                stack[-1].items.append(n)
            elif root is None:
                root = n
            else:
                raise BoardManagerError("unexpected data after the end of the file")
            stack.append(n)
        elif t == ")":
            if not stack:
                raise BoardManagerError("unbalanced brackets")
            stack.pop().end = m.end()
        elif stack:
            stack[-1].items.append((m.start(), m.end(), t))
    if root is None or stack:
        raise BoardManagerError("the file is empty or incomplete")
    return root


def quote(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def unquote(t):
    if not t.startswith('"'):
        return t
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "r": "\r", "t": "\t"}.get(m.group(1), m.group(1)),
                  t[1:-1], flags=re.S)


def value(node, index=1):
    try:
        return unquote(node.items[index][2])
    except (IndexError, TypeError):
        return None


def read_text(path):
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def write_text(path, text):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def _apply(text, edits):
    for start, end, new in sorted(edits, reverse=True):
        text = text[:start] + new + text[end:]
    return text


def _title_edits(text, root, title, rev):
    nl = "\r\n" if "\r\n" in text else "\n"
    blocks = root.nodes("title_block")
    if not blocks:
        after = None
        for name in ("paper", "uuid", "general", "generator_version", "generator", "version"):
            if root.nodes(name):
                after = root.nodes(name)[0].end
                break
        if after is None:
            raise BoardManagerError("no place for a title block was found")
        block = "{0}\t(title_block{0}\t\t(title {1}){0}\t\t(rev {2}){0}\t)".format(
            nl, quote(title), quote(rev))
        return [(after, after, block)]
    tb, edits, insert = blocks[0], [], ""
    head_end = tb.items[0][1]
    titles, revs, dates = tb.nodes("title"), tb.nodes("rev"), tb.nodes("date")
    if titles:
        edits.append((titles[0].start, titles[0].end, "(title %s)" % quote(title)))
    else:
        insert = "%s\t\t(title %s)" % (nl, quote(title))
    if revs:
        edits.append((revs[0].start, revs[0].end, "(rev %s)" % quote(rev)))
    else:
        anchor = (dates or titles)
        line = "%s\t\t(rev %s)" % (nl, quote(rev))
        if anchor:
            edits.append((anchor[0].end, anchor[0].end, line))
        else:
            insert += line
    if insert:
        edits.append((head_end, head_end, insert))
    return edits


def update_schematic(text, old, new, title, rev):
    root = parse(text)
    if root.head != "kicad_sch":
        raise BoardManagerError("this is not a KiCad schematic")
    edits = _title_edits(text, root, title, rev)
    if old != new:
        for inst in (n for n in root.walk() if n.head == "instances"):
            projects = inst.nodes("project")
            if not any(value(p) == old for p in projects):
                continue
            for p in projects:
                if value(p) == old:
                    edits.append((p.items[1][0], p.items[1][1], quote(new)))
                elif value(p) == new:   # stale leftover that would clash
                    edits.append((p.start, p.end, ""))
    return _apply(text, edits)


def update_board(text, old, new, title, rev):
    root = parse(text)
    if root.head != "kicad_pcb":
        raise BoardManagerError("this is not a KiCad PCB")
    edits = _title_edits(text, root, title, rev)
    for n in root.walk():
        if n.head == "sheetfile" and value(n) == old + ".kicad_sch":
            edits.append((n.items[1][0], n.items[1][1], quote(new + ".kicad_sch")))
    for prop in root.nodes("property"):     # KiCad's own copy of the text variables
        new_value = {BOARD_VAR: title, REV_VAR: rev}.get(value(prop))
        if new_value is not None and len(prop.items) > 2:
            edits.append((prop.items[2][0], prop.items[2][1], quote(new_value)))
    return _apply(text, edits)


def update_json(text, old, new):
    """Rename "<old>.kicad_xxx" file names without reformatting the file."""
    for ascii_only in (True, False):
        o = json.dumps(old, ensure_ascii=ascii_only)[1:-1]
        n = json.dumps(new, ensure_ascii=ascii_only)[1:-1]
        text = re.sub('"' + re.escape(o) + r'(?=\.kicad_[a-z]+")', lambda m: '"' + n, text)
    json.loads(text)
    return text


def update_project(text, old, new, title, rev):
    """Rename references, set the text variables and select the stamps.

    A drawing sheet the user chose is kept. Returns (text, stamps used).
    """
    pro = json.loads(update_json(text, old, new))
    pro.setdefault("text_variables", {}).update({BOARD_VAR: title, REV_VAR: rev})
    used = []
    for section, stamp in STAMPS:
        settings = pro.setdefault(section, {})
        current = settings.get("page_layout_descr_file") or ""
        if not current or current.replace("\\", "/").rsplit("/", 1)[-1] == stamp:
            settings["page_layout_descr_file"] = "${KIPRJMOD}/" + stamp
            used.append(stamp)
    out = json.dumps(pro, indent=2, ensure_ascii=False) + "\n"
    return out.replace("\n", "\r\n") if "\r\n" in text else out, used


def title_block(text):
    """(title, rev) as stored in a schematic or PCB file."""
    tb = parse(text).nodes("title_block")
    if not tb:
        return None, None
    return tuple(value(n[0]) if n else None for n in (tb[0].nodes("title"), tb[0].nodes("rev")))


def sheet_files(project_dir, stem):
    """All schematic files used by the project -> (inside project, outside, missing)."""
    base = Path(project_dir).resolve()
    todo = [base / (stem + ".kicad_sch")]
    try:
        pro = json.loads(read_text(base / (stem + ".kicad_pro")))
        for s in pro.get("schematic", {}).get("top_level_sheets", []):
            todo.append(base / s["filename"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    inside, outside, missing, seen = [], [], [], set()
    while todo:
        p = Path(os.path.normpath(todo.pop(0)))
        if p in seen:
            continue
        seen.add(p)
        if not p.is_file():
            missing.append(p)
            continue
        if base not in p.parents:
            outside.append(p)
            continue
        inside.append(p)
        try:
            root = parse(read_text(p))
        except (BoardManagerError, UnicodeDecodeError) as e:
            raise BoardManagerError("%s could not be read: %s" % (p.name, e))
        for sheet in root.nodes("sheet"):
            for prop in sheet.nodes("property"):
                if value(prop) in ("Sheetfile", "Sheet file"):
                    f = (value(prop, 2) or "").replace("${KIPRJMOD}", str(base))
                    todo.append(p.parent / f.replace("\\", "/"))
    return inside, outside, missing


# ---------------------------------------------------------------- creating versions

class Plan:
    """Everything that will happen, worked out before anything is written."""

    def __init__(self, det, kind, board, rev, variant):
        board = board.strip()
        if ILLEGAL_RE.search(board) or board.endswith("."):
            raise BoardManagerError("The board name contains characters Windows doesn't allow "
                                    "in file names.")
        if not BOARD_RE.match(board):
            raise BoardManagerError("The board name must look like:\nPCB-0001 - Stepper driver")
        if not re.match(r"^\d+$", str(rev).strip()):
            raise BoardManagerError("The revision must be a number, such as 0.")
        if not re.match(r"^[A-Za-z]{1,2}$", variant.strip()):
            raise BoardManagerError("The variant must be a letter, such as A.")
        self.det, self.kind, self.board = det, kind, board
        self.source = (int(rev), variant.strip().upper())
        taken = existing_versions(det.board_dir)
        self.target = next_version(kind, self.source[0], self.source[1], taken)

        # A project without rev/variant in its names first gets a correctly
        # named copy of itself; the original is never renamed or changed.
        self.targets = [self.target]
        proper = (det.in_rev_folder
                  and det.project_dir.name.lower() == folder_name(*self.source).lower()
                  and det.stem == self.stem(self.source))
        self.base_exists = False
        if not proper:
            if (det.board_dir / folder_name(*self.source)).exists():
                self.base_exists = det.project_dir.name.lower() != folder_name(*self.source).lower()
            else:
                self.targets.insert(0, self.source)

        self.unsaved = unsaved_files(det.project_dir)
        self.sheets, self.outside, self.missing = sheet_files(det.project_dir, det.stem)
        for v in self.targets:
            if self.folder(v).exists():
                raise BoardManagerError("%s already exists. Nothing was changed." % self.folder(v))

    def stem(self, v):
        return "%s %s" % (self.board, folder_name(*v))

    def folder(self, v):
        return self.det.board_dir / folder_name(*v)

    def project_file(self, v=None):
        v = v or self.target
        return self.folder(v) / (self.stem(v) + ".kicad_pro")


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
                        or (top and not det.in_rev_folder and FOLDER_RE.match(n))):
                    skip.add(n)
            elif SKIP_FILE_RE.match(n) or n == RECORD_FILE:
                skip.add(n)
        return skip
    return ignore


def _build(plan, version, tmp, notes):
    det, old, new = plan.det, plan.det.stem, plan.stem(version)
    rev = label(*version)
    shutil.copytree(det.project_dir, tmp, ignore=_ignore(det), dirs_exist_ok=True)

    base = det.project_dir.resolve()
    if not (tmp / (old + ".kicad_pcb")).exists():
        notes.append("This project has no PCB file, so only the schematic was updated.")

    def edit(path, func, *args):
        try:
            write_text(path, func(read_text(path), *args))
        except (BoardManagerError, ValueError) as e:
            raise BoardManagerError("%s could not be updated: %s" % (path.name, e))

    for sheet in plan.sheets:
        edit(tmp / sheet.relative_to(base), update_schematic, old, new, plan.board, rev)
    pcb = tmp / (old + ".kicad_pcb")
    if pcb.exists():
        edit(pcb, update_board, old, new, plan.board, rev)
        for t in silkscreen_labels(read_text(pcb), plan.board):
            notes.append("The PCB has fixed text that may need updating by hand: \"%s\"" % t)
    try:
        pro = tmp / (old + ".kicad_pro")
        text, stamps = update_project(read_text(pro), old, new, plan.board, rev)
        write_text(pro, text)
    except (ValueError, AttributeError) as e:
        raise BoardManagerError("%s.kicad_pro could not be updated: %s" % (old, e))
    for _, stamp in STAMPS:
        if stamp in stamps:
            shutil.copyfile(STAMP_DIR / stamp, tmp / stamp)
    if len(stamps) < len(STAMPS):
        notes.append("Your own drawing sheet was kept. To show the board and rev on new pages, "
                     "use ${%s} and ${%s} in it." % (BOARD_VAR, REV_VAR))
    for ext in (".kicad_prl", ".kicad_jobset"):
        if (tmp / (old + ext)).exists():
            edit(tmp / (old + ext), update_json, old, new)

    for p in list(tmp.iterdir()):
        if p.is_file() and p.name.startswith(old + ".kicad_"):
            p.rename(p.with_name(new + p.name[len(old):]))

    write_text(tmp / RECORD_FILE, json.dumps({
        "board": plan.board, "revision": version[0], "variant": version[1],
        "created_from": det.project_dir.name, "created_from_project": old,
        "created": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "board_manager": VERSION}, indent=2, ensure_ascii=False) + "\n")

    # Check the copy before it gets its final name.
    for sheet in plan.sheets:
        rel = sheet.relative_to(base)
        name = rel.with_name(new + ".kicad_sch") if str(rel) == old + ".kicad_sch" else rel
        if title_block(read_text(tmp / name)) != (plan.board, rev):
            raise BoardManagerError("the title block check failed for %s" % name)
    pcb = tmp / (new + ".kicad_pcb")
    if pcb.exists() and title_block(read_text(pcb)) != (plan.board, rev):
        raise BoardManagerError("the title block check failed for the PCB")
    if not (tmp / (new + ".kicad_pro")).exists():
        raise BoardManagerError("the project file is missing from the copy")

    old_paths = {str(det.project_dir), det.project_dir.as_posix()}
    for p in tmp.rglob("*"):
        if p.is_file() and (p.suffix.startswith(".kicad_") or p.name.endswith("-lib-table")):
            text = p.read_text(encoding="utf-8", errors="replace")
            if any(s in text or s.replace("\\", "\\\\") in text for s in old_paths):
                notes.append("%s still points to a file in the old folder." % p.name)


def silkscreen_labels(text, board):
    number = int(re.match(r"PCB-(\d+)", board).group(1))
    pattern = re.compile(r"PCB[-_ ]?0*%d(?!\d)|\brev[ ._-]?\d" % number, re.I)
    out = []
    for n in parse(text).walk():
        if n.head in ("gr_text", "gr_text_box"):
            t = " ".join((value(n) or "").split())
            if pattern.search(t):
                out.append(t)
    return _unique(out)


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
    """Create the planned folders. Returns notes for the user."""
    notes, built, done = [], [], []
    try:
        for v in plan.targets:
            # Not tempfile.mkdtemp: on Windows it gives the folder private permissions.
            tmp = plan.det.board_dir / (".bm-tmp-" + uuid.uuid4().hex[:12])
            tmp.mkdir()
            built.append((tmp, plan.folder(v)))
            _build(plan, v, tmp, notes)
            shutil.copystat(plan.det.project_dir, tmp)
        for tmp, final in built:
            if final.exists():
                raise BoardManagerError("%s already exists." % final)
            _move(tmp, final)
            done.append(final)
    except (BoardManagerError, OSError, UnicodeError, shutil.Error) as e:
        for tmp, _ in built:
            shutil.rmtree(tmp, ignore_errors=True)
        made = ("\n\nThis was already created: " + ", ".join(p.name for p in done)) if done else ""
        raise BoardManagerError("The copy was not created: %s\n\nYour original project was not "
                                "changed.%s" % (e, made))
    for p in plan.outside:
        notes.append("Sheet outside the project folder, shared and left as is: %s" % p)
    for p in plan.missing:
        notes.append("Sheet file not found: %s" % p.name)
    return _unique(notes)
