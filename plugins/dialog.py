"""Board Manager window."""
import wx

from . import core, launcher


class BoardManagerDialog(wx.Dialog):
    def __init__(self, parent, detected):
        super().__init__(parent, title="Board Manager " + core.VERSION,
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.det = detected
        gap = self.FromDIP(10)
        outer = wx.BoxSizer(wx.VERTICAL)

        grid = wx.FlexGridSizer(cols=2, vgap=self.FromDIP(6), hgap=gap)
        grid.AddGrowableCol(1)
        self.board = self._field(grid, "Board", detected.boards)
        self.rev = self._field(grid, "Revision", detected.revs)
        outer.Add(grid, 0, wx.EXPAND | wx.ALL, gap)

        self.info = wx.StaticText(self, label=self._info())
        self.info.Wrap(self.FromDIP(440))
        outer.Add(self.info, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, gap)

        self.button = wx.Button(self, label="Create new rev")
        self.button.SetMinSize(self.FromDIP(wx.Size(440, 44)))
        self.button.Bind(wx.EVT_BUTTON, self.create)
        outer.Add(self.button, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, gap)
        outer.Add(wx.Button(self, wx.ID_CANCEL, "Close"), 0,
                  wx.ALIGN_RIGHT | wx.RIGHT | wx.BOTTOM, gap)

        for f in (self.board, self.rev):
            f.Bind(wx.EVT_TEXT, self.refresh)
            f.Bind(wx.EVT_COMBOBOX, self.refresh)
        self.refresh()
        self.SetSizerAndFit(outer)
        self.CentreOnParent()

    def _field(self, grid, name, values):
        # If folder and file disagree the field starts empty: the user picks.
        box = wx.ComboBox(self, value=values[0] if len(values) == 1 else "", choices=values)
        grid.Add(wx.StaticText(self, label=name), 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(box, 1, wx.EXPAND)
        return box

    def _info(self):
        d, lines = self.det, []
        if d.conflicts:
            lines.append("The names don't match. Choose the right value above:")
            lines += ["  " + c for c in d.conflicts]
        if not d.boards:
            lines.append("No board number was found. Type it above, like: PCB-0001 - Stepper driver")
        if d.rev_missing:
            lines.append("No revision was found, so this project counts as rev0.")
        elif not d.complete:
            lines.append("This project is not in a folder named %s yet." % core.folder_name(int(d.revs[0])))
        elif not d.has_stamp:
            lines.append("This project doesn't have the Board Manager stamp. Its next revision will.")
        return "\n".join(lines) or "Open project: " + d.project_dir.name

    def _plan(self):
        return core.Plan(self.det, self.board.GetValue(), self.rev.GetValue())

    def refresh(self, evt=None):
        text = "Create new rev"
        try:
            rev = int(self.rev.GetValue())
            if self.det.complete:
                text += "  (%s)" % core.folder_name(core.next_rev(self.det, rev))
            else:
                exists = core.existing_first(self.det, rev)
                text = "%s %s" % ("Open" if exists else "Create", core.folder_name(rev))
        except (ValueError, OSError):
            pass
        self.button.SetLabel(text)
        self.button.Enable(all(f.GetValue().strip() for f in (self.board, self.rev)))
        if evt:
            evt.Skip()

    def _message(self, text, style):
        with wx.MessageDialog(self, text, "Board Manager", style) as d:
            return d.ShowModal()

    def confirm_text(self, plan):
        lines = ["Create %s from the open project (%s)?" % (
            core.folder_name(plan.target), self.det.project_dir.name), ""]
        if plan.first:
            lines += ["The open project is copied with the correct names. Further revisions are "
                      "created from there.", ""]
        lines += ["New project:", plan.stem, ""]
        if plan.unsaved:
            lines += ["UNSAVED CHANGES FOUND, they will NOT be copied:"]
            lines += ["  - " + f for f in plan.unsaved]
            lines += ["Choose No, save these files, then try again."]
        else:
            lines += ["Only saved work is copied. Save the schematic and the PCB before you continue."]
        return "\n".join(lines)

    def open_existing(self):
        """If this revision already has its own folder, open that instead."""
        try:
            pro = core.existing_first(self.det, int(self.rev.GetValue()))
        except ValueError:
            return False    # the plan explains what is wrong with the input
        if not pro:
            return False
        name = pro.parent.name
        if self._message("%s already exists. New revisions are created from there.\n\n"
                         "It may not have the latest changes from %s.\n\nOpen %s now?"
                         % (name, self.det.project_dir.name, name),
                         wx.YES_NO | wx.ICON_QUESTION) == wx.ID_YES:
            if not launcher.open_project(pro):
                self._message("KiCad could not be started. Open it yourself:\n%s" % pro,
                              wx.OK | wx.ICON_INFORMATION)
            self.EndModal(wx.ID_OK)
        return True

    def create(self, evt=None):
        try:
            if self.open_existing():
                return
            plan = self._plan()
            icon = wx.ICON_WARNING if plan.unsaved else wx.ICON_QUESTION
            if self._message(self.confirm_text(plan),
                             wx.YES_NO | wx.NO_DEFAULT | icon) != wx.ID_YES:
                return
            plan = self._plan()     # files may have been saved meanwhile
            with wx.BusyCursor():
                notes = core.execute(plan)
        except core.BoardManagerError as e:
            self._message(str(e), wx.OK | wx.ICON_ERROR)
            return
        except OSError as e:
            self._message("The project could not be read:\n%s" % e, wx.OK | wx.ICON_ERROR)
            return
        opened = launcher.open_project(plan.project_file)
        text = "%s was created." % core.folder_name(plan.target)
        if opened:
            text += ("\n\n%s is opening in a new KiCad window. Close this one so you don't edit "
                     "the old version by mistake." % core.folder_name(plan.target))
        else:
            text += "\n\nKiCad could not be started. Open it yourself:\n%s" % plan.project_file
        if notes:
            text += "\n\nPlease check:\n" + "\n".join("  - " + n for n in notes)
        self._message(text, wx.OK | wx.ICON_INFORMATION)
        self.EndModal(wx.ID_OK)
