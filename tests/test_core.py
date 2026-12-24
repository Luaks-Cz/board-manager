"""Run from the repo folder: python -m unittest discover tests"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins"))
import core  # noqa: E402

BOARD = "PCB-0001 - Demo"


def make_project(root, folder="rev0", stem=BOARD + " rev0"):
    d = Path(root) / BOARD / folder
    d.mkdir(parents=True)
    inst = '(instances (project "%s" (path "/x" (reference "R1"))))' % stem
    core.write_text(d / (stem + ".kicad_sch"),
                    '(kicad_sch (version 1) (paper "A4") (symbol %s) (sheet '
                    '(property "Sheetfile" "Power.kicad_sch") %s))' % (inst, inst))
    core.write_text(d / "Power.kicad_sch",
                    '(kicad_sch (paper "A4") (title_block (title "old") (rev "x")) (symbol %s))' % inst)
    core.write_text(d / (stem + ".kicad_pcb"),
                    '(kicad_pcb (paper "A4") (footprint (sheetfile "%s.kicad_sch")))' % stem)
    core.write_text(d / (stem + ".kicad_pro"), json.dumps({"meta": {"filename": stem + ".kicad_pro"}}))
    return d / (stem + ".kicad_pcb")


def run(path):
    det = core.detect(path)
    plan = core.Plan(det, det.boards[0], det.revs[0])
    core.execute(plan)
    return plan


def names(folder):
    return sorted(p.name for p in folder.iterdir())


class CoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_new_rev(self):
        pcb = make_project(self.tmp.name)
        before = {p.name: p.read_bytes() for p in pcb.parent.iterdir()}
        plan = run(pcb)
        self.assertEqual(before, {p.name: p.read_bytes() for p in pcb.parent.iterdir()})
        self.assertEqual(names(pcb.parent.parent), ["rev0", "rev1"])
        for name in (BOARD + " rev1.kicad_sch", "Power.kicad_sch", BOARD + " rev1.kicad_pcb"):
            text = core.read_text(plan.folder / name)
            self.assertEqual(core.title_block(text), (BOARD, "1"))
            self.assertNotIn("rev0", text)
        self.assertEqual(run(pcb).target, 2)     # never reuses rev1

    def test_incomplete_projects_become_their_revision_first(self):
        for folder, stem in (("rev0A", BOARD + " rev0A"), ("rev0 old", BOARD + " rev0"),
                             ("work", BOARD)):
            with self.subTest(folder), tempfile.TemporaryDirectory() as tmp:
                pcb = make_project(tmp, folder, stem)
                plan = run(pcb)
                self.assertEqual(names(pcb.parent.parent), sorted([folder, "rev0"]))
                self.assertTrue(plan.project_file.is_file())
                self.assertEqual(core.existing_first(core.detect(pcb), 0), plan.project_file)
                with self.assertRaises(core.BoardManagerError):
                    run(pcb)
                self.assertEqual(run(plan.project_file).target, 1)

    def test_kicad_variants_are_kept(self):
        pcb = make_project(self.tmp.name)
        pro = pcb.with_suffix(".kicad_pro")
        variants = [{"name": "B", "description": "24 V"}]
        core.write_text(pro, json.dumps({"schematic": {"variants": variants}}))
        new = json.loads(core.read_text(run(pcb).project_file))
        self.assertEqual(new["schematic"]["variants"], variants)

    def test_damaged_file_leaves_nothing_behind(self):
        pcb = make_project(self.tmp.name)
        core.write_text(pcb, "(kicad_pcb (paper")
        with self.assertRaises(core.BoardManagerError):
            run(pcb)
        self.assertEqual([p.name for p in pcb.parent.parent.iterdir()], ["rev0"])

    def test_stamp_and_variables(self):
        plan = run(make_project(self.tmp.name))
        pro = json.loads(core.read_text(plan.project_file))
        self.assertEqual(pro["text_variables"], {"BOARD": BOARD, "BOARD_REV": "1"})
        for section, stamp in core.STAMPS:
            self.assertEqual(pro[section]["page_layout_descr_file"], "${KIPRJMOD}/" + stamp)
            core.parse(core.read_text(plan.project_file.with_name(stamp)))

    def test_own_drawing_sheet_is_kept(self):
        text = json.dumps({"schematic": {"page_layout_descr_file": "mine.kicad_wks"},
                           "text_variables": {"BOARD_REV": "0A", "OTHER": "x"}})
        out, used = core.update_project(text, "a", "b", BOARD, "1A")
        pro = json.loads(out)
        self.assertEqual(pro["schematic"]["page_layout_descr_file"], "mine.kicad_wks")
        self.assertEqual(used, ["board_manager_pcb.kicad_wks"])
        self.assertEqual(pro["text_variables"], {"BOARD": BOARD, "BOARD_REV": "1A", "OTHER": "x"})

    def test_variables_cached_in_pcb(self):
        text = '(kicad_pcb (paper "A4") (property "BOARD_REV" "0A") (property "X" "0A"))'
        out = core.update_board(text, "a", "b", BOARD, "1A")
        self.assertIn('(property "BOARD_REV" "1A") (property "X" "0A")', out)


if __name__ == "__main__":
    unittest.main()
