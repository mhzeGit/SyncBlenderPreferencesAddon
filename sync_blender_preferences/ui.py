"""
UI drawing helpers for the Sync Blender Preferences addon.

All panel / preference drawing is centralised here so the operators
and __init__ modules stay slim.
"""

import bpy
from datetime import datetime


def draw_addon_preferences(prefs, layout):
    """Draw the full addon preferences panel."""

    # ── Sync Folder ─────────────────────────────────────────────────────────
    box = layout.box()
    row = box.row()
    row.label(text="Sync Folder", icon='FILE_FOLDER')

    row = box.row(align=True)
    row.prop(prefs, "sync_folder", text="")

    if prefs.sync_folder:
        from .version_control import VersionControl

        folder = bpy.path.abspath(prefs.sync_folder)
        vc = VersionControl(folder)

        if vc.is_initialized():
            row.operator("syncprefs.export_quick", text="", icon='EXPORT')
        else:
            sub = box.row()
            sub.operator(
                "syncprefs.initialize_folder",
                text="Initialize Folder",
                icon='NEWFOLDER',
            )

    row = box.row()
    row.operator("syncprefs.import_folder", text="Import Existing Folder", icon='IMPORT')

    # ── Auto-Sync ───────────────────────────────────────────────────────────
    box = layout.box()
    box.label(text="Auto-Sync", icon='FILE_REFRESH')
    box.prop(prefs, "auto_sync_enabled")

    if prefs.auto_sync_enabled:
        col = box.column(align=True)
        col.prop(prefs, "sync_on_save")
        col.prop(prefs, "check_interval")

    # ── Manual Export ───────────────────────────────────────────────────────
    if prefs.sync_folder:
        from .version_control import VersionControl

        folder = bpy.path.abspath(prefs.sync_folder)
        vc = VersionControl(folder)

        if vc.is_initialized():
            box = layout.box()
            box.label(text="Manual Export", icon='EXPORT')
            row = box.row(align=True)
            row.operator("syncprefs.export", text="Export with Message", icon='TEXT')
            row.operator("syncprefs.export_quick", text="Quick Export", icon='EXPORT')

            # ── Version History ──────────────────────────────────────────
            _draw_version_history(layout, vc, prefs)


def _draw_version_history(layout, vc, prefs):
    """Render the scrollable version-history section."""
    box = layout.box()

    # Header row
    header = box.row()
    header.label(text="Version History", icon='RECOVER_LAST')
    header.operator("syncprefs.cleanup_versions", text="", icon='TRASH')

    history = vc.get_history()

    if not history:
        box.label(text="No versions yet.", icon='INFO')
        return

    max_display = prefs.max_versions_display

    # Show latest first
    displayed = list(reversed(history[-max_display:]))

    if len(history) > max_display:
        box.label(text=f"Showing latest {max_display} of {len(history)} versions")

    # Column headers
    header_row = box.row(align=True)
    _col(header_row, 0.15, "  #")
    _col(header_row, 0.35, "Date / Time")
    _col(header_row, 0.50, "Message")

    # Separator
    box.separator(factor=0.3)

    for version in displayed:
        row = box.row(align=True)

        v_id = version["id"]
        timestamp = version.get("timestamp", "")
        message = version.get("message", "")
        blender_ver = version.get("blender_version_string", "")

        # Format timestamp
        try:
            dt = datetime.fromisoformat(timestamp)
            time_str = dt.strftime("%Y-%m-%d %H:%M")
        except (ValueError, TypeError):
            time_str = timestamp[:16] if timestamp else "?"

        _col(row, 0.15, f"v{v_id}")
        _col(row, 0.35, time_str)

        msg_text = message[:50]
        if blender_ver:
            msg_text += f"  [{blender_ver}]"
        _col(row, 0.50, msg_text)

        # Action buttons
        op = row.operator("syncprefs.restore_version", text="", icon='LOOP_BACK')
        op.version_id = v_id

        op = row.operator("syncprefs.delete_version", text="", icon='X')
        op.version_id = v_id

    # Folder info
    box.separator(factor=0.5)
    info_row = box.row()
    size_bytes = vc.get_folder_size()
    if size_bytes < 1024:
        size_str = f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        size_str = f"{size_bytes / 1024:.1f} KB"
    else:
        size_str = f"{size_bytes / (1024 * 1024):.1f} MB"
    info_row.label(text=f"{len(history)} versions  ·  {size_str} on disk", icon='DISK_DRIVE')


def _col(row, scale, text):
    """Helper: add a label column with a given scale."""
    sub = row.row()
    sub.scale_x = scale
    sub.label(text=text)
