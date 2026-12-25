"""Export tests. The full export runs when BM_KICAD_PLUGINS names a folder with
InteractiveHtmlBom and Fabrication Toolkit, and needs a real KiCad 10."""
import csv
import io
import json
import os
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
package = types.ModuleType("board_manager")     # avoids __init__.py, which needs KiCad
package.__path__ = [str(ROOT / "plugins")]
sys.modules["board_manager"] = package
from board_manager import core, export, partlist  # noqa: E402

PLUGINS = os.environ.get("BM_KICAD_PLUGINS")
BOARD = "PCB-0009 - Řídicí deska"
STEM = BOARD + " rev0"
ROOT_ID = "11111111-0000-4000-8000-000000000001"


def symbol(n, value, part, shop, variant=""):
    uid = "22222222-0000-4000-8000-00000000000%d" % n
    fields = (("Reference", "R%d" % n), ("Value", value), ("Footprint", "Test:R"), ("Datasheet", ""),
              ("Description", ""), ("Part No.", part), ("Distributor", shop), ("Link", ""))
    props = " ".join('(property "%s" "%s" (at %d 50 0) (effects (font (size 1.27 1.27))))'
                     % (k, v, n * 30) for k, v in fields)
    return ('(symbol (lib_id "Test:R") (at %d 50 0) (unit 1) (body_style 1) (exclude_from_sim no) '
            '(in_bom yes) (on_board yes) (in_pos_files yes) (dnp no) (uuid "%s") %s '
            '(pin "1" (uuid "33333333-0000-4000-8000-00000000000%d")) '
            '(instances (project "%s" (path "/%s" (reference "R%d") (unit 1) %s))))'
            % (n * 30, uid, props, n, STEM, ROOT_ID, n, variant))


def footprint(n, value, part, variant=""):
    props = " ".join('(property "%s" "%s" (at 0 -2 0) (layer "F.Fab") (effects (font (size 1 1) '
                     '(thickness 0.15))))' % kv for kv in (
                         ("Reference", "R%d" % n), ("Value", value), ("Part No.", part)))
    return ('(footprint "Test:R" (layer "F.Cu") (uuid "44444444-0000-4000-8000-00000000000%d") '
            '(at %d 120) %s (path "/22222222-0000-4000-8000-00000000000%d") (attr smd) '
            '(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu" "F.Mask" "F.Paste") '
            '(uuid "55555555-0000-4000-8000-00000000000%d")) %s)' % (n, 100 + n * 5, props, n, n, variant))


def make_board(root):
    folder = Path(root) / BOARD / "rev0"
    folder.mkdir(parents=True)
    template = (ROOT / "new_project" / "new_project.ps1").read_text(encoding="ascii")

    def block(name):
        text = template.split("$%s = @'\n" % name, 1)[1].split("\n'@", 1)[0]
        for k, v in (("UUID", ROOT_ID), ("DATE", "01.01.2026"), ("STEM", STEM), ("BOARD", BOARD)):
            text = text.replace("@@%s@@" % k, v)
        return text

    lib = ('(lib_symbols (symbol "Test:R" (exclude_from_sim no) (in_bom yes) (on_board yes) '
           '(property "Reference" "R" (at 0 0 0) (effects (font (size 1.27 1.27)))) '
           '(property "Value" "R" (at 0 0 0) (effects (font (size 1.27 1.27)))) '
           '(symbol "R_1_1" (pin passive line (at 0 5 270) (length 2.54) '
           '(name "" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27))))))))')
    parts = [symbol(1, "10k", "RES-10K", "Mouser",
                    '(variant (name "B") (field (name "Value") (value "22k")) '
                    '(field (name "Part No.") (value "RES-22K")))'),
             symbol(2, "1k", "RES-1K ", "TME", '(variant (name "B") (dnp yes))'),
             symbol(3, "1k", "RES-1K", "TME"), symbol(4, "5k", "", "")]
    sch = block("schematic").replace("(lib_symbols)", lib + " " + " ".join(parts))
    feet = [footprint(1, "10k", "RES-10K", '(variant (name "B") (field (name "Value") (value "22k")) '
                      '(field (name "Part No.") (value "RES-22K")))'),
            footprint(2, "1k", "RES-1K", '(variant (name "B") (dnp yes))'),
            footprint(3, "1k", "RES-1K"), footprint(4, "5k", "")]
    edge = ('(gr_rect (start 95 110) (end 130 130) (stroke (width 0.05) (type default)) (fill no) '
            '(layer "Edge.Cuts") (uuid "66666666-0000-4000-8000-000000000001"))')
    pcb = block("pcb").replace("\t(embedded_fonts no)", '(variants (variant (name "B"))) %s %s '
                               "(embedded_fonts no)" % (" ".join(feet), edge))
    pro = json.loads(block("project"))
    pro["schematic"]["variants"] = [{"name": "B", "description": ""}]
    core.write_text(folder / (STEM + ".kicad_sch"), sch)
    core.write_text(folder / (STEM + ".kicad_pcb"), pcb)
    core.write_text(folder / (STEM + ".kicad_pro"), json.dumps(pro))
    for _, stamp in core.STAMPS:
        core.write_text(folder / stamp, core.read_text(core.STAMP_DIR / stamp))
    return folder / (STEM + ".kicad_pcb")


class PartsTest(unittest.TestCase):
    CSV = ('"reference","value","footprint","dnp","part_number","distributor"\n'
           '"R10,R2","10k","F","","RES-10K ","Mouser"\n"R1","10k","F","","res-10k","mouser"\n'
           '"C1","1u","F","DNP","CAP","TME"\n"JP1","A","F","","",""\n"JP2","B","F","","",""\n')

    def test_parts(self):
        parts = export.read_parts(self.CSV)
        self.assertEqual([p["reference"] for p in parts], ["C1", "JP1", "JP2", "R1", "R2", "R10"])
        self.assertEqual([p["reference"] for p in parts if not p["fitted"]], ["C1"])
        lines = export.group_parts([p for p in parts if p["fitted"]], ("part_number", "distributor"))
        self.assertEqual([(line["quantity"], line["references"]) for line in lines],
                         [(1, ["JP1"]), (1, ["JP2"]), (3, ["R1", "R2", "R10"])])

    def test_fields_and_shops(self):
        self.assertEqual(export.find_fields({"Part No.", "Distributor", "Link", "Value"}),
                         {"part_number": "Part No.", "distributor": "Distributor", "link": "Link"})
        self.assertEqual([export.shop_of(d) for d in ("mouser", "TME", "Mouser CZ", "LCSC", "")],
                         ["Mouser", "TME", "Mouser", "other", "other"])

    def test_variant_names(self):
        for good in ("", "B", "AB"):
            export.check_variant(good)
        for bad in ("b", "24V", "Variant 1", "ABC", "B/"):
            with self.assertRaises(export.ExportError):
                export.check_variant(bad)


class PartListTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "parts.csv"

    def assign(self, *parts):
        ids = partlist.PartList(self.path)
        parts = [dict(reference="R%d" % i, part_number=n, part_id=pid, value="v", footprint="f",
                      distributor="", link="") for i, (n, pid) in enumerate(parts, 1)]
        ids.assign(parts)
        ids.save()
        return [p["part_id"] for p in parts], ids

    def test_ids_are_stable(self):
        self.assertEqual(self.assign(("A", ""), ("B", ""), ("a ", ""), ("", ""))[0],
                         ["P-0001", "P-0002", "P-0001", ""])
        first = self.path.read_bytes()
        self.assertEqual(self.assign(("B", ""))[0], ["P-0002"])
        self.assertEqual(self.path.read_bytes(), first)
        got, ids = self.assign(("C", ""), ("A", ""))
        self.assertEqual(got, ["P-0003", "P-0001"])
        self.assertTrue(self.path.read_bytes().startswith(first))
        self.assertIn("1 new part(s)", ids.summary())

    def test_alternatives_and_excel(self):
        # As Excel in Czech saves it, with an own column and no line end.
        self.path.write_bytes("Part number;ID;Poznámka\r\nA;P-0007;běžný\r\nB;p-0007;".encode("cp1250"))
        self.assertEqual(self.assign(("B", ""), ("NEW;X", ""))[0], ["P-0007", "P-0008"])
        text = self.path.read_text(encoding="utf-8-sig")
        self.assertIn("běžný", text)
        self.assertTrue(text.endswith('"NEW;X";P-0008;\n'), text)

    def test_ids_in_symbols(self):
        got, ids = self.assign(("A", "P-0005"), ("B", ""), ("C", "P-0005"), ("D", "junk"))
        self.assertEqual(got, ["P-0005", "P-0006", "P-0007", "P-0008"])
        self.assertEqual(len(ids.warnings), 2)      # C and D
        self.assertEqual(self.assign(("", "P-0005"), ("", "P-0099"))[0], ["P-0005", ""])

    def test_bad_file_is_not_touched(self):
        for text in ("Name;Part number\nx;A\n", "ID;Part number\n12;A\n", "ID;Part number\n;A\n"):
            self.path.write_text(text)
            with self.assertRaises(core.BoardManagerError):
                self.assign(("B", ""))
            self.assertEqual(self.path.read_text(), text)

    def test_double_part_number(self):
        self.path.write_text("ID;Part number\nP-0001;A\nP-0002;A\n")
        got, ids = self.assign(("A", ""))
        self.assertEqual((got, len(ids.warnings)), (["P-0001"], 1))


@unittest.skipUnless(PLUGINS, "needs KiCad 10")
class FullExportTest(unittest.TestCase):
    maxDiff = None

    def run_export(self, variant, plugin_dirs):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        pcb = make_board(tmp.name)
        if variant:
            core.write_text(pcb.with_suffix(".kicad_prl"), '{"board": {"active_layer": 5}}')
        before = {p.name: p.read_bytes() for p in pcb.parent.iterdir()}
        job = export.Export(core.detect(pcb), variant, export.Tools(plugin_dirs))
        path = job.run(lambda i, text: print(" ", text, flush=True))
        after = {p.name: p.read_bytes() for p in pcb.parent.iterdir() if p.is_file()}
        self.assertEqual([n for n in {**before, **after} if before.get(n) != after.get(n)], [])
        with zipfile.ZipFile(path) as z:
            files = {n: z.read(n) for n in z.namelist()}
        print(json.dumps(json.loads(files["manifest.json"]), indent=1, ensure_ascii=True))
        return job, files

    def bom(self, files, name):
        rows = csv.DictReader(io.StringIO(files[name].decode("utf-8-sig")))
        return [(r["Part number"], r["Quantity"], r["Value"], r["References"]) for r in rows]

    def check(self, variant, mouser, tme, unfitted):
        job, files = self.run_export(variant, [PLUGINS])
        name = "PCB-0009_rev0" + variant
        self.assertEqual(set(files), {"manifest.json", "PCB-0009_rev0_gerbers.zip"} | {
            name + s for s in ("_BOM_full.csv", "_BOM_Mouser.csv", "_BOM_TME.csv", "_BOM_other.csv",
                               "_schematic.pdf", "_placement.csv", "_ibom.html", ".step", "_ERC.rpt",
                               "_DRC.rpt")})
        self.assertEqual(self.bom(files, name + "_BOM_Mouser.csv"), mouser)
        self.assertEqual(self.bom(files, name + "_BOM_TME.csv"), tme)
        self.assertEqual(self.bom(files, name + "_BOM_other.csv"), [("", "1", "5k", "R4")])
        manifest = json.loads(files["manifest.json"])
        self.assertEqual(manifest["not_fitted"], unfitted)
        self.assertEqual(manifest["gerbers_made_by"], "Fabrication Toolkit")
        self.assertEqual([p["part_id"] for p in manifest["parts"]], ["P-0001", "P-0002", ""])
        self.assertIn(b"P-0001", files[name + "_BOM_Mouser.csv"])
        listed = job.parts_file.read_text(encoding="utf-8-sig").splitlines()
        self.assertEqual([row.split(";")[:2] for row in listed[1:]],
                         [["P-0001", mouser[0][0]], ["P-0002", "RES-1K"]])
        placed = files[name + "_placement.csv"].decode()
        self.assertEqual([r for r in ("R1", "R2", "R3", "R4") if r not in placed], unfitted)
        self.assertEqual("22k" in placed, variant == "B")
        gerbers = zipfile.ZipFile(io.BytesIO(files["PCB-0009_rev0_gerbers.zip"])).namelist()
        self.assertGreater(len(gerbers), 8)
        self.assertEqual([n for n in gerbers if not n.startswith("PCB-0009_rev0-")], [])
        self.assertTrue(files[name + "_schematic.pdf"].startswith(b"%PDF"))
        html = files[name + "_ibom.html"].decode("utf-8")
        data = json.JSONDecoder().raw_decode(html.split("var pcbdata = ", 1)[1])[0]
        print({k: data["metadata"].get(k) for k in ("title", "revision", "variant")})
        rows = [([ref for ref, _ in row], data["bom"]["fields"][str(row[0][1])])
                for row in data["bom"]["both"]]
        print(ascii(rows))
        self.assertEqual(sorted(r for refs, _ in rows for r in refs),
                         [r for r in ("R1", "R2", "R3", "R4") if r not in unfitted])
        self.assertIn(mouser[0][0], next(f for refs, f in rows if refs == ["R1"]))

    def test_default(self):
        self.check("", [("RES-10K", "1", "10k", "R1")], [("RES-1K", "2", "1k", "R2, R3")], [])

    def test_variant(self):
        self.check("B", [("RES-22K", "1", "22k", "R1")], [("RES-1K", "1", "1k", "R3")], ["R2"])

    def test_without_helper_plugins(self):
        job, files = self.run_export("", [])
        self.assertEqual(json.loads(files["manifest.json"])["gerbers_made_by"], "KiCad")
        gerbers = zipfile.ZipFile(io.BytesIO(files["PCB-0009_rev0_gerbers.zip"])).namelist()
        self.assertGreater(len(gerbers), 8)
        self.assertEqual([n for n in gerbers if not n.startswith("PCB-0009_rev0-")], [])
        self.assertTrue(any("interactive BOM is missing" in w for w in job.warnings))


if __name__ == "__main__":
    unittest.main()
