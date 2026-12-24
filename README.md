# Board Manager

A KiCad 10 plugin that creates new revisions of a board and enforces one naming scheme.

**Status:** early test version. Try it on a copy of your projects first.

## Naming

```
PCB-0001 - Stepper driver TMC5240/
  rev0/
    PCB-0001 - Stepper driver TMC5240 rev0.kicad_pro
  rev1/    the PCB itself changed
```

Different parts on the same PCB are KiCad 10 design variants inside the project, named `A`, `B` and so on. The default variant has no letter.

A project without a revision counts as `rev0`. If it isn't in a `revN` folder yet, it is first copied into one, and new revisions are then created from there. That includes folders from older versions, such as `rev0A`.

## What it does

- Copies the open project into the next free revision folder
- Renames the project files and updates KiCad's references to them
- Fills in the title and revision on every schematic page and the PCB page
- Adds a stamp that shows the board, sheet name, revision and active variant, also on sheets you add later
- Leaves out backups, autosaves, lock files and the `production` folder
- Never changes the original project or overwrites an existing folder

Only saved work is copied, so save the schematic and PCB first.

## Title stamp

Each new version gets two project text variables, `BOARD` and `BOARD_REV`, and a drawing sheet that shows them together with KiCad's `VARIANT`. It looks like KiCad's standard one. If a project already uses its own drawing sheet, that one is kept.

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
