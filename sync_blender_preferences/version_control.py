"""
Local version control for Blender preference snapshots.

Stores full JSON snapshots in a versions/ subdirectory with a history.json
manifest.  Supports snapshot creation (with deduplication), loading,
deletion, diff summaries, and cleanup of old versions.
"""

import json
import hashlib
import os
from pathlib import Path
from datetime import datetime

CURRENT_FILE = "current.bpref"
HISTORY_FILE = "history.json"
VERSIONS_DIR = "versions"
FORMAT_VERSION = 1


class VersionControl:
    """Simple file-based version control for .bpref snapshots."""

    def __init__(self, base_path):
        self.base_path = Path(base_path)
        self.versions_dir = self.base_path / VERSIONS_DIR
        self.history_file = self.base_path / HISTORY_FILE
        self.current_file = self.base_path / CURRENT_FILE

    # ── Lifecycle ───────────────────────────────────────────────────────────

    def initialize(self):
        """Create the folder structure if it does not exist."""
        self.base_path.mkdir(parents=True, exist_ok=True)
        self.versions_dir.mkdir(exist_ok=True)
        if not self.history_file.exists():
            self._save_history({"format_version": FORMAT_VERSION, "versions": []})

    def is_initialized(self):
        """Return True when the sync folder looks valid."""
        return self.history_file.exists() and self.versions_dir.exists()

    # ── Snapshot CRUD ───────────────────────────────────────────────────────

    def create_snapshot(self, data, message=""):
        """
        Write a new versioned snapshot.

        Returns the new version id, or *None* if the data is identical to the
        most recent snapshot (deduplication).
        """
        self.initialize()

        content = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False)
        content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()

        history = self._load_history()
        versions = history.get("versions", [])

        # Deduplicate: skip when hash matches latest version
        if versions and versions[-1].get("hash") == content_hash:
            return None

        version_id = len(versions) + 1
        timestamp = datetime.now()
        filename = f"v{version_id:04d}_{timestamp.strftime('%Y%m%d_%H%M%S')}.bpref"

        # Write versioned file
        (self.versions_dir / filename).write_text(content, encoding="utf-8")

        # Write current file (always the latest)
        self.current_file.write_text(content, encoding="utf-8")

        # Append to history
        versions.append({
            "id": version_id,
            "filename": filename,
            "timestamp": timestamp.isoformat(),
            "message": message or f"Version {version_id}",
            "hash": content_hash,
            "blender_version": data.get("blender_version", []),
            "blender_version_string": data.get("blender_version_string", ""),
        })
        history["versions"] = versions
        self._save_history(history)

        return version_id

    def load_snapshot(self, version_id):
        """Load and return the data dict for *version_id*, or None."""
        history = self._load_history()
        for v in history.get("versions", []):
            if v["id"] == version_id:
                filepath = self.versions_dir / v["filename"]
                if filepath.exists():
                    return json.loads(filepath.read_text(encoding="utf-8"))
        return None

    def load_current(self):
        """Load the latest snapshot (current.bpref), or None."""
        if self.current_file.exists():
            try:
                return json.loads(self.current_file.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                pass
        return None

    def delete_version(self, version_id):
        """Remove a single version from disk and history."""
        history = self._load_history()
        versions = history.get("versions", [])

        new_versions = []
        for v in versions:
            if v["id"] == version_id:
                filepath = self.versions_dir / v["filename"]
                if filepath.exists():
                    filepath.unlink()
            else:
                new_versions.append(v)

        history["versions"] = new_versions
        self._save_history(history)

    # ── History queries ─────────────────────────────────────────────────────

    def get_history(self):
        """Return the full list of version metadata dicts."""
        return self._load_history().get("versions", [])

    def get_latest_version_id(self):
        """Return the id of the newest version, or 0."""
        versions = self.get_history()
        return versions[-1]["id"] if versions else 0

    # ── Diff ────────────────────────────────────────────────────────────────

    def get_diff_summary(self, version_id_a, version_id_b):
        """Return a list of change dicts between two versions, or None."""
        data_a = self.load_snapshot(version_id_a)
        data_b = self.load_snapshot(version_id_b)

        if not data_a or not data_b:
            return None

        return _compute_diff(
            data_a.get("preferences", {}),
            data_b.get("preferences", {}),
        )

    # ── Hash ────────────────────────────────────────────────────────────────

    @staticmethod
    def compute_hash(data):
        """SHA-256 hash of the canonical JSON representation."""
        content = json.dumps(data, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    # ── Maintenance ─────────────────────────────────────────────────────────

    def cleanup_old_versions(self, keep_count=50):
        """Delete the oldest versions, keeping the latest *keep_count*."""
        history = self._load_history()
        versions = history.get("versions", [])

        if len(versions) <= keep_count:
            return 0

        to_remove = versions[:-keep_count]
        for v in to_remove:
            filepath = self.versions_dir / v["filename"]
            if filepath.exists():
                filepath.unlink()

        removed = len(to_remove)
        history["versions"] = versions[-keep_count:]
        self._save_history(history)
        return removed

    def get_folder_size(self):
        """Return total size in bytes of all files in the sync folder."""
        total = 0
        for dirpath, _dirnames, filenames in os.walk(self.base_path):
            for f in filenames:
                fp = os.path.join(dirpath, f)
                try:
                    total += os.path.getsize(fp)
                except OSError:
                    pass
        return total

    # ── Internal ────────────────────────────────────────────────────────────

    def _load_history(self):
        if self.history_file.exists():
            try:
                return json.loads(self.history_file.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                pass
        return {"format_version": FORMAT_VERSION, "versions": []}

    def _save_history(self, history):
        self.history_file.write_text(
            json.dumps(history, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )


# ── Diff helper ─────────────────────────────────────────────────────────────────

def _compute_diff(dict_a, dict_b, path=""):
    """Recursively compute a flat list of changes between two dicts."""
    changes = []
    all_keys = sorted(set(list(dict_a.keys()) + list(dict_b.keys())))

    for key in all_keys:
        current_path = f"{path}.{key}" if path else key

        if key not in dict_a:
            changes.append({"path": current_path, "type": "added"})
        elif key not in dict_b:
            changes.append({"path": current_path, "type": "removed"})
        elif dict_a[key] != dict_b[key]:
            if isinstance(dict_a[key], dict) and isinstance(dict_b[key], dict):
                changes.extend(_compute_diff(dict_a[key], dict_b[key], current_path))
            else:
                changes.append({
                    "path": current_path,
                    "type": "changed",
                    "from": str(dict_a[key])[:100],
                    "to": str(dict_b[key])[:100],
                })

    return changes
