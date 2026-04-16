"""
Event handlers for automatic preference syncing.

* save_post  – exports after the user saves a .blend file.
* app timer  – periodically hashes preferences and exports on change.

Both mechanisms honour the addon's auto_sync_enabled flag.
"""

import bpy
import hashlib
import json
import logging

logger = logging.getLogger(__name__)

# ── Module-level state ──────────────────────────────────────────────────────────
_last_prefs_hash = None
_sync_in_progress = False
_timer_registered = False


def _get_addon_prefs():
    addon = bpy.context.preferences.addons.get(__package__)
    return addon.preferences if addon else None


# ── Core sync logic ─────────────────────────────────────────────────────────────

def _do_sync(message="Auto-sync"):
    """Serialize preferences and create a snapshot if they changed."""
    global _sync_in_progress, _last_prefs_hash

    if _sync_in_progress:
        return

    prefs = _get_addon_prefs()
    if not prefs or not prefs.sync_folder:
        return

    _sync_in_progress = True
    try:
        from . import serializer
        from .version_control import VersionControl

        folder = bpy.path.abspath(prefs.sync_folder)
        vc = VersionControl(folder)

        data = serializer.serialize_all_preferences()
        vid = vc.create_snapshot(data, message)

        # Update stored hash so the timer doesn't immediately re-trigger
        content = json.dumps(data, sort_keys=True, ensure_ascii=False)
        _last_prefs_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()

        if vid:
            logger.info("[SyncPrefs] %s → v%s", message, vid)
    except Exception as e:
        logger.error("[SyncPrefs] Sync failed: %s", e)
    finally:
        _sync_in_progress = False


# ── save_post handler ───────────────────────────────────────────────────────────

def _on_save_post(*_args):
    prefs = _get_addon_prefs()
    if not prefs or not prefs.auto_sync_enabled or not prefs.sync_on_save:
        return
    if not prefs.sync_folder:
        return
    _do_sync("Auto-sync on project save")


# ── Timer-based change detection ────────────────────────────────────────────────

def _check_preferences_timer():
    """Periodically hash preferences and sync when they differ."""
    global _last_prefs_hash

    prefs = _get_addon_prefs()
    if not prefs or not prefs.auto_sync_enabled or not prefs.sync_folder:
        # Keep the timer alive (user might toggle auto-sync later)
        return 10.0

    try:
        from . import serializer

        data = serializer.serialize_all_preferences()
        content = json.dumps(data, sort_keys=True, ensure_ascii=False)
        current_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()

        if _last_prefs_hash is not None and current_hash != _last_prefs_hash:
            _do_sync_with_data(data, "Auto-sync (preference change detected)")

        _last_prefs_hash = current_hash
    except Exception as e:
        logger.debug("[SyncPrefs] Timer check failed: %s", e)

    return prefs.check_interval


def _do_sync_with_data(data, message):
    """Create a snapshot from already-serialized data (avoids double work)."""
    global _sync_in_progress, _last_prefs_hash

    if _sync_in_progress:
        return

    prefs = _get_addon_prefs()
    if not prefs or not prefs.sync_folder:
        return

    _sync_in_progress = True
    try:
        from .version_control import VersionControl

        folder = bpy.path.abspath(prefs.sync_folder)
        vc = VersionControl(folder)
        vid = vc.create_snapshot(data, message)

        content = json.dumps(data, sort_keys=True, ensure_ascii=False)
        _last_prefs_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()

        if vid:
            logger.info("[SyncPrefs] %s → v%s", message, vid)
    except Exception as e:
        logger.error("[SyncPrefs] Sync failed: %s", e)
    finally:
        _sync_in_progress = False


# ── Registration ────────────────────────────────────────────────────────────────

def register_handlers():
    global _timer_registered, _last_prefs_hash

    if _on_save_post not in bpy.app.handlers.save_post:
        bpy.app.handlers.save_post.append(_on_save_post)

    # Seed the hash so the first timer tick doesn't trigger a false positive
    _last_prefs_hash = None  # will be set on first tick

    if not _timer_registered:
        bpy.app.timers.register(
            _check_preferences_timer,
            first_interval=15.0,
            persistent=True,
        )
        _timer_registered = True


def unregister_handlers():
    global _timer_registered

    if _on_save_post in bpy.app.handlers.save_post:
        bpy.app.handlers.save_post.remove(_on_save_post)

    if _timer_registered:
        try:
            bpy.app.timers.unregister(_check_preferences_timer)
        except Exception:
            pass
        _timer_registered = False
