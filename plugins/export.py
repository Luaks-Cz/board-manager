"""Export one variant of a board as a zip with everything needed to build it.

No KiCad or GUI imports. The work is done by kicad-cli, InteractiveHtmlBom and
Fabrication Toolkit, each as a separate process on the saved files.
"""
import csv
import datetime
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from . import core, launcher
from . import kicad_files as kf

EXPORT_DIR = "export"
VARIANT_RE = re.compile(r"^[A-Z]{1,2}$")
PART_ID_RE = re.compile(r"^P-\d{4,}$")
SHOPS = ("TME", "Mouser")       # every other distributor goes to "other"

# Accepted spellings of the part fields, compared without case and punctuation.
FIELD_NAMES = {
    "part_number": ("partno", "partnumber", "mpn", "manufacturerpartnumber", "manufacturerpartno"),
    "manufacturer": ("manufacturer", "mfr"),
    "distributor": ("distributor", "supplier"),
    "order_code": ("ordercode",),
    "link": ("link", "url"),
    "part_id": ("partid",),
}


class ExportError(kf.BoardManagerError):
    pass


def check_variant(variant):
    if variant and not VARIANT_RE.match(variant):
        raise ExportError(
            "The active KiCad variant is called \"%s\".\n\nBoard Manager puts the variant name right "
            "after the revision, as in rev0B, so it must be one or two capital letters. Rename it "
            "in the schematic editor's Symbol Fields Table, update the PCB from the schematic, "
            "then try again." % variant)


# ---------------------------------------------------------------- tools

class Tools:
    """Finds the programs. plugin_dirs: folders that contain installed plugins."""

    def __init__(self, plugin_dirs=()):
        self.cli = self._find_cli()
        self.python = self._find_python()
        self.ibom = self._find(plugin_dirs, "generate_interactive_bom.py")
        self.toolkit = self._find(plugin_dirs, "transformations.csv", "cli.py")

    @staticmethod
    def _find_cli():
        for exe in launcher.candidates("kicad-cli"):
            if exe.is_file():
                return exe
        raise ExportError("KiCad's command-line tool (kicad-cli) was not found.")

    def _find_python(self):
        folder = Path(self.cli).resolve().parent
        for p in (folder / "python.exe",
                  folder.parent / "Frameworks/Python.framework/Versions/Current/bin/python3"):
            if p.is_file():
                return p
        if "python" in Path(sys.executable or "").name.lower():
            return Path(sys.executable)
        return Path(shutil.which("python3") or "python3")

    @staticmethod
    def _find(plugin_dirs, *names):
        for base in plugin_dirs:
            for first in sorted(Path(base).glob("*/" + names[0])) + sorted(
                    Path(base).glob("*/InteractiveHtmlBom/" + names[0])):
                if all((first.parent / n).is_file() for n in names):
                    return first.parent
        return None


def _run(args, cwd=None, env=None):
    full = dict(os.environ, PYTHONUTF8="1", **(env or {}))
    extra = {}
    if os.name == "nt":
        # KiCad sets these for its own embedded Python; they confuse a separate one.
        full.pop("PYTHONHOME", None)
        full.pop("PYTHONPATH", None)
        extra["creationflags"] = subprocess.CREATE_NO_WINDOW
    r = subprocess.run([str(a) for a in args], cwd=cwd and str(cwd), env=full,
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       **extra)
    return r.returncode, r.stdout.decode("utf-8", errors="replace").strip()


def _tail(text):
    return "\n".join(text.splitlines()[-6:]) or "no message"


# ---------------------------------------------------------------- parts

def find_fields(names):
    """{"part_number": "Part No.", ...} for the names used in the schematic."""
    out = {}
    for key, accepted in FIELD_NAMES.items():
        for n in sorted(names):
            if re.sub(r"[^a-z0-9]", "", n.lower()) in accepted:
                out[key] = n
                break
    return out


def schematic_fields(sheets):
    names = set()
    for sheet in sheets:
        for symbol in kf.parse(kf.read_text(sheet)).nodes("symbol"):
            names.update(kf.value(p) for p in symbol.nodes("property"))
    return names - {None}


def _ref_key(ref):
    m = re.match(r"(\D*)(\d*)(.*)", ref)
    return m.group(1), int(m.group(2) or 0), m.group(3)


def read_parts(text):
    """Parts from kicad-cli's CSV, one entry per reference."""
    parts = {}
    for row in csv.DictReader(io.StringIO(text)):
        row = {k: (v or "").strip() for k, v in row.items() if k}
        for ref in re.split(r"[,\s]+", row.pop("reference", "")):
            if ref:
                parts[ref] = dict(row, reference=ref)
    for p in parts.values():
        p["fitted"] = p.pop("dnp", "").lower() in ("", "0", "no", "false")
        for key in FIELD_NAMES:
            p.setdefault(key, "")
    return [parts[r] for r in sorted(parts, key=_ref_key)]


def group_parts(parts, keys):
    groups = {}
    for p in parts:
        # Parts without a part number are only merged if they look the same.
        by = tuple(p[k].lower() for k in keys) + (
            () if p["part_number"] else (p["value"].lower(), p["footprint"].lower()))
        groups.setdefault(by, []).append(p)
    lines = []
    for members in groups.values():
        line = {k: v for k, v in members[0].items() if k not in ("reference", "fitted")}
        line["quantity"] = len(members)
        line["references"] = [m["reference"] for m in members]
        lines.append(line)
    return lines


def check_ids(parts):
    """Warnings about part IDs and order codes that contradict each other."""
    out, numbers, ids, codes = [], {}, {}, {}
    missing = [p["reference"] for p in parts if p["part_number"] and not p["part_id"]]
    if missing:
        out.append("No part ID: %s" % ", ".join(missing))
    for p in parts:
        part_id, number = p["part_id"], p["part_number"]
        if p["order_code"]:
            codes.setdefault(p["order_code"], {})[number.lower()] = number or "no part number"
        if part_id and not PART_ID_RE.match(part_id):
            out.append("%s: \"%s\" is not a part ID such as P-0001." % (p["reference"], part_id))
        elif part_id and number:
            numbers.setdefault(part_id, {})[number.lower()] = number
            ids.setdefault(number.lower(), {})[part_id] = number
    # Alternatives may share an ID, so this is only something to look at.
    out += ["%s is used for different part numbers: %s" % (i, ", ".join(n.values()))
            for i, n in numbers.items() if len(n) > 1]
    out += ["%s has different part IDs: %s" % (list(i.values())[0], ", ".join(i))
            for i in ids.values() if len(i) > 1]
    out += ["Order code %s is used for different part numbers: %s" % (c, ", ".join(n.values()))
            for c, n in codes.items() if len(n) > 1]
    return out


def shop_of(distributor):
    for shop in SHOPS:
        if shop.lower() in distributor.lower().split() or distributor.lower().startswith(shop.lower()):
            return shop
    return "other"


COLUMNS = (("Part number", "part_number"), ("Manufacturer", "manufacturer"),
           ("Quantity", "quantity"), ("ID", "part_id"), ("Value", "value"),
           ("References", "references"), ("Distributor", "distributor"),
           ("Order code", "order_code"), ("Footprint", "footprint"), ("Link", "link"))


def write_bom(path, lines):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow([title for title, _ in COLUMNS])
        for line in lines:
            w.writerow([", ".join(line[k]) if k == "references" else line[k] for _, k in COLUMNS])


# ---------------------------------------------------------------- export

class Export:
    STEPS = ("Parts lists", "Gerbers for JLC", "Schematic PDF", "Placement file", "Interactive BOM",
             "3D model", "ERC and DRC", "Zip")

    def __init__(self, det, variant, tools):
        check_variant(variant)
        if not det.complete or not det.boards:
            raise ExportError("Create %s with the button above first." % core.folder_name(int(det.revs[0])))
        if det.conflicts:
            raise ExportError("The folder and file names don't match:\n" + "\n".join(det.conflicts))
        self.det, self.variant, self.tools = det, variant, tools
        self.board = det.boards[0]
        self.number = re.match(r"PCB-\d+", self.board).group()
        self.rev = int(det.revs[0])
        self.bare = "%s_%s" % (self.number, core.folder_name(self.rev))
        self.name = self.bare + variant
        self.created = datetime.datetime.now().astimezone()
        self.zip_path = det.project_dir / EXPORT_DIR / (
            "%s_%s.zip" % (self.name, self.created.strftime("%Y-%m-%d")))
        self.sch = det.project_dir / (det.stem + ".kicad_sch")
        self.pcb = det.project_dir / (det.stem + ".kicad_pcb")
        for f in (self.sch, self.pcb):
            if not f.is_file():
                raise ExportError("%s was not found." % f.name)
        self.warnings, self.checks = [], {}

    def cli(self, *args, variant=False):
        """Run kicad-cli. The last argument is the input file."""
        args = [self.tools.cli, *args]
        if variant and self.variant:
            args[-1:-1] = ["--variant", self.variant]
        return _run(args)

    def copy_board(self, folder):
        """The Python tools write next to the board, so they get a copy.

        They also name files after it, so it gets a short name every shop accepts.
        """
        work = self.tmp / folder
        work.mkdir()
        for ext in (".kicad_pcb", ".kicad_pro"):
            shutil.copy(self.det.project_dir / (self.det.stem + ext), work / (self.bare + ext))
        return work / (self.bare + ".kicad_pcb")

    def optional(self, what, path, result):
        """Warn if a file was not made. Only missing parts lists or gerbers stop the export."""
        if not path.is_file():
            self.warnings.append("%s is missing: %s" % (what, _tail(result[1])))
            return False
        return True

    def run(self, progress=lambda index, text: None):
        steps = (self.parts, self.gerbers, self.pdf, self.placement, self.interactive_bom,
                 self.model, self.reports, self.pack)
        # kicad-cli rewrites the project's view settings; put them back afterwards.
        settings = self.det.project_dir / (self.det.stem + ".kicad_prl")
        before = settings.read_bytes() if settings.is_file() else None
        try:
            with tempfile.TemporaryDirectory(prefix="board-manager-") as tmp:
                self.tmp, self.out = Path(tmp), Path(tmp) / "out"
                self.out.mkdir()
                for i, (step, text) in enumerate(zip(steps, self.STEPS)):
                    progress(i, text)
                    step()
        finally:
            if before is None:
                settings.unlink(missing_ok=True)
            elif settings.read_bytes() != before:
                settings.write_bytes(before)
        return self.zip_path

    def parts(self):
        sheets, outside, missing = kf.sheet_files(self.det.project_dir, self.det.stem)
        if missing:
            raise ExportError("Sheet file not found: %s" % missing[0].name)
        self.fields = find_fields(schematic_fields(sheets + outside))
        names = {"reference": "Reference", "value": "Value", "footprint": "Footprint",
                 "dnp": "${DNP}", **self.fields}
        path = self.tmp / "parts.csv"
        code, text = self.cli("sch", "export", "bom", "-o", path, "--fields", ",".join(names.values()),
                              "--labels", ",".join(names), "--ref-range-delimiter", "", self.sch,
                              variant=True)
        if code or not path.is_file():
            raise ExportError("KiCad could not create the parts list:\n%s" % _tail(text))
        parts = read_parts(path.read_text(encoding="utf-8-sig"))
        fitted = [p for p in parts if p["fitted"]]
        self.unfitted = [p["reference"] for p in parts if not p["fitted"]]
        self.lines = group_parts(fitted, ("part_id", "part_number", "distributor", "order_code",
                                          "value", "footprint"))
        write_bom(self.out / (self.name + "_BOM_full.csv"), self.lines)
        shops = {}
        for p in fitted:
            shops.setdefault(shop_of(p["distributor"]), []).append(p)
        for shop, members in sorted(shops.items()):
            lines = group_parts(members, ("part_id", "part_number", "distributor", "order_code"))
            # The shop's own number is unambiguous, so it takes the place of the part number.
            write_bom(self.out / ("%s_BOM_%s.csv" % (self.name, shop)),
                      [dict(line, part_number=line["order_code"] or line["part_number"])
                       for line in lines])
        if not fitted:
            self.warnings.append("The parts list is empty.")
        for key, label in (("part_number", "part number"), ("manufacturer", "manufacturer"),
                           ("distributor", "distributor")):
            refs = [p["reference"] for p in fitted if not p[key]]
            if key not in self.fields:
                self.warnings.append("No %s field was found in the schematic." % label)
            elif refs:
                self.warnings.append("No %s: %s" % (label, ", ".join(refs)))
        self.warnings += check_ids(fitted)

    def gerbers(self):
        # The bare board is the same for every variant, so its name has no letter.
        name = self.bare + "_gerbers"
        target = self.out / (name + ".zip")
        if self.tools.toolkit:
            pcb = self.copy_board("jlc")
            _, text = _run([self.tools.python, "-m", self.tools.toolkit.name + ".cli", "-p", pcb,
                            "-f", "-nI"], cwd=self.tools.toolkit.parent)
            # Its own archive name is used, because -aN crashes up to version 5.3.0.
            made = list((pcb.parent / "production").glob("*.zip"))
            if len(made) == 1 and zipfile.is_zipfile(made[0]):
                shutil.copy(made[0], target)
                self.gerbers_by = "Fabrication Toolkit"
                return
            self.warnings.append("Fabrication Toolkit failed, so the gerbers were made by KiCad "
                                 "itself: %s" % _tail(text).splitlines()[-1])
        else:
            self.warnings.append("Fabrication Toolkit is not installed, so the gerbers were made by "
                                 "KiCad itself.")
        self.gerbers_by = "KiCad"
        folder = self.tmp / "gerbers"
        folder.mkdir()
        copper = re.findall(r'\(\d+ "([^"]+\.Cu)"', kf.read_text(self.pcb).split("(setup", 1)[0])
        layers = copper + ["F.Paste", "B.Paste", "F.SilkS", "B.SilkS", "F.Mask", "B.Mask", "Edge.Cuts"]
        for args in (("gerbers", "-o", str(folder) + os.sep, "-l", ",".join(layers), "--no-x2",
                      "--subtract-soldermask", "--use-drill-file-origin", "--check-zones"),
                     ("drill", "-o", str(folder) + os.sep, "--drill-origin", "plot",
                      "--excellon-separate-th", "--generate-map", "--map-format", "gerberx2")):
            code, text = self.cli("pcb", "export", *args, self.pcb)
            if code:
                raise ExportError("KiCad could not create the gerbers:\n%s" % _tail(text))
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(folder.iterdir()):
                z.write(f, f.name.replace(self.det.stem, self.bare))

    def pdf(self):
        path = self.out / (self.name + "_schematic.pdf")
        self.optional("The schematic PDF", path, self.cli(
            "sch", "export", "pdf", "-o", path, "--no-background-color", self.sch, variant=True))

    def placement(self):
        path = self.out / (self.name + "_placement.csv")
        self.optional("The placement file", path, self.cli(
            "pcb", "export", "pos", "-o", path, "--format", "csv", "--units", "mm", "--side", "both",
            "--use-drill-file-origin", "--exclude-dnp", self.pcb, variant=True))

    def interactive_bom(self):
        what, folder = "The interactive BOM", self.tools.ibom
        if not folder:
            self.warnings.append("%s is missing: install Interactive Html Bom in KiCad's Plugin and "
                                 "Content Manager." % what)
            return
        if self.variant and "--kicad-variant" not in kf.read_text(folder / "core" / "config.py"):
            self.warnings.append("%s is missing: this version doesn't know KiCad variants. Update "
                                 "Interactive Html Bom to 2.13 or newer." % what)
            return
        pcb, text = self.copy_board("ibom"), kf.read_text(self.pcb)
        shown = ["Value", "Footprint"]
        for key, position in (("part_id", 0), ("part_number", 3)):
            field = self.fields.get(key)
            if field and kf.quote(field) in text:
                shown.insert(position, field)
            elif field:
                self.warnings.append("\"%s\" is missing in the interactive BOM: run Update PCB from "
                                     "Schematic, save, then export again." % field)
        name = self.name + "_ibom"
        args = [self.tools.python, folder / "generate_interactive_bom.py", "--no-browser",
                "--no-compression", "--dest-dir", self.out, "--name-format", name, "--include-tracks", "--include-nets",
                "--highlight-pin1", "all", "--checkboxes", "Sourced,Placed",
                "--extra-data-file", pcb, "--show-fields", ",".join(shown),
                "--group-fields", ",".join(shown), "--dnp-field", "kicad_dnp"]
        if self.variant:
            args += ["--kicad-variant", self.variant]
        result = _run(args + [pcb], env={"INTERACTIVE_HTML_BOM_NO_DISPLAY": "1"})
        self.optional(what, self.out / (name + ".html"), result)

    def model(self):
        path = self.out / (self.name + ".step")
        self.optional("The 3D model", path, self.cli(
            "pcb", "export", "step", "-o", path, "--force", "--subst-models", "--no-dnp", self.pcb,
            variant=True))

    def reports(self):
        for check, args in (("ERC", ("sch", "erc", self.sch)),
                            ("DRC", ("pcb", "drc", "--schematic-parity", "--refill-zones", self.pcb))):
            *command, source = args
            command += ["--severity-error", "--severity-warning"]
            data = self.tmp / (check + ".json")
            result = self.cli(*command, "--format", "json", "-o", data, source)
            if not self.optional("The %s report" % check, data, result):
                continue
            self.cli(*command, "-o", self.out / ("%s_%s.rpt" % (self.name, check)), source)
            self.checks[check] = count = count_problems(json.loads(kf.read_text(data)))
            if count["error"]:
                self.warnings.append("%s found %d error(s)." % (check, count["error"]))

    def pack(self):
        files = sorted(self.out.iterdir())
        _, version = self.cli("version")
        manifest = {
            "format": 1, "board": self.number, "name": self.board[len(self.number):].strip(" -"),
            "revision": self.rev, "variant": self.variant,
            "created": self.created.isoformat(timespec="seconds"),
            "board_manager": core.VERSION, "kicad": version, "gerbers_made_by": self.gerbers_by,
            "checks": self.checks, "warnings": self.warnings,
            "parts": self.lines, "not_fitted": self.unfitted,
            "files": {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files}}
        kf.write_text(self.out / "manifest.json",
                        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
        self.zip_path.parent.mkdir(exist_ok=True)
        part = self.zip_path.with_suffix(".part")
        try:
            with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
                for f in [self.out / "manifest.json"] + files:
                    z.write(f, f.name)
            os.replace(part, self.zip_path)
        except OSError as e:
            part.unlink(missing_ok=True)
            raise ExportError("The zip could not be saved. Is it open in another program?\n%s" % e)


def count_problems(report):
    """Errors and warnings in KiCad's ERC or DRC JSON report."""
    out = {"error": 0, "warning": 0}
    for group in [report] + report.get("sheets", []):
        for key in ("violations", "unconnected_items", "schematic_parity"):
            for v in group.get(key, []):
                if v.get("severity") in out and not v.get("excluded"):
                    out[v["severity"]] += 1
    return out
