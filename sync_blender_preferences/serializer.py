"""
Serializer module for Blender preferences.

Handles export (serialization) and import (deserialization) of ALL Blender
preference settings using Blender's RNA introspection system.

Custom file format: .bpref (JSON-based)
"""

import bpy
import json
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

# RNA identifiers to always skip
_SKIP_IDENTIFIERS = frozenset({'rna_type', 'bl_rna'})

# Collections handled separately (not via generic struct serializer)
_FILEPATHS_SKIP_COLLECTIONS = frozenset({'asset_libraries', 'script_directories'})


# ─── Generic RNA Serialization ─────────────────────────────────────────────────

def _serialize_rna_struct(obj, depth=0, max_depth=20, skip_props=None):
    """Recursively serialize an RNA struct to a dictionary."""
    if obj is None or not hasattr(obj, 'bl_rna') or depth > max_depth:
        return None

    result = {}
    for prop in obj.bl_rna.properties:
        ident = prop.identifier
        if ident in _SKIP_IDENTIFIERS:
            continue
        if skip_props and ident in skip_props:
            continue
        if getattr(prop, 'is_skip_save', False):
            continue

        try:
            value = getattr(obj, ident)
        except (AttributeError, TypeError, RuntimeError):
            continue

        try:
            serialized = _serialize_value(value, prop, depth)
            if serialized is not None:
                result[ident] = serialized
        except Exception as e:
            logger.debug("Could not serialize %s: %s", ident, e)
            continue

    return result


def _serialize_value(value, prop, depth=0):
    """Serialize a single RNA property value based on its type."""
    ptype = prop.type

    if ptype == 'BOOLEAN':
        if getattr(prop, 'is_array', False):
            return list(value)
        return bool(value)

    elif ptype == 'INT':
        if getattr(prop, 'is_array', False):
            return list(value)
        return int(value)

    elif ptype == 'FLOAT':
        if getattr(prop, 'is_array', False):
            return [round(float(v), 6) for v in value]
        return round(float(value), 6)

    elif ptype == 'STRING':
        return str(value)

    elif ptype == 'ENUM':
        if getattr(prop, 'is_enum_flag', False):
            return sorted(list(value))
        return str(value)

    elif ptype == 'POINTER':
        if value is not None:
            return _serialize_rna_struct(value, depth + 1)
        return None

    elif ptype == 'COLLECTION':
        items = []
        for item in value:
            s = _serialize_rna_struct(item, depth + 1)
            if s:
                if hasattr(item, 'name'):
                    s['__name__'] = item.name
                items.append(s)
        return items

    return None


# ─── Generic RNA Deserialization ────────────────────────────────────────────────

def _apply_rna_struct(obj, data, depth=0, max_depth=20):
    """Apply serialized data to an RNA struct."""
    if obj is None or not isinstance(data, dict) or depth > max_depth:
        return
    if not hasattr(obj, 'bl_rna'):
        return

    for prop in obj.bl_rna.properties:
        ident = prop.identifier
        if ident in _SKIP_IDENTIFIERS:
            continue
        if prop.is_readonly:
            continue
        if ident not in data:
            continue

        value = data[ident]

        try:
            _apply_single_value(obj, prop, ident, value, depth)
        except Exception as e:
            logger.debug("Could not apply %s: %s", ident, e)
            continue


def _apply_single_value(obj, prop, ident, value, depth):
    """Apply a single property value to an RNA object."""
    ptype = prop.type

    if ptype == 'POINTER':
        ptr = getattr(obj, ident, None)
        if ptr is not None and isinstance(value, dict):
            _apply_rna_struct(ptr, value, depth + 1)

    elif ptype == 'COLLECTION':
        collection = getattr(obj, ident)
        _apply_collection(collection, value, depth)

    elif ptype == 'ENUM':
        if getattr(prop, 'is_enum_flag', False):
            valid = _get_valid_enum_items(prop)
            if valid is not None:
                setattr(obj, ident, set(v for v in value if v in valid))
            else:
                try:
                    setattr(obj, ident, set(value) if isinstance(value, list) else value)
                except Exception:
                    pass
        else:
            valid = _get_valid_enum_items(prop)
            if valid is None or value in valid:
                try:
                    setattr(obj, ident, value)
                except Exception:
                    pass

    elif ptype in ('BOOLEAN', 'INT', 'FLOAT'):
        if getattr(prop, 'is_array', False):
            attr = getattr(obj, ident)
            for i in range(min(len(value), len(attr))):
                try:
                    attr[i] = type(attr[i])(value[i])
                except (IndexError, TypeError, ValueError):
                    pass
        else:
            v = _clamp_numeric(value, prop)
            setattr(obj, ident, v)

    elif ptype == 'STRING':
        setattr(obj, ident, str(value))


def _get_valid_enum_items(prop):
    """Safely get valid enum item identifiers."""
    try:
        return {item.identifier for item in prop.enum_items}
    except Exception:
        return None


def _clamp_numeric(value, prop):
    """Clamp a numeric value to the property's hard limits."""
    if prop.type == 'INT':
        v = int(value)
    elif prop.type == 'FLOAT':
        v = float(value)
    else:
        v = value

    hard_min = getattr(prop, 'hard_min', None)
    hard_max = getattr(prop, 'hard_max', None)
    if hard_min is not None:
        v = max(hard_min, v)
    if hard_max is not None:
        v = min(hard_max, v)
    return v


def _apply_collection(collection, data, depth):
    """Apply data to a collection property (update items in place)."""
    if not isinstance(data, list):
        return
    for i, item_data in enumerate(data):
        if i < len(collection):
            if isinstance(item_data, dict):
                _apply_rna_struct(collection[i], item_data, depth + 1)


# ─── Theme Serialization ───────────────────────────────────────────────────────

def _serialize_themes():
    """Serialize all installed themes."""
    themes = bpy.context.preferences.themes
    result = []
    for theme in themes:
        theme_data = _serialize_rna_struct(theme)
        if theme_data:
            theme_data['__name__'] = theme.name
            result.append(theme_data)
    return result


def _apply_themes(data):
    """Apply theme data (update existing themes in place)."""
    if not isinstance(data, list) or not data:
        return
    themes = bpy.context.preferences.themes
    for i, theme_data in enumerate(data):
        if i < len(themes):
            _apply_rna_struct(themes[i], theme_data)


# ─── Addon Serialization ───────────────────────────────────────────────────────

def _serialize_addons():
    """Serialize enabled addons and their individual preferences."""
    enabled = list(bpy.context.preferences.addons.keys())

    preferences = {}
    for addon_name in enabled:
        addon = bpy.context.preferences.addons.get(addon_name)
        if addon and hasattr(addon, 'preferences') and addon.preferences:
            try:
                prefs_data = _serialize_rna_struct(addon.preferences)
                if prefs_data:
                    preferences[addon_name] = prefs_data
            except Exception:
                pass

    return {
        "enabled": enabled,
        "preferences": preferences,
    }


def _apply_addons(data):
    """Enable/disable addons and restore their preferences."""
    import addon_utils

    target_enabled = set(data.get("enabled", []))
    current_enabled = set(bpy.context.preferences.addons.keys())
    our_addon = __package__
    errors = []

    # Enable addons that should be enabled
    for addon_name in sorted(target_enabled - current_enabled):
        if addon_name == our_addon:
            continue
        try:
            addon_utils.enable(addon_name, default_set=True, persistent=True)
        except Exception as e:
            errors.append(f"Could not enable addon '{addon_name}': {e}")

    # Disable addons that should not be enabled
    for addon_name in sorted(current_enabled - target_enabled):
        if addon_name == our_addon:
            continue
        try:
            addon_utils.disable(addon_name, default_set=True)
        except Exception as e:
            errors.append(f"Could not disable addon '{addon_name}': {e}")

    # Apply addon-specific preferences
    addon_prefs = data.get("preferences", {})
    for addon_name, prefs_data in addon_prefs.items():
        addon = bpy.context.preferences.addons.get(addon_name)
        if addon and hasattr(addon, 'preferences') and addon.preferences:
            try:
                _apply_rna_struct(addon.preferences, prefs_data)
            except Exception as e:
                errors.append(f"Addon prefs '{addon_name}': {e}")

    return errors


# ─── Keymap Serialization ──────────────────────────────────────────────────────

def _serialize_keymaps():
    """Serialize the user keyconfig keymaps."""
    wm = bpy.context.window_manager
    kc = wm.keyconfigs.user
    if kc is None:
        return {}

    result = {
        "keyconfig_name": kc.name,
        "keymaps": {},
    }

    for km in kc.keymaps:
        km_key = f"{km.name}|{km.space_type}|{km.region_type}"
        km_data = {
            "name": km.name,
            "space_type": km.space_type,
            "region_type": km.region_type,
            "is_modal": km.is_modal,
            "items": [],
        }

        for kmi in km.keymap_items:
            try:
                kmi_data = _serialize_keymap_item(kmi, km.is_modal)
                if kmi_data:
                    km_data["items"].append(kmi_data)
            except Exception as e:
                logger.debug("Could not serialize keymap item: %s", e)

        result["keymaps"][km_key] = km_data

    return result


def _serialize_keymap_item(kmi, is_modal=False):
    """Serialize a single keymap item."""
    data = {
        "type": kmi.type,
        "value": kmi.value,
        "active": kmi.active,
        "map_type": kmi.map_type,
        "any": kmi.any,
        "key_modifier": kmi.key_modifier,
    }

    # Repeat (may not exist in all Blender versions)
    if hasattr(kmi, 'repeat'):
        data["repeat"] = kmi.repeat

    if is_modal:
        data["propvalue"] = kmi.propvalue
    else:
        data["idname"] = kmi.idname

    # Modifier keys
    for mod in ('shift', 'ctrl', 'alt', 'oskey'):
        if hasattr(kmi, mod):
            data[mod] = getattr(kmi, mod)
    # Blender 4.0+ UI modifier variants
    for mod in ('shift_ui', 'ctrl_ui', 'alt_ui', 'oskey_ui'):
        if hasattr(kmi, mod):
            data[mod] = getattr(kmi, mod)

    # Operator properties
    if hasattr(kmi, 'properties') and kmi.properties:
        props = _serialize_rna_struct(kmi.properties)
        if props:
            data["properties"] = props

    return data


def _apply_keymaps(data):
    """Apply saved keymap data to the user keyconfig."""
    if not isinstance(data, dict):
        return []

    wm = bpy.context.window_manager
    kc = wm.keyconfigs.user
    if kc is None:
        return ["No user keyconfig found"]

    errors = []
    keymaps_data = data.get("keymaps", {})

    for km_key, km_data in keymaps_data.items():
        km_name = km_data["name"]
        space_type = km_data["space_type"]
        region_type = km_data["region_type"]
        is_modal = km_data.get("is_modal", False)

        # Find matching keymap
        km = None
        for existing_km in kc.keymaps:
            if (existing_km.name == km_name and
                    existing_km.space_type == space_type and
                    existing_km.region_type == region_type):
                km = existing_km
                break

        if km is None:
            continue

        # Restore keymap to default, then apply saved items
        try:
            km.restore_to_default()
        except Exception:
            pass

        for item_data in km_data.get("items", []):
            try:
                _apply_keymap_item(km, item_data, is_modal)
            except Exception as e:
                name = item_data.get("idname", item_data.get("propvalue", "?"))
                errors.append(f"Keymap item '{name}' in '{km_name}': {e}")

    return errors


def _apply_keymap_item(km, item_data, is_modal):
    """Create or update a single keymap item."""
    type_val = item_data.get("type", 'NONE')
    value_val = item_data.get("value", 'PRESS')

    kmi = None

    if is_modal:
        propvalue = item_data.get("propvalue", "")
        # Try to find existing match
        for existing in km.keymap_items:
            if (existing.propvalue == propvalue and
                    existing.type == type_val and
                    existing.value == value_val):
                kmi = existing
                break
        if kmi is None:
            try:
                kmi = km.keymap_items.new_modal(
                    propvalue=propvalue,
                    type=type_val,
                    value=value_val,
                )
            except Exception:
                return
    else:
        idname = item_data.get("idname", "")
        if not idname:
            return
        # Try to find existing match
        for existing in km.keymap_items:
            if (existing.idname == idname and
                    existing.type == type_val and
                    existing.value == value_val):
                kmi = existing
                break
        if kmi is None:
            try:
                kmi = km.keymap_items.new(
                    idname=idname,
                    type=type_val,
                    value=value_val,
                )
            except Exception:
                return

    # Apply shared properties
    kmi.active = item_data.get("active", True)
    kmi.any = item_data.get("any", False)
    kmi.key_modifier = item_data.get("key_modifier", 'NONE')

    if hasattr(kmi, 'repeat'):
        kmi.repeat = item_data.get("repeat", False)

    for mod in ('shift', 'ctrl', 'alt', 'oskey'):
        if mod in item_data and hasattr(kmi, mod):
            try:
                setattr(kmi, mod, item_data[mod])
            except Exception:
                pass

    # Operator properties
    if "properties" in item_data and hasattr(kmi, 'properties') and kmi.properties:
        _apply_rna_struct(kmi.properties, item_data["properties"])


# ─── Asset Libraries ───────────────────────────────────────────────────────────

def _serialize_asset_libraries():
    """Serialize user asset library configuration."""
    prefs = bpy.context.preferences
    if not hasattr(prefs.filepaths, 'asset_libraries'):
        return []

    result = []
    for lib in prefs.filepaths.asset_libraries:
        entry = {"name": lib.name, "path": lib.path}
        if hasattr(lib, 'import_method'):
            entry["import_method"] = lib.import_method
        result.append(entry)
    return result


def _apply_asset_libraries(data):
    """Clear and recreate asset library entries."""
    if not isinstance(data, list):
        return

    prefs = bpy.context.preferences
    if not hasattr(prefs.filepaths, 'asset_libraries'):
        return

    asset_libs = prefs.filepaths.asset_libraries

    # Remove existing
    while len(asset_libs) > 0:
        try:
            bpy.ops.preferences.asset_library_remove(index=0)
        except Exception:
            break

    # Recreate
    for lib_data in data:
        try:
            bpy.ops.preferences.asset_library_add(directory=lib_data.get("path", ""))
            if len(asset_libs) > 0:
                new_lib = asset_libs[-1]
                new_lib.name = lib_data.get("name", "")
                if hasattr(new_lib, 'import_method') and 'import_method' in lib_data:
                    new_lib.import_method = lib_data["import_method"]
        except Exception:
            pass


# ─── Script Directories (Blender 4.0+) ─────────────────────────────────────────

def _serialize_script_directories():
    """Serialize user script directory configuration."""
    prefs = bpy.context.preferences
    if not hasattr(prefs.filepaths, 'script_directories'):
        return []

    result = []
    for sd in prefs.filepaths.script_directories:
        result.append({
            "name": sd.name,
            "directory": sd.directory,
        })
    return result


def _apply_script_directories(data):
    """Clear and recreate script directory entries."""
    if not isinstance(data, list):
        return

    prefs = bpy.context.preferences
    if not hasattr(prefs.filepaths, 'script_directories'):
        return

    sds = prefs.filepaths.script_directories

    while len(sds) > 0:
        try:
            bpy.ops.preferences.script_directory_remove(index=0)
        except Exception:
            break

    for sd_data in data:
        try:
            bpy.ops.preferences.script_directory_add(directory=sd_data.get("directory", ""))
            if len(sds) > 0:
                sds[-1].name = sd_data.get("name", "")
        except Exception:
            pass


# ─── Studio Lights ─────────────────────────────────────────────────────────────

def _serialize_studio_lights():
    """Serialize user-defined studio light references."""
    prefs = bpy.context.preferences
    result = []
    for light in prefs.studio_lights:
        if light.is_user_defined:
            entry = {
                "name": light.name,
                "type": light.type,
            }
            if hasattr(light, 'path'):
                entry["path"] = light.path
            result.append(entry)
    return result


# ─── Main Entry Points ─────────────────────────────────────────────────────────

def serialize_all_preferences():
    """
    Serialize ALL Blender preferences into a dictionary.

    Returns a dict suitable for JSON serialization in the .bpref format.
    Covers: edit, filepaths, inputs, system, view, experimental,
            themes, addons, keymaps, asset libraries, script directories,
            and studio lights.
    """
    prefs = bpy.context.preferences

    data = {
        "format_version": 1,
        "blender_version": list(bpy.app.version),
        "blender_version_string": bpy.app.version_string,
        "timestamp": datetime.now().isoformat(),
        "preferences": {},
    }

    p = data["preferences"]

    # Core preference sections
    p["edit"] = _serialize_rna_struct(prefs.edit)
    p["filepaths"] = _serialize_rna_struct(
        prefs.filepaths, skip_props=_FILEPATHS_SKIP_COLLECTIONS
    )
    p["inputs"] = _serialize_rna_struct(prefs.inputs)
    p["system"] = _serialize_rna_struct(prefs.system)
    p["view"] = _serialize_rna_struct(prefs.view)

    # Experimental features (Blender 3.0+)
    if hasattr(prefs, 'experimental'):
        p["experimental"] = _serialize_rna_struct(prefs.experimental)

    # Themes
    p["themes"] = _serialize_themes()

    # Addons
    p["addons"] = _serialize_addons()

    # Keymaps
    p["keymaps"] = _serialize_keymaps()

    # Dynamic collections (handled separately from filepaths)
    p["asset_libraries"] = _serialize_asset_libraries()
    p["script_directories"] = _serialize_script_directories()

    # Studio lights (user-defined references)
    p["studio_lights"] = _serialize_studio_lights()

    return data


def apply_all_preferences(data, skip_addons=False, skip_keymaps=False):
    """
    Apply ALL preferences from a serialized data dictionary.

    Args:
        data: Dictionary from a deserialized .bpref file.
        skip_addons: If True, skip addon enable/disable and addon prefs.
        skip_keymaps: If True, skip keymap restoration.

    Returns:
        dict with 'success' (bool) and 'errors' (list of str).
    """
    if not isinstance(data, dict) or "preferences" not in data:
        return {"success": False, "errors": ["Invalid data format"]}

    prefs = bpy.context.preferences
    p = data["preferences"]
    errors = []

    # Core sections
    for section_name in ("edit", "filepaths", "inputs", "system", "view"):
        if section_name in p:
            try:
                _apply_rna_struct(getattr(prefs, section_name), p[section_name])
            except Exception as e:
                errors.append(f"Section '{section_name}': {e}")

    # Experimental
    if "experimental" in p and hasattr(prefs, 'experimental'):
        try:
            _apply_rna_struct(prefs.experimental, p["experimental"])
        except Exception as e:
            errors.append(f"Section 'experimental': {e}")

    # Themes
    if "themes" in p:
        try:
            _apply_themes(p["themes"])
        except Exception as e:
            errors.append(f"Themes: {e}")

    # Asset Libraries
    if "asset_libraries" in p:
        try:
            _apply_asset_libraries(p["asset_libraries"])
        except Exception as e:
            errors.append(f"Asset libraries: {e}")

    # Script Directories
    if "script_directories" in p:
        try:
            _apply_script_directories(p["script_directories"])
        except Exception as e:
            errors.append(f"Script directories: {e}")

    # Addons
    if not skip_addons and "addons" in p:
        addon_errors = _apply_addons(p["addons"])
        errors.extend(addon_errors)

    # Keymaps
    if not skip_keymaps and "keymaps" in p:
        keymap_errors = _apply_keymaps(p["keymaps"])
        errors.extend(keymap_errors)

    # Persist changes
    try:
        bpy.ops.wm.save_userpref()
    except Exception as e:
        errors.append(f"Saving preferences: {e}")

    return {"success": len(errors) == 0, "errors": errors}
