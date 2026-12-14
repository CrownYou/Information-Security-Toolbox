# -*- coding: utf-8 -*-
"""通用控件：卡片、路径选择、文本区、提示条、按钮工厂、图片取点视图。"""
import numpy as np
from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QGraphicsOpacityEffect, QGraphicsPixmapItem,
    QGraphicsScene, QGraphicsView, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPlainTextEdit, QPushButton, QSizePolicy, QSlider, QVBoxLayout,
    QWidget,
)

from app.theme import C, FONT_MONO_CANDIDATES, R, SIZE, SPACE


def mono_font(size=SIZE["mono"]):
    font = QFont()
    font.setFamilies(list(FONT_MONO_CANDIDATES))
    font.setPointSize(size)
    return font


def make_button(text, variant="secondary", on_click=None, parent=None):
    button = QPushButton(text, parent)
    if variant and variant != "secondary":
        button.setProperty("variant", variant)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    if on_click is not None:
        button.clicked.connect(on_click)
    return button


def muted(text, parent=None):
    label = QLabel(text, parent)
    label.setObjectName("Muted")
    label.setWordWrap(True)
    return label


def hint(text, parent=None):
    label = QLabel(text, parent)
    label.setObjectName("Faint")
    label.setWordWrap(True)
    return label


def divider(parent=None):
    line = QFrame(parent)
    line.setObjectName("Divider")
    line.setFrameShape(QFrame.Shape.NoFrame)
    line.setFixedHeight(1)
    return line


class Card(QFrame):
    """白底圆角卡片，标题可选。内容往 self.body 里加。"""

    def __init__(self, title=None, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(SPACE["lg"], SPACE["md"], SPACE["lg"], SPACE["lg"])
        outer.setSpacing(SPACE["sm"])

        self.header = QHBoxLayout()
        self.header.setSpacing(SPACE["sm"])
        if title:
            label = QLabel(title)
            label.setObjectName("CardTitle")
            self.header.addWidget(label)
        self.header.addStretch(1)
        outer.addLayout(self.header)

        self.body = QVBoxLayout()
        self.body.setSpacing(SPACE["sm"])
        outer.addLayout(self.body)

    def add(self, widget):
        self.body.addWidget(widget)
        return widget

    def add_header_widget(self, widget):
        self.header.addWidget(widget)
        return widget


class _DropLineEdit(QLineEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if urls:
            self.setText(urls[0].toLocalFile())
            event.acceptProposedAction()


class PathField(QWidget):
    """说明 + 路径输入 + 浏览按钮，支持把文件拖进来。"""

    def __init__(self, caption, folder=False, file_filter="所有文件 (*.*)", parent=None):
        super().__init__(parent)
        self.folder = folder
        self.file_filter = file_filter
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self.caption = QLabel(caption)
        self.caption.setObjectName("SectionLabel")
        layout.addWidget(self.caption)

        row = QHBoxLayout()
        row.setSpacing(SPACE["sm"])
        self.edit = _DropLineEdit()
        self.edit.setPlaceholderText("选择或把文件拖到这里")
        row.addWidget(self.edit, 1)
        self.browse = make_button("浏览…", parent=self)
        self.browse.clicked.connect(self._browse)
        row.addWidget(self.browse)
        layout.addLayout(row)

    def _browse(self):
        if self.folder:
            path = QFileDialog.getExistingDirectory(self, "选择文件夹")
        else:
            path, _ = QFileDialog.getOpenFileName(self, "选择文件", "", self.file_filter)
        if path:
            self.edit.setText(path)

    def path(self):
        return self.edit.text().strip().strip('"').strip("“”")

    def set_path(self, value):
        self.edit.setText(value or "")

    def is_empty(self):
        return not self.path()


class TextArea(QPlainTextEdit):
    """统一的多行文本区。"""

    def __init__(self, height=120, read_only=False, monospace=True, parent=None):
        super().__init__(parent)
        self.setFixedHeight(height)
        self.setReadOnly(read_only)
        self.setFont(mono_font() if monospace else self.font())
        self.setProperty("readOnly", "true" if read_only else "false")
        self.setTabChangesFocus(True)

    def text(self):
        return self.toPlainText()

    def set_text(self, value):
        self.setPlainText(value or "")


class ImagePreview(QLabel):
    """固定高度的图片预览：等比缩放，不依赖 OpenCV 的高 GUI 窗口。"""

    def __init__(self, height=190, placeholder="暂无预览", parent=None):
        super().__init__(parent)
        self._placeholder = placeholder
        self._source = None
        self.setObjectName("ImagePreview")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumHeight(height)
        self.setMaximumHeight(height)
        self.setStyleSheet(
            "border: 1px dashed %s; border-radius: %dpx; background: %s; color: %s;"
            % (C.border_strong, R["card"], C.surface_muted, C.text_faint))
        self.clear_image()

    def clear_image(self):
        self._source = None
        self.setPixmap(QPixmap())
        self.setText(self._placeholder)

    def set_image(self, path):
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            self._source = None
            self.setPixmap(QPixmap())
            self.setText("无法预览这张图片")
            return False
        self._source = pixmap
        self._rescale()
        return True

    def set_array(self, image):
        """直接显示 numpy 图片，省掉写临时文件再读回来。"""
        try:
            pixmap = array_to_pixmap(image)
        except Exception:               # noqa: BLE001 - 预览失败只提示，不抛给界面
            self._source = None
            self.setPixmap(QPixmap())
            self.setText("无法预览这张图片")
            return False
        self._source = pixmap
        self._rescale()
        return True

    def _rescale(self):
        area = self.contentsRect().size()
        if area.width() <= 4 or area.height() <= 4:
            return
        self.setPixmap(self._source.scaled(
            area, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._source is not None:
            self._rescale()


def array_to_pixmap(image):
    """numpy 图片（灰度 / BGR / BGRA）转 QPixmap，不经过临时文件。"""
    array = np.ascontiguousarray(image)
    if array.ndim == 2:
        height, width = array.shape
        fmt = QImage.Format.Format_Grayscale8
    elif array.ndim == 3 and array.shape[2] == 3:
        height, width = array.shape[:2]
        fmt = QImage.Format.Format_BGR888
    elif array.ndim == 3 and array.shape[2] == 4:
        height, width = array.shape[:2]
        fmt = QImage.Format.Format_ARGB32      # 小端机器上就是 BGRA 字节序
    else:
        raise ValueError("不支持的图片数组形状：%r" % (array.shape,))

    qimage = QImage(array.tobytes(), width, height, array.strides[0], fmt).copy()
    return QPixmap.fromImage(qimage)


def form_row(caption, widget):
    """说明文字 + 控件的一行，用于参数区。"""
    row = QHBoxLayout()
    row.setSpacing(SPACE["sm"])
    label = QLabel(caption)
    label.setObjectName("SectionLabel")
    row.addWidget(label)
    row.addWidget(widget, 1)
    holder = QWidget()
    holder.setLayout(row)
    return holder


def form_grid(rows):
    """把 (说明, 控件) 按两列排成参数区，行距 8px，窄窗口不会挤成一行。"""
    grid = QGridLayout()
    grid.setHorizontalSpacing(SPACE["md"])
    grid.setVerticalSpacing(SPACE["sm"])
    for index, (caption, widget) in enumerate(rows):
        row, column = divmod(index, 2)
        label = QLabel(caption)
        label.setObjectName("SectionLabel")
        grid.addWidget(label, row, column * 2)
        grid.addWidget(widget, row, column * 2 + 1)
    grid.setColumnStretch(4, 1)
    holder = QWidget()
    holder.setLayout(grid)
    return holder


def slider_row(caption, minimum, maximum, value=None, suffix=""):
    """说明 + 横向滑块 + 实时读数，返回 (控件, 滑块)。"""
    row = QHBoxLayout()
    row.setSpacing(SPACE["sm"])
    label = QLabel(caption)
    label.setObjectName("SectionLabel")
    slider = QSlider(Qt.Orientation.Horizontal)
    slider.setRange(minimum, maximum)
    slider.setValue(minimum if value is None else value)
    readout = QLabel("%d%s" % (slider.value(), suffix))
    readout.setMinimumWidth(56)
    readout.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    slider.valueChanged.connect(lambda current: readout.setText("%d%s" % (current, suffix)))
    row.addWidget(label)
    row.addWidget(slider, 1)
    row.addWidget(readout)
    holder = QWidget()
    holder.setLayout(row)
    return holder, slider


class PickImageView(QGraphicsView):
    """在图片上取点、框选的视图，坐标换算成原图像素。

    `pointPicked(x, y, button)` 里 button 是 "left" 或 "right"；左键拖拽时改发
    `regionPicked(x, y, w, h)`。十字线、取点标记和选框都画在前景，不弹 OpenCV 窗口。
    """

    pointPicked = Signal(int, int, str)
    regionPicked = Signal(int, int, int, int)

    def __init__(self, height=380, placeholder="载入图片后在这里点选或框选", parent=None):
        super().__init__(parent)
        self._placeholder = placeholder
        self._canvas = QGraphicsScene(self)
        self.setScene(self._canvas)
        self._item = QGraphicsPixmapItem()
        self._item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self._canvas.addItem(self._item)
        self._size = (0, 0)
        self._point = None
        self._hover = None
        self._press = None
        self._move = None
        self._region = None
        self._dragging = False
        self._pixmap = QPixmap()

        self.setObjectName("PickView")
        self.setMinimumHeight(height)
        self.setMaximumHeight(height)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QColor(C.surface_muted))
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet(
            "QGraphicsView { border: 1px dashed %s; border-radius: %dpx; background: %s; }"
            % (C.border_strong, R["card"], C.surface_muted))
        self.viewport().setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)

    def clear_image(self):
        self._pixmap = QPixmap()
        self._item.setPixmap(self._pixmap)
        self._size = (0, 0)
        self._canvas.setSceneRect(QRectF())
        self._clear_marks()
        self.viewport().update()

    def set_array(self, image):
        try:
            pixmap = array_to_pixmap(image)
        except Exception:               # noqa: BLE001 - 预览失败不该让按钮炸掉
            self.clear_image()
            return False
        self._pixmap = pixmap
        self._item.setPixmap(pixmap)
        self._size = (pixmap.width(), pixmap.height())
        self._canvas.setSceneRect(QRectF(0, 0, pixmap.width(), pixmap.height()))
        self._clear_marks()
        self._fit()
        self.viewport().update()
        return True

    def _clear_marks(self):
        self._point = self._hover = self._press = self._move = self._region = None
        self._dragging = False

    def clear_marks(self):
        self._clear_marks()
        self.viewport().update()

    def set_point(self, x, y):
        """在图片坐标处放置十字标记（用于默认中心点）。"""
        if self._size == (0, 0):
            return
        self._point = (min(max(int(x), 0), self._size[0] - 1),
                       min(max(int(y), 0), self._size[1] - 1))
        self._region = None
        self.viewport().update()

    def set_region(self, x, y, width, height):
        if self._size == (0, 0) or width <= 0 or height <= 0:
            return
        self._region = (int(x), int(y), int(width), int(height))
        self._point = None
        self.viewport().update()

    def _fit(self):
        if self._pixmap.isNull():
            return
        area = self.viewport().size()
        if area.width() <= 4 or area.height() <= 4:
            return
        self.fitInView(self._item, Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _image_point(self, position, clamp=False):
        width, height = self._size
        if width <= 0 or height <= 0:
            return None
        scene_point = self.mapToScene(position)
        x = int(round(scene_point.x()))
        y = int(round(scene_point.y()))
        if clamp:
            return min(max(x, 0), width - 1), min(max(y, 0), height - 1)
        if 0 <= x < width and 0 <= y < height:
            return x, y
        return None

    def mousePressEvent(self, event):
        if self._pixmap.isNull():
            return super().mousePressEvent(event)
        position = event.position().toPoint()
        if event.button() == Qt.MouseButton.RightButton:
            point = self._image_point(position)
            if point is not None:
                self._point = point
                self._region = None
                self.viewport().update()
                self.pointPicked.emit(point[0], point[1], "right")
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            point = self._image_point(position, clamp=True)
            self._press = point
            self._move = point
            self._dragging = False
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._pixmap.isNull():
            return super().mouseMoveEvent(event)
        position = event.position().toPoint()
        if self._press is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self._move = self._image_point(position, clamp=True)
            if not self._dragging:
                dx = abs(self._move[0] - self._press[0])
                dy = abs(self._move[1] - self._press[1])
                self._dragging = dx >= 3 or dy >= 3
            self.viewport().update()
            event.accept()
            return
        self._hover = self._image_point(position)
        self.viewport().update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self._press is None:
            return super().mouseReleaseEvent(event)
        start = self._press
        end = self._image_point(event.position().toPoint(), clamp=True)
        if self._dragging:
            x0, x1 = sorted((start[0], end[0]))
            y0, y1 = sorted((start[1], end[1]))
            self._region = (x0, y0, x1 - x0, y1 - y0)
            self._point = None
            self.viewport().update()
            self.regionPicked.emit(x0, y0, x1 - x0, y1 - y0)
        else:
            self._point = end
            self._region = None
            self.viewport().update()
            self.pointPicked.emit(end[0], end[1], "left")
        self._press = self._move = None
        self._dragging = False
        event.accept()

    def drawForeground(self, painter, rect):
        painter.save()
        if self._pixmap.isNull():
            painter.resetTransform()
            painter.setPen(QPen(QColor(C.text_faint), 0))
            painter.drawText(self.viewport().rect(), Qt.AlignmentFlag.AlignCenter, self._placeholder)
            painter.restore()
            return

        if self._region is not None:
            x, y, width, height = self._region
            fill = QColor(C.accent)
            fill.setAlpha(36)
            painter.setBrush(fill)
            painter.setPen(QPen(QColor(C.accent), 0))
            painter.drawRect(QRectF(x, y, width, height))

        if self._press is not None and self._move is not None and self._dragging:
            x0, x1 = sorted((self._press[0], self._move[0]))
            y0, y1 = sorted((self._press[1], self._move[1]))
            pen = QPen(QColor(C.accent), 0)
            pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(x0, y0, x1 - x0, y1 - y0))

        if self._point is not None:
            x, y = self._point
            painter.setPen(QPen(QColor(C.danger), 0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawLine(QPointF(0, y), QPointF(self._size[0], y))
            painter.drawLine(QPointF(x, 0), QPointF(x, self._size[1]))
            painter.drawRect(QRectF(x - 5, y - 5, 10, 10))
        elif self._hover is not None and not self._dragging:
            x, y = self._hover
            pen = QPen(QColor(C.text_muted), 0)
            pen.setStyle(Qt.PenStyle.DotLine)
            painter.setPen(pen)
            painter.drawLine(QPointF(x - 8, y), QPointF(x + 8, y))
            painter.drawLine(QPointF(x, y - 8), QPointF(x, y + 8))
        painter.restore()


TOAST_TEXT = "已复制"
TOAST_HOLD_MS = 1600
TOAST_FADE_IN_MS = 160
TOAST_FADE_OUT_MS = 240


class _CopyToast(QLabel):
    """窗口内的复制提示气泡：不挡鼠标、不抢焦点，宿主窗口一关就跟着销毁。"""

    def __init__(self, host):
        super().__init__(TOAST_TEXT, host)
        self.setObjectName("CopyToast")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setStyleSheet(
            "QLabel#CopyToast { background: rgba(26, 31, 43, 235); color: #FFFFFF;"
            " border-radius: 8px; padding: 8px 18px; font-size: 10pt; }")
        self.hide()

        self._effect = QGraphicsOpacityEffect(self)
        self._effect.setOpacity(0.0)
        self.setGraphicsEffect(self._effect)

        self._fade_in = QPropertyAnimation(self._effect, b"opacity", self)
        self._fade_in.setDuration(TOAST_FADE_IN_MS)
        self._fade_in.setStartValue(0.0)
        self._fade_in.setEndValue(1.0)
        self._fade_in.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._fade_out = QPropertyAnimation(self._effect, b"opacity", self)
        self._fade_out.setDuration(TOAST_FADE_OUT_MS)
        self._fade_out.setStartValue(1.0)
        self._fade_out.setEndValue(0.0)
        self._fade_out.setEasingCurve(QEasingCurve.Type.InCubic)
        self._fade_out.finished.connect(self.hide)

        self._hold = QTimer(self)
        self._hold.setSingleShot(True)
        self._hold.timeout.connect(self._fade_out.start)

    def pop_up(self, text=TOAST_TEXT):
        self.setText(text)
        self.adjustSize()
        host = self.parentWidget()
        width, height = self.width(), self.height()
        left = max(SPACE["md"], (host.width() - width) // 2)
        top = max(SPACE["md"], host.height() - height - 64)
        self.move(left, top)
        self._fade_in.stop()
        self._fade_out.stop()
        self._effect.setOpacity(0.0)
        self.show()
        self.raise_()
        self._fade_in.start()
        self._hold.start(TOAST_FADE_IN_MS + TOAST_HOLD_MS)


def _toast_host(widget):
    if isinstance(widget, QWidget):
        # HomePage 自己有个 self.window 属性，不能用 widget.window()
        window = widget.topLevelWidget()
    else:
        window = QApplication.activeWindow()
    if window is None:
        return None
    central = window.centralWidget() if hasattr(window, "centralWidget") else None
    return central or window


def show_toast(widget, text=TOAST_TEXT):
    """在宿主窗口中央下方浮出页内提示气泡，不抢焦点。"""
    host = _toast_host(widget)
    if host is None:
        return
    toast = getattr(host, "_copy_toast", None)
    if toast is None:
        toast = _CopyToast(host)
        host._copy_toast = toast
    toast.pop_up(text)


def copy_with_toast(widget, text):
    """写入剪贴板，并浮出「已复制」气泡。"""
    QGuiApplication.clipboard().setText(text or "")
    show_toast(widget, TOAST_TEXT)


def show_error(parent, title, message):
    QMessageBox.critical(parent, title, str(message))


def show_info(parent, title, message):
    QMessageBox.information(parent, title, str(message))


def confirm(parent, title, message):
    answer = QMessageBox.question(parent, title, str(message),
                                  QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    return answer == QMessageBox.StandardButton.Yes


def badge(text, color, size=22, parent=None):
    label = QLabel(text, parent)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setFixedSize(size, size)
    label.setStyleSheet(
        "background: %s; color: %s; border-radius: %dpx; font-weight: 600;" % (color, C.text_inverse, R["control"]))
    return label

