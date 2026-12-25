"""KiCad 10 toolbar button. The only file tied to KiCad's plugin interface."""
import os
import sys
import traceback

import pcbnew
import wx


class BoardManagerAction(pcbnew.ActionPlugin):
    def defaults(self):
        self.name = "Board Manager"
        self.category = "Project management"
        self.description = "Create a new revision of the open board or export it for manufacturing"
        self.show_toolbar_button = True
        icon = os.path.join(os.path.dirname(__file__), "icon.png")
        self.icon_file_name = icon
        self.dark_icon_file_name = icon

    def Run(self):
        # Load the files as they are on disk now, so an update installed while
        # KiCad is open works without a restart.
        prefix = __package__ + "."
        for name in [m for m in sys.modules if m.startswith(prefix) and m != __name__]:
            vars(sys.modules[__package__]).pop(name[len(prefix):], None)
            del sys.modules[name]
        from . import core
        from .dialog import BoardManagerDialog
        from .kicad_files import BoardManagerError
        parent = next((w for w in wx.GetTopLevelWindows()
                       if w.GetName() == "PcbFrame"), None)
        try:
            board = pcbnew.GetBoard()
            path = board.GetFileName() if board else ""
            if not path:
                raise BoardManagerError("Open and save a board first.")
            variant = board.GetCurrentVariant() if hasattr(board, "GetCurrentVariant") else ""
            here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            plugin_dirs = [here] + [d for d in getattr(pcbnew, "PLUGIN_DIRECTORIES_SEARCH", None) or []
                                    if os.path.isdir(d)]
            modified = bool(parent and parent.GetTitle().startswith("*"))
            with BoardManagerDialog(parent, core.detect(path), str(variant), plugin_dirs,
                                    modified) as dlg:
                dlg.ShowModal()
        except BoardManagerError as e:
            wx.MessageBox(str(e), "Board Manager", wx.OK | wx.ICON_ERROR, parent)
        except Exception:
            wx.MessageBox("Something went wrong. Please send this text to the developer:\n\n"
                          + traceback.format_exc(), "Board Manager", wx.OK | wx.ICON_ERROR, parent)
