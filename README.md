# Board Manager

A KiCad 10 plugin that creates new revisions of a board and exports them for manufacturing, plus a small Windows file that starts new projects. Both enforce one naming scheme.

**Status:** early test version. Try it on a copy of your projects first.

## Naming

```
kicad_projects/
  new-pcb-project.bat
  parts.csv    internal part IDs, created by the first export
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

## Export for manufacturing

Click Board Manager in the PCB editor, then **Export for manufacturing**. It exports the variant that is active in the PCB editor into `revN/export/PCB-0001_rev0B_2026-12-25.zip`:

| File | Made by |
|---|---|
| `_BOM_full`, `_BOM_TME`, `_BOM_Mouser`, `_BOM_other` (.csv) | KiCad and this plugin |
| `PCB-0001_rev0_gerbers.zip`, ready to upload to JLC | [Fabrication Toolkit](https://github.com/bennymeg/Fabrication-Toolkit), or KiCad if it isn't installed |
| `_ibom.html` | [Interactive Html Bom](https://github.com/openscopeproject/InteractiveHtmlBom), 2.13 or newer for variants |
| `_schematic.pdf`, `_placement.csv`, `.step` | KiCad |
| `_ERC.rpt`, `_DRC.rpt` | KiCad |
| `manifest.json` | All parts, checks, warnings and file hashes, for other programs |

- The parts lists use the symbol fields `Part No.`, `Distributor` and `Link`.
- Every part number gets an internal ID, see below.
- Variant names must be one or two capital letters, such as `B`.
- ERC and DRC problems and missing part numbers are shown and noted in the manifest, but don't stop the export.

## Part IDs

`parts.csv`, next to the board folders, gives every part number an ID such as `P-0001`. An export adds part numbers it hasn't seen before and never changes existing rows. The IDs are in all parts lists and in the manifest.

- **Alternatives:** add a row with the same ID and the other part number.
- **Symbols** can have a `Part ID` field, but don't need one. The part number decides; the export warns if the field disagrees with `parts.csv`.
- Don't reuse IDs or delete rows. Close the file in Excel before exporting.

## Title stamp

New projects and revisions have the text variables `BOARD` and `BOARD_REV`, and a drawing sheet that shows them with the sheet name and active variant. Sheets added later are covered too. If a project already uses its own drawing sheet, the plugin keeps it.

## Development

| Path | Purpose |
|---|---|
| `plugins/core.py` | Naming, copying and file updates, with no KiCad dependency |
| `plugins/export.py`, `partlist.py` | Export for manufacturing, and part IDs |
| `plugins/dialog.py`, `launcher.py` | The window, and opening projects in KiCad |
| `plugins/action.py` | Toolbar button; must be replaced for KiCad 11 |
| `plugins/stamps/` | The drawing sheets, also used for new projects |
| `new_project/` | Source of `new-pcb-project.bat` |
| `build.py` | Builds everything into `dist/` |

Run the tests with `python -m unittest discover tests`. To release, change the version in both `metadata.json` and `plugins/core.py` and merge to `main`. GitHub then tests, builds and publishes it. Pull requests also run a complete export with the real KiCad 10 on Windows and Linux.
