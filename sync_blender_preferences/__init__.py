"""
Sync Blender Preferences – main addon package.

Export, import, and version-control ALL Blender preference settings
with a simple local file-based history.
"""

bl_info = {
    "name": "Sync Blender Preferences",
    "author": "SyncPrefs",
    "version": (1, 0, 0),
    "blender": (3, 0, 0),
    "location": "Edit > Preferences > Add-ons > Sync Blender Preferences",
    "description": (
        "Export, import, and auto-sync all Blender preferences "
        "with local version control"
    ),
    "warning": "",
    "doc_url": "",
    "category": "System",
}

# ── Reload support ──────────────────────────────────────────────────────────────
if "bpy" in locals():
    import importlib
    importlib.reload(serializer)
    importlib.reload(version_control)
    importlib.reload(operators)
    importlib.reload(ui)
    importlib.reload(handlers)
else:
    from . import serializer
    from . import version_control
    from . import operators
    from . import ui
    from . import handlers

import bpy
from bpy.props import (
    StringProperty,
    BoolProperty,
    FloatProperty,
    IntProperty,
)


# ── Addon Preferences ──────────────────────────────────────────────────────────

class SyncPrefsAddonPreferences(bpy.types.AddonPreferences):
    bl_idname = __package__

    sync_folder: StringProperty(
        name="Sync Folder",
        subtype='DIR_PATH',
        default="",
        description="Folder to store preference snapshots and version history",
    )

    auto_sync_enabled: BoolProperty(
        name="Enable Auto-Sync",
        default=False,
        description="Automatically export preferences when changes are detected",
    )

    sync_on_save: BoolProperty(
        name="Sync on Project Save",
        default=True,
        description="Also export preferences every time you save a .blend file",
    )

    check_interval: FloatProperty(
        name="Change-Detection Interval (sec)",
        default=10.0,
        min=2.0,
        max=300.0,
        description="How often to check for unsaved preference changes",
    )

    max_versions_display: IntProperty(
        name="Max Versions Displayed",
        default=20,
        min=5,
        max=200,
        description="Number of versions shown in the history panel",
    )

    def draw(self, context):
        ui.draw_addon_preferences(self, self.layout)


# ── Register / Unregister ───────────────────────────────────────────────────────

def register():
    for cls in operators.classes:
        bpy.utils.register_class(cls)
    bpy.utils.register_class(SyncPrefsAddonPreferences)
    handlers.register_handlers()


def unregister():
    handlers.unregister_handlers()
    bpy.utils.unregister_class(SyncPrefsAddonPreferences)
    for cls in reversed(operators.classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
