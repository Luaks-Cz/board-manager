# Board Manager

A KiCad 10 plugin that creates new revisions and variants of a board and enforces one naming scheme.

**Status:** early test version. Try it on a copy of your projects first.

## Naming

```
PCB-0001 - Stepper driver TMC5240/
  rev0A/
    PCB-0001 - Stepper driver TMC5240 rev0A.kicad_pro
  rev0B/    same bare PCB, different parts fitted
  rev1A/    the PCB itself changed
```

A missing revision counts as `0` and a missing variant as `A`. Such a project is first copied as `rev0A`; new revs and variants are then created from there.

## What it does

- Copies the open project into the next free revision or variant folder
- Renames the project files and updates KiCad's references to them
- Fills in the title and revision on every schematic page and the PCB page
- Adds a stamp that shows the board, sheet name and revision, also on sheets you add later
- Leaves out backups, autosaves, lock files and the `production` folder
- Never changes the original project or overwrites an existing folder

Only saved work is copied, so save the schematic and PCB first.

## Title stamp

Each new version gets two project text variables, `BOARD` and `BOARD_REV`, and a drawing sheet that shows them. It looks like KiCad's standard one. If a project already uses its own drawing sheet, that one is kept.

## Install

1. In KiCad, open Plugin and Content Manager and click **Manage...**
2. Add this link:
   `https://github.com/Luaks-Cz/board-manager/releases/latest/download/repository.json`
3. Choose the Board Manager repository in the list, install the plugin and apply the changes.
4. Open a board in the PCB editor and click the Board Manager button.

The link only works while this repo is public.

## Development

| File | Purpose |
|---|---|
| `plugins/core.py` | Naming, copying and file updates, with no KiCad dependency |
| `plugins/dialog.py` | The window |
| `plugins/launcher.py` | Opens the new project in KiCad |
| `plugins/action.py` | Toolbar button; must be replaced for KiCad 11 |

Run the tests with `python -m unittest discover tests`. To release, change the version in both `metadata.json` and `plugins/core.py` and push to `main`. GitHub then tests, builds and publishes it.

To build a zip by hand, run `python build.py` and use **Install from File** in KiCad.

## Planned

- Export a complete manufacturing zip (BOMs, schematic PDF, iBOM, STEP, JLC files)
