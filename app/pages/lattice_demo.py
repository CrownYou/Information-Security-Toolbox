# -*- coding: utf-8 -*-
"""二维格问题演示页：拖滑块改基，点画布设目标点，比较高斯约减、Babai 与邻域最近点。"""
import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QFrame, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel, QVBoxLayout, QWidget,
)

from app.core import lattice
from app.pages.base import PageBase
from app.theme import C, R, SPACE
from app.widgets import TextArea, hint, make_button, slider_row

SCALE = 42.0             # 1 个格坐标单位画多少像素
TARGET_LIMIT = 8.0       # 目标点可点的范围
FRAME_MARGIN = 0.3       # 视野在基向量外接框外再留 30%
MIN_COEFFICIENT = 4      # 格点至少画到 ±4 个系数
MAX_COEFFICIENT = 24     # 视野很大时最多画到 ±24 个系数
GRID_COLOR = C.border
POINT_COLOR = C.text_faint
ORIGINAL_COLOR = C.accent
REDUCED_COLOR = C.warning
TARGET_COLOR = C.danger
BABAI_COLOR = "#9333EA"
NEAREST_COLOR = C.success

DEFAULT_BASIS = ((4, 1), (1, 3))
DEFAULT_TARGET = (3.4, 2.7)


def _point_text(point):
    return "(%g, %g)" % (float(point[0]), float(point[1]))


def nearest_in_neighbourhood(basis, target, radius=2):
    """在 Babai 系数附近 (2r+1)² 个格点里找最近的，返回 (距离, 格点, 系数)。"""
    base = np.asarray(basis, dtype=float)
    inverse = np.linalg.inv(base)
    point = np.asarray(target, dtype=float)
    center = np.rint(point @ inverse).astype(np.int64)
    best = None
    for offset_x in range(-radius, radius + 1):
        for offset_y in range(-radius, radius + 1):
            coefficients = center + np.array([offset_x, offset_y], dtype=np.int64)
            candidate = coefficients @ base
            distance = float(np.linalg.norm(candidate - point))
            if best is None or distance < best[0] - 1e-12:
                best = (distance, candidate, coefficients)
    return best


class LatticeCanvas(QGraphicsView):
    """画格点、原始基、约减后的基、目标点与两个候选点；resize 时 fitInView 适应窗口。"""

    targetPicked = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._canvas = QGraphicsScene(self)
        self.setScene(self._canvas)

        self._basis = None
        self._reduced = None
        self._target = None
        self._babai = None
        self._nearest = None
        self._valid = False

        self.setObjectName("LatticeView")
        self.setMinimumHeight(430)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QColor(C.surface))
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet(
            "QGraphicsView#LatticeView { border: 1px dashed %s; border-radius: %dpx;"
            " background: %s; }" % (C.border_strong, R["card"], C.surface))
        self.viewport().setCursor(Qt.CursorShape.CrossCursor)

    def set_state(self, basis, reduced, target, babai, nearest, valid=True):
        self._basis = None if basis is None else np.asarray(basis, dtype=float)
        self._reduced = None if reduced is None else np.asarray(reduced, dtype=float)
        self._target = target
        self._babai = babai
        self._nearest = nearest
        self._valid = bool(valid) and self._basis is not None
        self._fit_view()
        self.viewport().update()

    def _frame_rect(self):
        """原点、两个基向量及其反向、目标点的外接框，四边各外扩 30%。

        只取原点加两个基向量端点的话，视野里只剩基本单元格的四个角，
        看不出斜网格；带上反向向量等于把格子往四周各扩一格。
        """
        points = [QPointF(0.0, 0.0)]
        if self._basis is not None:
            for vector in self._basis:
                end = self._to_scene(vector)
                points.append(end)
                points.append(QPointF(-end.x(), -end.y()))
        if self._target is not None:
            points.append(self._to_scene(self._target))
        for candidate in (self._babai, self._nearest):
            if candidate is not None:
                points.append(self._to_scene(candidate))

        left = min(point.x() for point in points)
        right = max(point.x() for point in points)
        top = min(point.y() for point in points)
        bottom = max(point.y() for point in points)
        width = max(right - left, 2 * SCALE)
        height = max(bottom - top, 2 * SCALE)
        margin_x = width * FRAME_MARGIN
        margin_y = height * FRAME_MARGIN
        return QRectF(left - margin_x, top - margin_y,
                      width + 2 * margin_x, height + 2 * margin_y)

    def _fit_view(self):
        frame = self._frame_rect()
        self.setSceneRect(frame)
        if self.viewport().width() > 8 and self.viewport().height() > 8:
            self.fitInView(frame, Qt.AspectRatioMode.KeepAspectRatio)

    def view_span(self):
        """当前可见范围（格坐标单位），用于测试和调试。"""
        visible = self.mapToScene(self.viewport().rect()).boundingRect()
        return visible.width() / SCALE, visible.height() / SCALE

    def _lattice_points(self, scene_rect):
        if self._basis is None:
            return np.zeros((0, 2), dtype=float)
        try:
            inverse = np.linalg.inv(self._basis)
        except np.linalg.LinAlgError:
            return np.zeros((0, 2), dtype=float)

        corners = np.array([
            [scene_rect.left() / SCALE, -scene_rect.top() / SCALE],
            [scene_rect.right() / SCALE, -scene_rect.top() / SCALE],
            [scene_rect.left() / SCALE, -scene_rect.bottom() / SCALE],
            [scene_rect.right() / SCALE, -scene_rect.bottom() / SCALE],
        ])
        bound = int(math.ceil(float(np.abs(corners @ inverse).max()))) + 1
        bound = min(max(bound, MIN_COEFFICIENT), MAX_COEFFICIENT)
        coefficients = np.arange(-bound, bound + 1)
        first, second = np.meshgrid(coefficients, coefficients, indexing="ij")
        flat = np.stack([first.ravel(), second.ravel()], axis=1)
        return flat @ self._basis

    def visible_lattice_points(self):
        """当前视野里画出来的格点，测试用它确认仍是斜网格。"""
        if not self._valid:
            return np.zeros((0, 2), dtype=float)
        visible = self.mapToScene(self.viewport().rect()).boundingRect()
        points = self._lattice_points(visible)
        if not len(points):
            return points
        inside = ((points[:, 0] * SCALE >= visible.left())
                  & (points[:, 0] * SCALE <= visible.right())
                  & (-points[:, 1] * SCALE >= visible.top())
                  & (-points[:, 1] * SCALE <= visible.bottom()))
        return points[inside]

    def hud_lines(self):
        """画布左下角的两行小字：行列式绝对值、约减前后的基向量长度。"""
        if self._basis is None:
            return ("|det B| = -", "还没有有效基")
        first_line = "|det B| = %.2f" % abs(float(np.linalg.det(self._basis)))
        lengths = [float(np.linalg.norm(vector)) for vector in self._basis]
        second_line = "|b₁| = %.2f   |b₂| = %.2f" % tuple(lengths)
        if self._reduced is not None:
            reduced_lengths = [float(np.linalg.norm(vector)) for vector in self._reduced]
            second_line += "   →   |g₁| = %.2f   |g₂| = %.2f" % tuple(reduced_lengths)
        else:
            second_line += "   →   基共线，未约减"
        return first_line, second_line

    def world_at(self, scene_point):
        """把场景坐标换成格坐标，并夹在可点范围内。"""
        x = min(max(scene_point.x() / SCALE, -TARGET_LIMIT), TARGET_LIMIT)
        y = min(max(-scene_point.y() / SCALE, -TARGET_LIMIT), TARGET_LIMIT)
        return round(x, 2), round(y, 2)

    def _to_scene(self, point):
        return QPointF(float(point[0]) * SCALE, -float(point[1]) * SCALE)

    def drawBackground(self, painter, rect):
        painter.save()
        frame = self.sceneRect().united(rect)
        painter.setPen(QPen(QColor(GRID_COLOR), 1))
        painter.drawLine(QPointF(frame.left(), 0), QPointF(frame.right(), 0))
        painter.drawLine(QPointF(0, frame.top()), QPointF(0, frame.bottom()))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(C.text_muted))
        painter.drawEllipse(QPointF(0, 0), 3, 3)

        if self._valid and self._basis is not None:
            points = self._lattice_points(rect)
            if len(points):
                dots = QPainterPath()
                for x_value, y_value in points:
                    dots.addEllipse(QPointF(x_value * SCALE, -y_value * SCALE), 2.6, 2.6)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(POINT_COLOR))
                painter.drawPath(dots)

        if self._basis is not None:
            for vector in self._basis:
                self._draw_vector(painter, vector, ORIGINAL_COLOR, False)
        if self._reduced is not None:
            for vector in self._reduced:
                self._draw_vector(painter, vector, REDUCED_COLOR, True)
        painter.restore()

    def _draw_vector(self, painter, vector, color, dashed):
        end = self._to_scene(vector)
        if end.x() == 0 and end.y() == 0:
            return
        pen = QPen(QColor(color), 2.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        if dashed:
            pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawLine(QPointF(0, 0), end)

        angle = math.atan2(end.y(), end.x())
        size = 11.0
        left = QPointF(end.x() - size * math.cos(angle - 0.42),
                       end.y() - size * math.sin(angle - 0.42))
        right = QPointF(end.x() - size * math.cos(angle + 0.42),
                        end.y() - size * math.sin(angle + 0.42))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        painter.drawPolygon(QPolygonF([end, left, right]))

    def drawForeground(self, painter, rect):
        painter.save()
        if self._target is not None and self._babai is not None:
            pen = QPen(QColor(C.text_faint), 1)
            pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawLine(self._to_scene(self._target), self._to_scene(self._babai))

        if self._nearest is not None:
            painter.setPen(QPen(QColor(NEAREST_COLOR), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(self._to_scene(self._nearest), 9, 9)
        if self._babai is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(BABAI_COLOR))
            painter.drawEllipse(self._to_scene(self._babai), 5, 5)
        if self._target is not None:
            target = self._to_scene(self._target)
            painter.setPen(QPen(QColor(TARGET_COLOR), 1.4))
            painter.setBrush(QColor(TARGET_COLOR))
            painter.drawEllipse(target, 5, 5)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(target, 9, 9)
        painter.restore()

        self._labels(painter)
        self._hud(painter)

    def _labels(self, painter):
        painter.save()
        painter.resetTransform()
        font = QFont()
        font.setPointSize(8)
        painter.setFont(font)
        if self._basis is not None:
            for index, vector in enumerate(self._basis):
                self._draw_text(painter, vector, "b%d" % (index + 1), ORIGINAL_COLOR, 7, -7)
        if self._reduced is not None:
            for index, vector in enumerate(self._reduced):
                self._draw_text(painter, vector, "g%d" % (index + 1), REDUCED_COLOR, 7, 12)
        painter.restore()

    def _draw_text(self, painter, world_point, text, color, dx, dy):
        view_point = self.mapFromScene(self._to_scene(world_point))
        painter.setPen(QPen(QColor(color)))
        painter.drawText(QPointF(view_point.x() + dx, view_point.y() + dy), text)

    def _hud(self, painter):
        """左下角两行小字，固定在视口坐标里，不跟着画布缩放。"""
        first_line, second_line = self.hud_lines()
        painter.save()
        painter.resetTransform()
        font = QFont()
        font.setPointSize(8)
        painter.setFont(font)
        painter.setPen(QPen(QColor(C.text_muted)))
        baseline = self.viewport().height() - 8
        painter.drawText(QPointF(10, baseline - 16), first_line)
        painter.drawText(QPointF(10, baseline), second_line)
        painter.restore()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            world = self.world_at(self.mapToScene(event.position().toPoint()))
            self.targetPicked.emit(world[0], world[1])
            event.accept()
            return
        super().mousePressEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_view()

    def showEvent(self, event):
        super().showEvent(event)
        self._fit_view()


class LatticeDemoPage(PageBase):
    def __init__(self):
        super().__init__(
            "二维格问题演示",
            "拖动滑块改两个基向量的分量，画布里是它们张成的整数格点；点击画布空白处设置目标点。"
            "页面用高斯约减把基变短，再用 Babai 四舍五入求一个格点，最后在它附近穷举，"
            "看最近的格点是不是同一个。")

        self.basis = [list(DEFAULT_BASIS[0]), list(DEFAULT_BASIS[1])]
        self.reduced = None
        self.target = DEFAULT_TARGET
        self.babai_point = None
        self.babai_original_point = None
        self.babai_distance = None
        self.babai_original_distance = None
        self.nearest_point = None
        self.nearest_distance = None

        control_card = self.add_card("① 基向量（滑块 −8 到 8）")
        first_row, self.b1x_slider = slider_row("b₁ 的 x", -8, 8, DEFAULT_BASIS[0][0])
        second_row, self.b1y_slider = slider_row("b₁ 的 y", -8, 8, DEFAULT_BASIS[0][1])
        third_row, self.b2x_slider = slider_row("b₂ 的 x", -8, 8, DEFAULT_BASIS[1][0])
        fourth_row, self.b2y_slider = slider_row("b₂ 的 y", -8, 8, DEFAULT_BASIS[1][1])

        top = QHBoxLayout()
        top.setSpacing(SPACE["md"])
        top.addWidget(first_row, 1)
        top.addWidget(second_row, 1)
        bottom = QHBoxLayout()
        bottom.setSpacing(SPACE["md"])
        bottom.addWidget(third_row, 1)
        bottom.addWidget(fourth_row, 1)
        slider_holder = QWidget()
        slider_layout = QVBoxLayout(slider_holder)
        slider_layout.setContentsMargins(0, 0, 0, 0)
        slider_layout.setSpacing(SPACE["sm"])
        slider_layout.addLayout(top)
        slider_layout.addLayout(bottom)
        control_card.add(slider_holder)

        self.basis_status = QLabel("")
        self.basis_status.setWordWrap(True)
        self.basis_status.setStyleSheet("color: %s;" % C.text_muted)
        control_card.add(self.basis_status)

        reset_row = QHBoxLayout()
        reset_row.setSpacing(SPACE["sm"])
        reset_row.addWidget(make_button("重置基与目标点", "ghost", self._reset))
        reset_row.addStretch(1)
        reset_holder = QWidget()
        reset_holder.setLayout(reset_row)
        control_card.add(reset_holder)
        control_card.add(hint("两个向量共线时张不成二维格，页面会提示并把格点清空；"
                              "约减后的基和原始基张成同一个格，只是更短、更接近垂直。"))

        canvas_card = self.add_card("② 画布（点击空白处设置目标点）")
        self.legend = QLabel("")
        self.legend.setTextFormat(Qt.TextFormat.RichText)
        self.legend.setWordWrap(True)
        self.legend.setText(self._legend_text())
        canvas_card.add(self.legend)

        self.canvas = LatticeCanvas()
        self.canvas.targetPicked.connect(self._set_target)
        canvas_card.add(self.canvas)

        result_card = self.add_card("③ 结果")
        self.report_text = TextArea(148, read_only=True)
        result_card.add(self.report_text)
        result_card.add(hint("Babai 只是把目标点在这组基下的系数四舍五入，基越接近正交结果越好，"
                             "但不保证最优；「邻域最近」是在 Babai 附近 5×5 个系数里穷举出来的。"
                             "绿色圆环套住紫色圆点时，说明 Babai 已经选中了邻域里最近的那个。"))

        for slider in (self.b1x_slider, self.b1y_slider, self.b2x_slider, self.b2y_slider):
            slider.valueChanged.connect(self._refresh)
        self._refresh()

    def _legend_text(self):
        return (
            '<span style="color:%s">●</span> 格点&nbsp;&nbsp;'
            '<span style="color:%s">━━</span> 原始基&nbsp;&nbsp;'
            '<span style="color:%s">┅┅</span> 约减后的基&nbsp;&nbsp;'
            '<span style="color:%s">●</span> 目标点&nbsp;&nbsp;'
            '<span style="color:%s">●</span> Babai 结果&nbsp;&nbsp;'
            '<span style="color:%s">○</span> 邻域最近格点'
            % (POINT_COLOR, ORIGINAL_COLOR, REDUCED_COLOR, TARGET_COLOR,
               BABAI_COLOR, NEAREST_COLOR))

    def _set_target(self, x_value, y_value):
        self.target = (round(float(x_value), 2), round(float(y_value), 2))
        self._refresh()

    def _reset(self):
        for slider, value in ((self.b1x_slider, DEFAULT_BASIS[0][0]),
                              (self.b1y_slider, DEFAULT_BASIS[0][1]),
                              (self.b2x_slider, DEFAULT_BASIS[1][0]),
                              (self.b2y_slider, DEFAULT_BASIS[1][1])):
            slider.setValue(value)
        self.target = DEFAULT_TARGET
        self._refresh()

    def _set_status(self, text, color):
        self.basis_status.setText(text)
        self.basis_status.setStyleSheet("color: %s;" % color)

    def _refresh(self):
        basis = [[self.b1x_slider.value(), self.b1y_slider.value()],
                 [self.b2x_slider.value(), self.b2y_slider.value()]]
        self.basis = basis
        target = np.asarray(self.target, dtype=float)
        try:
            reduced = lattice.gauss_reduce(basis)
        except ValueError as exc:
            self.reduced = None
            self.babai_point = self.babai_original_point = None
            self.nearest_point = None
            self.nearest_distance = None
            self.babai_distance = self.babai_original_distance = None
            self._set_status("基无效：%s" % exc, C.danger)
            self.canvas.set_state(basis, None, self.target, None, None, valid=False)
            self.report_text.setPlainText(
                "这两个向量张不成二维格。两个基向量的行列式为 0 时，格点会退化成一条直线，"
                "高斯约减和 Babai 都无法进行，请调整滑块让它们不共线。")
            return

        reduced_list = [[int(value) for value in row] for row in reduced]
        self.reduced = reduced_list
        original_base = np.asarray(basis, dtype=float)
        reduced_base = np.asarray(reduced_list, dtype=float)

        babai_original = lattice.babai_closest(basis, self.target)
        babai = lattice.babai_closest(reduced_list, self.target)
        distance, nearest, _coefficients = nearest_in_neighbourhood(reduced_list, self.target)

        self.babai_point = (int(babai[0]), int(babai[1]))
        self.babai_original_point = (int(babai_original[0]), int(babai_original[1]))
        self.babai_distance = float(np.linalg.norm(babai - target))
        self.babai_original_distance = float(np.linalg.norm(babai_original - target))
        self.nearest_point = (int(nearest[0]), int(nearest[1]))
        self.nearest_distance = distance

        original_energy = int(np.sum(original_base * original_base))
        reduced_energy = int(np.sum(reduced_base * reduced_base))
        determinant = abs(float(np.linalg.det(original_base)))
        self._set_status(
            "b₁=%s，b₂=%s；约减后 g₁=%s，g₂=%s（|det| %g，长度平方和 %d → %d）"
            % (_point_text(basis[0]), _point_text(basis[1]),
               _point_text(reduced_list[0]), _point_text(reduced_list[1]),
               determinant, original_energy, reduced_energy), C.success)

        same = self.babai_point == self.nearest_point
        lines = [
            "原始基 b₁=%s，b₂=%s；|b₁|=%.2f，|b₂|=%.2f"
            % (_point_text(basis[0]), _point_text(basis[1]),
               float(np.linalg.norm(original_base[0])),
               float(np.linalg.norm(original_base[1]))),
            "高斯约减 g₁=%s，g₂=%s；|g₁|=%.2f，|g₂|=%.2f"
            % (_point_text(reduced_list[0]), _point_text(reduced_list[1]),
               float(np.linalg.norm(reduced_base[0])),
               float(np.linalg.norm(reduced_base[1]))),
            "目标点 t=%s" % _point_text(self.target),
            "Babai（原始基，系数四舍五入）：格点 %s，距离 %.2f"
            % (_point_text(self.babai_original_point), self.babai_original_distance),
            "Babai（约减基）：格点 %s，距离 %.2f"
            % (_point_text(self.babai_point), self.babai_distance),
            "邻域穷举最近点：格点 %s，距离 %.2f"
            % (_point_text(self.nearest_point), self.nearest_distance),
            "最近点与约减基的 Babai %s。" % ("相同" if same else "不同"),
        ]
        self.report_text.setPlainText("\n".join(lines))
        self.canvas.set_state(basis, reduced_list, self.target,
                              self.babai_point, self.nearest_point, valid=True)

    def nearest_is_on_lattice(self, point):
        """测试用：把格点解回整数系数，验证它确实在约减基张成的格上。"""
        if self.reduced is None or point is None:
            return False
        solved = np.asarray(point, dtype=float) @ np.linalg.inv(
            np.asarray(self.reduced, dtype=float))
        return bool(np.allclose(solved, np.rint(solved), atol=1e-9))
