"""Loads the plugin's modules without its __init__.py, which needs KiCad."""
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
package = types.ModuleType("board_manager")
package.__path__ = [str(ROOT / "plugins")]
sys.modules["board_manager"] = package

from board_manager import core, export  # noqa: E402,F401
from board_manager import kicad_files as kf  # noqa: E402,F401
