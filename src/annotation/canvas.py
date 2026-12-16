"""标注画布：自适应显示截图 + 绘制/文字/马赛克/序号 + 撤销重做。

交互与文字输入逻辑参考 Snipdraw（MIT License，见 LICENSE-Snipdraw.txt）的
overlay 标注实现，改为嵌入普通对话框的画布。
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPalette
from PySide6.QtWidgets import QFrame, QTextEdit, QWidget

from .model import AnnotationModel
from .shapes import (
    ArrowShape,
    BadgeShape,
    EllipseShape,
    HighlightShape,
    MosaicPenShape,
    MosaicShape,
    PenShape,
    RectShape,
    Shape,
    Style,
    TextShape,
)

BADGE_BLOCK = 10.0
MOSAIC_BLOCK = 8.0

class InlineTextEdit(QTextEdit):
    """内联文字输入框，支持中文输入法组合状态。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._preedit_text = ""
        self.setInputMethodHints(Qt.InputMethodHint.ImhMultiLine)

    def preedit_text(self) -> str:
        return self._preedit_text

    def is_composing(self) -> bool:
        return bool(self._preedit_text)

    def inputMethodEvent(self, event) -> None:
        super().inputMethodEvent(event)
        self._preedit_text = event.preeditString()
        self.updateMicroFocus()

    def inputMethodQuery(self, query, argument=None):
        if query == Qt.InputMethodQuery.ImCursorRectangle:
            rect = self.cursorRect()
            top_left = self.viewport().mapTo(self, rect.topLeft())
            return QRectF(top_left.x(), top_left.y(), rect.width(), rect.height())
        if argument is None:
            return super().inputMethodQuery(query)
        return super().inputMethodQuery(query, argument)

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        self.updateMicroFocus()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.updateMicroFocus()

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        self.updateMicroFocus()


class AnnotationCanvas(QWidget):
    """显示一张截图并在其上做标注；所有坐标均为截图原始像素。"""

    cancelRequested = Signal()
    toolShortcutRequested = Signal(str)
    fontSizeChanged = Signal(int)
    mosaicBlockStepRequested = Signal(int)
    zoomChanged = Signal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setMinimumSize(480, 300)

        self.model = AnnotationModel(self)
        self.model.changed.connect(self._on_model_changed)

        self.style = Style(QColor("#ff3b30"), 4.0, 22)
        self._mosaic_block = MOSAIC_BLOCK
        self._tool = "rect"
        self._base = QImage()
        self._scale = 1.0
        self._origin = QPointF(0.0, 0.0)
        self._fit_mode = True

        self._draft: Shape | None = None
        self._draft_anchor: QPointF | None = None
        self._text_edit: InlineTextEdit | None = None
        self._text_pos: QPointF | None = None
        self._move_index: int | None = None
        self._move_start = QPointF(0.0, 0.0)
        self._move_delta = QPointF(0.0, 0.0)
        self._panning = False
        self._pan_start = QPoint()

    # ---------------- 图片与坐标 ----------------

    def load(self, path: str) -> bool:
        image = QImage(path)
        if image.isNull():
            return False
        self._close_text_edit(commit=False)
        self._draft = None
        self._move_index = None
        self.model.reset()
        self._base = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        self._fit_mode = True
        self._update_geometry()
        self.setFocus()
        self.update()
        return True

    def image(self) -> QImage:
        return self._base

    def _fit_scale(self) -> float:
        if self._base.isNull():
            return 1.0
        width = max(self.width(), 1)
        height = max(self.height(), 1)
        return max(min(width / self._base.width(), height / self._base.height()), 0.01)

    def _update_geometry(self) -> None:
        if self._base.isNull():
            self._scale, self._origin = 1.0, QPointF(0.0, 0.0)
            return
        if self._fit_mode:
            self._scale = self._fit_scale()
            x = (max(self.width(), 1) - self._base.width() * self._scale) / 2.0
            y = (max(self.height(), 1) - self._base.height() * self._scale) / 2.0
            self._origin = QPointF(x, y)
        else:
            self._clamp_origin()
        self.zoomChanged.emit(self._scale)

    def _clamp_origin(self) -> None:
        if self._base.isNull():
            return
        width = max(self.width(), 1)
        height = max(self.height(), 1)
        scaled_w = self._base.width() * self._scale
        scaled_h = self._base.height() * self._scale
        if scaled_w <= width:
            x = (width - scaled_w) / 2.0
        else:
            x = max(width - scaled_w, min(0.0, self._origin.x()))
        if scaled_h <= height:
            y = (height - scaled_h) / 2.0
        else:
            y = max(height - scaled_h, min(0.0, self._origin.y()))
        self._origin = QPointF(x, y)

    def fit_to_window(self) -> None:
        if self._base.isNull():
            return
        self._close_text_edit(commit=True)
        self._fit_mode = True
        self._update_geometry()
        self.update()

    def zoom_in(self) -> None:
        self._zoom_by(1.25)

    def zoom_out(self) -> None:
        self._zoom_by(1 / 1.25)

    def _zoom_by(self, factor: float, anchor: QPointF | None = None) -> None:
        if self._base.isNull():
            return
        self._close_text_edit(commit=True)
        if anchor is None:
            anchor = QPointF(self.width() / 2.0, self.height() / 2.0)
        self.set_zoom(self._scale * factor, anchor)

    def set_zoom(self, new_scale: float, anchor: QPointF | None = None) -> None:
        if self._base.isNull():
            return
        new_scale = max(0.05, min(8.0, float(new_scale)))
        if abs(new_scale - self._scale) < 1e-6:
            return
        if anchor is None:
            anchor = QPointF(self.width() / 2.0, self.height() / 2.0)
        phys = QPointF(
            (anchor.x() - self._origin.x()) / self._scale,
            (anchor.y() - self._origin.y()) / self._scale,
        )
        self._scale = new_scale
        self._fit_mode = False
        self._origin = QPointF(
            anchor.x() - phys.x() * new_scale,
            anchor.y() - phys.y() * new_scale,
        )
        self._clamp_origin()
        self.zoomChanged.emit(self._scale)
        self.update()

    def _image_rect(self) -> QRectF:
        if self._base.isNull():
            return QRectF()
        return QRectF(
            self._origin.x(), self._origin.y(),
            self._base.width() * self._scale,
            self._base.height() * self._scale,
        )

    def _to_image(self, point: QPointF) -> QPointF:
        x = (point.x() - self._origin.x()) / self._scale
        y = (point.y() - self._origin.y()) / self._scale
        x = max(0.0, min(float(self._base.width()), x))
        y = max(0.0, min(float(self._base.height()), y))
        return QPointF(x, y)

    def _to_widget(self, point: QPointF) -> QPointF:
        return QPointF(
            self._origin.x() + point.x() * self._scale,
            self._origin.y() + point.y() * self._scale,
        )

    # ---------------- 外部设置 ----------------

    def set_tool(self, tool: str) -> None:
        self._tool = tool
        self._apply_cursor()

    def _apply_cursor(self) -> None:
        if self._tool == "text":
            self.setCursor(Qt.CursorShape.IBeamCursor)
        elif self._tool == "move":
            self.setCursor(Qt.CursorShape.ArrowCursor)
        else:
            self.setCursor(Qt.CursorShape.CrossCursor)

    def set_style(self, color: QColor, width: float, font_size: int) -> None:
        size_changed = self.style.font_size != int(font_size)
        self.style.color = QColor(color)
        self.style.width = float(width)
        self.style.font_size = int(font_size)
        if size_changed and self._text_edit is not None:
            self._apply_text_edit_font(self._text_edit)
            self.update()

    def set_mosaic_block(self, block: int) -> None:
        self._mosaic_block = float(max(2, int(block)))

    def _apply_text_edit_font(self, edit: InlineTextEdit) -> None:
        font = QFont()
        font.setPixelSize(max(6, int(round(self.style.font_size * self._scale))))
        edit.setFont(font)
        self._adjust_text_edit_height(edit)

    def _wheel_adjust_font(self, step: int, pos: QPointF | None = None) -> None:
        if pos is not None and self._image_rect().contains(pos):
            index = self.model.topmost_at(
                self._to_image(pos), max(6.0, 6.0 / self._scale)
            )
            shapes = self.model.shapes
            if index is not None and shapes[index].kind in ("text", "badge"):
                current = int(shapes[index].style.font_size)
                new_size = max(10, min(96, current + step * 2))
                if new_size != current:
                    self.model.change_font_size(index, new_size)
                self.fontSizeChanged.emit(new_size)
                return
        new_size = max(10, min(96, self.style.font_size + step * 2))
        if new_size != self.style.font_size:
            self.style.font_size = new_size
            if self._text_edit is not None:
                self._apply_text_edit_font(self._text_edit)
            self.update()
        self.fontSizeChanged.emit(new_size)

    def wheelEvent(self, event) -> None:
        if not self._base.isNull() and self._text_edit is None:
            delta = event.angleDelta().y()
            if delta:
                step = 1 if delta > 0 else -1
                if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                    self._zoom_by(1.12 ** step, event.position())
                    event.accept()
                    return
                if self._tool in ("text", "badge"):
                    self._wheel_adjust_font(step, event.position())
                    event.accept()
                    return
                if self._tool == "mosaic":
                    self.mosaicBlockStepRequested.emit(step)
                    event.accept()
                    return
                self._zoom_by(1.12 ** step, event.position())
                event.accept()
                return
        super().wheelEvent(event)

    def _on_model_changed(self) -> None:
        self.update()

    def commit_pending_edit(self) -> None:
        self._close_text_edit(commit=True)

    # ---------------- 鼠标 ----------------

    def mousePressEvent(self, event) -> None:
        if self._base.isNull():
            return
        if event.button() == Qt.MouseButton.MiddleButton:
            self._panning = True
            self._pan_start = event.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        widget_pos = event.position()
        if not self._image_rect().contains(widget_pos):
            return
        self._close_text_edit(commit=True)
        self.setFocus()
        phys = self._to_image(widget_pos)
        if self._tool == "move":
            index = self.model.topmost_at(phys, max(6.0, 6.0 / self._scale))
            if index is not None:
                self._move_index = index
                self._move_start = phys
                self._move_delta = QPointF(0.0, 0.0)
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        self._begin_shape(phys)

    def mouseMoveEvent(self, event) -> None:
        if self._panning:
            pos = event.position().toPoint()
            delta = pos - self._pan_start
            self._pan_start = pos
            self._origin = QPointF(
                self._origin.x() + delta.x(), self._origin.y() + delta.y()
            )
            self._fit_mode = False
            self._clamp_origin()
            self.update()
            event.accept()
            return
        if self._move_index is not None:
            delta = self._to_image(event.position()) - self._move_start
            shapes = self.model.shapes
            if 0 <= self._move_index < len(shapes):
                bounds = shapes[self._move_index].bounds().translated(delta)
                iw, ih = float(self._base.width()), float(self._base.height())
                dx = dy = 0.0
                if bounds.width() <= iw:
                    if bounds.left() < 0:
                        dx = -bounds.left()
                    elif bounds.right() > iw:
                        dx = iw - bounds.right()
                elif bounds.width() > iw:
                    pass
                if bounds.height() <= ih:
                    if bounds.top() < 0:
                        dy = -bounds.top()
                    elif bounds.bottom() > ih:
                        dy = ih - bounds.bottom()
                self._move_delta = delta + QPointF(dx, dy)
            self.update()
            return
        if self._draft is None:
            return
        self._update_draft(self._to_image(event.position()))
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.MiddleButton and self._panning:
            self._panning = False
            self._apply_cursor()
            event.accept()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._move_index is not None:
            index = self._move_index
            delta = self._move_delta
            self._move_index = None
            self._move_delta = QPointF(0.0, 0.0)
            self._apply_cursor()
            if not delta.isNull():
                self.model.move(index, delta)
            self.update()
            return
        if self._draft is not None:
            self._commit_draft()

    # ---------------- 画图元 ----------------

    def _begin_shape(self, phys: QPointF) -> None:
        tool = self._tool
        style = self.style.copy()

        if tool == "text":
            self._start_text(phys)
            return
        if tool == "badge":
            self.model.add(BadgeShape(phys, self.model.next_badge(), style), "添加序号")
            return

        if tool == "rect":
            self._draft = RectShape(QRectF(phys, phys), style)
            self._draft_anchor = phys
        elif tool == "ellipse":
            self._draft = EllipseShape(QRectF(phys, phys), style)
            self._draft_anchor = phys
        elif tool == "arrow":
            self._draft = ArrowShape(phys, phys, style)
        elif tool == "pen":
            self._draft = PenShape([phys], style)
        elif tool == "highlight":
            self._draft = HighlightShape([phys], style)
        elif tool == "mosaic":
            self._draft = MosaicPenShape([phys], style, block=self._mosaic_block)
        else:
            self._draft = RectShape(QRectF(phys, phys), style)
            self._draft_anchor = phys
        self.update()

    def _update_draft(self, phys: QPointF) -> None:
        draft = self._draft
        if draft is None:
            return
        if isinstance(draft, (PenShape, HighlightShape)):
            draft.points.append(phys)
            return
        if isinstance(draft, (RectShape, EllipseShape, MosaicShape)):
            anchor = self._draft_anchor or draft.rect.topLeft()
            draft.rect = QRectF(anchor, phys).normalized()
            return
        if isinstance(draft, ArrowShape):
            draft.end = phys

    def _commit_draft(self) -> None:
        draft = self._draft
        self._draft = None
        self._draft_anchor = None
        if draft is None:
            return
        if isinstance(draft, (RectShape, EllipseShape, MosaicShape)):
            if draft.rect.width() < 2 or draft.rect.height() < 2:
                self.update()
                return
        if isinstance(draft, ArrowShape):
            if (abs(draft.end.x() - draft.start.x()) < 2
                    and abs(draft.end.y() - draft.start.y()) < 2):
                self.update()
                return
        if isinstance(draft, (PenShape, HighlightShape)) and len(draft.points) < 2:
            self.update()
            return
        self.model.add(draft)

    # ---------------- 文字 ----------------

    def _start_text(self, phys: QPointF) -> None:
        self._close_text_edit(commit=True)
        click = self._to_widget(phys)
        image_rect = self._image_rect()
        x = max(image_rect.left(), click.x())
        y = max(image_rect.top(), click.y())
        available_width = max(40.0, image_rect.right() - x - 4.0)

        edit = InlineTextEdit(self)
        edit.setFrameShape(QFrame.Shape.NoFrame)
        edit.document().setDocumentMargin(0)
        edit.viewport().setAutoFillBackground(False)
        edit.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled, True)
        palette = edit.palette()
        palette.setColor(QPalette.ColorRole.Base, QColor(0, 0, 0, 0))
        palette.setColor(QPalette.ColorRole.Window, QColor(0, 0, 0, 0))
        edit.setPalette(palette)
        edit.setStyleSheet(
            "QTextEdit { background: rgba(0, 0, 0, 90); border: 1px dashed "
            f"{self.style.color.name()}; padding: 2px; color: {self.style.color.name()}; }}"
        )
        self._apply_text_edit_font(edit)
        edit.setFixedWidth(int(available_width))
        edit.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        edit.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        edit.move(int(x), int(y))
        edit.show()
        edit.setFocus(Qt.FocusReason.MouseFocusReason)
        edit.installEventFilter(self)
        edit.textChanged.connect(lambda: self._adjust_text_edit_height(edit))
        edit.cursorPositionChanged.connect(edit.updateMicroFocus)
        self._text_edit = edit
        self._text_pos = phys
        self._adjust_text_edit_height(edit)
        edit.updateMicroFocus()

    def _adjust_text_edit_height(self, edit: QTextEdit | None = None) -> None:
        edit = edit or self._text_edit
        if edit is None:
            return
        max_height = max(28.0, self.height() - edit.y() - 8.0)
        edit.document().setTextWidth(edit.viewport().width())
        content_height = edit.document().size().height()
        edit.setFixedHeight(int(min(max_height, max(28.0, content_height + 6.0))))

    def _commit_text_edit_if_current(self, edit: InlineTextEdit) -> None:
        if self._text_edit is edit:
            self._close_text_edit(commit=True)

    def _close_text_edit(self, commit: bool) -> None:
        edit = self._text_edit
        if edit is None:
            return
        if commit and edit.is_composing():
            QGuiApplication.inputMethod().commit()
        text = edit.toPlainText().rstrip("\n")
        if commit and edit.is_composing() and edit.preedit_text():
            text = (text + edit.preedit_text()).rstrip("\n")
        width = edit.viewport().width() / max(self._scale, 0.01)
        position = self._text_pos
        self._text_edit = None
        self._text_pos = None
        edit.removeEventFilter(self)
        edit.hide()
        edit.deleteLater()
        if commit and text.strip() and position is not None:
            shape = TextShape(position, text, self.style.copy(), width)
            self.model.add(shape, "添加文字")
        self.setFocus()

    def eventFilter(self, obj, event) -> bool:
        edit = self._text_edit
        if obj is edit and edit is not None:
            if event.type() == QEvent.Type.Wheel:
                delta = event.angleDelta().y()
                if delta:
                    step = 1 if delta > 0 else -1
                    if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                        self._zoom_by(1.12 ** step, self.mapFromGlobal(event.globalPosition().toPoint()))
                    else:
                        self._wheel_adjust_font(step)
                    return True
                return False
            if event.type() == QEvent.Type.KeyPress:
                if event.key() == Qt.Key.Key_Escape:
                    self._close_text_edit(commit=False)
                    return True
                if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
                    event.modifiers() & (Qt.KeyboardModifier.ControlModifier
                                         | Qt.KeyboardModifier.MetaModifier)
                ):
                    self._close_text_edit(commit=True)
                    return True
            if event.type() == QEvent.Type.FocusOut:
                if edit.is_composing():
                    QTimer.singleShot(0, lambda: self._commit_text_edit_if_current(edit))
                    return False
                self._close_text_edit(commit=True)
                return False
        return super().eventFilter(obj, event)

    # ---------------- 键盘 ----------------

    def keyPressEvent(self, event) -> None:
        if self._text_edit is not None:
            super().keyPressEvent(event)
            return

        key = event.key()
        modifiers = event.modifiers()
        ctrl = modifiers & (Qt.KeyboardModifier.ControlModifier
                            | Qt.KeyboardModifier.MetaModifier)

        if key == Qt.Key.Key_Escape:
            self.cancelRequested.emit()
            return
        if ctrl and key == Qt.Key.Key_Z:
            if modifiers & Qt.KeyboardModifier.ShiftModifier:
                self.model.redo()
            else:
                self.model.undo()
            return
        if ctrl and key == Qt.Key.Key_Y:
            self.model.redo()
            return
        if ctrl and key in (Qt.Key.Key_Equal, Qt.Key.Key_Plus):
            self.zoom_in()
            return
        if ctrl and key == Qt.Key.Key_Minus:
            self.zoom_out()
            return
        if ctrl and key == Qt.Key.Key_0:
            self.fit_to_window()
            return

        shortcuts = {
            Qt.Key.Key_V: "move",
            Qt.Key.Key_R: "rect",
            Qt.Key.Key_E: "ellipse",
            Qt.Key.Key_A: "arrow",
            Qt.Key.Key_P: "pen",
            Qt.Key.Key_H: "highlight",
            Qt.Key.Key_T: "text",
            Qt.Key.Key_M: "mosaic",
            Qt.Key.Key_N: "badge",
        }
        if key in shortcuts and not ctrl:
            self.toolShortcutRequested.emit(shortcuts[key])
            return
        super().keyPressEvent(event)

    # ---------------- 渲染 ----------------

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._text_edit is not None:
            self._close_text_edit(commit=True)
        self._update_geometry()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        try:
            painter.fillRect(self.rect(), QColor("#151517"))
            if self._base.isNull():
                painter.setPen(QColor("#71717a"))
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "截图无法加载")
                return
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            target = self._image_rect()
            painter.drawImage(target, self._base)

            painter.save()
            painter.setClipRect(self.rect())
            painter.translate(self._origin)
            painter.scale(self._scale, self._scale)
            for index, shape in enumerate(self.model.shapes):
                if index == self._move_index and not self._move_delta.isNull():
                    shape.translated(self._move_delta).paint(painter, self._base, 1.0)
                else:
                    shape.paint(painter, self._base, 1.0)
            if self._draft is not None:
                self._draft.paint(painter, self._base, 1.0)
            painter.restore()
        finally:
            painter.end()

    def render_image(self) -> QImage | None:
        if self._base.isNull():
            return None
        out = QImage(self._base.size(), QImage.Format.Format_ARGB32_Premultiplied)
        out.fill(Qt.GlobalColor.transparent)
        painter = QPainter(out)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.drawImage(0, 0, self._base)
            for shape in self.model.shapes:
                shape.paint(painter, self._base, 1.0)
        finally:
            painter.end()
        return out

    def save(self, path: str) -> bool:
        image = self.render_image()
        if image is None:
            return False
        fmt = "PNG" if path.lower().endswith(".png") else "JPG"
        if fmt == "JPG":
            return image.save(path, "JPG", 95)
        return image.save(path, "PNG")
