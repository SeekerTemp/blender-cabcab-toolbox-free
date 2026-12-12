# Costume Studio (Blender 5.0+)

Costume sets on one base body and ONE armature. Every item set is a collection; switch sets, turn parts on/off,
choose which body segments each part hides, move a part or pull its vertices in Blender (no export step),
then **Save** writes `studio-config.json` and **Build** runs the game's build, which re-rigs the edited parts.

- Install: the `cabcabtoolbox` folder here is the toolbox with only this module; zip it, Preferences > Add-ons >
  Install from Disk, tick CabCab Toolbox, switch on **Costume Studio**, set **Game repo** in its settings.
- Panel: 3D View > N > CabCab.
- Written for the Blender 5.2 API, tested on 5.0.1 (headless round trip: pulled vertices and moved parts come back
  from the build within 0.1 mm).

Part of the CabCab Blender toolbox: https://github.com/SeekerTemp/blender-cabcab-toolbox-free (branch `main` = the combined add-on).
