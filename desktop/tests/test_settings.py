"""
Where the settings live, and Dacx.exe's first start: Store Python kept the
settings in a private folder, and they are copied over once (Dacx plan F7).
Every folder here is a temporary one.
"""

import os
import tempfile

from dacx import settings, single
from tests import DacxTest


class StoreSettings(DacxTest):
    def setUp(self):
        super().setUp()
        self.root = self.enterContext(tempfile.TemporaryDirectory())
        self.local = os.path.join(self.root, "Local")
        self.real = os.path.join(self.root, "Roaming", "Dacx")
        self.store = os.path.join(self.local, "Packages", "PythonSoftwareFoundation.Python.3.12_qbz5n2kfra8p0",
                                  "LocalCache", "Roaming", "Dacx")

    def put(self, folder, name, text):
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, name), "w") as f:
            f.write(text)

    def test_the_first_start_brings_the_phones_deck_and_spotify_link(self):
        for name in ("phones.json", "deck.json", "spotify_token.cache"):
            self.put(self.store, name, name)
        self.assertEqual(settings.adopt_store_python(self.real, self.local), self.store)
        self.assertEqual(sorted(os.listdir(self.real)), ["deck.json", "phones.json", "spotify_token.cache"])

    def test_settings_already_there_are_never_overwritten(self):
        self.put(self.store, "phones.json", "old")
        self.put(self.real, "phones.json", "current")
        self.assertIsNone(settings.adopt_store_python(self.real, self.local))
        with open(os.path.join(self.real, "phones.json")) as f:
            self.assertEqual(f.read(), "current")

    def test_nothing_to_bring_starts_empty(self):
        self.assertIsNone(settings.adopt_store_python(self.real, self.local))
        self.assertFalse(os.path.exists(self.real))


class DevSettings(DacxTest):
    def test_defaults(self):
        self.assertEqual(settings.port({}), 9876)
        self.assertEqual(settings.user_data({"APPDATA": "C:\\A"}), os.path.join("C:\\A", "Dacx"))

    def test_a_second_dacx_gets_its_own_folder_port_and_lock(self):
        env = {"DACX_HOME": "C:\\T", "DACX_PORT": "9877"}
        self.assertEqual(settings.user_data(env), "C:\\T")
        self.assertEqual(settings.port(env), 9877)
        self.assertNotEqual(single.name_for(9877), single.name_for(9876))
        self.assertEqual(single.name_for(9876), single.NAME)   # still finds a Dacx from before

    def test_a_bad_port_falls_back(self):
        self.assertEqual(settings.port({"DACX_PORT": "x"}), 9876)
        self.assertEqual(settings.port({"DACX_PORT": "70000"}), 9876)
