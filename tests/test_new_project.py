"""Builds new-pcb-project.bat and runs it (its PowerShell part outside Windows)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins"))
import core  # noqa: E402

PWSH = shutil.which("pwsh")


@unittest.skipUnless(os.name == "nt" or PWSH, "needs PowerShell")
class NewProjectTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run([sys.executable, str(ROOT / "build.py")], check=True, stdout=subprocess.DEVNULL)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name) / "kicad projects"
        self.base.mkdir()
        self.bat = self.base / "new-pcb-project.bat"
        shutil.copy(ROOT / "dist" / "new-pcb-project.bat", self.bat)

    def create(self, number, name):
        if os.name == "nt":
            cmd, env = '""%s" "%s" "%s""' % (self.bat, number, name), None
            return subprocess.run("cmd /d /c " + cmd, env=env, capture_output=True, text=True)
        env = dict(os.environ, BM_FILE=str(self.bat), BM_FOLDER=str(self.base) + "/",
                   BM_NUMBER=number, BM_NAME=name)
        code = "& ([ScriptBlock]::Create([IO.File]::ReadAllText($env:BM_FILE)))"
        return subprocess.run([PWSH, "-NoProfile", "-Command", code], env=env,
                              capture_output=True, text=True)

    def test_new_project_and_next_rev(self):
        board = "PCB-0003 - Stepper & 24V (test)"
        r = self.create("3", "Stepper & 24V (test)")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        folder = self.base / board / "rev0"
        stem = folder / (board + " rev0")
        pro = json.loads(core.read_text(stem.with_name(stem.name + ".kicad_pro")))
        self.assertEqual(pro["text_variables"], {"BOARD": board, "BOARD_REV": "0"})
        for ext in (".kicad_sch", ".kicad_pcb"):
            text = core.read_text(stem.with_name(stem.name + ext))
            self.assertEqual(core.title_block(text), (board, "0"))
        for _, stamp in core.STAMPS:
            self.assertEqual(core.read_text(folder / stamp).replace("\r", ""),
                             core.read_text(core.STAMP_DIR / stamp).replace("\r", ""))
        det = core.detect(stem.with_name(stem.name + ".kicad_pcb"))
        self.assertTrue(det.complete and det.has_stamp and not det.conflicts)
        plan = core.Plan(det, det.boards[0], det.revs[0])
        self.assertEqual(core.execute(plan), [])
        self.assertEqual(plan.folder.name, "rev1")

    def test_bad_input_creates_nothing(self):
        (self.base / "PCB-0001 - Used").mkdir()
        for number, name in (("1", "New"), ("abc", "New"), ("2", "a/b"), ("2", "Thing rev0"),
                             ("2", "")):
            with self.subTest(number=number, name=name):
                self.assertEqual(self.create(number, name).returncode, 1)
        self.assertEqual(sorted(p.name for p in self.base.iterdir()),
                         ["PCB-0001 - Used", "new-pcb-project.bat"])


if __name__ == "__main__":
    unittest.main()
