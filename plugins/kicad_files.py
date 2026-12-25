"""Reading and editing KiCad files: schematics, PCBs and project settings.

No KiCad or GUI imports. Edits replace only the text they concern, so the rest
of a file stays exactly as KiCad wrote it.
"""
import json
import os
import re
from pathlib import Path

# The stamps show these project text variables, so sheets added later are
# filled in by KiCad itself.
BOARD_VAR, REV_VAR = "BOARD", "BOARD_REV"
STAMP_DIR = Path(__file__).resolve().parent / "stamps"
STAMPS = (("schematic", "board_manager_sch.kicad_wks"), ("pcbnew", "board_manager_pcb.kicad_wks"))


class BoardManagerError(Exception):
    """A problem to show to the user as is."""


# ---------------------------------------------------------------- parsing

_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|[()]|[^\s()"]+', re.S)


class Node:
    """One (head ...) list. Items are Nodes or (start, end, text) tuples."""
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
    """Parse a KiCad file, keeping positions so that edits leave the rest untouched."""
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
    """The text after the head, or None."""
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


def apply_edits(text, edits):
    """edits: (start, end, new text), not overlapping."""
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
    return apply_edits(text, edits)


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
    return apply_edits(text, edits)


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


def fixed_labels(text, board):
    """Text on the PCB that spells out the board number or a revision."""
    number = int(re.match(r"PCB-(\d+)", board).group(1))
    pattern = re.compile(r"PCB[-_ ]?0*%d(?!\d)|\brev[ ._-]?\d" % number, re.I)
    out = []
    for n in parse(text).walk():
        if n.head in ("gr_text", "gr_text_box"):
            t = " ".join((value(n) or "").split())
            if pattern.search(t):
                out.append(t)
    return list(dict.fromkeys(out))
