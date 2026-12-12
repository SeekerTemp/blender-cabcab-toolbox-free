# Break Mesh (board damage states)

Break a finished board into damage states without touching its original mesh: nose broken off (left / right
chunks) and shattered (5+ pieces), jagged boolean cracks, cut faces keep material and UV. Reusable to fake a
break animation. Headless: `blender -b --factory-startup --python make_states.py -- <board.fbx> --out <dir>`.
`check_states.py` checks the result; `maya_make_states.py` is the Maya version.
Status: script, not yet a toolbox module (the toolbox `break_mesh` module is a simple split placeholder).

Part of the CabCab Blender toolbox: https://github.com/SeekerTemp/blender-cabcab-toolbox-free (branch `main` = the combined add-on).
