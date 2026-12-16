"""截图编辑弹窗 — 基于 Snipdraw 标注组件（MIT）嵌入图文工作台"""

from os import makedirs
from os.path import dirname

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout,
)

from annotation.canvas import AnnotationCanvas
from annotation.toolbar import AnnotationToolbar
from theme import theme


class ScreenshotEditorDialog(QDialog):
    """截图编辑弹窗：标注、文字、马赛克、序号、撤销重做"""

    def __init__(self, source_path, output_path, title, parent=None):
        super().__init__(parent)
        self._source_path = source_path
        self._output_path = output_path
        self.setWindowTitle(f"编辑截图 · {title}")
        self.resize(1180, 740)
        self.setMinimumSize(900, 560)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 12)
        root.setSpacing(8)

        header = QHBoxLayout()
        self._title_label = QLabel(f"编辑截图 · {title}")
        self._title_label.setObjectName("editorTitle")
        header.addWidget(self._title_label)
        header.addStretch()
        self._status = QLabel("拖动绘制标注；文字工具点击后直接输入，Ctrl+Enter 完成")
        header.addWidget(self._status)
        root.addLayout(header)

        self._toolbar = AnnotationToolbar(
            color="#ff3b30", width=4, font_size=22, mosaic_block=8, parent=self
        )
        root.addWidget(self._toolbar)

        self._canvas = AnnotationCanvas(self)
        root.addWidget(self._canvas, 1)

        footer = QHBoxLayout()
        self._hint = QLabel(
            "V 移动  R 矩形  E 椭圆  A 箭头  P 画笔  H 高亮  T 文字  M 马赛克  N 序号  ·  "
            "文字/序号工具：滚轮实时调字号（悬停已有文字/序号或输入中直接缩放）  ·  "
            "马赛克工具：滚轮调颗粒  ·  Ctrl+滚轮缩放画布，中键平移  ·  Ctrl+Z 撤销"
        )
        self._hint.setObjectName("editorHint")
        footer.addWidget(self._hint)
        footer.addStretch()
        self._cancel_button = QPushButton("取消")
        self._save_button = QPushButton("保存编辑")
        self._save_button.setObjectName("saveButton")
        footer.addWidget(self._cancel_button)
        footer.addWidget(self._save_button)
        root.addLayout(footer)

        self._toolbar.toolChanged.connect(self._on_tool_changed)
        self._toolbar.styleChanged.connect(self._sync_style)
        self._toolbar.undoRequested.connect(self._canvas.model.undo)
        self._toolbar.redoRequested.connect(self._canvas.model.redo)
        self._toolbar.clearRequested.connect(self._canvas.model.clear)
        self._canvas.toolShortcutRequested.connect(self._toolbar.select_tool)
        self._canvas.fontSizeChanged.connect(self._on_canvas_font_size)
        self._canvas.mosaicBlockStepRequested.connect(self._step_mosaic_block)
        self._canvas.zoomChanged.connect(
            lambda scale: self._toolbar.set_zoom_percent(round(scale * 100))
        )
        self._toolbar.zoomInRequested.connect(self._canvas.zoom_in)
        self._toolbar.zoomOutRequested.connect(self._canvas.zoom_out)
        self._toolbar.zoomFitRequested.connect(self._canvas.fit_to_window)
        self._canvas.cancelRequested.connect(self.reject)
        self._canvas.model.changed.connect(self._sync_undo_state)
        self._cancel_button.clicked.connect(self.reject)
        self._save_button.clicked.connect(self._save)

        self._on_tool_changed("rect")
        self._sync_style()
        self._sync_undo_state()

        if not self._canvas.load(source_path):
            QMessageBox.warning(self, "打开失败", "截图无法读取。")
            self.reject()
            return

        self._apply_theme()
        theme.theme_changed.connect(self._apply_theme)
        self._canvas.setFocus()

    def _on_tool_changed(self, tool):
        self._canvas.set_tool(tool)
        labels = {
            "move": "移动（点选文字/图形后拖动）",
            "rect": "矩形", "ellipse": "椭圆", "arrow": "箭头", "pen": "画笔",
            "highlight": "高亮", "text": "文字", "mosaic": "马赛克", "badge": "序号",
        }
        self._status.setText(f"当前工具：{labels.get(tool, tool)}")

    def _sync_style(self):
        self._canvas.set_style(
            self._toolbar.color(), self._toolbar.line_width(), self._toolbar.font_size()
        )
        self._canvas.set_mosaic_block(self._toolbar.mosaic_block())

    def _on_canvas_font_size(self, size):
        self._toolbar.font_spin.setValue(int(size))
        self._status.setText(f"文字/序号字号：{self._toolbar.font_size()}")

    def _step_mosaic_block(self, step):
        self._toolbar.mosaic_spin.setValue(self._toolbar.mosaic_spin.value() + step * 2)
        self._status.setText(f"马赛克大小：{self._toolbar.mosaic_spin.value()}")

    def _sync_undo_state(self):
        self._toolbar.set_undo_state(
            self._canvas.model.can_undo(), self._canvas.model.can_redo()
        )

    def _save(self):
        self._canvas.commit_pending_edit()
        directory = dirname(self._output_path)
        if directory:
            makedirs(directory, exist_ok=True)
        if self._canvas.save(self._output_path):
            self.accept()
        else:
            QMessageBox.critical(self, "保存失败", "编辑后的截图无法保存。")

    def _apply_theme(self):
        self.setStyleSheet(f"""
            QDialog {{ background: {theme.color('bg')}; }}
            QLabel {{ color: {theme.color('text')}; background: transparent; }}
            QLabel#editorTitle {{ font-size: 16px; font-weight: 600; }}
            QLabel#editorHint {{ color: {theme.color('text_dim')}; font-size: 12px; }}
            QPushButton {{
                background: {theme.color('panel')};
                color: {theme.color('text')};
                border: 1px solid {theme.color('border')};
                border-radius: 7px;
                padding: 8px 16px;
            }}
            QPushButton:hover {{ background: {theme.color('hover')}; }}
            #saveButton {{
                background: {theme.color('accent')};
                border-color: {theme.color('accent')};
                color: white;
            }}
        """)
