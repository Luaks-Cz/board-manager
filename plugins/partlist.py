"""parts.csv: the internal part IDs shared by all projects.

One row per part number. Rows with the same ID are interchangeable parts. The
part number decides which ID a part gets; new part numbers get the next one.
Existing rows are never changed, only new ones are added at the end.
"""
import csv
import io
import os
import re

from . import core

FILE_NAME = "parts.csv"
ID_RE = re.compile(r"^P-\d{4,}$")
COLUMNS = (("ID", "part_id"), ("Part number", "part_number"), ("Value", "value"),
           ("Footprint", "footprint"), ("Distributor", "distributor"), ("Link", "link"))


def _key(part_number):
    return part_number.strip().lower()


class PartList:
    def __init__(self, path):
        self.path = path
        self.ids = {}           # part number (lower case) -> ID
        self.used = set()       # every ID in the file
        self.header = [title for title, _ in COLUMNS]
        self.new = []           # rows added since loading
        self.warnings = []
        self.text = ""
        # Czech and most other European versions of Excel expect semicolons.
        self.delimiter = ";"
        if path.is_file():
            self._read()

    def _read(self):
        data = self.path.read_bytes()
        try:
            self.text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            self.text = data.decode("cp1250", errors="replace")     # saved by Excel as plain CSV
        header = self.text.split("\n", 1)[0]
        self.delimiter = max(";,\t", key=header.count)
        rows = csv.reader(io.StringIO(self.text, newline=""), delimiter=self.delimiter)
        self.header = [h.strip() for h in next(rows, [])]
        for needed in ("ID", "Part number"):
            if needed not in self.header:
                raise core.BoardManagerError("%s has no \"%s\" column. Nothing was changed.\n\n%s"
                                             % (FILE_NAME, needed, self.path))
        id_col, number_col = self.header.index("ID"), self.header.index("Part number")
        for row in rows:
            if not any(c.strip() for c in row):
                continue
            row += [""] * (len(self.header) - len(row))
            part_id, number = row[id_col].strip().upper(), row[number_col].strip()
            if not ID_RE.match(part_id):
                raise core.BoardManagerError(
                    "%s, line %d: \"%s\" is not a part ID such as P-0001. Nothing was changed.\n\n%s"
                    % (FILE_NAME, rows.line_num, row[id_col], self.path))
            self.used.add(part_id)
            if number and self.ids.setdefault(_key(number), part_id) != part_id:
                self.warnings.append("%s lists %s under both %s and %s; %s was used." % (
                    FILE_NAME, number, self.ids[_key(number)], part_id, self.ids[_key(number)]))

    def assign(self, parts):
        """Set part_id on every part that has a part number."""
        wrong = {}
        # IDs already in the symbols must not be given to another part.
        claimed = {p["part_id"].upper() for p in parts if ID_RE.match(p["part_id"].upper())}
        for p in parts:
            symbol_id, p["part_id"] = p["part_id"].upper(), ""
            valid = bool(ID_RE.match(symbol_id))
            if not p["part_number"]:
                if valid and symbol_id in self.used:
                    p["part_id"] = symbol_id
                continue
            key = _key(p["part_number"])
            if key not in self.ids:
                part_id = symbol_id if valid and symbol_id not in self.used else self._next(claimed)
                self.ids[key] = part_id
                self.used.add(part_id)
                self.new.append(dict(p, part_id=part_id))
            p["part_id"] = self.ids[key]
            if symbol_id and symbol_id != p["part_id"]:
                wrong.setdefault((symbol_id, p["part_number"], p["part_id"]), []).append(p["reference"])
        for (symbol_id, number, part_id), refs in wrong.items():
            self.warnings.append("%s: the symbol says %s, but %s is %s in %s." % (
                ", ".join(refs), symbol_id, number, part_id, FILE_NAME))

    def _next(self, claimed):
        return "P-%04d" % (max([int(i[2:]) for i in self.used | claimed], default=0) + 1)

    def save(self):
        if not self.new:
            return
        out = io.StringIO(newline="")
        writer = csv.writer(out, delimiter=self.delimiter, lineterminator="\r\n")
        if not self.text:
            writer.writerow(self.header)
        keys = dict(COLUMNS)
        for part in self.new:
            writer.writerow([part.get(keys.get(title), "") for title in self.header])
        text = self.text
        if text and not text.endswith("\n"):
            text += "\r\n"
        temporary = self.path.with_name(self.path.name + ".tmp")
        try:
            temporary.write_bytes((text + out.getvalue()).encode("utf-8-sig"))
            os.replace(temporary, self.path)
        except OSError as e:
            try:
                temporary.unlink()
            except OSError:
                pass
            raise core.BoardManagerError("%s could not be saved. Close it if it is open in Excel, "
                                         "then try again.\n\n%s" % (FILE_NAME, e))

    def summary(self):
        ids = sorted({p["part_id"] for p in self.new}, key=lambda i: int(i[2:]))
        if not ids:
            return ""
        span = ids[0] if len(ids) == 1 else "%s to %s" % (ids[0], ids[-1])
        return "%d new part(s) added to %s: %s" % (len(self.new), FILE_NAME, span)
