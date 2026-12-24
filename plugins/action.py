"""KiCad 10 toolbar button. The only file tied to KiCad's plugin interface."""
import os
import traceback

import pcbnew
import wx


class BoardManagerAction(pcbnew.ActionPlugin):
    def defaults(self):
        self.name = "Board Manager"
        self.category = "Project management"
        self.description = "Create new revisions and variants of the open board"
        self.show_toolbar_button = True
        icon = os.path.join(os.path.dirname(__file__), "icon.png")
        self.icon_file_name = icon
        self.dark_icon_file_name = icon

    def Run(self):
        from . import core
        from .dialog import BoardManagerDialog
        parent = next((w for w in wx.GetTopLevelWindows()
                       if w.GetName() == "PcbFrame"), None)
        try:
            board = pcbnew.GetBoard()
            path = board.GetFileName() if board else ""
            if not path:
                raise core.BoardManagerError("Open and save a board first.")
            with BoardManagerDialog(parent, core.detect(path)) as dlg:
                dlg.ShowModal()
        except core.BoardManagerError as e:
            wx.MessageBox(str(e), "Board Manager", wx.OK | wx.ICON_ERROR, parent)
        except Exception:
            wx.MessageBox("Something went wrong. Please send this text to the developer:\n\n"
                          + traceback.format_exc(), "Board Manager", wx.OK | wx.ICON_ERROR, parent)
