# -*- coding: utf-8 -*-
"""数独零知识证明教学页：一轮四步亲手做，洗牌封箱、出题、开箱、验证。"""
import html

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QPlainTextEdit, QPushButton, QRadioButton, QSizePolicy, QVBoxLayout, QWidget,
)

from app.core import sudoku_zk as zk
from app.pages.base import PageBase
from app.theme import C, R, SPACE
from app.widgets import Card, divider, hint, make_button, mono_font

PROVER_COLOR = "#7C3AED"
PROVER_SOFT = "#F3EEFF"
VERIFIER_COLOR = "#0E7490"
VERIFIER_SOFT = "#E4F6FA"

MODES = (
    ("honest", "诚实证明者"),
    ("cheater", "作弊证明者"),
    ("simulator", "模拟器（先猜一个挑战）"),
)

MODE_HELP = {
    "honest": "知道唯一解：按真实答案洗牌、封箱，28 种挑战都能回答。",
    "cheater": "拿另一张合法数独冒充：把答案里的 1 和 2 对调。它满足所有行、列、宫，"
               "却不符合线索；27 个单元挑战都能过，只有「线索核对」会抓到它。",
    "simulator": "不知道解：先押一个挑战，只造一份能通过这个挑战的假着色。"
                 "押中（概率 1/28）就通过，押错就失败。这不是真能骗过随机抽签。",
}

SIGMA_DEFAULT = "σ 尚未公布：还没有洗牌。点「随机洗牌（生成 σ）」，这里会给出 1→? 的对照表。"

STEPS = (
    ("洗牌与封箱", "prover", "证明者"),
    ("出题", "verifier", "验证者"),
    ("开箱", "prover", "证明者"),
    ("验证", "verifier", "验证者"),
)

STEP_OF_PHASE = {
    "shuffle": 1, "seal": 1, "challenge": 2, "open": 3, "verify": 4, "done": 4,
}
TURN_OF_PHASE = {
    "shuffle": "prover", "seal": "prover", "challenge": "verifier",
    "open": "prover", "verify": "verifier", "done": None,
}

UNIT_MODES = (
    ("row", "整行", "点网格里任意一格，就挑战它所在的那一行（9 格）。"),
    ("col", "整列", "点网格里任意一格，就挑战它所在的那一列（9 格）。"),
    ("box", "整宫", "点网格里任意一格，就挑战它所在的 3×3 宫（9 格）。"),
)

RESULT_STYLES = {
    "idle": (C.surface_muted, C.text_muted, C.border),
    "ready": (C.accent_soft, C.accent, C.accent),
    "pass": (C.success_soft, C.success, C.success),
    "fail": (C.danger_soft, C.danger, C.danger),
}

COMMIT_STYLES = {
    "empty": (C.surface_muted, C.text_faint, C.border, "solid"),
    "hash": (C.surface, C.text_muted, C.border_strong, "solid"),
    "pickable": (C.surface, C.text_muted, VERIFIER_COLOR, "dashed"),
    "chosen": (VERIFIER_SOFT, VERIFIER_COLOR, VERIFIER_COLOR, "solid"),
    "locked": (C.surface_muted, C.text_faint, C.border_strong, "dashed"),
    "revealed": (C.accent_soft, C.accent, C.accent, "solid"),
    "duplicate": (C.danger_soft, C.danger, C.danger, "solid"),
}


def _format_ratio_power(rounds):
    probability = zk.soundness_error(rounds)
    percent = probability * 100
    if 0 < percent < 0.001:
        shown = "%.2e%%" % percent
    else:
        shown = "%.3f%%" % percent
    return "(27/28)^%d = %s" % (rounds, shown)


def _cell_name(index):
    return "第 %d 行第 %d 列" % (index // 9 + 1, index % 9 + 1)


def _short_hex(data, digits=8):
    return data.hex()[:digits] + "…"


def _chip_stylesheet(role, state):
    color, soft, _name = ROLE_LOOK[role]
    if state == "current":
        return ("QFrame { background-color:%s; border:2px solid %s; border-radius:8px; }"
                % (soft, color))
    if state == "done":
        return ("QFrame { background-color:%s; border:1px solid %s; border-radius:8px; }"
                % (C.surface, color))
    return ("QFrame { background-color:%s; border:1px solid %s; border-radius:8px; }"
            % (C.surface_muted, C.border))


def _make_unit_mode_button(label):
    button = QPushButton(label)
    button.setCheckable(True)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setStyleSheet(
        "QPushButton { padding:5px 6px; border:1px solid %s; border-radius:6px;"
        " background-color:%s; color:%s; }"
        "QPushButton:hover { border-color:%s; }"
        "QPushButton:checked { background-color:%s; color:%s; border-color:%s;"
        " font-weight:700; }"
        "QPushButton:disabled { color:%s; background-color:%s; border-color:%s; }"
        % (C.border_strong, C.surface, C.text_muted, VERIFIER_COLOR,
           VERIFIER_SOFT, VERIFIER_COLOR, VERIFIER_COLOR,
           C.text_faint, C.surface_muted, C.border))
    return button


def _make_action_button(text, slot, tip):
    """步骤动作按钮：主色，但禁用时明确变灰（全局 QSS 的 primary 会盖过 :disabled）。"""
    button = make_button(text, "primary", slot)
    button.setToolTip(tip)
    button.setStyleSheet(
        "QPushButton { background-color:%s; border:1px solid %s; color:%s;"
        " border-radius:%dpx; padding:6px 14px; font-weight:600; }"
        "QPushButton:hover { background-color:%s; border-color:%s; }"
        "QPushButton:pressed { background-color:%s; }"
        "QPushButton:disabled { background-color:%s; color:%s; border-color:%s;"
        " font-weight:500; }"
        % (C.accent, C.accent, C.text_inverse, R["control"],
           C.accent_hover, C.accent_hover, C.accent_pressed,
           C.surface_muted, C.text_faint, C.border))
    return button


ROLE_LOOK = {
    "prover": (PROVER_COLOR, PROVER_SOFT, "证明者（紫色）"),
    "verifier": (VERIFIER_COLOR, VERIFIER_SOFT, "验证者（青色）"),
}


class _CommitmentCell(QLabel):
    """可点击的承诺格：只在验证者出题的那一步发出 clicked。"""

    clicked = Signal(int)

    def __init__(self, index, parent=None):
        super().__init__(parent)
        self.index = index

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.index)
        super().mouseReleaseEvent(event)


class SudokuZkPage(PageBase):
    def __init__(self):
        super().__init__(
            "数独零知识证明",
            "证明者知道数独的解，又不想交出来。现在你轮流扮演双方：先洗牌封箱，再让验证者出题，"
            "然后按要求开箱，最后亲手验证。跟着顶部的步骤条，一轮四步一步一步做。")
        self.puzzle_index = 0
        self.puzzle = zk.PUZZLES[0]
        self.clues = self.puzzle.flat_clues
        self.solution = self.puzzle.flat_solution
        self.round = None
        self.rounds_completed = 0
        self.passed_count = 0
        self.caught_count = 0
        self._mode = "honest"
        self.phase = "shuffle"
        self.pending_sigma = None
        self.selected_challenge = None
        self._unit_mode = "row"
        self._verdict = None
        self._verified = False
        self._sigma_expanded = False
        self._recheck = {}
        self._duplicates = ()
        self._mismatch_cells = set()
        self._evidence_text = ""
        self.mode_buttons = {}
        self.sudoku_cells = []
        self.commitment_cells = []
        self.explanation_labels = []
        self.explanation_plain = ""
        self.explanation_visible = True
        self.unit_mode_buttons = {}
        self.step_chips = []
        self.sigma_table_labels = []

        self._build_step_card()
        self._build_sudoku_card()
        self._build_control_card()
        self.add_columns(self.sudoku_card, self.control_card)
        self._build_commitment_card()
        self._build_evidence_card()
        self._build_explanation_card()

        self._update_puzzle_texts()
        self._refresh_sudoku()
        self._refresh_all()

    # ------------------------------------------------------------------ 顶部步骤条

    def _build_step_card(self):
        self.step_card = self.add_card("本轮步骤条（一轮四步；紫色是证明者，青色是验证者）")

        head = QHBoxLayout()
        head.setSpacing(SPACE["sm"])
        self.round_step_label = QLabel()
        self.round_step_label.setStyleSheet("color:%s; font-weight:700;" % C.text)
        head.addWidget(self.round_step_label)
        self.turn_label = QLabel()
        self.turn_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head.addWidget(self.turn_label)
        head.addStretch(1)
        self.new_button = make_button("开始新一轮（重新洗牌）", "secondary",
                                      self.start_next_round)
        self.new_button.setToolTip(
            "回到第 1 步开始新一轮：如果当前一轮还没验证完，会被作废；累计统计不清零。")
        head.addWidget(self.new_button)
        head_holder = QWidget()
        head_holder.setLayout(head)
        self.step_card.add(head_holder)

        chips_row = QHBoxLayout()
        chips_row.setSpacing(SPACE["sm"])
        for index, (name, role, role_name) in enumerate(STEPS):
            frame = QFrame()
            inner = QVBoxLayout(frame)
            inner.setContentsMargins(10, 6, 10, 6)
            inner.setSpacing(2)
            title = QLabel("%d  %s" % (index + 1, name))
            title.setStyleSheet("color:%s; font-weight:600;" % C.text)
            role_label = QLabel(role_name)
            inner.addWidget(title)
            inner.addWidget(role_label)
            self.step_chips.append({
                "frame": frame, "title": title, "role": role_label,
                "state": "todo", "base_title": "%d  %s" % (index + 1, name),
            })
            chips_row.addWidget(frame, 1)
        chip_holder = QWidget()
        chip_holder.setLayout(chips_row)
        self.step_card.add(chip_holder)

        self.instruction_label = QLabel()
        self.instruction_label.setWordWrap(True)
        self.instruction_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self.instruction_label.setStyleSheet(
            "background-color:%s; color:%s; border:1px solid %s; border-radius:6px;"
            " padding:8px 10px;" % (C.accent_soft, C.text, C.accent))
        self.step_card.add(self.instruction_label)

        action_row = QHBoxLayout()
        action_row.setSpacing(SPACE["sm"])
        self.shuffle_button = _make_action_button(
            "随机洗牌（生成 σ）", self.shuffle,
            "第 1 步（证明者）：随机生成 1–9 的置换 σ，并展开 1→? 对照表。")
        self.seal_button = _make_action_button(
            "撒盐并封箱（生成 81 个承诺）", self.seal,
            "第 1 步（证明者）：给 81 格各取一个独立的 16 字节新盐，"
            "提交 81 个 SHA-256 承诺。")
        self.open_button = _make_action_button(
            "按要求开箱", self.open_answer,
            "第 3 步（证明者）：只打开验证者选中的格子，交出这些格的值和盐。")
        self.verify_button = _make_action_button(
            "验证本轮", self.verify_round,
            "第 4 步（验证者）：逐格重算哈希、检查本轮各项，给出通过或失败。")
        for button in (self.shuffle_button, self.seal_button,
                       self.open_button, self.verify_button):
            action_row.addWidget(button)
        action_row.addStretch(1)
        action_holder = QWidget()
        action_holder.setLayout(action_row)
        self.step_card.add(action_holder)

    def _display_round_number(self):
        if self.phase == "done":
            return max(1, self.rounds_completed)
        return self.rounds_completed + 1

    def _instruction_text(self):
        if self.phase == "shuffle":
            if self._mode == "simulator":
                return ("你现在要做什么：模拟器不知道答案。先在右侧「模拟器先押」里选一个挑战，"
                        "再点「撒盐并封箱（生成 81 个承诺）」——它只造一份能骗过所押挑战的假着色。")
            return ("你现在要做什么：你是证明者。点「随机洗牌（生成 σ）」，给 1–9 每个数字"
                    "换一个本轮的新名字（σ 只有你看得到，每轮都重新随机）。")
        if self.phase == "seal":
            return ("你现在要做什么：σ 已经洗好。点「撒盐并封箱（生成 81 个承诺）」，"
                    "给 81 格各取一个 16 字节的新盐并算出承诺，交给验证者。")
        if self.phase == "challenge":
            return ("你现在要做什么：你是验证者。先选「整行 / 整列 / 整宫」，再点左边承诺网格的任意一格；"
                    "也可以点右侧「线索核对（打开全部线索格）」，或直接「随机抽一个挑战」。")
        if self.phase == "open":
            cells = 0
            if self.selected_challenge is not None:
                cells = len(zk.revealed_cells(self.selected_challenge, self.clues))
            return ("你现在要做什么：你是证明者。验证者出的是「%s」，要求打开 %d 格。"
                    "点「按要求开箱」，把这几格的置换值和盐交给验证者。"
                    % (zk.challenge_title(self.selected_challenge), cells))
        if self.phase == "verify":
            return ("你现在要做什么：你是验证者。点「验证本轮」，逐格重算 SHA-256，"
                    "再检查其余各项。下方「开箱明细」已经列出每一格的重算结果。")
        if self.phase == "done":
            ok = self._verdict[0] if self._verdict else False
            return ("本轮结束（%s）：σ 和 81 个盐已作废，下一轮必须重新洗牌、重新撒盐，"
                    "同一份承诺不能回答第二次。你现在要做什么：点「开始下一轮（重新洗牌）」，"
                    "或换身份 / 换一道题重新开始。"
                    % ("通过" if ok else "失败"))
        return ""

    def _refresh_step_bar(self):
        number = self._display_round_number()
        step = STEP_OF_PHASE[self.phase]
        if self.phase == "done":
            self.round_step_label.setText("第 %d 轮 · 4 步全部完成" % number)
        else:
            self.round_step_label.setText(
                "第 %d 轮 · 第 %d 步 / 共 4 步" % (number, step))

        turn = TURN_OF_PHASE[self.phase]
        if turn is None:
            self.turn_label.setText("本轮完成")
            self.turn_label.setStyleSheet(
                "background-color:%s; color:%s; border:1px solid %s; border-radius:10px;"
                " padding:3px 10px; font-weight:600;"
                % (C.success_soft, C.success, C.success))
        else:
            color, soft, turn_name = ROLE_LOOK[turn]
            self.turn_label.setText("现在轮到：" + turn_name)
            self.turn_label.setStyleSheet(
                "background-color:%s; color:%s; border:1px solid %s; border-radius:10px;"
                " padding:3px 10px; font-weight:600;" % (soft, color, color))

        for index, chip in enumerate(self.step_chips):
            role = STEPS[index][1]
            color, _soft, role_name = ROLE_LOOK[role]
            if self.phase == "done":
                state = "done"
            elif index + 1 < step:
                state = "done"
            elif index + 1 == step:
                state = "current"
            else:
                state = "todo"
            chip["state"] = state
            chip["frame"].setStyleSheet(_chip_stylesheet(role, state))
            chip["title"].setText(
                ("✓ " if state == "done" else "") + chip["base_title"])
            chip["title"].setStyleSheet(
                "color:%s; font-weight:600;"
                % (C.text if state != "todo" else C.text_faint))
            chip["role"].setStyleSheet(
                "color:%s;" % (color if state != "todo" else C.text_faint))

        self.instruction_label.setText(self._instruction_text())

    # ------------------------------------------------------------------ 左侧题面

    def _build_sudoku_card(self):
        self.sudoku_card = Card("① 数独题面（线索格深色，空格浅色）")
        info_row = QHBoxLayout()
        info_row.setSpacing(SPACE["sm"])
        self.puzzle_info_label = QLabel()
        self.puzzle_info_label.setWordWrap(True)
        self.puzzle_info_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self.puzzle_info_label.setStyleSheet(
            "color: %s; font-weight: 600;" % C.text)
        info_row.addWidget(self.puzzle_info_label, 1)
        self.next_puzzle_button = make_button("换一道题", "secondary", self.next_puzzle)
        self.next_puzzle_button.setToolTip(
            "按顺序换到下一道内置谜题（4 道都有唯一解）。题面、我的解、本轮承诺、"
            "累计统计会一起重置。")
        info_row.addWidget(self.next_puzzle_button)
        info_holder = QWidget()
        info_holder.setLayout(info_row)
        self.sudoku_card.add(info_holder)

        board = QWidget()
        self.sudoku_grid = QGridLayout(board)
        self.sudoku_grid.setContentsMargins(0, 0, 0, 0)
        self.sudoku_grid.setSpacing(0)
        for index in range(81):
            row, column = divmod(index, 9)
            cell = QLabel()
            cell.setObjectName("SudokuZkCell")
            cell.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cell.setFixedHeight(44)
            cell.setMinimumWidth(0)
            cell.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.sudoku_grid.addWidget(cell, row, column)
            self.sudoku_cells.append(cell)
        self.sudoku_card.add(board)

        toggle_row = QHBoxLayout()
        toggle_row.setSpacing(SPACE["sm"])
        self.solution_toggle = QCheckBox("我的解（显示完整解）")
        self.solution_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.solution_toggle.setToolTip(
            "勾选后在本页空格里显示当前这道题的唯一解；再点一次藏回去。换题时自动取消勾选。")
        self.solution_toggle.toggled.connect(self._refresh_sudoku)
        toggle_row.addWidget(self.solution_toggle)
        toggle_row.addStretch(1)
        toggle_holder = QWidget()
        toggle_holder.setLayout(toggle_row)
        self.sudoku_card.add(toggle_holder)
        self.sudoku_hint = hint("")
        self.sudoku_card.add(self.sudoku_hint)

    def _update_puzzle_texts(self):
        puzzle = self.puzzle
        self.puzzle_info_label.setText(
            "第 %d 题 / 共 %d 题 · %s · %d 个线索"
            % (puzzle.number, len(zk.PUZZLES), puzzle.level, puzzle.clue_count))
        self.sudoku_hint.setText(
            "当前第 %d 题，难度「%s」：题面有 %d 个线索、%d 个空格。"
            "内置回溯求解器核对过，它只有这一个解。粗线把 9×9 盘面分成 9 个 3×3 宫。"
            % (puzzle.number, puzzle.level, puzzle.clue_count, puzzle.blank_count))

    def _sudoku_cell_style(self, row, column, given, color):
        thick = C.text_muted
        top = ("2px solid %s" % thick) if row % 3 == 0 else ("1px solid %s" % C.border)
        left = ("2px solid %s" % thick) if column % 3 == 0 else ("1px solid %s" % C.border)
        right = ("2px solid %s" % thick) if column == 8 else "none"
        bottom = ("2px solid %s" % thick) if row == 8 else "none"
        background = C.surface_muted if given else C.surface
        return ("border-top:%s; border-left:%s; border-right:%s; border-bottom:%s;"
                " background-color:%s; color:%s; padding:0px;"
                % (top, left, right, bottom, background, color))

    def _refresh_sudoku(self, *_args):
        showing = self.solution_toggle.isChecked()
        for index, cell in enumerate(self.sudoku_cells):
            row, column = divmod(index, 9)
            clue = self.clues[index]
            given = clue != 0
            if given:
                text, color, bold = str(clue), C.text, True
            elif showing:
                text, color, bold = str(self.solution[index]), C.accent, True
            else:
                text, color, bold = "·", C.text_faint, False
            cell.setText(text)
            font = mono_font(14 if given else 13)
            font.setBold(bold)
            cell.setFont(font)
            cell.setStyleSheet(self._sudoku_cell_style(row, column, given, color))
            if given:
                cell.setToolTip("第 %d 行第 %d 列：题面线索 %d" % (row + 1, column + 1, clue))
            elif showing:
                cell.setToolTip("第 %d 行第 %d 列：我的解 %d（只在勾选「我的解」时显示）"
                                % (row + 1, column + 1, self.solution[index]))
            else:
                cell.setToolTip("第 %d 行第 %d 列：空格待填" % (row + 1, column + 1))

    # ------------------------------------------------------------------ 换题 / 重新开始

    def next_puzzle(self):
        self._select_puzzle((self.puzzle_index + 1) % len(zk.PUZZLES))

    def _discard_round(self):
        if self.round is not None:
            zk.cancel_round(self.round)
        self.round = None
        self.pending_sigma = None
        self.selected_challenge = None
        self._verdict = None
        self._verified = False
        self._recheck = {}
        self._duplicates = ()
        self._mismatch_cells = set()
        self._evidence_text = ""

    def _reset_evidence_view(self):
        self.evidence_view.setPlainText("")
        self.evidence_sigma_label.setText("")
        self.evidence_sigma_label.setVisible(False)
        self.verdict_label.setText("")
        self.verdict_label.setVisible(False)
        self.evidence_card.setVisible(False)

    def start_next_round(self):
        """作废未完成的一轮（如果有），回到第 1 步重新洗牌；累计统计不清零。"""
        self._discard_round()
        self.phase = "shuffle"
        self._sigma_expanded = False
        self._reset_evidence_view()
        label = dict(MODES)[self._mode]
        if self._mode == "simulator":
            message = ("开始新一轮（模拟器先押挑战）。原承诺作废；请先在右侧「模拟器先押」里"
                       "选一个挑战，再点「撒盐并封箱（生成 81 个承诺）」。")
        else:
            message = ("开始新一轮。原承诺作废；第 1 步轮到证明者：点「随机洗牌（生成 σ）」，"
                       "给 1–9 换一组本轮的新名字。")
        self._set_result("idle", message)
        self._refresh_all()

    def _select_puzzle(self, index):
        self._discard_round()
        self.puzzle_index = index
        self.puzzle = zk.PUZZLES[index]
        self.clues = self.puzzle.flat_clues
        self.solution = self.puzzle.flat_solution
        self.rounds_completed = 0
        self.passed_count = 0
        self.caught_count = 0
        self._mode = "honest"
        self.phase = "shuffle"
        self._unit_mode = "row"
        self._sigma_expanded = False
        self.solution_toggle.blockSignals(True)
        self.solution_toggle.setChecked(False)
        self.solution_toggle.blockSignals(False)
        for mode_key, button in self.mode_buttons.items():
            button.blockSignals(True)
            button.setChecked(mode_key == "honest")
            button.blockSignals(False)
        self.mode_buttons["honest"].setChecked(True)
        self.mode_help.setText(MODE_HELP["honest"])
        self.guess_label.setText("")
        self.challenge_box.setCurrentIndex(0)
        self.unit_mode_buttons["row"].setChecked(True)
        self.sigma_label.setText(SIGMA_DEFAULT)
        self._reset_evidence_view()
        self._update_puzzle_texts()
        self._set_result(
            "idle",
            "已换到第 %d 题（%s，%d 个线索）。本轮承诺与累计统计已清零；"
            "点「随机洗牌（生成 σ）」开始新一轮。"
            % (self.puzzle.number, self.puzzle.level, self.puzzle.clue_count))
        self._refresh_sudoku()
        self._refresh_all()

    # ------------------------------------------------------------------ 右侧身份控制区

    def _build_control_card(self):
        self.control_card = Card("② 你的身份 · 本轮 σ · 轮次与结果")
        mode_title = QLabel("选择你的身份（换身份会作废当前这轮）")
        mode_title.setStyleSheet("color: %s; font-weight: 600;" % C.text)
        self.control_card.add(mode_title)

        modes_holder = QWidget()
        modes_layout = QVBoxLayout(modes_holder)
        modes_layout.setContentsMargins(0, 0, 0, 0)
        modes_layout.setSpacing(2)
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        for key, label in MODES:
            button = QRadioButton(label)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(MODE_HELP[key])
            button.toggled.connect(
                lambda checked, current=key: self._on_mode_toggled(current, checked))
            self.mode_group.addButton(button)
            self.mode_buttons[key] = button
            modes_layout.addWidget(button)
        self.control_card.add(modes_holder)
        self.mode_buttons["honest"].setChecked(True)

        self.mode_help = QLabel(MODE_HELP["honest"])
        self.mode_help.setWordWrap(True)
        self.mode_help.setStyleSheet("color: %s;" % C.text_muted)
        self.control_card.add(self.mode_help)

        self.sim_guess_holder = QWidget()
        sim_layout = QVBoxLayout(self.sim_guess_holder)
        sim_layout.setContentsMargins(0, 0, 0, 0)
        sim_layout.setSpacing(4)
        guess_title = QLabel("模拟器先押：验证者会抽哪个挑战？")
        guess_title.setWordWrap(True)
        guess_title.setStyleSheet("color: %s; font-weight: 600;" % PROVER_COLOR)
        sim_layout.addWidget(guess_title)
        self.sim_guess_box = QComboBox()
        for challenge in zk.CHALLENGES:
            self.sim_guess_box.addItem(zk.challenge_label(challenge), challenge)
        self.sim_guess_box.setToolTip(
            "模拟器不知道答案。它先押验证者会抽的挑战，再按这个挑战造一份假着色。")
        sim_layout.addWidget(self.sim_guess_box)
        sim_layout.addWidget(hint(
            "押中的概率 1/28。押中时它交出的记录和诚实证明者一模一样；押错就会露馅。"))
        self.control_card.add(self.sim_guess_holder)

        self.guess_label = QLabel("")
        self.guess_label.setWordWrap(True)
        self.guess_label.setStyleSheet("color: %s; font-weight: 600;" % C.accent)
        self.control_card.add(self.guess_label)

        self.control_card.add(divider())
        sigma_head = QHBoxLayout()
        sigma_head.setSpacing(SPACE["sm"])
        sigma_title = QLabel("本轮 σ（只给证明者看）")
        sigma_title.setStyleSheet("color: %s; font-weight: 600;" % C.text)
        sigma_head.addWidget(sigma_title)
        sigma_head.addStretch(1)
        self.sigma_toggle = make_button("展开 σ 对照表", "secondary", self._on_sigma_toggled)
        self.sigma_toggle.setCheckable(True)
        self.sigma_toggle.setToolTip("展开或收起 σ 的 1→? 对照表（1 到 9 每个数字本轮的新名字）。")
        sigma_head.addWidget(self.sigma_toggle)
        sigma_head_holder = QWidget()
        sigma_head_holder.setLayout(sigma_head)
        self.control_card.add(sigma_head_holder)

        self.sigma_table_holder = QWidget()
        sigma_layout = QHBoxLayout(self.sigma_table_holder)
        sigma_layout.setContentsMargins(0, 0, 0, 0)
        sigma_layout.setSpacing(2)
        for _index in range(9):
            label = QLabel("—→—")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setFont(mono_font(9))
            label.setStyleSheet(
                "background-color:%s; color:%s; border:1px solid %s; border-radius:4px;"
                " padding:2px 0;" % (C.surface_muted, C.text_muted, C.border_strong))
            sigma_layout.addWidget(label, 1)
            self.sigma_table_labels.append(label)
        self.control_card.add(self.sigma_table_holder)

        self.sigma_label = QLabel(SIGMA_DEFAULT)
        self.sigma_label.setWordWrap(True)
        self.sigma_label.setFont(mono_font(9))
        self.sigma_label.setStyleSheet("color: %s;" % C.text_muted)
        self.sigma_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.control_card.add(self.sigma_label)

        self.control_card.add(divider())
        stats_title = QLabel("轮次与统计")
        stats_title.setStyleSheet("color: %s; font-weight: 600;" % C.text)
        self.control_card.add(stats_title)
        self.round_label = QLabel()
        self.tally_label = QLabel()
        self.soundness_label = QLabel()
        for label in (self.round_label, self.tally_label, self.soundness_label):
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.control_card.add(label)
        self.soundness_label.setStyleSheet("color: %s; font-weight: 600;" % C.accent)
        self.control_card.add(hint(
            "声不足（可靠性误差）= 作弊者蒙混过关的概率上界。每轮独立抽签，"
            "最多 27/28 能蒙混；k 轮全过最多 (27/28)^k。"))

        self.control_card.add(divider())
        result_title = QLabel("本轮结果（第 4 步验证后给出）")
        result_title.setStyleSheet("color: %s; font-weight: 600;" % C.text)
        self.control_card.add(result_title)
        self.result_label = QLabel()
        self.result_label.setWordWrap(True)
        self.result_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.result_label.setMinimumHeight(78)
        self.result_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self._set_result("idle", "还没有开始。第 1 步轮到证明者：点上方「随机洗牌（生成 σ）」。")
        self.control_card.add(self.result_label)

    def _set_result(self, kind, text):
        background, foreground, border = RESULT_STYLES[kind]
        self.result_label.setText(text)
        self.result_label.setStyleSheet(
            "background-color:%s; color:%s; border:1px solid %s; border-radius:%dpx;"
            " padding:8px;" % (background, foreground, border, R["control"]))

    def _on_mode_toggled(self, key, checked):
        if not checked or key == self._mode:
            return
        self._mode = key
        self.mode_help.setText(MODE_HELP[key])
        label = dict(MODES)[key]
        self._discard_round()
        self.phase = "shuffle"
        self._sigma_expanded = False
        self._reset_evidence_view()
        self.guess_label.setText("")
        self.sim_guess_box.setCurrentIndex(0)
        sigma_hint = ("已切换为「%s」。原有承诺作废；模拟器不知道答案，先押一个挑战再封箱。"
                      % label) if key == "simulator" else (
                      "已切换为「%s」。原有承诺作废；第 1 步轮到证明者，点「随机洗牌（生成 σ）」。"
                      % label)
        self._set_result("idle", sigma_hint)
        self._refresh_all()

    # ------------------------------------------------------------------ 第 1 步：洗牌、封箱

    def shuffle(self):
        """证明者洗牌：只生成 σ，还没有盐、也还没有承诺。"""
        if self._mode == "simulator" or self.phase not in ("shuffle", "seal"):
            return
        self.pending_sigma = zk.random_permutation()
        self.phase = "seal"
        self._sigma_expanded = True
        self._set_result(
            "ready", "已洗好 σ：1–9 每个数字都换了一个本轮的新名字。"
                     "接下来点「撒盐并封箱（生成 81 个承诺）」。")
        self._refresh_all()

    def seal(self):
        """给 81 格撒新盐并提交承诺；模拟器则按押中的挑战造假着色。"""
        if self.phase == "shuffle" and self._mode == "simulator":
            guess = self.sim_guess_box.currentData()
            if guess not in zk.CHALLENGES:
                return
            self._discard_round()
            self.round = zk.simulate_for(self.clues, guess)
            self.guess_label.setText(
                "模拟器押的挑战：%s。抽中它就能通过；抽到别的就会失败。"
                % zk.challenge_label(guess))
        elif self.phase == "seal" and self._mode in ("honest", "cheater"):
            if self.pending_sigma is None:
                return
            if self._mode == "honest":
                solution = self.puzzle.solution
            else:
                solution = zk.swap_digits(self.puzzle.solution, 1, 2)
            self.round = zk.new_round(solution, self.clues, self.pending_sigma,
                                      zk.random_salts())
            self.pending_sigma = None
            self.guess_label.setText("")
            self._sigma_expanded = True
        else:
            return
        self.phase = "challenge"
        self.selected_challenge = None
        self._set_result(
            "ready", "81 个承诺已提交给验证者。现在是第 2 步：你来当验证者，"
                     "在网格上点一格选整行 / 整列 / 整宫，或选「线索核对」、随机抽一个挑战。")
        self._refresh_all()

    # ------------------------------------------------------------------ 第 2 步：验证者出题

    def _set_unit_mode(self, mode):
        if mode not in ("row", "col", "box"):
            return
        self._unit_mode = mode
        self._refresh_unit_mode_hint()

    def _refresh_unit_mode_hint(self):
        if self.phase != "challenge":
            if self.selected_challenge is not None:
                self.unit_mode_hint.setText(
                    "已经出题：%s。出题台锁定，等开箱和验证做完再换下一轮。"
                    % zk.challenge_title(self.selected_challenge))
            else:
                self.unit_mode_hint.setText(
                    "第 2 步轮到你出题时，先在这里选一类，再点左边网格任意一格。")
            return
        for key, _label, sentence in UNIT_MODES:
            if key == self._unit_mode:
                self.unit_mode_hint.setText(sentence)
                break

    def _clue_challenge(self):
        self._choose_challenge(zk.CLUE_CHALLENGE)

    def _random_challenge(self):
        if self.phase != "challenge" or self.round is None:
            return
        self._choose_challenge(zk.random_challenge())

    def _selected_challenge(self):
        if self.phase != "challenge" or self.round is None:
            return
        self._choose_challenge(self.challenge_box.currentData())

    def _on_commitment_clicked(self, index):
        if self.phase != "challenge" or self.round is None:
            return
        row, column = divmod(index, 9)
        if self._unit_mode == "row":
            challenge = "row-%d" % row
        elif self._unit_mode == "col":
            challenge = "col-%d" % column
        else:
            challenge = "box-%d" % ((row // 3) * 3 + column // 3)
        self._choose_challenge(challenge)

    def _choose_challenge(self, challenge):
        """验证者选定一个挑战：高亮它要检查的格子，进入第 3 步（等待开箱）。"""
        if self.phase != "challenge" or self.round is None:
            return
        try:
            zk.challenge_title(challenge)
        except ValueError:
            return
        self.selected_challenge = challenge
        self.phase = "open"
        self.challenge_box.blockSignals(True)
        self.challenge_box.setCurrentIndex(zk.CHALLENGES.index(challenge))
        self.challenge_box.blockSignals(False)
        self._set_result(
            "ready", "验证者已经出题：%s。%s"
                     "现在轮到证明者，点「按要求开箱」。"
                     % (zk.challenge_title(challenge), zk.challenge_label(challenge)))
        self._refresh_all()

    # ------------------------------------------------------------------ 第 3 步：开箱

    def open_answer(self):
        """证明者按要求打开格子：调用 core.answer 一次，结果留给第 4 步验证。"""
        if self.phase != "open" or self.round is None or self.selected_challenge is None:
            return
        ok, reason = zk.answer(self.round, self.selected_challenge)
        self._verdict = (ok, reason)
        self.phase = "verify"
        self._prepare_evidence()
        if self.round.answer is not None and self.round.answer.sigma is not None:
            self._sigma_expanded = True
        title = zk.challenge_title(self.selected_challenge)
        opened = sum(1 for value in self.round.answer.values if value is not None)
        self._set_result(
            "ready", "%s 已按要求开箱，打开了 %d 格。下方「开箱明细」逐格列出公开的值、盐和"
                     "重算 SHA-256 的结果。现在轮到你（验证者）点「验证本轮」做最终判定。"
                     % (title, opened))
        self._refresh_all()

    def _prepare_evidence(self):
        opening = self.round.answer
        cells = [index for index, value in enumerate(opening.values) if value is not None]
        is_clue = opening.challenge == zk.CLUE_CHALLENGE
        sigma = opening.sigma
        self._recheck = {}
        lines = []
        for index in cells:
            value = opening.values[index]
            salt = opening.salts[index]
            digest = zk.commit(value, salt)
            matches = digest == self.round.commitments[index]
            self._recheck[index] = (matches, digest)
            name = _cell_name(index)
            mark = "✓" if matches else "✗"
            if is_clue:
                clue = self.round.clues[index]
                if sigma is None:
                    clue_text = "线索 %d → σ 未公布  ✗ 无法核对" % clue
                else:
                    expected = sigma[clue - 1]
                    clue_text = ("线索 %d → σ(%d) = %d  开出的值 %d  %s"
                                 % (clue, clue, expected, value,
                                    "✓" if expected == value else "✗ 对不上"))
                lines.append(
                    "%s  %s  盐 %s  SHA-256(…) = %s…  %s 与已提交一致"
                    % (name, clue_text, _short_hex(salt), digest[:8], mark))
            else:
                lines.append(
                    "%s  值 %d  盐 %s  SHA-256(…) = %s…  %s 与已提交一致"
                    % (name, value, _short_hex(salt), digest[:8], mark))
        self._duplicates = ()
        self._mismatch_cells = set()
        if not is_clue:
            buckets = {}
            for index in cells:
                buckets.setdefault(opening.values[index], []).append(index)
            self._duplicates = tuple(
                (digit, tuple(indices))
                for digit, indices in sorted(buckets.items()) if len(indices) > 1)
        elif sigma is not None:
            for index in cells:
                clue = self.round.clues[index]
                if opening.values[index] != sigma[clue - 1]:
                    self._mismatch_cells.add(index)
        self._evidence_text = "\n".join(lines)

    def _check_items(self):
        """把本轮检查项拆成 (过没过, 白话说明)，给第 4 步的判定面板用。"""
        opening = self.round.answer if self.round is not None else None
        if opening is None:
            return []
        cells = [index for index, value in enumerate(opening.values) if value is not None]
        items = []
        bad_hash = [index for index in cells
                    if index in self._recheck and not self._recheck[index][0]]
        if bad_hash:
            items.append((False, "哈希重算一致：%s 重算 SHA-256 后和原承诺对不上。" % _cell_name(bad_hash[0])))
        else:
            items.append((True, "哈希重算一致：打开 %d 格，「值 + 盐」重算的 SHA-256 都等于原承诺。"
                                % len(cells)))
        if opening.challenge == zk.CLUE_CHALLENGE:
            sigma = opening.sigma
            if sigma is None:
                items.append((False, "公布 σ：这次回答里没有公布 σ（模拟器押的不是线索核对）。"))
                items.append((False, "线索逐条一致：没有 σ，无法比对 σ(线索) 和开出的值。"))
            else:
                bad = []
                for index in cells:
                    clue = self.round.clues[index]
                    expected = sigma[clue - 1]
                    if opening.values[index] != expected:
                        bad.append((index, clue, expected, opening.values[index]))
                if bad:
                    shown = "；".join(
                        "%s 线索 %d → σ(%d)=%d，开出的是 %d"
                        % (_cell_name(index), clue, clue, expected, actual)
                        for index, clue, expected, actual in bad[:4])
                    more = " 等共 %d 处" % len(bad) if len(bad) > 4 else ""
                    items.append((False, "线索逐条一致：%d 个线索格里有 %d 处对不上——%s%s。"
                                        % (len(cells), len(bad), shown, more)))
                else:
                    items.append((True, "线索逐条一致：%d 个线索格的开出值都等于 σ(线索)。"
                                        % len(cells)))
                items.append((True, "σ 已公布：9 个 1→? 的对应都可见；其余 %d 格没有打开。"
                                    % (81 - len(cells))))
        else:
            values = [opening.values[index] for index in cells]
            if len(set(values)) == 9:
                items.append((True, "9 个值互不相同：正好是 1–9 各一次。"))
            elif self._duplicates:
                shown = "；".join(
                    "数字 %d 同时出现在 %s"
                    % (digit, "、".join(_cell_name(index) for index in indices))
                    for digit, indices in self._duplicates[:4])
                items.append((False, "9 个值互不相同：有重复——%s。" % shown))
            else:
                items.append((False, "9 个值互不相同：开出的 9 个值没有凑齐 1–9 各一次。"))
            items.append((True, "σ 不公布：只打开被挑战的 9 格，其余 72 格没有打开。"))
        return items

    # ------------------------------------------------------------------ 第 4 步：验证并结束本轮

    def verify_round(self):
        if self.phase != "verify" or self.round is None or self._verdict is None:
            return
        ok, reason = self._verdict
        self._verified = True
        self.rounds_completed += 1
        if ok:
            self.passed_count += 1
        else:
            self.caught_count += 1
        self.phase = "done"
        title = zk.challenge_title(self.round.answer.challenge)
        self._set_result(
            "pass" if ok else "fail",
            "%s：%s\n%s\n本轮已结束：点「开始下一轮（重新洗牌）」换新的 σ 和 81 个盐。"
            % (title, "通过" if ok else "失败", reason))
        self._refresh_all()

    def _verdict_html(self):
        if not self._verified or self._verdict is None:
            return ""
        ok, reason = self._verdict
        parts = []
        for passed, text in self._check_items():
            color = C.success if passed else C.danger
            parts.append('<span style="color:%s;">%s %s</span>'
                         % (color, "✓" if passed else "✗", html.escape(text)))
        parts.append('<span style="color:%s; font-weight:700;">结论：%s</span>'
                     % (C.success if ok else C.danger,
                        "本轮通过" if ok else "本轮失败"))
        if not ok:
            parts.append('<span style="color:%s;">验证者指出的问题：%s</span>'
                         % (C.danger, html.escape(reason)))
        return ('<div style="line-height:150%;">' + "<br>".join(parts) + "</div>")

    def _refresh_controls(self):
        self._refresh_step_bar()
        self.shuffle_button.setEnabled(
            self.phase in ("shuffle", "seal") and self._mode != "simulator")
        self.seal_button.setEnabled(
            (self.phase == "seal" and self._mode in ("honest", "cheater"))
            or (self.phase == "shuffle" and self._mode == "simulator"))
        self.open_button.setEnabled(self.phase == "open")
        self.verify_button.setEnabled(self.phase == "verify")
        self.new_button.setEnabled(True)
        self.next_puzzle_button.setEnabled(True)

        can_challenge = self.phase == "challenge" and self.round is not None
        self.random_button.setEnabled(can_challenge)
        self.selected_button.setEnabled(can_challenge)
        self.challenge_box.setEnabled(can_challenge)
        self.clue_button.setEnabled(can_challenge)
        for button in self.unit_mode_buttons.values():
            button.setEnabled(can_challenge)
        self.unit_mode_hint.setVisible(True)

        simulator = self._mode == "simulator"
        self.sim_guess_holder.setVisible(simulator)
        self.sim_guess_box.setEnabled(
            simulator and self.phase == "shuffle" and self.round is None)

        if self.phase == "done":
            self.new_button.setText("开始下一轮（重新洗牌）")
        elif self.phase == "shuffle" and self.round is None:
            self.new_button.setText("开始新一轮（重新洗牌）")
        else:
            self.new_button.setText("作废本轮，重新洗牌")

        self._refresh_sigma()
        if self.selected_challenge is None:
            self.selected_challenge_label.setText("还没有出题：第 2 步轮到你当验证者。")
        else:
            self.selected_challenge_label.setText(
                "已选挑战：%s\n%s"
                % (zk.challenge_title(self.selected_challenge),
                   zk.challenge_label(self.selected_challenge)))

    def _refresh_all(self):
        self._refresh_controls()
        self._refresh_unit_mode_hint()
        self._refresh_commitments()
        self._refresh_evidence()
        self._refresh_stats()

    def _refresh_stats(self):
        self.round_label.setText("已完成轮次：%d" % self.rounds_completed)
        self.tally_label.setText("累计通过：%d · 被抓：%d"
                                 % (self.passed_count, self.caught_count))
        self.soundness_label.setText(
            "当前声不足概率：" + _format_ratio_power(self.rounds_completed))

    # ------------------------------------------------------------------ 本轮 σ

    def _display_sigma(self):
        """页面上当前能给用户看的 σ：证明者自己的笔记，或线索核对公布的 σ。"""
        if self.round is None:
            return self.pending_sigma
        if self.round.answered:
            answer = self.round.answer
            return answer.sigma if answer is not None else None
        return self.round.sigma

    def _on_sigma_toggled(self, checked):
        self._sigma_expanded = bool(checked)
        self._refresh_sigma()

    def _refresh_sigma(self):
        sigma = self._display_sigma()
        if sigma is None:
            self.sigma_table_holder.setVisible(False)
            self.sigma_toggle.setEnabled(False)
            self.sigma_toggle.blockSignals(True)
            self.sigma_toggle.setChecked(False)
            self.sigma_toggle.blockSignals(False)
            self.sigma_toggle.setText("σ 对照表（暂不可看）")
        else:
            for index, label in enumerate(self.sigma_table_labels):
                label.setText("%d→%d" % (index + 1, sigma[index]))
            self.sigma_toggle.setEnabled(True)
            self.sigma_toggle.blockSignals(True)
            self.sigma_toggle.setChecked(self._sigma_expanded)
            self.sigma_toggle.blockSignals(False)
            self.sigma_toggle.setText(
                "收起 σ 对照表" if self._sigma_expanded else "展开 σ 对照表")
            self.sigma_table_holder.setVisible(self._sigma_expanded)

        if self.round is None:
            if self.pending_sigma is not None:
                self.sigma_label.setText(
                    "本轮 σ 已洗好（只在证明者手里）。接着点「撒盐并封箱」。")
            elif self._mode == "simulator":
                self.sigma_label.setText(
                    "模拟器不洗牌：它先押一个挑战，再按这个挑战造假着色。")
            else:
                self.sigma_label.setText(SIGMA_DEFAULT)
            return
        if not self.round.answered:
            if self._mode == "simulator":
                if sigma is None:
                    self.sigma_label.setText(
                        "模拟器没有 σ：它押的是单元挑战，只给那 9 格摆了一组假颜色。")
                else:
                    self.sigma_label.setText(
                        "模拟器押的是线索核对：它拿公开题面取了一个 σ，准备用 σ(线索) 填线索格。")
            else:
                self.sigma_label.setText(
                    "承诺已交给验证者；σ 留在证明者手里，抽到单元挑战时不会公布。")
            return
        answer = self.round.answer
        challenge = answer.challenge if answer is not None else ""
        if answer is not None and answer.sigma is not None:
            self.sigma_label.setText("已公布的 σ：" + zk.sigma_text(answer.sigma))
        elif challenge == zk.CLUE_CHALLENGE:
            self.sigma_label.setText("线索核对失败：没有可用的 σ 公布。")
        else:
            self.sigma_label.setText(
                "%s挑战不公布 σ；只打开了 %d 格。"
                % (zk.challenge_title(challenge),
                   len(zk.revealed_cells(challenge, self.round.clues))))

    # ------------------------------------------------------------------ 承诺网格 + 验证者出题台

    def _build_commitment_card(self):
        self.commitment_card = self.add_card(
            "③ 承诺区与验证者出题台（每格显示 SHA-256 承诺的前 8 位，悬停看完整哈希）")
        self.commitment_card.add(hint(
            "承诺 = SHA-256(域分隔 || 盐 || 字节(置换后的数字))，域分隔是 b\"sudoku-zk-v2\"。"
            "每格一个独立的 16 字节随机盐；提交时只公开 81 个指纹（哈希），盐和数字留在"
            "证明者手里。挑战要求打开哪些格，才显示哪些格。"))

        body = QHBoxLayout()
        body.setSpacing(SPACE["md"])

        left = QVBoxLayout()
        left.setSpacing(SPACE["sm"])
        self.commitment_holder = QWidget()
        self.commitment_grid = QGridLayout(self.commitment_holder)
        self.commitment_grid.setContentsMargins(0, 0, 0, 0)
        self.commitment_grid.setHorizontalSpacing(4)
        self.commitment_grid.setVerticalSpacing(4)
        for index in range(81):
            row, column = divmod(index, 9)
            cell = _CommitmentCell(index)
            cell.setObjectName("SudokuZkCommitmentCell")
            cell.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cell.setFixedHeight(34)
            cell.setMinimumWidth(0)
            cell.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            cell.clicked.connect(self._on_commitment_clicked)
            self.commitment_grid.addWidget(cell, row, column)
            self.commitment_cells.append(cell)
        left.addWidget(self.commitment_holder)

        self.commitment_hint = hint("")
        left.addWidget(self.commitment_hint)
        left_holder = QWidget()
        left_holder.setLayout(left)
        body.addWidget(left_holder, 1)

        panel = QWidget()
        panel.setObjectName("SudokuZkChallengePanel")
        panel.setMinimumWidth(250)
        panel.setMaximumWidth(318)
        panel.setStyleSheet(
            "QWidget#SudokuZkChallengePanel { background-color:%s; border:1px solid %s;"
            " border-radius:8px; }" % (C.surface_muted, C.border))
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(12, 10, 12, 12)
        panel_layout.setSpacing(6)

        self.challenge_panel_title = QLabel("验证者出题台（第 2 步）")
        self.challenge_panel_title.setStyleSheet(
            "color:%s; font-weight:700;" % VERIFIER_COLOR)
        panel_layout.addWidget(self.challenge_panel_title)

        self.unit_mode_hint = hint("点网格里任意一格，就挑战它所在的那一行（9 格）。")
        panel_layout.addWidget(self.unit_mode_hint)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(4)
        self.unit_mode_group = QButtonGroup(self)
        self.unit_mode_group.setExclusive(True)
        for key, label, _sentence in UNIT_MODES:
            button = _make_unit_mode_button(label)
            button.clicked.connect(lambda _checked=False, current=key: self._set_unit_mode(current))
            self.unit_mode_group.addButton(button)
            self.unit_mode_buttons[key] = button
            mode_row.addWidget(button, 1)
        self.unit_mode_buttons["row"].setChecked(True)
        mode_row_holder = QWidget()
        mode_row_holder.setLayout(mode_row)
        panel_layout.addWidget(mode_row_holder)

        self.clue_button = make_button(
            "线索核对（打开全部线索格）", "secondary", self._clue_challenge)
        self.clue_button.setToolTip(
            "第 28 种挑战：公布 σ，打开全部线索格，逐条核对 σ(线索)。")
        panel_layout.addWidget(self.clue_button)

        or_label = QLabel("—— 或者直接选 28 种挑战之一 ——")
        or_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        or_label.setWordWrap(True)
        or_label.setStyleSheet("color:%s;" % C.text_faint)
        panel_layout.addWidget(or_label)

        self.challenge_box = QComboBox()
        for challenge in zk.CHALLENGES:
            self.challenge_box.addItem(zk.challenge_label(challenge), challenge)
        self.challenge_box.setToolTip(
            "28 种挑战：1 种线索核对 + 9 行 + 9 列 + 9 宫。随机抽才符合协议；"
            "指定一个只是方便观察。")
        panel_layout.addWidget(self.challenge_box)

        self.selected_button = make_button("按所选挑战出题", "secondary", self._selected_challenge)
        self.selected_button.setToolTip(
            "用下拉框选中的挑战来出题（高亮所选格子，进入第 3 步开箱）。")
        panel_layout.addWidget(self.selected_button)

        self.random_button = _make_action_button(
            "随机抽一个挑战", self._random_challenge,
            "验证者从 28 种挑战里等概率抽 1 种：27 个单元之一，或线索核对。")
        panel_layout.addWidget(self.random_button)

        self.selected_challenge_label = QLabel("还没有出题：第 2 步轮到你当验证者。")
        self.selected_challenge_label.setWordWrap(True)
        self.selected_challenge_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self.selected_challenge_label.setStyleSheet(
            "color:%s; font-weight:600;" % VERIFIER_COLOR)
        panel_layout.addWidget(self.selected_challenge_label)
        panel_layout.addStretch(1)
        body.addWidget(panel)

        body_holder = QWidget()
        body_holder.setLayout(body)
        self.commitment_card.add(body_holder)

        self.commitment_card.add(hint(
            "悬停任一格可看第几行第几列和完整 64 位哈希。选「整行 / 整列 / 整宫」后，"
            "点网格任意一格出题，被选中的格子会立刻高亮；抽到行/列/宫只打开 9 格，"
            "抽到线索核对打开全部线索格。任何挑战都不会打开整盘，也不会公布完整答案。"))

    def _style_commitment_cell(self, cell, kind, font_size, bold=False):
        background, foreground, border, style = COMMIT_STYLES[kind]
        font = mono_font(font_size)
        font.setBold(bold)
        cell.setFont(font)
        cell.setStyleSheet(
            "background-color:%s; color:%s; border:1px %s %s; border-radius:4px;"
            " padding:0px;" % (background, foreground, style, border))

    def _exposed_indices(self):
        found = set()
        for _digit, indices in self._duplicates:
            found.update(indices)
        found.update(self._mismatch_cells)
        return found

    def _challenge_cells(self):
        if self.selected_challenge is None:
            return ()
        return zk.revealed_cells(self.selected_challenge, self.clues)

    def _refresh_commitments(self):
        chosen_cells = set(self._challenge_cells())
        exposed_cells = self._exposed_indices() if self._verified else set()
        picking = self.phase == "challenge" and self.round is not None
        for index, cell in enumerate(self.commitment_cells):
            row, column = divmod(index, 9)
            cell.setCursor(Qt.CursorShape.PointingHandCursor if picking
                           else Qt.CursorShape.ArrowCursor)
            if self.round is None:
                cell.setText("--------")
                self._style_commitment_cell(cell, "empty", 8)
                cell.setToolTip("第 %d 行第 %d 列尚未提交承诺。" % (row + 1, column + 1))
                continue
            full = self.round.commitments[index]
            value = None
            if self.round.answer is not None:
                value = self.round.answer.values[index]
            if value is not None:
                if index in exposed_cells:
                    self._style_commitment_cell(cell, "duplicate", 13, bold=True)
                    if index in self._mismatch_cells:
                        clue = self.round.clues[index]
                        sigma = self.round.answer.sigma
                        cell.setToolTip(
                            "第 %d 行第 %d 列\nSHA-256 承诺：%s\n已揭示的置换值：%d\n"
                            "线索核对抓到：线索是 %d，应公布 σ(%d)=%d，实际开出的是 %d。"
                            % (row + 1, column + 1, full, value, clue, clue,
                               sigma[clue - 1], value))
                    else:
                        cell.setToolTip(
                            "第 %d 行第 %d 列\nSHA-256 承诺：%s\n已揭示的置换值：%d\n"
                            "这个值在本轮挑战的 9 格里重复出现，被验证者抓到。"
                            % (row + 1, column + 1, full, value))
                else:
                    self._style_commitment_cell(cell, "revealed", 13, bold=True)
                    salt = self.round.answer.salts[index]
                    cell.setToolTip(
                        "第 %d 行第 %d 列\nSHA-256 承诺：%s\n已揭示的置换值：%d\n"
                        "本轮公开的盐：%s"
                        % (row + 1, column + 1, full, value,
                           salt.hex() if salt is not None else ""))
                cell.setText(str(value))
            elif picking:
                cell.setText(full[:8])
                self._style_commitment_cell(cell, "pickable", 8)
                cell.setToolTip(
                    "第 %d 行第 %d 列\nSHA-256 承诺：%s\n"
                    "现在轮到验证者出题：点这一格，会挑战它所在的整行 / 整列 / 整宫。"
                    % (row + 1, column + 1, full))
            elif index in chosen_cells and not self.round.answered:
                cell.setText(full[:8])
                self._style_commitment_cell(cell, "chosen", 8, bold=True)
                cell.setToolTip(
                    "第 %d 行第 %d 列\nSHA-256 承诺：%s\n已选中：%s，等待证明者开箱。"
                    % (row + 1, column + 1, full,
                       zk.challenge_title(self.selected_challenge)))
            elif self.round.answered:
                cell.setText(full[:8])
                self._style_commitment_cell(cell, "locked", 8)
                cell.setToolTip(
                    "第 %d 行第 %d 列\nSHA-256 承诺：%s\n本轮没有打开这一格，只显示前 8 位。"
                    % (row + 1, column + 1, full))
            else:
                cell.setText(full[:8])
                self._style_commitment_cell(cell, "hash", 8)
                cell.setToolTip(
                    "第 %d 行第 %d 列\nSHA-256 承诺：%s\n尚未打开，只显示前 8 位。"
                    % (row + 1, column + 1, full))

        if picking:
            self.commitment_hint.setText(
                "现在轮到验证者出题：先选「整行 / 整列 / 整宫」，再直接点上面网格的任意一格。"
                "可点的格子现在是青色虚线边框、鼠标是手形；选中的 9 格会变成青色实线高亮。")
        elif self.selected_challenge is not None and not self.round.answered:
            cells = len(self._challenge_cells())
            self.commitment_hint.setText(
                "已出题：%s → 高亮了 %d 格。现在轮到证明者点「按要求开箱」。"
                % (zk.challenge_title(self.selected_challenge), cells))
        elif self.round is not None and self.round.answered:
            self.commitment_hint.setText(
                "已开箱：显示值的是被打开的格子（共 %d 格），其余格子只有短指纹。"
                "悬停任一格可看完整 64 位哈希。" % sum(
                    1 for cell in self.commitment_cells if len(cell.text()) == 1))
        else:
            self.commitment_hint.setText(
                "还没有承诺。先完成第 1 步：证明者点「随机洗牌（生成 σ）」，再「撒盐并封箱」。")

    # ------------------------------------------------------------------ 开箱明细与验证结果

    def _build_evidence_card(self):
        self.evidence_card = self.add_card(
            "④ 开箱明细与验证结果（验证者逐格重算 SHA-256）")
        self.evidence_card.add(hint(
            "第 3 步证明者开箱后，这里逐格列出：哪一格、公布的置换值、盐、验证者用"
            "「值 + 盐」重算出来的 SHA-256（前 8 位），以及和已提交承诺比对的 ✓ / ✗。"
            "线索核对还会公布 σ，并逐条比对 σ(线索)。"))

        self.evidence_sigma_label = QLabel("")
        self.evidence_sigma_label.setWordWrap(True)
        self.evidence_sigma_label.setFont(mono_font(9))
        self.evidence_sigma_label.setStyleSheet(
            "color:%s; font-weight:600;" % C.text)
        self.evidence_sigma_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self.evidence_sigma_label.setVisible(False)
        self.evidence_card.add(self.evidence_sigma_label)

        self.evidence_view = QPlainTextEdit()
        self.evidence_view.setReadOnly(True)
        self.evidence_view.setFont(mono_font(9))
        self.evidence_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.evidence_view.setFixedHeight(190)
        self.evidence_view.setStyleSheet(
            "QPlainTextEdit { background-color:%s; color:%s; border:1px solid %s;"
            " border-radius:6px; padding:6px; }" % (C.surface_muted, C.text, C.border))
        self.evidence_card.add(self.evidence_view)

        self.verdict_label = QLabel("")
        self.verdict_label.setWordWrap(True)
        self.verdict_label.setTextFormat(Qt.TextFormat.RichText)
        self.verdict_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self.verdict_label.setStyleSheet(
            "background-color:%s; border:1px solid %s; border-radius:6px; padding:8px;"
            % (C.surface, C.border))
        self.verdict_label.setVisible(False)
        self.evidence_card.add(self.verdict_label)

        self.evidence_card.add(hint(
            "盐和哈希都只显示前 8 位；完整的承诺哈希可以回到网格上悬停查看。"
            "如果验证失败，红色 ✗ 会指出是哪一格、为什么。"))
        self.evidence_card.setVisible(False)

    def _refresh_evidence(self):
        opening = self.round.answer if self.round is not None else None
        if opening is None:
            self.evidence_card.setVisible(False)
            self.evidence_view.setPlainText("")
            self.evidence_sigma_label.setVisible(False)
            self.verdict_label.setText("")
            self.verdict_label.setVisible(False)
            return
        self.evidence_card.setVisible(True)
        self.evidence_view.setPlainText(self._evidence_text)
        lines = self._evidence_text.splitlines()
        self.evidence_view.setFixedHeight(max(70, min(310, 28 + 19 * max(1, len(lines)))))
        if opening.sigma is not None:
            self.evidence_sigma_label.setText(
                "已公布的 σ：" + zk.sigma_text(opening.sigma))
            self.evidence_sigma_label.setVisible(True)
        else:
            self.evidence_sigma_label.setText("")
            self.evidence_sigma_label.setVisible(False)
        if self._verified:
            self.verdict_label.setText(self._verdict_html())
            self.verdict_label.setVisible(True)
        else:
            self.verdict_label.setText("")
            self.verdict_label.setVisible(False)

    # ------------------------------------------------------------------ 原理解释

    def _build_explanation_card(self):
        self.explanation_card = self.add_card("⑤ 看懂原理（新手版）")
        self.explain_toggle = make_button("收起", "secondary", self._toggle_explanation)
        self.explain_toggle.setToolTip("把这段原理讲解折叠或展开。")
        self.explanation_card.add_header_widget(self.explain_toggle)
        self.explanation_holder = QWidget()
        holder_layout = QVBoxLayout(self.explanation_holder)
        holder_layout.setContentsMargins(0, 0, 0, 0)
        holder_layout.setSpacing(SPACE["sm"])
        paragraphs = (
            ("① 跟着做：一轮四步，你轮流当证明者和验证者",
             "顶部步骤条写着第几轮、第几步、现在轮到谁：证明者用紫色，验证者用青色，"
             "「你现在要做什么」那句话就是这一轮的手把手提示。第 1 步（证明者）：点"
             "「随机洗牌（生成 σ）」，展开 σ 的 1→? 对照表，再点「撒盐并封箱（生成 81 个承诺）」。"
             "第 2 步（验证者）：先选「整行 / 整列 / 整宫」，再直接点承诺网格里任意一格，"
             "被选中的 9 格会青色高亮；也可以点右侧「线索核对（打开全部线索格）」，或"
             "「随机抽一个挑战」。第 3 步（证明者）：点「按要求开箱」，下方逐格列出发出的值、"
             "盐和验证者重算 SHA-256 的结果（✓ 与已提交一致）；线索核对还会公布 σ，"
             "并逐条写出「线索 c → σ(c) = 开出的值 ✓」。第 4 步（验证者）：点「验证本轮」，"
             "检查项会逐条展开（哈希重算一致、9 个值互不相同；或线索逐条一致），"
             "最后给出本轮通过还是失败；失败会指出哪一格、为什么。一轮结束会提示 σ 和盐"
             "已经作废，下一轮必须重新洗牌。右上角还能切换诚实证明者、作弊证明者、模拟器，"
             "三种身份都按同样的四步走。", C.text_muted),
            ("② 提交承诺，到底交了什么东西？",
             "每轮证明者给 81 格各取一个新的随机盐（16 字节，像每格一把新钥匙）。"
             "再给每格的数字套上本轮随机置换 σ，变成另一个 1–9 的名字。"
             "最后算 SHA-256(域分隔 + 盐 + 这个名字)，得到一串 64 位十六进制指纹。"
             "81 个指纹就是这次「提交承诺」。公开的只有指纹；数字和盐留在证明者手里。"
             "可以想成把写着数字的纸锁进透明保险箱：箱子看得见，里面看不见；盐就是钥匙。"
             "之后交出钥匙和数字，谁都能重算指纹，确认是同一份。"
             "同一个数字换个盐，指纹就完全不同。", C.text_muted),
            ("③ 谁是证明者、谁是验证者？每轮挑战什么？",
             "证明者知道答案，负责洗牌、封箱和开箱回答。验证者只负责出题、重算和判定。"
             "每轮四步。第一步，证明者取新的 σ 和 81 个新盐，公开 81 个承诺。"
             "第二步，验证者从 28 种挑战里等概率抽 1 种：27 种是"
             "「某一整行、某一整列或某一整宫」，第 28 种是「线索核对」。"
             "第三步，证明者只能按抽到的这一种打开格子。"
             "抽到某个单元：只打开这 9 格。验证者重算承诺，再检查 9 个置换后的数字互不相同；"
             "σ 不公布。抽到线索核对：公布 σ，打开全部线索格（数量见题面）；"
             "验证者重算承诺，再检查每个值正好等于 σ(线索数字)。"
             "一轮只回答一次。回答完就丢掉本轮的盐和 σ，下轮全部重来。", C.text_muted),
            ("④ 为什么验证者学不到答案？",
             "抽到行、列或宫时，验证者只看到 9 个各不相同的数字。"
             "它们是答案经过随机 σ 换了名字后的样子。σ 没公布，而且每轮都重新洗牌。"
             "所以这 9 个名字对不上真正的数字；同样的两个格子，下轮打开时颜色又变了。"
             "抽到线索核对时，只看到本来就公开的线索，以及 σ 给它们换的名字。"
             "空格一个也没打开。这就像模拟器：它不知道答案，只拿公开题面。"
             "它先押验证者会抽哪个挑战（页面里「模拟器先押」的下拉框就是让它先猜），"
             "再按猜到的挑战造假着色。猜中单元，就在那个单元摆 9 个互不相同的随机颜色，"
             "其余格子随便写；猜中线索核对，就随便取个 σ 给线索编号。"
             "只要猜中，它交出的记录和诚实证明者一模一样；猜不中才会露馅。"
             "既然不看答案也能造出同样的记录，记录里就没有答案可学。"
             "严格说，这是「计算不可区分」，靠的是随机盐和 SHA-256 的隐藏性。", C.text_muted),
            ("⑤ 为什么作弊会被抓？概率是多少？",
             "如果 27 个单元挑战对同一份承诺全都能答对，每行、每列、每宫就都是 1–9 各一次，"
             "整盘是一个合法数独。若「线索核对」也能答对，把 σ 反回去，题目的线索全部对上，"
             "那就是这道题的解。所以不知道答案的人，同一份承诺最多答对 28 种挑战里的 27 种。"
             "验证者等概率抽签：单轮被抓至少 1/28，蒙混过关至多 27/28。"
             "每轮都换新承诺时，k 轮全过的概率至多 (27/28)^k，至少被抓 1 − (27/28)^k。"
             "本页的作弊证明者用的是另一张合法数独（把答案里的 1 和 2 对调）："
             "27 个单元挑战都能过，只有线索核对抓它。它每轮恰好蒙混 27/28。"
             "跟着四步做一遍就能看到：它的每格哈希都能对上，可线索核对那一步会指出"
             "哪一条线索的 σ(线索) 和开出的值对不上。", C.text_muted),
            ("⑥ 它和加密有什么不同？",
             "加密用密钥把内容藏起来，有钥匙的人能还原。零知识证明不把答案加密，"
             "也不给你能解开的钥匙。它只公开指纹，和每次抽查到的那几格。"
             "谁拿到公开记录都能验证，但没人能从记录里「解密」出完整答案。"
             "盐不是密钥。σ 也不是解密钥匙：抽到单元时它根本不公布，而且每轮都换。"
             "SHA-256 在这里是承诺，不是加密。", C.text_muted),
            ("⑦ 教学边界：严格零知识也有前提",
             "本页采用 Gradwohl、Naor、Pinkas、Rothblum 的 28 挑战数独协议"
             "（Cryptographic and Physical Zero-Knowledge Proof Systems for Solutions "
             "of Sudoku Puzzles）。它是计算意义上的严格零知识：存在不掌握答案的高效模拟器，"
             "能生成与真实交互不可区分的记录。它也有可靠性：不会解题的人单轮最多蒙混 "
             "27/28，k 轮最多 (27/28)^k。前提有四条。第一，承诺藏得住：每格用本轮新的 "
             "16 字节随机盐，不重复。第二，承诺绑得住（绑定性）：依赖 SHA-256 的抗碰撞与"
             "第二原像，交了承诺就不能换数字。第三，每轮 σ 和 81 个盐都重新随机，"
             "验证者的挑战独立、均匀。第四，同一份承诺只能回答一次，回答后立刻丢掉"
             "未公开的盐和值。"
             "只要违反一条，比如重复用盐、提前知道挑战、同一份承诺答两次，零知识或可靠性"
             "就可能失效。旧版「挑战 A 打开全盘、挑战 B 核对线索」会泄露答案，已经删除。"
             "这里的哈希承诺没有做常数时间等工程防护，也不是抗量子的形式化证明。"
             "不要拿来用于真实身份认证。", C.warning),
        )
        for heading, body, color in paragraphs:
            label = QLabel()
            label.setTextFormat(Qt.TextFormat.RichText)
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            label.setText(
                '<span style="font-weight:600; color:%s;">%s</span><br>'
                '<span style="color:%s;">%s</span>'
                % (C.text, html.escape(heading), color, html.escape(body)))
            self.explanation_labels.append(label)
            self.explanation_plain += heading + "\n" + body + "\n"
            holder_layout.addWidget(label)
        self.explanation_card.add(self.explanation_holder)

    def _toggle_explanation(self):
        self.explanation_visible = not self.explanation_visible
        self.explanation_holder.setVisible(self.explanation_visible)
        self.explain_toggle.setText("收起" if self.explanation_visible else "展开")
