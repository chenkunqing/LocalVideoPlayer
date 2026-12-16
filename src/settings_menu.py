"""设置按钮共用菜单 — 快捷键 / 深浅主题 / 检查更新"""

from PySide6.QtWidgets import QMenu, QDialog, QVBoxLayout

from shortcut_settings import ShortcutSettingsPanel
from theme import theme
from update_dialog import UpdateDialog
from updater import UpdateConfig


def open_shortcut_settings(parent, shortcut_config) -> None:
    """弹出快捷键设置对话框"""
    if shortcut_config is None:
        return
    dlg = QDialog(parent)
    dlg.setWindowTitle("快捷键设置")
    dlg.resize(720, 640)
    layout = QVBoxLayout(dlg)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(ShortcutSettingsPanel(shortcut_config))
    dlg.exec()


class SettingsMenu(QMenu):
    """设置菜单：快捷键、主题切换、检查更新"""

    def __init__(self, parent, shortcut_config, data_dir, on_shortcuts=None,
                 on_export_dir=None, on_open_html_folder=None):
        super().__init__(parent)
        self._shortcut_config = shortcut_config
        self._update_config = UpdateConfig(data_dir)
        self._on_shortcuts = on_shortcuts
        self._on_export_dir = on_export_dir

        self._shortcut_action = self.addAction("快捷键")
        self._shortcut_action.setEnabled(shortcut_config is not None)
        self._shortcut_action.triggered.connect(self._open_shortcuts)

        self._export_dir_action = None
        if on_export_dir is not None:
            self._export_dir_action = self.addAction("导出位置")
            self._export_dir_action.triggered.connect(on_export_dir)

        self._open_html_folder_action = None
        if on_open_html_folder is not None:
            self._open_html_folder_action = self.addAction("打开HTML文件夹")
            self._open_html_folder_action.triggered.connect(on_open_html_folder)

        self._theme_action = self.addAction("")
        self._theme_action.triggered.connect(theme.toggle)

        self._update_action = self.addAction("检查更新")
        self._update_action.triggered.connect(self._check_update)

        theme.theme_changed.connect(self._on_theme_changed)
        self._on_theme_changed()

    def _on_theme_changed(self) -> None:
        self._theme_action.setText("浅色模式" if theme.is_dark else "深色模式")
        self._apply_theme()

    def _apply_theme(self) -> None:
        self.setStyleSheet(f"""
            QMenu {{
                background: {theme.color("menu_bg")};
                border: 1px solid {theme.color("border")};
                border-radius: 8px;
                padding: 4px 0;
            }}
            QMenu::item {{
                padding: 6px 20px;
                color: {theme.color("text")};
                font-size: 12px;
            }}
            QMenu::item:selected {{
                background: {theme.color("hover_strong")};
            }}
        """)

    def popup_below(self, button) -> None:
        """在按钮下方右对齐弹出菜单"""
        self.ensurePolished()
        pos = button.mapToGlobal(button.rect().bottomRight())
        pos.setX(pos.x() - self.sizeHint().width())
        self.exec(pos)

    def _open_shortcuts(self) -> None:
        if self._on_shortcuts is not None:
            self._on_shortcuts()
        else:
            open_shortcut_settings(self.parentWidget(), self._shortcut_config)

    def _check_update(self) -> None:
        UpdateDialog(self._update_config, self.parentWidget()).exec()
