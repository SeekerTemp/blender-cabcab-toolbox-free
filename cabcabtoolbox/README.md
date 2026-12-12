# CabCab Toolbox

One Blender add-on (Blender 5.0+, tested on 5.0.1) that holds the team's Blender tools. Every tool is a module that
can be switched on or off. All panels sit in one sidebar tab: 3D View > N > **CabCab**.

## Install

Zip the `cabcabtoolbox` folder, then Preferences > Add-ons > Install from Disk, and tick **CabCab Toolbox**.
For development, link the folder into `<Blender config>/scripts/addons/cabcabtoolbox` instead, so edits show after a restart.
Turn off the old single add-ons it replaces (Align & Distribute, Face Align to World, Super Batch Export (Unity Ready,
Simple), Auto Sync Object Data Names): they register the same operators.
A module whose file is missing (each branch of this repo ships only its own module) is skipped; the rest still load.

## Switch tools on / off

Preferences > Add-ons > CabCab Toolbox (with each module's settings), or the **Toolbox** panel at the top of the
CabCab tab. The choice is saved in the user preferences.

| Module | What it does | Source |
|---|---|---|
| Align & Distribute | sort and space objects along an axis, parent / child aware | AlignDistribute_toolv106.py |
| Fix Face Rotation | find the dominant face direction, align the object to the world axes | PerfectRotate_toolv101.py |
| Sync Rename | object data name follows the object name (auto + manual) | Auto-Sync-Object-Data-Name (GeeDoubleU, GPL-3.0, see modules/sync_names/LICENSE) |
| Batch Export (Unity) | one file per object / collection, Unity axes and scale | SuperBatchExport_Unity_v2.py |
| Capture to Icon | each selected object rendered from the viewport to a square transparent PNG | Blender_Render_byViewPort.py |
| Log Object Scale | CSV of size, child count, vertex count per selected model | LogObjectsScale.py |
| Break Mesh | split into loose parts / by material, origin per part | placeholder; the board-break states script lives on branch `break-mesh` |
| Costume Studio | costume sets on one body + one armature: sets as collections, parts on/off, hidden body segments, move parts or pull vertices, save `studio-config.json`, run the game build (re-rig) | branch `costume-studio`; set the game repo in the add-on preferences |

## Add a tool

1. Put `modules/<id>.py` with `register()` and `unregister()`; panels use `bl_category = "CabCab"`.
2. Optional settings kept in the preferences: `SETTINGS = <PropertyGroup class>` and `draw_prefs(layout, settings)`;
   read them with `from .. import settings; settings("<id>")`.
3. Add one line to `MODULES` in `__init__.py`.
