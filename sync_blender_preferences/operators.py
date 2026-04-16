"""
Blender operators for the Sync Blender Preferences addon.
"""

import bpy
from bpy.props import StringProperty, IntProperty, BoolProperty


def _get_prefs():
    """Return the addon preferences instance, or None."""
    addon = bpy.context.preferences.addons.get(__package__)
    return addon.preferences if addon else None


def _get_vc():
    """Return a VersionControl for the configured sync folder, or None."""
    prefs = _get_prefs()
    if prefs and prefs.sync_folder:
        from .version_control import VersionControl
        return VersionControl(bpy.path.abspath(prefs.sync_folder))
    return None


# ── Export ──────────────────────────────────────────────────────────────────────

class SYNCPREFS_OT_export(bpy.types.Operator):
    """Export current preferences with an optional version message"""
    bl_idname = "syncprefs.export"
    bl_label = "Export Preferences"
    bl_options = {'REGISTER'}

    message: StringProperty(
        name="Message",
        default="",
        description="Optional note for this version",
    )

    def execute(self, context):
        from . import serializer
        from .version_control import VersionControl

        prefs = _get_prefs()
        if not prefs or not prefs.sync_folder:
            self.report({'ERROR'}, "Sync folder not set")
            return {'CANCELLED'}

        vc = VersionControl(bpy.path.abspath(prefs.sync_folder))
        try:
            data = serializer.serialize_all_preferences()
            vid = vc.create_snapshot(data, self.message or "Manual export")
            if vid:
                self.report({'INFO'}, f"Exported as version {vid}")
            else:
                self.report({'INFO'}, "No changes detected – skipped")
        except Exception as e:
            self.report({'ERROR'}, f"Export failed: {e}")
            return {'CANCELLED'}
        return {'FINISHED'}

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.prop(self, "message")


class SYNCPREFS_OT_export_quick(bpy.types.Operator):
    """Quick-export preferences (no message dialog)"""
    bl_idname = "syncprefs.export_quick"
    bl_label = "Quick Export"
    bl_options = {'REGISTER'}

    def execute(self, context):
        from . import serializer
        from .version_control import VersionControl

        prefs = _get_prefs()
        if not prefs or not prefs.sync_folder:
            self.report({'ERROR'}, "Sync folder not set")
            return {'CANCELLED'}

        vc = VersionControl(bpy.path.abspath(prefs.sync_folder))
        try:
            data = serializer.serialize_all_preferences()
            vid = vc.create_snapshot(data, "Quick export")
            if vid:
                self.report({'INFO'}, f"Exported v{vid}")
            else:
                self.report({'INFO'}, "No changes")
        except Exception as e:
            self.report({'ERROR'}, f"Export failed: {e}")
            return {'CANCELLED'}
        return {'FINISHED'}


# ── Import ──────────────────────────────────────────────────────────────────────

class SYNCPREFS_OT_import_folder(bpy.types.Operator):
    """Select an existing sync folder and import its latest preferences"""
    bl_idname = "syncprefs.import_folder"
    bl_label = "Import from Folder"
    bl_options = {'REGISTER'}

    directory: StringProperty(subtype='DIR_PATH')
    filter_folder: BoolProperty(default=True, options={'HIDDEN'})

    skip_addons: BoolProperty(
        name="Skip Addons",
        default=False,
        description="Do not enable/disable addons",
    )
    skip_keymaps: BoolProperty(
        name="Skip Keymaps",
        default=False,
        description="Do not restore keymaps",
    )

    def execute(self, context):
        from . import serializer
        from .version_control import VersionControl

        if not self.directory:
            self.report({'ERROR'}, "No folder selected")
            return {'CANCELLED'}

        folder = bpy.path.abspath(self.directory)
        vc = VersionControl(folder)

        if not vc.is_initialized():
            self.report({'ERROR'}, "Not a valid sync folder (no history found)")
            return {'CANCELLED'}

        data = vc.load_current()
        if not data:
            self.report({'ERROR'}, "No preference data found in folder")
            return {'CANCELLED'}

        result = serializer.apply_all_preferences(
            data,
            skip_addons=self.skip_addons,
            skip_keymaps=self.skip_keymaps,
        )

        if result["success"]:
            self.report({'INFO'}, "Preferences imported successfully")
        else:
            n = len(result["errors"])
            self.report({'WARNING'}, f"Imported with {n} issue(s) – see console")
            for err in result["errors"]:
                print(f"  [SyncPrefs] {err}")

        # Point addon at this folder going forward
        prefs = _get_prefs()
        if prefs:
            prefs.sync_folder = self.directory

        return {'FINISHED'}

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}


# ── Initialize ──────────────────────────────────────────────────────────────────

class SYNCPREFS_OT_initialize_folder(bpy.types.Operator):
    """Initialize the sync folder and create the first snapshot"""
    bl_idname = "syncprefs.initialize_folder"
    bl_label = "Initialize Sync Folder"
    bl_options = {'REGISTER'}

    def execute(self, context):
        from . import serializer
        from .version_control import VersionControl

        prefs = _get_prefs()
        if not prefs or not prefs.sync_folder:
            self.report({'ERROR'}, "Set a sync folder path first")
            return {'CANCELLED'}

        vc = VersionControl(bpy.path.abspath(prefs.sync_folder))
        vc.initialize()

        data = serializer.serialize_all_preferences()
        vid = vc.create_snapshot(data, "Initial export")
        self.report({'INFO'}, f"Folder initialized – version {vid}")
        return {'FINISHED'}


# ── Restore ─────────────────────────────────────────────────────────────────────

class SYNCPREFS_OT_restore_version(bpy.types.Operator):
    """Restore preferences from a previous version (creates a safety backup first)"""
    bl_idname = "syncprefs.restore_version"
    bl_label = "Restore Version"
    bl_options = {'REGISTER'}

    version_id: IntProperty(name="Version", default=0)

    skip_addons: BoolProperty(name="Skip Addons", default=False)
    skip_keymaps: BoolProperty(name="Skip Keymaps", default=False)

    def execute(self, context):
        from . import serializer

        vc = _get_vc()
        if not vc:
            self.report({'ERROR'}, "Sync folder not configured")
            return {'CANCELLED'}

        data = vc.load_snapshot(self.version_id)
        if not data:
            self.report({'ERROR'}, f"Version {self.version_id} not found")
            return {'CANCELLED'}

        # Safety backup before restoring
        try:
            current = serializer.serialize_all_preferences()
            vc.create_snapshot(
                current,
                f"Auto-backup before restoring v{self.version_id}",
            )
        except Exception:
            pass

        result = serializer.apply_all_preferences(
            data,
            skip_addons=self.skip_addons,
            skip_keymaps=self.skip_keymaps,
        )

        if result["success"]:
            self.report({'INFO'}, f"Restored version {self.version_id}")
        else:
            n = len(result["errors"])
            self.report({'WARNING'}, f"Restored with {n} issue(s) – see console")
            for err in result["errors"]:
                print(f"  [SyncPrefs] {err}")

        return {'FINISHED'}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)


# ── Delete version ──────────────────────────────────────────────────────────────

class SYNCPREFS_OT_delete_version(bpy.types.Operator):
    """Delete a version snapshot"""
    bl_idname = "syncprefs.delete_version"
    bl_label = "Delete Version"
    bl_options = {'REGISTER'}

    version_id: IntProperty(name="Version")

    def execute(self, context):
        vc = _get_vc()
        if not vc:
            self.report({'ERROR'}, "Sync folder not configured")
            return {'CANCELLED'}
        vc.delete_version(self.version_id)
        self.report({'INFO'}, f"Deleted version {self.version_id}")
        return {'FINISHED'}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)


# ── Diff ────────────────────────────────────────────────────────────────────────

class SYNCPREFS_OT_show_diff(bpy.types.Operator):
    """Print a summary of changes between two versions to the console"""
    bl_idname = "syncprefs.show_diff"
    bl_label = "Show Changes"
    bl_options = {'REGISTER'}

    version_a: IntProperty(name="Version A")
    version_b: IntProperty(name="Version B")

    def execute(self, context):
        vc = _get_vc()
        if not vc:
            self.report({'ERROR'}, "Sync folder not configured")
            return {'CANCELLED'}

        diff = vc.get_diff_summary(self.version_a, self.version_b)
        if diff is None:
            self.report({'ERROR'}, "Could not compute diff")
            return {'CANCELLED'}

        if not diff:
            self.report({'INFO'}, "No differences found")
            return {'FINISHED'}

        print(f"\n[SyncPrefs] Changes v{self.version_a} → v{self.version_b}:")
        limit = 80
        for change in diff[:limit]:
            if change["type"] == "changed":
                print(f"  ~ {change['path']}: {change['from']} → {change['to']}")
            elif change["type"] == "added":
                print(f"  + {change['path']}")
            elif change["type"] == "removed":
                print(f"  - {change['path']}")
        if len(diff) > limit:
            print(f"  … and {len(diff) - limit} more")

        self.report({'INFO'}, f"{len(diff)} change(s) – see console")
        return {'FINISHED'}


# ── Cleanup ─────────────────────────────────────────────────────────────────────

class SYNCPREFS_OT_cleanup_versions(bpy.types.Operator):
    """Remove old version snapshots, keeping the latest N"""
    bl_idname = "syncprefs.cleanup_versions"
    bl_label = "Cleanup Old Versions"
    bl_options = {'REGISTER'}

    keep_count: IntProperty(
        name="Keep Latest",
        default=50,
        min=5,
        max=1000,
    )

    def execute(self, context):
        vc = _get_vc()
        if not vc:
            self.report({'ERROR'}, "Sync folder not configured")
            return {'CANCELLED'}

        removed = vc.cleanup_old_versions(self.keep_count)
        self.report({'INFO'}, f"Removed {removed} old version(s)")
        return {'FINISHED'}

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.prop(self, "keep_count")


# ── Registration list ───────────────────────────────────────────────────────────

classes = (
    SYNCPREFS_OT_export,
    SYNCPREFS_OT_export_quick,
    SYNCPREFS_OT_import_folder,
    SYNCPREFS_OT_initialize_folder,
    SYNCPREFS_OT_restore_version,
    SYNCPREFS_OT_delete_version,
    SYNCPREFS_OT_show_diff,
    SYNCPREFS_OT_cleanup_versions,
)
