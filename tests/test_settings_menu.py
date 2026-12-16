import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJECT_ROOT, "src"))

from PySide6.QtWidgets import QApplication

from controls_overlay import ControlsOverlay
from settings_menu import SettingsMenu
from shortcut_config import ShortcutConfig
from theme import theme

_app = QApplication.instance() or QApplication([])


class SettingsMenuTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_theme = "dark" if theme.is_dark else "light"
        theme.set_theme("dark")
        self.config = ShortcutConfig(self._tmp.name)

    def tearDown(self):
        theme.set_theme(self._old_theme)
        self._tmp.cleanup()

    def test_menu_actions_and_shortcut_callback(self):
        called = []
        menu = SettingsMenu(
            None, self.config, self._tmp.name,
            on_shortcuts=lambda: called.append(True),
        )
        texts = [action.text() for action in menu.actions()]
        self.assertEqual(texts, ["快捷键", "浅色模式", "检查更新"])
        menu._shortcut_action.trigger()
        self.assertEqual(called, [True])

    def test_export_dir_action_only_when_callback_given(self):
        menu = SettingsMenu(None, self.config, self._tmp.name)
        self.assertIsNone(menu._export_dir_action)
        called = []
        menu = SettingsMenu(
            None, self.config, self._tmp.name,
            on_export_dir=lambda: called.append(True),
        )
        texts = [action.text() for action in menu.actions()]
        self.assertEqual(texts, ["快捷键", "导出位置", "浅色模式", "检查更新"])
        menu._export_dir_action.trigger()
        self.assertEqual(called, [True])

    def test_open_html_folder_action(self):
        menu = SettingsMenu(None, self.config, self._tmp.name)
        self.assertIsNone(menu._open_html_folder_action)
        called = []
        menu = SettingsMenu(
            None, self.config, self._tmp.name,
            on_export_dir=lambda: None,
            on_open_html_folder=lambda: called.append(True),
        )
        texts = [action.text() for action in menu.actions()]
        self.assertEqual(texts, ["快捷键", "导出位置", "打开HTML文件夹", "浅色模式", "检查更新"])
        menu._open_html_folder_action.trigger()
        self.assertEqual(called, [True])

    def test_theme_action_toggles_and_updates_label(self):
        menu = SettingsMenu(None, self.config, self._tmp.name)
        menu._theme_action.trigger()
        self.assertEqual(theme.is_dark, False)
        self.assertEqual(menu._theme_action.text(), "深色模式")

    def test_shortcut_action_disabled_without_config(self):
        menu = SettingsMenu(None, None, self._tmp.name)
        self.assertFalse(menu._shortcut_action.isEnabled())

    def test_playback_overlay_has_top_right_settings_button(self):
        overlay = ControlsOverlay()
        self.assertEqual(overlay.settings_button.text(), "设置")
        self.assertTrue(overlay._top_bar.isAncestorOf(overlay.settings_button))


if __name__ == "__main__":
    unittest.main()
