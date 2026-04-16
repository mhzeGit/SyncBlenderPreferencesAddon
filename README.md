# Sync Blender Preferences

A Blender addon that **exports, imports, and auto-syncs all Blender preference settings** with a simple local file-based version control system.

## Features

- **Complete preference export** – serialises every section of Blender's preferences:
  - Editing, File Paths, Input, System, Interface/View, Experimental
  - Themes (full colour/dimension data)
  - Enabled addons and per-addon preferences
  - User keymaps (keyconfig bindings + operator properties)
  - Asset libraries and script directories
  - User-defined studio lights (references)
- **Custom `.bpref` format** – human-readable JSON so you can inspect and diff snapshots
- **Local version control** – every export creates a timestamped, SHA-256-hashed snapshot with deduplication (identical states are not stored twice)
- **History rollback** – restore any previous version; a safety backup is created automatically before each restore
- **Auto-sync** – optionally detects preference changes on a configurable timer **and** on every project save
- **Manual export** – quick-export button or export-with-message dialog
- **Cleanup** – prune old versions to save disk space

## Installation

1. **Zip the addon folder:**

   ```
   sync_blender_preferences/
   ├── __init__.py
   ├── serializer.py
   ├── version_control.py
   ├── operators.py
   ├── ui.py
   └── handlers.py
   ```

   Create a ZIP named `sync_blender_preferences.zip` containing the folder above.

2. **Install in Blender:**

   `Edit → Preferences → Add-ons → Install…` → select the ZIP.

3. **Enable** the addon: search for *"Sync Blender Preferences"* and tick the checkbox.

## Usage

### First-time setup

1. Open the addon preferences (expand the addon entry in the add-ons list).
2. Set a **Sync Folder** – any empty or new directory on your machine.
3. Click **Initialize Folder** – this creates the folder structure and the first snapshot.

### Importing an existing preferences folder

1. Click **Import Existing Folder** and select a folder that already contains `history.json` and `versions/`.
2. The latest snapshot will be applied to your Blender immediately, and the addon will point at that folder for future syncs.

### Manual export

| Button | Behaviour |
|---|---|
| **Export with Message** | Opens a dialog where you can type a short note for the version |
| **Quick Export** | Immediately creates a snapshot with a default message |

### Auto-sync

Enable **Auto-Sync** in the addon preferences to get:

| Option | What it does |
|---|---|
| **Sync on Project Save** | Exports preferences every time you save a `.blend` file |
| **Change-Detection Interval** | A background timer checks for preference changes every N seconds and exports automatically |

### Version history

The addon preferences panel shows a scrollable list of all versions with:
- Version number
- Timestamp
- Message
- Blender version tag
- **Restore** button (↩) – rolls back to that snapshot
- **Delete** button (✕) – removes that snapshot

Use **Cleanup Old Versions** (trash icon) to bulk-delete everything except the latest N snapshots.

## File / Folder Structure

```
<sync_folder>/
├── current.bpref          # Always the latest snapshot
├── history.json            # Version manifest (id, timestamp, message, hash)
└── versions/
    ├── v0001_20260416_120000.bpref
    ├── v0002_20260416_143000.bpref
    └── ...
```

### `.bpref` format (JSON)

```jsonc
{
  "format_version": 1,
  "blender_version": [4, 2, 0],
  "blender_version_string": "4.2.0",
  "timestamp": "2026-04-16T12:00:00",
  "preferences": {
    "edit": { /* all editing prefs */ },
    "filepaths": { /* file path prefs */ },
    "inputs": { /* input prefs */ },
    "system": { /* system / GPU prefs */ },
    "view": { /* interface prefs */ },
    "experimental": { /* experimental flags */ },
    "themes": [ /* full theme colour data */ ],
    "addons": {
      "enabled": ["addon_a", "addon_b"],
      "preferences": { "addon_a": { /* per-addon prefs */ } }
    },
    "keymaps": { /* full user keyconfig */ },
    "asset_libraries": [ /* name + path */ ],
    "script_directories": [ /* name + path */ ],
    "studio_lights": [ /* user-defined light refs */ ]
  }
}
```

## Compatibility

- **Blender 3.0 +** (tested primarily with 4.x)
- Cross-version import is supported on a best-effort basis: properties that don't exist in the target version are silently skipped.

## Tips

- Keep the sync folder inside a Git or cloud-sync directory for off-machine backup.
- The `.bpref` files are plain JSON – you can `diff` them with standard tools.
- If a restore goes wrong, the auto-backup version created right before restoring lets you get back to where you were.
