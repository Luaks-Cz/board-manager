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


def run(path, kind):
    det = core.detect(path)
    plan = core.Plan(det, kind, det.boards[0], det.revs[0], det.variants[0])
    core.execute(plan)
    return plan


class CoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_unmarked_project_then_new_rev(self):
        pcb = make_project(self.tmp.name)
        before = {p.name: p.read_bytes() for p in pcb.parent.iterdir()}
        first = run(pcb, "variant")
        self.assertEqual(first.target, (0, "A"))
        self.assertEqual(sorted(p.name for p in pcb.parent.parent.iterdir()), ["rev0", "rev0A"])
        self.assertEqual(before, {p.name: p.read_bytes() for p in pcb.parent.iterdir()})
        # The old project can't be used for further versions, only rev0A can.
        self.assertEqual(core.existing_first_version(core.detect(pcb), 0, "A"), first.project_file())
        for kind in ("rev", "variant"):
            with self.assertRaises(core.BoardManagerError):
                run(pcb, kind)
        self.assertIsNone(core.existing_first_version(core.detect(first.project_file()), 0, "A"))
        self.assertEqual(run(first.project_file(), "variant").target, (0, "B"))
        plan = run(first.project_file(), "rev")
        self.assertEqual(plan.target, (1, "A"))
        new = plan.folder(plan.target)
        for name in (BOARD + " rev1A.kicad_sch", "Power.kicad_sch", BOARD + " rev1A.kicad_pcb"):
            text = core.read_text(new / name)
            self.assertEqual(core.title_block(text), (BOARD, "1A"))
            self.assertNotIn("rev0", text)

    def test_damaged_file_leaves_nothing_behind(self):
        pcb = make_project(self.tmp.name)
        core.write_text(pcb, "(kicad_pcb (paper")
        with self.assertRaises(core.BoardManagerError):
            run(pcb, "rev")
        self.assertEqual([p.name for p in pcb.parent.parent.iterdir()], ["rev0"])

    def test_stamp_and_variables(self):
        plan = run(make_project(self.tmp.name), "variant")
        pro = json.loads(core.read_text(plan.project_file()))
        self.assertEqual(pro["text_variables"], {"BOARD": BOARD, "BOARD_REV": "0A"})
        for section, stamp in core.STAMPS:
            self.assertEqual(pro[section]["page_layout_descr_file"], "${KIPRJMOD}/" + stamp)
            core.parse(core.read_text(plan.project_file().with_name(stamp)))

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

    def test_next_variant(self):
        self.assertEqual([core.next_variant(v) for v in ("A", "Z", "AZ")], ["B", "AA", "BA"])


if __name__ == "__main__":
    unittest.main()
