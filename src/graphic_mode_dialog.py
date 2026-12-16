"""图文模式分屏工作台 — 关键帧编辑、截图备注与 HTML 导出"""

import json
import os

from PySide6.QtCore import Qt, QThread, QTimer, QEvent, Signal, QPoint, QRect
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPen, QPixmap, QPolygon, QShortcut
from PySide6.QtWidgets import (
    QAbstractButton, QApplication, QDialog, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QProgressBar,
    QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from constants import (
    GRAPHIC_DIALOG_HEIGHT, GRAPHIC_DIALOG_WIDTH, GRAPHIC_NOTE_MIN_HEIGHT,
    GRAPHIC_PREVIEW_MIN_HEIGHT, GRAPHIC_SHOTS_DIR, GRAPHIC_SHOT_HEIGHT,
    GRAPHIC_SHOT_WIDTH, GRAPHIC_TIMELINE_HEIGHT, SPEED_OPTIONS,
)
from graphic_exporter import build_html
from graphic_importer import import_html_manual
from mpv_widget import MpvWidget
from screenshot_editor import ScreenshotEditorDialog
from settings_menu import SettingsMenu, open_shortcut_settings
from text_import import parse_pasted_text
from theme import SETTINGS_FILE, theme
from thumbnail_manager import capture_keyframes
from utils import delete_keyframe_shots, edited_keyframe_shot_path, format_time


class _ClickableLabel(QLabel):
    """点击截图即可选中对应关键帧"""

    clicked = Signal()

    def mousePressEvent(self, event):
        self.clicked.emit()
        super().mousePressEvent(event)


class KeyframeCaptureWorker(QThread):
    """后台批量截取关键帧"""

    progress = Signal(int, int, object)
    captured = Signal(object, list)
    error = Signal(str)

    def __init__(self, video_path, times, shot_dir, context="batch", parent=None):
        super().__init__(parent)
        self._video_path = video_path
        self._times = times
        self._shot_dir = shot_dir
        self._context = context

    def _on_progress(self, current, total):
        if self.isInterruptionRequested():
            raise InterruptedError
        self.progress.emit(current, total, self._context)

    def run(self):
        try:
            frames = capture_keyframes(
                self._video_path, self._times, self._shot_dir, self._on_progress
            )
            self.captured.emit(self._context, frames)
        except InterruptedError:
            pass
        except Exception as exc:
            self.error.emit(str(exc))


class KeyframeTimeline(QWidget):
    """带关键帧标记的时间轴"""

    seek_requested = Signal(float)
    marker_clicked = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._duration = 1.0
        self._position = 0.0
        self._times = []
        self._selected = None
        self.setFixedHeight(GRAPHIC_TIMELINE_HEIGHT)
        self.setMouseTracking(True)

    def set_duration(self, duration):
        self._duration = max(float(duration or 0), 1.0)
        self.update()

    def set_position(self, position):
        self._position = max(0.0, min(float(position or 0), self._duration))
        self.update()

    def set_keyframes(self, times, selected=None):
        self._times = sorted(times)
        self._selected = selected
        self.update()

    def _track_rect(self):
        return QRect(10, self.height() // 2, self.width() - 20, 8)

    def _time_at(self, x):
        rect = self._track_rect()
        ratio = (x - rect.left()) / max(rect.width(), 1)
        return max(0.0, min(ratio * self._duration, self._duration))

    def mousePressEvent(self, event):
        time_pos = self._time_at(event.position().x())
        nearest = min(self._times, key=lambda t: abs(t - time_pos), default=None)
        threshold = max(self._duration * 0.03, 1.5)
        if nearest is not None and abs(nearest - time_pos) <= threshold:
            self.marker_clicked.emit(nearest)
        else:
            self.seek_requested.emit(time_pos)

    def paintEvent(self, event):
        painter = QPainter(self)
        rect = self._track_rect()

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.color("border")))
        painter.drawRoundedRect(rect, 4, 4)

        filled = QRect(
            rect.left(), rect.top(),
            int(rect.width() * self._position / self._duration), rect.height(),
        )
        painter.setBrush(QColor(theme.color("accent")))
        painter.drawRoundedRect(filled, 4, 4)

        for time_pos in self._times:
            x = rect.left() + rect.width() * time_pos / self._duration
            color = theme.color("accent_light") if time_pos == self._selected else theme.color("text_dim")
            painter.setBrush(QColor(color))
            diamond = QPolygon([
                QPoint(int(x), rect.top() - 6),
                QPoint(int(x) + 6, rect.top() + rect.height() // 2),
                QPoint(int(x), rect.bottom() + 6),
                QPoint(int(x) - 6, rect.top() + rect.height() // 2),
            ])
            painter.drawPolygon(diamond)

        x = rect.left() + rect.width() * self._position / self._duration
        painter.setPen(QPen(QColor(theme.color("text")), 2))
        painter.drawLine(QPoint(int(x), rect.top() - 8), QPoint(int(x), rect.bottom() + 8))


class GraphicModeDialog(QDialog):
    """左侧视频时间轴、右侧逐行截图备注卡片的图文工作台"""

    def __init__(self, video_path, times, keyframe_manager, data_dir,
                 shortcut_config=None, parent=None):
        super().__init__(parent)
        self._shortcut_config = shortcut_config
        self._video_path = video_path
        self._video_name = os.path.basename(video_path)
        self._times = sorted(times)
        self._keyframe_manager = keyframe_manager
        self._data_dir = data_dir
        self._shot_dir = os.path.join(data_dir, GRAPHIC_SHOTS_DIR)
        self._export_dir = self._load_export_dir()
        self._notes = keyframe_manager.get_notes(video_path)
        self._frames = []
        self._cards = {}
        self._items = {}
        self._selected_time = self._times[0] if self._times else None
        self._duration = 0.0
        self._worker = None
        self._recapture_pending = False
        self._right_active = False
        self._settings_menu = None

        self.setWindowTitle("图文模式 · 分屏工作台")
        self.resize(GRAPHIC_DIALOG_WIDTH, GRAPHIC_DIALOG_HEIGHT)
        self.setMinimumSize(GRAPHIC_DIALOG_WIDTH, GRAPHIC_DIALOG_HEIGHT)

        self._build_ui()
        self._refresh_export_dir_tip()
        self._apply_theme()
        theme.theme_changed.connect(self._apply_theme)
        self._setup_shortcuts()
        self._watch_widgets()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(12)

        header = QHBoxLayout()
        self._title_label = QLabel(f"图文模式 · {self._video_name}")
        self._title_label.setObjectName("dialogTitle")
        header.addWidget(self._title_label)
        header.addStretch()
        self._status_label = QLabel("正在生成截图…")
        header.addWidget(self._status_label)
        self._progress = QProgressBar()
        self._progress.setFixedWidth(160)
        self._progress.setRange(0, max(len(self._times), 1))
        self._progress.setValue(0)
        header.addWidget(self._progress)
        # 设置按钮（右上角）
        self._settings_btn = QPushButton("设置")
        self._settings_btn.setToolTip("快捷键 / 主题 / 检查更新")
        self._settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._settings_btn.clicked.connect(self._open_settings_menu)
        header.addWidget(self._settings_btn)
        root.addLayout(header)

        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(self._build_left_panel(), 55)
        body.addWidget(self._build_right_panel(), 45)
        root.addLayout(body, 1)

        self._preview.play(self._video_path)
        self._preview.set_pause(True)

    def _build_left_panel(self):
        panel = QFrame()
        panel.setObjectName("panel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        title = QLabel("① 视频播放与关键帧编辑")
        title.setObjectName("panelTitle")
        layout.addWidget(title)

        preview_box = QFrame()
        preview_box.setObjectName("previewBox")
        preview_layout = QVBoxLayout(preview_box)
        preview_layout.setContentsMargins(0, 0, 0, 0)
        self._preview = MpvWidget(preview_box)
        self._preview.setMinimumHeight(GRAPHIC_PREVIEW_MIN_HEIGHT)
        self._preview.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        preview_layout.addWidget(self._preview)
        layout.addWidget(preview_box, 1)

        controls = QHBoxLayout()
        self._play_button = QPushButton("▶")
        self._play_button.setToolTip("播放/暂停")
        self._prev_button = QPushButton("‹ 上一帧")
        self._next_button = QPushButton("下一帧 ›")
        self._time_label = QLabel("0:00 / 0:00")
        self._time_label.setObjectName("timeLabel")
        add_key = self._shortcut_config.get("keyframe_add") if self._shortcut_config else ""
        delete_key = self._shortcut_config.get("keyframe_delete") if self._shortcut_config else ""
        self._add_button = QPushButton(
            f"＋ 添加关键帧 ({add_key})" if add_key else "＋ 添加关键帧"
        )
        self._delete_button = QPushButton(
            f"删除所选 ({delete_key})" if delete_key else "删除所选"
        )
        self._delete_button.setToolTip("鼠标在右侧关键帧内容区时，按 Delete 可直接删除所选关键帧")
        controls.addWidget(self._play_button)
        controls.addWidget(self._prev_button)
        controls.addWidget(self._next_button)
        controls.addWidget(self._time_label)
        controls.addStretch()
        controls.addWidget(self._add_button)
        controls.addWidget(self._delete_button)
        layout.addLayout(controls)

        self._timeline = KeyframeTimeline()
        layout.addWidget(self._timeline)

        self._keyframe_list = QListWidget()
        self._keyframe_list.setObjectName("keyframeList")
        self._keyframe_list.setFixedHeight(180)
        layout.addWidget(self._keyframe_list)

        self._relation_label = QLabel("联动关系：— → 截图 — → 备注 —")
        self._relation_label.setObjectName("relation")
        layout.addWidget(self._relation_label)

        self._play_button.clicked.connect(self._toggle_pause)
        self._prev_button.clicked.connect(lambda: self._select_neighbor(-1))
        self._next_button.clicked.connect(lambda: self._select_neighbor(1))
        self._add_button.clicked.connect(self._add_keyframe)
        self._delete_button.clicked.connect(self._delete_keyframe)
        self._timeline.seek_requested.connect(self._preview.seek_absolute)
        self._timeline.marker_clicked.connect(self.select_keyframe)
        self._keyframe_list.currentItemChanged.connect(self._on_list_selection)
        self._preview.position_changed.connect(self._timeline.set_position)
        self._preview.position_changed.connect(self._update_current_time)
        self._preview.duration_changed.connect(self._timeline.set_duration)
        self._preview.duration_changed.connect(self._update_duration)
        self._preview.pause_changed.connect(self._update_play_button)
        return panel

    def _build_right_panel(self):
        panel = QFrame()
        panel.setObjectName("panel")
        self._right_panel = panel
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        head = QHBoxLayout()
        title = QLabel("② 关键帧内容区")
        title.setObjectName("panelTitle")
        head.addWidget(title)
        head.addStretch()
        self._paste_button = QPushButton("粘贴列表")
        self._paste_button.setToolTip("粘贴时间列表，自动生成关键帧截图与备注")
        self._paste_button.clicked.connect(self._paste_list)
        head.addWidget(self._paste_button)
        self._import_button = QPushButton("导入 HTML")
        self._import_button.clicked.connect(self._import_html)
        head.addWidget(self._import_button)
        self._export_button = QPushButton("导出 HTML 说明书")
        self._export_button.setEnabled(False)
        self._export_button.clicked.connect(self._export_html)
        head.addWidget(self._export_button)
        self._close_button = QPushButton("关闭")
        self._close_button.clicked.connect(self.close)
        head.addWidget(self._close_button)
        layout.addLayout(head)

        self._selected_label = QLabel("当前选中：—")
        self._selected_label.setObjectName("selectedLabel")
        layout.addWidget(self._selected_label)

        search_row = QHBoxLayout()
        self._search_input = QLineEdit()
        self._search_input.setObjectName("noteSearch")
        self._search_input.setPlaceholderText("搜索备注关键词")
        self._search_input.setClearButtonEnabled(True)
        self._search_input.textChanged.connect(self._apply_search)
        search_row.addWidget(self._search_input, 1)
        self._search_label = QLabel("")
        self._search_label.setObjectName("selectedLabel")
        search_row.addWidget(self._search_label)
        layout.addLayout(search_row)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setObjectName("cardScroll")
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.viewport().setObjectName("cardScrollViewport")
        self._scroll.viewport().setAutoFillBackground(False)
        self._card_host = QWidget()
        self._card_host.setObjectName("cardHost")
        self._card_host.setAutoFillBackground(False)
        self._card_layout = QVBoxLayout(self._card_host)
        self._card_layout.setContentsMargins(0, 0, 6, 0)
        self._card_layout.setSpacing(10)
        self._scroll.setWidget(self._card_host)
        layout.addWidget(self._scroll, 1)
        return panel

    def _watch_widgets(self):
        """记录鼠标点击位于左侧还是右侧，不抢占焦点，避免出现焦点边框"""
        for widget in self.findChildren(QWidget):
            widget.installEventFilter(self)

    def _note_input_of(self, widget):
        current = widget
        while current is not None:
            if isinstance(current, QPlainTextEdit):
                return current
            current = current.parentWidget()
        return None

    def _is_note_input(self, widget):
        return self._note_input_of(widget) is not None

    def eventFilter(self, obj, event):
        if isinstance(obj, QWidget) and event.type() == QEvent.Type.MouseButtonPress:
            self._right_active = (
                obj is self._right_panel or self._right_panel.isAncestorOf(obj)
            )
            if self._right_active:
                note = self._note_input_of(obj)
                if note is not None:
                    if QApplication.focusWidget() is not note:
                        note.setFocus(Qt.FocusReason.MouseFocusReason)
                elif isinstance(obj, QLineEdit):
                    obj.setFocus(Qt.FocusReason.MouseFocusReason)
                elif isinstance(obj, QAbstractButton):
                    if isinstance(QApplication.focusWidget(), QPlainTextEdit):
                        self._preview.setFocus(Qt.FocusReason.MouseFocusReason)
                elif QApplication.focusWidget() is not self._preview:
                    # 点击右侧卡片内容等非输入区域时，焦点切回预览让快捷键继续生效
                    self._preview.setFocus(Qt.FocusReason.MouseFocusReason)
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Delete and self._right_active:
            focus = QApplication.focusWidget()
            if focus is None or not self._is_note_input(focus):
                self._delete_keyframe()
                event.accept()
                return
        super().keyPressEvent(event)

    def _open_settings_menu(self):
        if self._settings_menu is None:
            self._settings_menu = SettingsMenu(
                self, self._shortcut_config, self._data_dir,
                on_shortcuts=self._open_shortcuts_settings,
                on_export_dir=self._choose_export_dir,
                on_open_html_folder=self._open_html_folder,
            )
        self._settings_menu.popup_below(self._settings_btn)

    def _open_shortcuts_settings(self):
        open_shortcut_settings(self, self._shortcut_config)
        self._setup_shortcuts()

    def _setup_shortcuts(self):
        """在图文模式内注册与播放模式完全一致的快捷键"""
        for shortcut in getattr(self, "_shortcuts", []):
            shortcut.setEnabled(False)
            shortcut.deleteLater()
        self._shortcuts = []
        save_shortcut = QShortcut(QKeySequence("Ctrl+S"), self)
        save_shortcut.activated.connect(self._save_all_notes)
        self._shortcuts.append(save_shortcut)
        if not self._shortcut_config:
            return
        preview = self._preview

        def bind(action, handler):
            seq = self._shortcut_config.get(action)
            if not seq:
                return
            shortcut = QShortcut(QKeySequence(seq), self)
            shortcut.activated.connect(handler)
            self._shortcuts.append(shortcut)

        def volume_up():
            preview.set_volume(preview.get_volume() + 5)

        def volume_down():
            preview.set_volume(preview.get_volume() - 5)

        def mute_toggle():
            current = preview.get_volume()
            if current > 0:
                self._pre_mute_volume = current
                preview.set_volume(0)
            else:
                preview.set_volume(getattr(self, "_pre_mute_volume", 100))

        def fullscreen_toggle():
            if self.isFullScreen():
                self.showNormal()
            else:
                self.showFullScreen()

        def escape_fullscreen():
            if self.isFullScreen():
                self.showNormal()
            else:
                self.close()

        def speed_up():
            current = preview.get_speed()
            for s in SPEED_OPTIONS:
                if s > current + 0.01:
                    preview.set_speed(s)
                    break

        def speed_down():
            current = preview.get_speed()
            for s in reversed(SPEED_OPTIONS):
                if s < current - 0.01:
                    preview.set_speed(s)
                    break

        bind("play_pause", self._toggle_pause)
        bind("seek_forward_1", lambda: preview.seek(1))
        bind("seek_backward_1", lambda: preview.seek(-1))
        bind("seek_forward_3", lambda: preview.seek(3))
        bind("seek_backward_3", lambda: preview.seek(-3))
        bind("frame_forward", preview.frame_step)
        bind("frame_backward", preview.frame_back_step)
        bind("volume_up", volume_up)
        bind("volume_down", volume_down)
        bind("mute_toggle", mute_toggle)
        bind("fullscreen_toggle", fullscreen_toggle)
        bind("escape_fullscreen", escape_fullscreen)
        bind("keyframe_add", self._add_keyframe)
        bind("keyframe_delete", self._delete_keyframe)
        bind("keyframe_next", lambda: self._select_neighbor(1))
        bind("keyframe_prev", lambda: self._select_neighbor(-1))
        bind("speed_up", speed_up)
        bind("speed_down", speed_down)
        bind("speed_reset", lambda: preview.set_speed(1.0))

        # 焦点落在视频预览上，避免空格被工具栏按钮抢走
        preview.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        preview.setFocus()

    def _update_play_button(self, paused):
        self._play_button.setText("▶" if paused else "⏸")

    def _toggle_pause(self):
        if self._preview.is_eof:
            self._preview.seek_absolute(0)
            self._preview.set_pause(False)
            return
        self._preview.toggle_pause()

    def start_capture(self):
        """开始批量截取全部关键帧"""
        if not self._times:
            self._status_label.setText("当前视频还没有关键帧")
            self._progress.setValue(1)
            return
        self._start_worker(list(self._times), "batch")

    def _start_worker(self, times, context):
        if self._worker and self._worker.isRunning():
            return
        self._worker = KeyframeCaptureWorker(
            self._video_path, times, self._shot_dir, context, self
        )
        self._worker.progress.connect(self._on_capture_progress)
        self._worker.captured.connect(self._on_captured)
        self._worker.error.connect(self._on_capture_error)
        self._worker.start()

    def _on_capture_progress(self, current, total, context):
        self._progress.setRange(0, max(total, 1))
        self._progress.setValue(current)
        self._status_label.setText(f"正在生成截图 {current}/{total}")

    def _on_captured(self, context, captures):
        if context == "batch":
            self._frames = []
            for capture in captures:
                time_pos = capture["time"]
                self._frames.append({
                    "time": time_pos,
                    "path": capture["path"],
                    "original_path": capture["path"],
                    "note": self._notes.get(time_pos, ""),
                    "edited": False,
                })
            self._rebuild_cards()
            failed = sum(1 for frame in self._frames if not frame["path"])
            self._status_label.setText(
                f"已生成 {len(self._frames) - failed}/{len(self._frames)} 张截图"
                if failed else f"已生成 {len(self._frames)} 张截图"
            )
            if failed:
                QMessageBox.warning(self, "截图失败", f"{failed} 个关键帧截图失败，无法导出。")
            if self._frames:
                self.select_keyframe(self._frames[0]["time"])
        else:
            capture = captures[0]
            time_pos = capture["time"]
            frame = {
                "time": time_pos,
                "path": capture["path"],
                "original_path": capture["path"],
                "note": self._notes.get(time_pos, ""),
                "edited": False,
            }
            self._frames.append(frame)
            self._frames.sort(key=lambda item: item["time"])
            self._times = [item["time"] for item in self._frames]
            self._rebuild_cards()
            self.select_keyframe(time_pos)
            self._status_label.setText(
                "截图已生成" if frame["path"] else "截图生成失败"
            )
            if not frame["path"]:
                QMessageBox.warning(self, "截图失败", "该关键帧截图失败。")
        self._timeline.set_keyframes(self._times, self._selected_time)
        self._update_export_state()
        self._progress.setValue(self._progress.maximum())
        if self._recapture_pending:
            self._recapture_pending = False
            QTimer.singleShot(0, self.start_capture)

    def _on_capture_error(self, message):
        self._status_label.setText(f"截图失败：{message}")
        self._progress.setValue(self._progress.maximum())
        QMessageBox.warning(self, "截图失败", message)

    def _update_export_state(self):
        self._export_button.setEnabled(
            bool(self._frames) and all(frame.get("path") for frame in self._frames)
        )

    def _rebuild_cards(self):
        self._cards.clear()
        self._items.clear()
        self._keyframe_list.clear()
        while self._card_layout.count():
            item = self._card_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

        for index, frame in enumerate(self._frames, start=1):
            self._card_layout.addWidget(self._create_card(frame, index))
            self._items[frame["time"]] = self._create_list_item(frame, index)

        self._timeline.set_keyframes(self._times, self._selected_time)
        self._watch_widgets()
        self._apply_search()

    def _apply_search(self):
        keyword = self._search_input.text().strip().lower()
        matched = 0
        for time_pos, card in self._cards.items():
            note = card["note_edit"].toPlainText().lower()
            visible = not keyword or keyword in note
            card["widget"].setVisible(visible)
            item = self._items.get(time_pos)
            if item:
                item.setHidden(not visible)
            if visible:
                matched += 1
        total = len(self._cards)
        self._search_label.setText(f"匹配 {matched}/{total}" if keyword else "")

    def _create_card(self, frame, index):
        time_pos = frame["time"]
        number = f"{index:02d}"
        card = QFrame()
        card.setObjectName("pairCard")
        card.setProperty("selected", time_pos == self._selected_time)

        head = QHBoxLayout()
        title = QLabel(f"KF-{number} · {format_time(time_pos)}")
        title.setObjectName("pairTitle")
        head.addWidget(title)
        shot_state = QLabel(self._shot_label(frame))
        shot_state.setObjectName("okState" if frame["path"] else "warnState")
        note_state = QLabel("备注已保存")
        note_state.setObjectName("okState")
        head.addWidget(shot_state)
        head.addWidget(note_state)
        head.addStretch()
        chain = QLabel(f"KF-{number} → 截图 {number} → 备注 {number}")
        chain.setObjectName("chain")
        head.addWidget(chain)

        body = QHBoxLayout()
        shot_area = QVBoxLayout()
        image = _ClickableLabel()
        image.setObjectName("pairShot")
        image.setFixedSize(GRAPHIC_SHOT_WIDTH, GRAPHIC_SHOT_HEIGHT)
        image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._set_card_image(image, frame)
        image.clicked.connect(lambda: self.select_keyframe(time_pos))
        shot_area.addWidget(image)

        edit_button = QPushButton("编辑截图")
        edit_button.setObjectName("editShotButton")
        edit_button.clicked.connect(lambda: self._edit_screenshot(time_pos))
        shot_area.addWidget(edit_button)
        body.addLayout(shot_area)

        note_area = QVBoxLayout()
        note_edit = QPlainTextEdit()
        note_edit.setObjectName("noteEdit")
        note_edit.setPlainText(frame["note"])
        note_edit.setMinimumHeight(GRAPHIC_NOTE_MIN_HEIGHT)
        note_edit.textChanged.connect(lambda: self._on_note_changed(time_pos))
        note_area.addWidget(note_edit)

        foot = QHBoxLayout()
        dirty_label = QLabel("备注已保存")
        dirty_label.setObjectName("okState")
        save_button = QPushButton("保存备注")
        save_button.setToolTip("保存当前备注（Ctrl+S 保存全部备注）")
        save_button.clicked.connect(lambda: self._save_one_note(time_pos))
        foot.addWidget(dirty_label)
        foot.addStretch()
        foot.addWidget(save_button)
        note_area.addLayout(foot)
        body.addLayout(note_area, 1)

        layout = QVBoxLayout(card)
        layout.addLayout(head)
        layout.addLayout(body)
        self._cards[time_pos] = {
            "widget": card,
            "image_label": image,
            "shot_state": shot_state,
            "note_edit": note_edit,
            "note_state": note_state,
            "dirty_label": dirty_label,
        }
        return card

    def _shot_label(self, frame):
        if not frame.get("path"):
            return "截图失败"
        return "截图已编辑" if frame.get("edited") else "截图已生成"

    def _set_card_image(self, label, frame):
        label.clear()
        if not frame.get("path"):
            label.setText("截图失败")
            return
        pixmap = QPixmap(frame["path"])
        if pixmap.isNull():
            label.setText("截图读取失败")
            return
        pixmap = pixmap.scaled(
            GRAPHIC_SHOT_WIDTH, GRAPHIC_SHOT_HEIGHT,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        label.setPixmap(pixmap)

    def _edit_screenshot(self, time_pos):
        frame = self._find_frame(time_pos)
        if not frame:
            return
        source = frame.get("original_path") or frame.get("path")
        if not source or not os.path.isfile(source):
            QMessageBox.warning(self, "无法编辑", "原始截图不存在，请重新生成截图。")
            return

        output = edited_keyframe_shot_path(self._video_path, time_pos, self._shot_dir)
        editor = ScreenshotEditorDialog(
            source,
            output,
            f"KF-{self._frames.index(frame) + 1:02d} · {format_time(time_pos)}",
            self,
        )
        if editor.exec() != QDialog.Accepted:
            return

        frame["path"] = output
        frame["edited"] = True
        self._refresh_shot(time_pos)
        self._status_label.setText(f"{format_time(time_pos)} 截图已编辑")

    def _refresh_shot(self, time_pos):
        card = self._cards.get(time_pos)
        frame = self._find_frame(time_pos)
        if not card or not frame:
            return
        self._set_card_image(card["image_label"], frame)
        label = self._shot_label(frame)
        card["shot_state"].setText(label)
        card["shot_state"].setObjectName("okState" if frame.get("path") else "warnState")
        card["shot_state"].style().unpolish(card["shot_state"])
        card["shot_state"].style().polish(card["shot_state"])
        item = self._items.get(time_pos)
        if item:
            index = self._frames.index(frame) + 1
            note_state = card["dirty_label"].text()
            item.setText(f"KF-{index:02d}  {format_time(time_pos)}  {label} · {note_state}")

    def _create_list_item(self, frame, index):
        shot_label = self._shot_label(frame)
        item = QListWidgetItem(f"KF-{index:02d}  {format_time(frame['time'])}  {shot_label} · 备注已保存")
        item.setData(Qt.ItemDataRole.UserRole, frame["time"])
        self._keyframe_list.addItem(item)
        return item

    def _on_list_selection(self, current, previous):
        if current:
            self.select_keyframe(current.data(Qt.ItemDataRole.UserRole))

    def _on_note_changed(self, time_pos):
        card = self._cards.get(time_pos)
        frame = self._find_frame(time_pos)
        if not card or not frame:
            return
        dirty = card["note_edit"].toPlainText() != frame["note"]
        label = "备注未保存" if dirty else "备注已保存"
        card["note_state"].setText(label)
        card["note_state"].setObjectName("warnState" if dirty else "okState")
        card["dirty_label"].setText(label)
        card["dirty_label"].setObjectName("warnState" if dirty else "okState")
        card["note_state"].style().unpolish(card["note_state"])
        card["note_state"].style().polish(card["note_state"])
        card["dirty_label"].style().unpolish(card["dirty_label"])
        card["dirty_label"].style().polish(card["dirty_label"])
        item = self._items.get(time_pos)
        if item:
            index = self._frames.index(frame) + 1
            shot_label = self._shot_label(frame)
            item.setText(f"KF-{index:02d}  {format_time(time_pos)}  {shot_label} · {label}")
        if self._search_input.text().strip():
            self._apply_search()

    def _save_one_note(self, time_pos):
        card = self._cards.get(time_pos)
        frame = self._find_frame(time_pos)
        if not card or not frame:
            return
        frame["note"] = card["note_edit"].toPlainText()
        self._notes[time_pos] = frame["note"]
        self._save_notes()
        self._on_note_changed(time_pos)
        self._status_label.setText(f"{format_time(time_pos)} 备注已保存")

    def _save_notes(self):
        for time_pos, card in self._cards.items():
            frame = self._find_frame(time_pos)
            if frame:
                frame["note"] = card["note_edit"].toPlainText()
        notes = {
            frame["time"]: frame["note"]
            for frame in self._frames
            if frame["note"].strip()
        }
        self._keyframe_manager.set_notes(self._video_path, notes)

    def _save_all_notes(self):
        self._save_notes()
        for time_pos in self._cards:
            self._on_note_changed(time_pos)
        self._status_label.setText("备注已全部保存")

    def _find_frame(self, time_pos):
        for frame in self._frames:
            if frame["time"] == time_pos:
                return frame
        return None

    def _select_neighbor(self, step):
        if not self._times or self._selected_time is None:
            return
        index = self._times.index(self._selected_time)
        index = max(0, min(len(self._times) - 1, index + step))
        self.select_keyframe(self._times[index])

    def select_keyframe(self, time_pos):
        if time_pos is None or time_pos not in self._cards:
            return
        self._selected_time = time_pos
        self._timeline.set_keyframes(self._times, time_pos)
        self._preview.seek_absolute(time_pos)

        self._keyframe_list.blockSignals(True)
        item = self._items.get(time_pos)
        if item:
            self._keyframe_list.setCurrentItem(item)
        self._keyframe_list.blockSignals(False)

        for key, card in self._cards.items():
            selected = key == time_pos
            card["widget"].setProperty("selected", selected)
            card["widget"].style().unpolish(card["widget"])
            card["widget"].style().polish(card["widget"])

        frame = self._find_frame(time_pos)
        if frame:
            number = self._frames.index(frame) + 1
            self._selected_label.setText(
                f"当前选中：KF-{number:02d} · {format_time(time_pos)}"
            )
            self._relation_label.setText(
                f"联动关系：KF-{number:02d} → 截图 {number:02d} → 备注 {number:02d}"
            )
            self._scroll.ensureWidgetVisible(self._cards[time_pos]["widget"])

    def _add_keyframe(self):
        time_pos = round(self._preview.current_position, 3)
        if not self._keyframe_manager.add_keyframe(self._video_path, time_pos):
            self._status_label.setText("该时间点附近已有关键帧")
            return
        self._times = self._keyframe_manager.get_keyframes(self._video_path)
        self._start_worker([time_pos], "add")

    def _delete_keyframe(self):
        if self._selected_time is None:
            return
        times_before = list(self._times)
        removed_index = (
            times_before.index(self._selected_time)
            if self._selected_time in times_before else 0
        )
        self._save_notes()
        removed_time = self._selected_time
        self._keyframe_manager.remove_keyframe(self._video_path, removed_time)
        delete_keyframe_shots(self._video_path, removed_time, self._shot_dir)
        self._notes = self._keyframe_manager.get_notes(self._video_path)
        self._times = self._keyframe_manager.get_keyframes(self._video_path)
        self._frames = [frame for frame in self._frames if frame["time"] in self._times]
        for frame in self._frames:
            frame["note"] = self._notes.get(frame["time"], "")
        if self._times:
            next_index = max(0, min(removed_index - 1, len(self._times) - 1))
            self._selected_time = self._times[next_index]
        else:
            self._selected_time = None
        self._rebuild_cards()
        self._update_export_state()
        if self._selected_time is not None:
            self.select_keyframe(self._selected_time)
        else:
            self._selected_label.setText("当前选中：—")
            self._relation_label.setText("联动关系：—")
        self._status_label.setText("关键帧、截图与备注已同步删除")

    def _paste_list(self):
        text, ok = QInputDialog.getMultiLineText(
            self,
            "粘贴时间列表",
            "每行一条：时间 + 说明\n例如：0:25-0:30——两块布重叠、车缝",
        )
        if not ok or not text.strip():
            return

        parsed = parse_pasted_text(text)
        if not parsed:
            QMessageBox.warning(self, "解析失败", "未识别到有效时间点。")
            return

        answer = QMessageBox.question(
            self,
            "确认导入",
            f"识别到 {len(parsed)} 条。将合并到当前视频，相同时间点覆盖备注。是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self._save_notes()
        notes = self._keyframe_manager.get_notes(self._video_path)
        for item in parsed:
            self._keyframe_manager.add_keyframe(self._video_path, item["time"])
            notes[item["time"]] = item["note"]
        self._keyframe_manager.set_notes(self._video_path, notes)
        self._notes = self._keyframe_manager.get_notes(self._video_path)
        self._times = self._keyframe_manager.get_keyframes(self._video_path)
        self._selected_time = self._times[0] if self._times else None
        self._status_label.setText(f"已解析 {len(parsed)} 条，正在生成截图…")
        if self._worker and self._worker.isRunning():
            self._recapture_pending = True
        else:
            self.start_capture()

    def _import_html(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "导入 HTML 说明书",
            os.path.expanduser("~"),
            "HTML 文件 (*.html);;所有文件 (*)",
        )
        if not path:
            return

        self._save_notes()
        try:
            with open(path, "r", encoding="utf-8") as f:
                imported = import_html_manual(f.read(), self._video_path, self._shot_dir)
        except (OSError, UnicodeDecodeError) as exc:
            QMessageBox.critical(self, "导入失败", str(exc))
            return

        if not imported:
            QMessageBox.warning(self, "导入失败", "未从 HTML 中识别到图文卡片。")
            return

        answer = QMessageBox.question(
            self,
            "确认导入",
            f"识别到 {len(imported)} 条图文。将合并到当前视频，相同时间点会覆盖截图与备注。是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        for item in imported:
            self._keyframe_manager.add_keyframe(self._video_path, item["time"])

        self._times = self._keyframe_manager.get_keyframes(self._video_path)
        notes = self._keyframe_manager.get_notes(self._video_path)
        existing_paths = {frame["time"]: frame["path"] for frame in self._frames}
        existing_originals = {
            frame["time"]: frame.get("original_path") or frame["path"]
            for frame in self._frames
        }

        imported_by_time = {}
        for item in imported:
            target = min(self._times, key=lambda t: abs(t - item["time"]))
            imported_by_time[target] = item
            notes[target] = item["note"]

        self._keyframe_manager.set_notes(self._video_path, notes)
        self._notes = self._keyframe_manager.get_notes(self._video_path)
        self._frames = []
        for time_pos in self._times:
            item = imported_by_time.get(time_pos)
            path = item["image_path"] if item else existing_paths.get(time_pos)
            self._frames.append({
                "time": time_pos,
                "path": path,
                "original_path": item["image_path"] if item else existing_originals.get(time_pos),
                "note": self._notes.get(time_pos, ""),
                "edited": False,
            })

        self._selected_time = self._times[0]
        self._rebuild_cards()
        self.select_keyframe(self._selected_time)
        self._status_label.setText(f"已导入 {len(imported)} 条图文")
        self._update_export_state()

    def _settings_path(self):
        return os.path.join(self._data_dir, SETTINGS_FILE)

    def _load_export_dir(self):
        try:
            with open(self._settings_path(), encoding="utf-8") as f:
                data = json.load(f)
            export_dir = data.get("html_export_dir", "")
            if export_dir and os.path.isdir(export_dir):
                return export_dir
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            pass
        return ""

    def _save_export_dir(self, export_dir):
        self._export_dir = export_dir
        path = self._settings_path()
        data = {}
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            pass
        data["html_export_dir"] = export_dir
        try:
            os.makedirs(self._data_dir, exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        except OSError:
            pass
        self._refresh_export_dir_tip()

    def _refresh_export_dir_tip(self):
        self._export_button.setToolTip(
            "导出单文件 HTML，可在页面顶部切换图文教程与仅看图片"
            + (f"\n直接保存到：{self._export_dir}" if self._export_dir else "")
        )

    def _choose_export_dir(self):
        start = self._export_dir or os.path.expanduser("~")
        export_dir = QFileDialog.getExistingDirectory(self, "选择默认导出文件夹", start)
        if not export_dir:
            return
        self._save_export_dir(export_dir)
        self._status_label.setText(f"默认导出位置已设为：{export_dir}")

    def _open_html_folder(self):
        folder = self._export_dir if self._export_dir and os.path.isdir(self._export_dir) else os.path.expanduser("~")
        os.startfile(folder)

    def _export_html(self):
        self._save_notes()
        default_name = f"{os.path.splitext(self._video_name)[0]}_图文说明.html"
        export_dir = self._export_dir if self._export_dir and os.path.isdir(self._export_dir) else ""
        if export_dir:
            path = os.path.join(export_dir, default_name)
            if os.path.exists(path):
                answer = QMessageBox.question(
                    self, "覆盖确认", f"文件已存在：\n{path}\n是否覆盖？"
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
        else:
            path, _ = QFileDialog.getSaveFileName(
                self,
                "导出 HTML 说明书",
                os.path.join(os.path.expanduser("~"), default_name),
                "HTML 文件 (*.html);;所有文件 (*)",
            )
            if not path:
                return
            chosen_dir = os.path.dirname(path)
            if chosen_dir and chosen_dir != self._export_dir:
                self._save_export_dir(chosen_dir)
        if not path.lower().endswith(".html"):
            path += ".html"

        frames = [
            {
                "time": frame["time"],
                "image_path": frame["path"],
                "note": frame["note"],
            }
            for frame in self._frames
            if frame["path"]
        ]
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(build_html(self._video_name, frames))
        except OSError as exc:
            QMessageBox.critical(self, "导出失败", str(exc))
            return
        self._status_label.setText("HTML 说明书已导出")
        QMessageBox.information(self, "导出完成", f"HTML 说明书已保存：\n{path}")

    def _update_current_time(self, position):
        self._time_label.setText(f"{format_time(position)} / {format_time(self._duration)}")

    def _update_duration(self, duration):
        self._duration = duration
        self._time_label.setText(f"{format_time(self._preview.current_position)} / {format_time(duration)}")

    def _apply_theme(self):
        self.setStyleSheet(f"""
            QDialog {{ background: {theme.color('bg')}; }}
            QLabel {{ color: {theme.color('text')}; }}
            #dialogTitle {{ font-size: 18px; font-weight: bold; }}
            #panelTitle {{ font-size: 14px; font-weight: bold; color: {theme.color('accent_light')}; }}
            #panel {{ background: {theme.color('panel')}; border: 1px solid {theme.color('border')}; border-radius: 12px; }}
            #previewBox {{ background: black; border: 1px solid {theme.color('border')}; border-radius: 10px; }}
            #timeLabel, #chain, #relation, #selectedLabel {{ color: {theme.color('text_dim')}; font-size: 12px; }}
            #keyframeList {{ background: {theme.color('panel')}; border: 1px solid {theme.color('border')}; border-radius: 8px; }}
            #keyframeList::item {{ padding: 8px; }}
            #keyframeList::item:selected {{ background: rgba(139,92,246,0.25); color: {theme.color('text')}; }}
            #cardScroll {{ border: 0; background: transparent; }}
            #cardScrollViewport {{ background: transparent; border: 0; }}
            #cardHost {{ background: transparent; border: 0; }}            #pairCard {{ background: {theme.color('panel')}; border: 1px solid {theme.color('border')}; border-radius: 10px; }}
            #pairCard[selected="true"] {{ border-color: {theme.color('accent')}; }}
            #pairTitle {{ font-weight: bold; color: {theme.color('accent_light')}; }}
            #pairShot {{ background: {theme.color('panel')}; border: 1px solid {theme.color('border')}; border-radius: 8px; }}
            #editShotButton {{ padding: 5px 8px; font-size: 11px; }}
            #okState {{ color: #86efac; font-size: 11px; }}
            #warnState {{ color: #fcd34d; font-size: 11px; }}
            QPlainTextEdit, QLineEdit {{
                background: {theme.color('input_bg')};
                border: 1px solid {theme.color('border')};
                border-radius: 6px;
                padding: 8px;
            }}
            QPushButton {{
                background: {theme.color('panel')};
                border: 1px solid {theme.color('border')};
                border-radius: 6px;
                padding: 7px 12px;
            }}
            QPushButton:hover {{ background: {theme.color('hover')}; }}
            QPushButton:disabled {{ color: {theme.color('text_dim')}; }}
            QProgressBar {{ border: 1px solid {theme.color('border')}; border-radius: 8px; text-align: center; }}
            QProgressBar::chunk {{ background: {theme.color('accent')}; border-radius: 8px; }}
            #cardScroll QScrollBar:vertical {{
                background: transparent;
                width: 8px;
                margin: 0;
            }}
            #cardScroll QScrollBar::handle:vertical {{
                background: {theme.color('scrollbar')};
                border-radius: 4px;
                min-height: 30px;
            }}
            #cardScroll QScrollBar::add-line:vertical,
            #cardScroll QScrollBar::sub-line:vertical {{ height: 0; }}
            #cardScroll QScrollBar::add-page:vertical,
            #cardScroll QScrollBar::sub-page:vertical {{ background: transparent; }}
        """)

    def closeEvent(self, event):
        self._save_notes()
        if self._worker and self._worker.isRunning():
            self._worker.requestInterruption()
            self._worker.wait(3000)
        self._preview.destroy()
        super().closeEvent(event)
