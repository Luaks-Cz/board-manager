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
        self.variant = self._field(grid, "Variant", detected.variants)
        outer.Add(grid, 0, wx.EXPAND | wx.ALL, gap)

        self.info = wx.StaticText(self, label=self._info())
        self.info.Wrap(self.FromDIP(440))
        outer.Add(self.info, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, gap)

        self.new_rev = wx.Button(self, label="Create new rev")
        self.new_variant = wx.Button(self, label="Create new variant")
        for button, kind in ((self.new_rev, "rev"), (self.new_variant, "variant")):
            button.SetMinSize(self.FromDIP(wx.Size(440, 44)))
            button.Bind(wx.EVT_BUTTON, lambda evt, k=kind: self.create(k))
            outer.Add(button, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, gap)
        outer.Add(wx.Button(self, wx.ID_CANCEL, "Close"), 0,
                  wx.ALIGN_RIGHT | wx.RIGHT | wx.BOTTOM, gap)

        for f in (self.board, self.rev, self.variant):
            f.Bind(wx.EVT_TEXT, self.refresh)
            f.Bind(wx.EVT_COMBOBOX, self.refresh)
        self.refresh()
        self.new_variant.Show()     # reserve room for both buttons
        self.SetSizerAndFit(outer)
        self.refresh()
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
            lines.append("No revision was found, so this project counts as rev0A.")
        elif d.variant_missing:
            lines.append("No variant was found, so this project counts as rev%sA." % d.revs[0])
        return "\n".join(lines) or "Open project: " + d.project_dir.name

    def _plan(self, kind):
        return core.Plan(self.det, kind, self.board.GetValue(), self.rev.GetValue(),
                         self.variant.GetValue())

    def refresh(self, evt=None):
        ready = all(f.GetValue().strip() for f in (self.board, self.rev, self.variant))
        try:
            source = (int(self.rev.GetValue()), self.variant.GetValue().strip().upper())
            if not source[1].isalpha() or not source[1].isascii():
                raise ValueError
            first = not core.is_complete(self.det)
            taken = core.existing_versions(self.det.board_dir)
        except (ValueError, OSError):
            source, first = None, False
        for button, kind, text in ((self.new_rev, "rev", "Create new rev"),
                                   (self.new_variant, "variant", "Create new variant")):
            if first:
                exists = core.existing_first_version(self.det, *source)
                text = "%s  (%s)" % ("Open first version" if exists else "Create first version",
                                     core.folder_name(*source))
            elif source:
                text += "  (%s)" % core.folder_name(*core.next_version(kind, *source, taken))
            button.SetLabel(text)
            button.Enable(ready)
        # An incomplete project can only become, or lead to, its first version.
        self.new_variant.Show(not first)
        if self.GetSizer():
            self.Layout()
        if evt:
            evt.Skip()

    def _message(self, text, style):
        with wx.MessageDialog(self, text, "Board Manager", style) as d:
            return d.ShowModal()

    def confirm_text(self, plan):
        lines = ["Create %s from the open project (%s)?" % (
            core.folder_name(*plan.target), self.det.project_dir.name), ""]
        if plan.first:
            lines += ["This project has no complete rev and variant yet, so it is first copied as "
                      "%s. Create further revs and variants from there."
                      % core.folder_name(*plan.target), ""]
        lines += ["New project:", plan.stem(plan.target), ""]
        if plan.unsaved:
            lines += ["UNSAVED CHANGES FOUND, they will NOT be copied:"]
            lines += ["  - " + f for f in plan.unsaved]
            lines += ["Choose No, save these files, then try again."]
        else:
            lines += ["Only saved work is copied. Save the schematic and the PCB before you continue."]
        return "\n".join(lines)

    def open_existing(self):
        """If rev0A was already made from this project, open that instead."""
        try:
            pro = core.existing_first_version(self.det, int(self.rev.GetValue()),
                                              self.variant.GetValue().strip().upper())
        except ValueError:
            return False    # the plan explains what is wrong with the input
        if not pro:
            return False
        name = pro.parent.name
        if self._message("%s already exists. New revs and variants are created from there.\n\n"
                         "Changes made in %s since then are not in it.\n\nOpen %s now?"
                         % (name, self.det.project_dir.name, name),
                         wx.YES_NO | wx.ICON_QUESTION) == wx.ID_YES:
            if not launcher.open_project(pro):
                self._message("KiCad could not be started. Open it yourself:\n%s" % pro,
                              wx.OK | wx.ICON_INFORMATION)
            self.EndModal(wx.ID_OK)
        return True

    def create(self, kind):
        try:
            if self.open_existing():
                return
            plan = self._plan(kind)
            icon = wx.ICON_WARNING if plan.unsaved else wx.ICON_QUESTION
            if self._message(self.confirm_text(plan),
                             wx.YES_NO | wx.NO_DEFAULT | icon) != wx.ID_YES:
                return
            plan = self._plan(kind)     # files may have been saved meanwhile
            with wx.BusyCursor():
                notes = core.execute(plan)
        except core.BoardManagerError as e:
            self._message(str(e), wx.OK | wx.ICON_ERROR)
            return
        except OSError as e:
            self._message("The project could not be read:\n%s" % e, wx.OK | wx.ICON_ERROR)
            return
        opened = launcher.open_project(plan.project_file())
        text = "%s was created." % core.folder_name(*plan.target)
        if opened:
            text += ("\n\n%s is opening in a new KiCad window. Close this one so you don't edit "
                     "the old version by mistake." % core.folder_name(*plan.target))
        else:
            text += "\n\nKiCad could not be started. Open it yourself:\n%s" % plan.project_file()
        if notes:
            text += "\n\nPlease check:\n" + "\n".join("  - " + n for n in notes)
        self._message(text, wx.OK | wx.ICON_INFORMATION)
        self.EndModal(wx.ID_OK)
