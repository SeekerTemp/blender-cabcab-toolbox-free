# Sync Rename: Auto Sync Object Data Names (GeeDoubleU, GPL-3.0-or-later) as a CabCab Toolbox module.
from . import core
from .prefs import ASODN_settings

SETTINGS = ASODN_settings


def draw_prefs(layout, s):
    s.draw(layout)  # draw(layout) is the original preferences draw, bound to the settings group


def register():
    core.register()


def unregister():
    core.unregister()
