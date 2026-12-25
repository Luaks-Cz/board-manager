# Board Manager

A KiCad 10 plugin that creates new revisions of a board, plus a small Windows file that starts new projects. Both enforce one naming scheme.

**Status:** early test version. Try it on a copy of your projects first.

## Naming

```
kicad_projects/
  new-pcb-project.bat
  PCB-0001 - Stepper driver TMC5240/
    rev0/
      PCB-0001 - Stepper driver TMC5240 rev0.kicad_pro
    rev1/    the PCB itself changed
```

Different parts on the same PCB are KiCad 10 design variants inside the project, named `B`, `C` and so on. The default variant has no letter.

## Install the plugin

1. In KiCad, open Plugin and Content Manager and click **Manage...**
2. Add this link:
   `https://github.com/Luaks-Cz/board-manager/releases/latest/download/repository.json`
3. Choose the Board Manager repository in the list, install the plugin and apply the changes.

## New project (Windows)

1. Download [new-pcb-project.bat](https://github.com/Luaks-Cz/board-manager/releases/latest/download/new-pcb-project.bat) into the folder that holds all your `PCB-xxxx` folders.
2. Double-click it, then enter the PCB number and name.

It suggests the next free number, refuses numbers already in use, and creates `rev0` with an empty schematic and PCB.

## New revision

Save the schematic and PCB, open the board in the PCB editor and click the Board Manager button. The plugin:

- Copies the project into the next free `revN` folder and renames its files
- Updates KiCad's references, the title and the revision on every page
- Leaves out backups, autosaves, lock files and the `production` folder
- Never changes the original project or overwrites an existing folder

A project that isn't in a `revN` folder yet, such as `rev0A` from an older version, is first copied into one.

## Title stamp

New projects and revisions have the text variables `BOARD` and `BOARD_REV`, and a drawing sheet that shows them with the sheet name and active variant. Sheets added later are covered too. If a project already uses its own drawing sheet, the plugin keeps it.

## Development

| Path | Purpose |
|---|---|
| `plugins/core.py` | Naming, copying and file updates, with no KiCad dependency |
| `plugins/dialog.py`, `launcher.py` | The window, and opening projects in KiCad |
| `plugins/action.py` | Toolbar button; must be replaced for KiCad 11 |
| `plugins/stamps/` | The drawing sheets, also used for new projects |
| `new_project/` | Source of `new-pcb-project.bat` |
| `build.py` | Builds everything into `dist/` |

Run the tests with `python -m unittest discover tests`. To release, change the version in both `metadata.json` and `plugins/core.py` and merge to `main`. GitHub then tests, builds and publishes it.

## Planned

- Export a complete manufacturing zip (BOMs, schematic PDF, iBOM, STEP, JLC files)
