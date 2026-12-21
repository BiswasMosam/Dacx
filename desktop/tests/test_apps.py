"""
Where the PC looks for the apps behind the app keys (18 Dec 2026, F5: two of
the six default paths were wrong on Mosam's own PC).
"""

import os
import tempfile
from unittest import mock

from dacx.actions import default_apps, find_program
from tests import DacxTest


def _touch(*parts: str) -> str:
    path = os.path.join(*parts)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "wb").close()
    return path


class DefaultApps(DacxTest):
    def setUp(self):
        super().setUp()
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.local, self.roaming, self.program_files = (
            os.path.join(root, d) for d in ("Local", "Roaming", "Program Files"))
        self.enterContext(mock.patch.dict(os.environ, {
            "LOCALAPPDATA": self.local, "APPDATA": self.roaming,
            "ProgramFiles": self.program_files,
            "ProgramFiles(x86)": os.path.join(root, "Program Files (x86)"),
        }))

    def path_of(self, app_id: str) -> str:
        return next(a["path"] for a in default_apps() if a["id"] == app_id)

    def test_vs_code_and_spotify_are_found_where_mosams_are(self):
        # VS Code's per-user install, and Spotify from the Microsoft Store.
        code = _touch(self.local, "Programs", "Microsoft VS Code", "Code.exe")
        spotify = _touch(self.local, "Microsoft", "WindowsApps", "Spotify.exe")
        self.assertEqual(self.path_of("vscode"), code)
        self.assertEqual(self.path_of("spotify"), spotify)

    def test_the_other_installers_are_found_too(self):
        code = _touch(self.program_files, "Microsoft VS Code", "Code.exe")
        spotify = _touch(self.roaming, "Spotify", "Spotify.exe")
        self.assertEqual(self.path_of("vscode"), code)
        self.assertEqual(self.path_of("spotify"), spotify)

    def test_an_app_found_nowhere_still_shows_a_path_to_fix(self):
        self.assertEqual(self.path_of("vscode"),
                         os.path.join(self.local, "Programs", "Microsoft VS Code", "Code.exe"))


class FindProgram(DacxTest):
    def setUp(self):
        super().setUp()
        self.dir = self.enterContext(tempfile.TemporaryDirectory())
        self.tool = _touch(self.dir, "tool.exe")

    def same(self, a, b):
        self.assertEqual(os.path.normcase(a or ""), os.path.normcase(b))

    def test_a_bare_name_is_found_on_the_path(self):
        with mock.patch.dict(os.environ, {"PATH": self.dir}):
            self.same(find_program("tool.exe"), self.tool)

    def test_quotes_and_variables_are_read_as_the_shell_read_them(self):
        # Explorer's "Copy as path" adds quotes; the shell also expanded %VARS%.
        self.same(find_program(f'"{self.tool}"'), self.tool)
        with mock.patch.dict(os.environ, {"DACX_TOOLS": self.dir}):
            self.same(find_program(r"%DACX_TOOLS%\tool.exe"), self.tool)

    def test_a_file_that_is_not_there_is_not_found(self):
        self.assertIsNone(find_program(os.path.join(self.dir, "gone.exe")))
        self.assertIsNone(find_program(""))
