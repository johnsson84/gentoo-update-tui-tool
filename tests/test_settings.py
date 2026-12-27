"""Side-effect-free tests for settings persistence (build step 3 + round 5).

SETTINGS_PATH is patched to a temporary file in every test, so the real
settings.json in the project folder is never read or written here.

Run from the project root with:
    .venv/bin/python -m unittest discover -s tests -v
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gentoo_update import settings as settings_module  # noqa: E402


class SettingsPersistenceTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.settings_path = Path(self._tmp.name) / "settings.json"
        patcher = patch.object(settings_module, "SETTINGS_PATH", self.settings_path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_defaults_have_no_sync_method(self):
        # Round 5: the sync-method setting was removed from the schema.
        self.assertNotIn("sync_method", settings_module.DEFAULTS)

    def test_defaults_have_no_oneshot(self):
        # Round 6: the oneshot setting was removed from the schema entirely.
        self.assertNotIn("oneshot", settings_module.DEFAULTS)

    def test_first_run_creates_file_with_defaults(self):
        data = settings_module.load_settings()
        self.assertEqual(data, dict(settings_module.DEFAULTS))
        saved = json.loads(self.settings_path.read_text(encoding="utf-8"))
        self.assertNotIn("sync_method", saved)

    def test_stale_sync_method_key_is_ignored_on_load(self):
        # Round 5: an existing settings.json from before the removal still
        # loads gracefully — the stale key is simply ignored.
        stale = dict(settings_module.DEFAULTS)
        stale["sync_method"] = "eix-sync"
        self.settings_path.write_text(json.dumps(stale), encoding="utf-8")

        data = settings_module.load_settings()
        self.assertNotIn("sync_method", data)
        # Known keys still load normally.
        for key in settings_module.DEFAULTS:
            self.assertEqual(data[key], stale[key])

    def test_stale_key_drops_out_on_next_save(self):
        # Round 5: no migration step — the key disappears on next save.
        stale = dict(settings_module.DEFAULTS)
        stale["sync_method"] = "eix-sync"
        self.settings_path.write_text(json.dumps(stale), encoding="utf-8")

        data = settings_module.load_settings()
        # The loaded dict is clean; saving it rewrites the file without the key.
        settings_module.save_settings(data)
        saved = json.loads(self.settings_path.read_text(encoding="utf-8"))
        self.assertNotIn("sync_method", saved)
        self.assertEqual(saved, {k: v for k, v in stale.items() if k != "sync_method"})

    def test_stale_oneshot_key_is_ignored_on_load(self):
        # Round 6: an existing settings.json from before the removal still
        # loads gracefully — the stale key is simply ignored.
        stale = dict(settings_module.DEFAULTS)
        stale["oneshot"] = True
        self.settings_path.write_text(json.dumps(stale), encoding="utf-8")

        data = settings_module.load_settings()
        self.assertNotIn("oneshot", data)
        for key in settings_module.DEFAULTS:
            self.assertEqual(data[key], stale[key])

    def test_stale_oneshot_key_drops_out_on_next_save(self):
        # Round 6: same pattern as sync_method — no migration step; the key
        # disappears on the next save.
        stale = dict(settings_module.DEFAULTS)
        stale["oneshot"] = True
        self.settings_path.write_text(json.dumps(stale), encoding="utf-8")

        data = settings_module.load_settings()
        settings_module.save_settings(data)
        saved = json.loads(self.settings_path.read_text(encoding="utf-8"))
        self.assertNotIn("oneshot", saved)
        self.assertEqual(saved, {k: v for k, v in stale.items() if k != "oneshot"})

    def test_corrupt_file_falls_back_to_defaults(self):
        self.settings_path.write_text("{not json", encoding="utf-8")
        data = settings_module.load_settings()
        self.assertEqual(data, dict(settings_module.DEFAULTS))


if __name__ == "__main__":
    unittest.main()