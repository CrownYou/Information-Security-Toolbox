# -*- coding: utf-8 -*-
"""数独零知识证明的教学协议（纯逻辑，不 import Qt）。

协议按 Gradwohl、Naor、Pinkas、Rothblum 的 28 挑战数独协议实现。一轮分三步：

1. 证明者取本轮全新的随机置换 σ（1–9 的排列）和 81 个逐格独立的随机盐，
   对每个格子提交 SHA-256(DOMAIN || salt || bytes(σ(数字)))。线索格也一样，
   提交的是 σ(线索数字)。
2. 验证者从 28 种挑战里等概率抽一种：27 个单元（9 行、9 列、9 宫）之一，
   或者「线索核对」。
3. 抽到单元就只打开那 9 格：验证者重算承诺，并检查 9 个 σ 值互不相同；
   σ 不公布。抽到线索核对就公布 σ 并打开全部线索格：验证者检查承诺，
   并检查公布的值等于 σ(线索)。

同一份承诺只能回答一次；回答后本轮私下的 σ、盐和 81 个置换值立即从 Round
上移除（只是丢掉引用，Python 不保证内存清零）。若 28 种挑战对同一份承诺都
能通过，那么 27 个单元挑战说明整盘是合法数独，线索核对说明它符合题面；
把 σ 逆回去就是一个解。所以不会解题的人最多答对 27 种挑战，单轮声不足至多
27/28，k 轮至多 (27/28)^k。

零知识是计算意义的：模拟器不知道解，只拿公开的题面。它先猜验证者会抽哪一
个挑战，再按这个挑战造一份能通过它的承诺（见 simulate_for 的文档）。猜中时
它造出的记录与真实交互在计算上不可区分；猜不中重来即可。因此验证者从记录
里学不到答案。前提是 SHA-256 承诺的计算隐藏与绑定性、每轮新鲜随机、挑战
独立均匀、同一份承诺只回答一次。
"""
import hashlib
import secrets
from dataclasses import dataclass
from typing import Optional, Tuple

DOMAIN = b"sudoku-zk-v2"
SALT_BYTES = 16
DIGITS = tuple(range(1, 10))
CLUE_CHALLENGE = "clue"


@dataclass(frozen=True)
class Puzzle:
    """一道内置谜题：number 从 1 开始，level 是难度标签。"""

    number: int
    level: str
    clues: Tuple[Tuple[int, ...], ...]
    solution: Tuple[Tuple[int, ...], ...]

    @property
    def clue_count(self):
        return sum(1 for row in self.clues for value in row if value)

    @property
    def blank_count(self):
        return 81 - self.clue_count

    @property
    def flat_clues(self):
        return tuple(value for row in self.clues for value in row)

    @property
    def flat_solution(self):
        return tuple(value for row in self.solution for value in row)


# 四道题各有唯一解（内置回溯求解器 count_solutions 核对过）。第一、三、四道
# 用固定种子生成：先随机生成完整解，再逐格挖洞，每挖一格都重数一次解，只保留
# 仍然唯一的挖法；线索越多越容易。第二道是流传很广的经典 30 线索谜题。
PUZZLES = (
    Puzzle(
        1, "入门",
        (
            (0, 0, 0, 0, 4, 9, 2, 0, 1),
            (0, 6, 0, 0, 0, 0, 3, 0, 9),
            (1, 0, 0, 0, 0, 0, 0, 6, 0),
            (0, 0, 9, 0, 6, 8, 0, 0, 5),
            (0, 3, 8, 0, 0, 0, 7, 4, 0),
            (6, 7, 0, 0, 3, 0, 0, 8, 0),
            (9, 4, 0, 1, 7, 3, 0, 0, 8),
            (0, 1, 2, 4, 0, 0, 0, 0, 7),
            (0, 0, 6, 0, 5, 2, 0, 1, 3),
        ),
        (
            (8, 5, 3, 6, 4, 9, 2, 7, 1),
            (2, 6, 4, 8, 1, 7, 3, 5, 9),
            (1, 9, 7, 3, 2, 5, 8, 6, 4),
            (4, 2, 9, 7, 6, 8, 1, 3, 5),
            (5, 3, 8, 2, 9, 1, 7, 4, 6),
            (6, 7, 1, 5, 3, 4, 9, 8, 2),
            (9, 4, 5, 1, 7, 3, 6, 2, 8),
            (3, 1, 2, 4, 8, 6, 5, 9, 7),
            (7, 8, 6, 9, 5, 2, 4, 1, 3),
        ),
    ),
    Puzzle(
        2, "简单",
        (
            (5, 3, 0, 0, 7, 0, 0, 0, 0),
            (6, 0, 0, 1, 9, 5, 0, 0, 0),
            (0, 9, 8, 0, 0, 0, 0, 6, 0),
            (8, 0, 0, 0, 6, 0, 0, 0, 3),
            (4, 0, 0, 8, 0, 3, 0, 0, 1),
            (7, 0, 0, 0, 2, 0, 0, 0, 6),
            (0, 6, 0, 0, 0, 0, 2, 8, 0),
            (0, 0, 0, 4, 1, 9, 0, 0, 5),
            (0, 0, 0, 0, 8, 0, 0, 7, 9),
        ),
        (
            (5, 3, 4, 6, 7, 8, 9, 1, 2),
            (6, 7, 2, 1, 9, 5, 3, 4, 8),
            (1, 9, 8, 3, 4, 2, 5, 6, 7),
            (8, 5, 9, 7, 6, 1, 4, 2, 3),
            (4, 2, 6, 8, 5, 3, 7, 9, 1),
            (7, 1, 3, 9, 2, 4, 8, 5, 6),
            (9, 6, 1, 5, 3, 7, 2, 8, 4),
            (2, 8, 7, 4, 1, 9, 6, 3, 5),
            (3, 4, 5, 2, 8, 6, 1, 7, 9),
        ),
    ),
    Puzzle(
        3, "中等",
        (
            (1, 0, 0, 0, 6, 0, 3, 0, 0),
            (0, 0, 0, 0, 8, 0, 0, 5, 2),
            (7, 0, 0, 0, 5, 9, 0, 0, 8),
            (0, 0, 4, 6, 0, 0, 0, 0, 1),
            (2, 0, 0, 0, 0, 0, 0, 9, 0),
            (0, 0, 5, 2, 0, 3, 0, 0, 0),
            (5, 0, 0, 0, 0, 7, 8, 0, 0),
            (8, 0, 9, 0, 3, 0, 6, 0, 7),
            (0, 0, 3, 0, 0, 0, 0, 0, 0),
        ),
        (
            (1, 5, 8, 4, 6, 2, 3, 7, 9),
            (3, 9, 6, 7, 8, 1, 4, 5, 2),
            (7, 4, 2, 3, 5, 9, 1, 6, 8),
            (9, 8, 4, 6, 7, 5, 2, 3, 1),
            (2, 3, 7, 1, 4, 8, 5, 9, 6),
            (6, 1, 5, 2, 9, 3, 7, 8, 4),
            (5, 6, 1, 9, 2, 7, 8, 4, 3),
            (8, 2, 9, 5, 3, 4, 6, 1, 7),
            (4, 7, 3, 8, 1, 6, 9, 2, 5),
        ),
    ),
    Puzzle(
        4, "困难",
        (
            (1, 0, 8, 0, 0, 0, 0, 0, 9),
            (9, 0, 0, 0, 0, 4, 0, 2, 0),
            (0, 7, 0, 0, 6, 1, 0, 0, 0),
            (5, 4, 0, 0, 8, 3, 0, 0, 0),
            (0, 0, 0, 0, 0, 0, 1, 0, 0),
            (0, 0, 0, 0, 0, 0, 8, 7, 5),
            (0, 6, 0, 0, 0, 0, 0, 0, 0),
            (0, 0, 7, 6, 0, 2, 0, 0, 0),
            (0, 0, 5, 0, 0, 0, 4, 8, 0),
        ),
        (
            (1, 3, 8, 2, 7, 5, 6, 4, 9),
            (9, 5, 6, 8, 3, 4, 7, 2, 1),
            (4, 7, 2, 9, 6, 1, 3, 5, 8),
            (5, 4, 1, 7, 8, 3, 9, 6, 2),
            (7, 8, 9, 5, 2, 6, 1, 3, 4),
            (6, 2, 3, 4, 1, 9, 8, 7, 5),
            (3, 6, 4, 1, 5, 8, 2, 9, 7),
            (8, 9, 7, 6, 4, 2, 5, 1, 3),
            (2, 1, 5, 3, 9, 7, 4, 8, 6),
        ),
    ),
)

# 默认题（页面里由 Puzzle 驱动，不依赖这三个别名）。
PUZZLE = PUZZLES[0].clues
SOLUTION = PUZZLES[0].solution
CLUE_COUNT = PUZZLES[0].clue_count


def swap_digits(board, first, second):
    """把盘面里所有的 first 与 second 对调，返回新的 9×9 元组。"""
    if first not in DIGITS or second not in DIGITS or first == second:
        raise ValueError("要互换的两个数字必须是 1–9 里不同的数字。")
    mapping = {first: second, second: first}
    return tuple(tuple(mapping.get(value, value) for value in row) for row in board)


def swap_cells(board, one, two):
    """只对调两个格子的值，返回新的 9×9 元组（不会修补行、列、宫）。"""
    grid = [list(row) for row in board]
    (row_a, col_a), (row_b, col_b) = one, two
    grid[row_a][col_a], grid[row_b][col_b] = grid[row_b][col_b], grid[row_a][col_a]
    return tuple(tuple(row) for row in grid)


def _flatten_full(board, name="盘面"):
    if not isinstance(board, (list, tuple)) or len(board) != 9:
        raise ValueError("%s必须是 9×9 的二维序列。" % name)
    flat = []
    for row_index, row in enumerate(board):
        if not isinstance(row, (list, tuple)) or len(row) != 9:
            raise ValueError("%s第 %d 行必须正好有 9 格。" % (name, row_index + 1))
        for column_index, value in enumerate(row):
            if (isinstance(value, bool) or not isinstance(value, int)
                    or value < 1 or value > 9):
                raise ValueError("%s第 %d 行第 %d 列必须是 1–9 的整数。"
                                 % (name, row_index + 1, column_index + 1))
            flat.append(value)
    return tuple(flat)


def _flatten_clues(clues):
    """线索可以是 9×9 的二维序列，也可以是摊平的 81 个 0–9 整数。"""
    if not isinstance(clues, (list, tuple)):
        raise ValueError("线索必须是 9×9 的二维序列，或 81 个 0–9 的整数。")
    if len(clues) == 81 and all(isinstance(value, int) and not isinstance(value, bool)
                                for value in clues):
        flat = []
        for index, value in enumerate(clues):
            if value < 0 or value > 9:
                raise ValueError("线索第 %d 行第 %d 列必须是 0–9 的整数（0 表示空格）。"
                                 % (index // 9 + 1, index % 9 + 1))
            flat.append(value)
    else:
        if len(clues) != 9:
            raise ValueError("线索必须是 9×9 的二维序列，或 81 个 0–9 的整数。")
        flat = []
        for row_index, row in enumerate(clues):
            if not isinstance(row, (list, tuple)) or len(row) != 9:
                raise ValueError("线索第 %d 行必须正好有 9 格。" % (row_index + 1))
            for column_index, value in enumerate(row):
                if (isinstance(value, bool) or not isinstance(value, int)
                        or value < 0 or value > 9):
                    raise ValueError("线索第 %d 行第 %d 列必须是 0–9 的整数（0 表示空格）。"
                                     % (row_index + 1, column_index + 1))
                flat.append(value)
    if not any(flat):
        raise ValueError("线索盘面至少要有一个已知数字，否则没有可核对的线索。")
    return tuple(flat)


def _check_units(values):
    """检查 81 个 1–9 的行、列、宫；返回 (是否合法, 具体原因)。"""
    units = []
    for row in range(9):
        units.append(("第 %d 行" % (row + 1), values[row * 9:(row + 1) * 9]))
    for column in range(9):
        units.append(("第 %d 列" % (column + 1),
                      tuple(values[row * 9 + column] for row in range(9))))
    for box_row in range(3):
        for box_column in range(3):
            cells = []
            for row in range(box_row * 3, box_row * 3 + 3):
                for column in range(box_column * 3, box_column * 3 + 3):
                    cells.append(values[row * 9 + column])
            units.append(("第 %d 宫（第 %d–%d 行、第 %d–%d 列）"
                          % (box_row * 3 + box_column + 1,
                             box_row * 3 + 1, box_row * 3 + 3,
                             box_column * 3 + 1, box_column * 3 + 3),
                          tuple(cells)))
    for label, unit in units:
        counts = [unit.count(digit) for digit in DIGITS]
        if all(count == 1 for count in counts):
            continue
        parts = []
        for digit, count in zip(DIGITS, counts):
            if count > 1:
                parts.append("数字 %d 出现了 %d 次" % (digit, count))
        for digit, count in zip(DIGITS, counts):
            if count == 0:
                parts.append("缺少数字 %d" % digit)
        return False, "%s不合法：%s。" % (label, "，".join(parts))
    return True, "每行、每列、每宫都恰好包含 1–9。"


def validate_solution(board):
    """校验完整盘面是否合法；返回 (是否合法, 具体原因)。"""
    try:
        values = _flatten_full(board, "候选解")
    except ValueError as exc:
        return False, str(exc)
    return _check_units(values)


def is_valid_solution(board):
    """完整盘面是不是合法数独解（每行、每列、每宫 1..9 各一次）。"""
    return validate_solution(board)[0]


def count_solutions(board, limit=2):
    """数一数这个带空格的盘面有多少个解，最多数到 limit 个（用来核对唯一解）。"""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("limit 必须是正整数。")
    try:
        flat = list(_flatten_clues(board))
    except ValueError:
        return 0
    rows = [0] * 9
    columns = [0] * 9
    boxes = [0] * 9
    for index, value in enumerate(flat):
        if not value:
            continue
        bit = 1 << value
        row, column = divmod(index, 9)
        box = (row // 3) * 3 + column // 3
        if rows[row] & bit or columns[column] & bit or boxes[box] & bit:
            return 0
        rows[row] |= bit
        columns[column] |= bit
        boxes[box] |= bit

    found = [0]

    def search():
        if found[0] >= limit:
            return
        best_index = -1
        best_mask = 0
        best_count = 10
        for index, value in enumerate(flat):
            if value:
                continue
            row, column = divmod(index, 9)
            mask = 0x3FE & ~(rows[row] | columns[column]
                             | boxes[(row // 3) * 3 + column // 3])
            count = bin(mask).count("1")
            if count == 0:
                return
            if count < best_count:
                best_count = count
                best_index = index
                best_mask = mask
                if count == 1:
                    break
        if best_index < 0:
            found[0] += 1
            return
        row, column = divmod(best_index, 9)
        box = (row // 3) * 3 + column // 3
        mask = best_mask
        while mask and found[0] < limit:
            bit = mask & -mask
            mask -= bit
            digit = bit.bit_length() - 1
            flat[best_index] = digit
            rows[row] |= bit
            columns[column] |= bit
            boxes[box] |= bit
            search()
            flat[best_index] = 0
            rows[row] ^= bit
            columns[column] ^= bit
            boxes[box] ^= bit

    search()
    return found[0]


def commit(value, salt):
    """计算一格承诺：SHA-256(域分隔 || 盐 || 单个字节的值) 的小写十六进制。"""
    if isinstance(value, bool) or not isinstance(value, int) or value not in DIGITS:
        raise ValueError("承诺的值必须是 1–9 的整数。")
    if not isinstance(salt, (bytes, bytearray)) or len(salt) < SALT_BYTES:
        raise ValueError("盐必须是至少 %d 字节的 bytes。" % SALT_BYTES)
    return hashlib.sha256(DOMAIN + bytes(salt) + bytes([value])).hexdigest()


def random_permutation(rng=None):
    """随机生成 σ（9 元组，σ[d-1] 是数字 d 的像）；默认用 secrets。"""
    rng = rng or secrets.SystemRandom()
    values = list(DIGITS)
    rng.shuffle(values)
    return tuple(values)


def _check_sigma(sigma):
    if not isinstance(sigma, (list, tuple)) or len(sigma) != 9:
        raise ValueError("σ 必须是 1–9 这 9 个数字的排列。")
    clean = []
    for value in sigma:
        if isinstance(value, bool) or not isinstance(value, int) or value not in DIGITS:
            raise ValueError("σ 的每一项都必须是 1–9 的整数。")
        clean.append(value)
    if sorted(clean) != list(DIGITS):
        raise ValueError("σ 必须是 1–9 的排列，每个数字恰好出现一次。")
    return tuple(clean)


def random_salts(rng=None):
    """为 81 格各生成一个独立的 16 字节随机盐。"""
    rng = rng or secrets.SystemRandom()
    return tuple(rng.randbytes(SALT_BYTES) for _ in range(81))


def _check_salts(salts):
    if not isinstance(salts, (list, tuple)) or len(salts) != 81:
        raise ValueError("每轮必须有 81 个盐（每格一个）。")
    clean = []
    for index, salt in enumerate(salts):
        if not isinstance(salt, (bytes, bytearray)) or len(salt) < SALT_BYTES:
            raise ValueError("第 %d 行第 %d 列的盐必须是至少 %d 字节的 bytes。"
                             % (index // 9 + 1, index % 9 + 1, SALT_BYTES))
        clean.append(bytes(salt))
    return tuple(clean)


# ---------------------------------------------------------------- 28 种挑战

@dataclass(frozen=True)
class Unit:
    """一个单元：整行、整列或整宫，共 9 格。"""

    key: str
    title: str
    cells: Tuple[int, ...]


def _build_units():
    units = []
    for row in range(9):
        units.append(Unit("row-%d" % row, "第 %d 行" % (row + 1),
                          tuple(row * 9 + column for column in range(9))))
    for column in range(9):
        units.append(Unit("col-%d" % column, "第 %d 列" % (column + 1),
                          tuple(row * 9 + column for row in range(9))))
    for box in range(9):
        row0, column0 = divmod(box, 3)
        row0 *= 3
        column0 *= 3
        units.append(Unit(
            "box-%d" % box, "第 %d 宫" % (box + 1),
            tuple(row * 9 + column
                  for row in range(row0, row0 + 3)
                  for column in range(column0, column0 + 3))))
    return tuple(units)


UNITS = _build_units()
UNITS_BY_KEY = {unit.key: unit for unit in UNITS}
CHALLENGES = (CLUE_CHALLENGE,) + tuple(unit.key for unit in UNITS)
CHALLENGE_COUNT = len(CHALLENGES)


def _check_challenge(challenge):
    """校验挑战名；线索核对返回 None，单元挑战返回 Unit。"""
    if challenge == CLUE_CHALLENGE:
        return None
    unit = UNITS_BY_KEY.get(challenge)
    if unit is None:
        raise ValueError("未知挑战：%r（应为 clue，或 row-0…row-8、col-0…col-8、"
                         "box-0…box-8）。" % (challenge,))
    return unit


def challenge_title(challenge):
    """挑战的短名字：「线索核对」或「第 1 行」等。"""
    unit = _check_challenge(challenge)
    return "线索核对" if unit is None else unit.title


def challenge_label(challenge):
    """给下拉框用的一句完整说明。"""
    unit = _check_challenge(challenge)
    if unit is None:
        return "线索核对：公布 σ，打开全部线索格"
    return "%s：只打开这 9 格" % unit.title


def revealed_cells(challenge, clues):
    """这个挑战会要求打开哪些格（线索核对：全部线索格；单元：该单元 9 格）。"""
    clue_values = _flatten_clues(clues)
    unit = _check_challenge(challenge)
    if unit is None:
        return tuple(index for index, clue in enumerate(clue_values) if clue)
    return unit.cells


def random_challenge(rng=None):
    """验证者等概率抽一个挑战，共 28 种。"""
    rng = rng or secrets.SystemRandom()
    return CHALLENGES[rng.randrange(CHALLENGE_COUNT)]


# ---------------------------------------------------------------- 承诺与轮次

@dataclass(frozen=True)
class Opening:
    """回答一个挑战：只给被要求打开的格子的值和盐。

    `sigma` 只在「线索核对」里公布；行/列/宫挑战不公布 σ。
    `values` / `salts` 是 81 元组，未要求打开的格子是 None。
    """

    challenge: str
    sigma: Optional[Tuple[int, ...]]
    values: Tuple[Optional[int], ...]
    salts: Tuple[Optional[bytes], ...]


@dataclass
class Round:
    """一轮承诺与证明者的私密材料。

    `values` 是 81 个被承诺的置换值（σ(solution)），`salts` 是 81 个盐。
    回答过挑战或被取消后，`sigma` / `values` / `salts` 会被丢掉（置 None），
    只留下公开的 `commitments` 和本轮真正公开的 `answer`。
    `guessed_challenge` 只有模拟器造出来的轮次才有值。
    """

    commitments: Tuple[str, ...]
    clues: Tuple[int, ...]
    sigma: Optional[Tuple[int, ...]]
    values: Optional[Tuple[Optional[int], ...]]
    salts: Optional[Tuple[Optional[bytes], ...]]
    guessed_challenge: Optional[str] = None
    answered: bool = False
    challenge: str = ""
    answer: Optional[Opening] = None


def new_round(solution, clues, sigma, salts):
    """按给定的解、σ 和盐创建一轮承诺（不校验解是否合法、是否符合线索）。

    这样作弊者也能先承诺一份错误着色，交给后面的验证去抓。
    """
    solution_values = _flatten_full(solution)
    clue_values = _flatten_clues(clues)
    sigma_values = _check_sigma(sigma)
    salt_values = _check_salts(salts)
    values = tuple(sigma_values[value - 1] for value in solution_values)
    commitments = tuple(commit(values[index], salt_values[index])
                        for index in range(81))
    return Round(commitments=commitments, clues=clue_values, sigma=sigma_values,
                 values=values, salts=salt_values)


def random_round(solution=SOLUTION, clues=PUZZLE, rng=None):
    """用新的随机 σ 和 81 个新盐，为给定解与题面创建一轮承诺。"""
    return new_round(solution, clues, random_permutation(rng), random_salts(rng))


def simulate_for(clues, challenge, rng=None):
    """零知识模拟器的一个分支：不知道解，只拿公开题面，造一份能过指定挑战的承诺。

    - 猜中单元（行/列/宫）：该单元 9 格填 1–9 的一个随机排列，其余 72 格随便
      填 1；σ 不公布（Round.sigma 为 None）。
    - 猜中线索核对：随机取 σ，线索格填 σ(线索)，其余格随便填 1；σ 会公布。

    每格都用新的独立随机盐，81 个承诺照常计算。真抽中所猜的挑战时，它会和
    诚实证明者一样通过；抽到别的挑战时通常会被抓。这正说明模拟器只要“猜中”
    就能伪造出同样格式的记录，而不用知道答案。
    """
    clue_values = _flatten_clues(clues)
    unit = _check_challenge(challenge)
    rng = rng or secrets.SystemRandom()
    salt_values = random_salts(rng)
    if unit is None:
        sigma = random_permutation(rng)
        values = tuple(sigma[clue - 1] if clue else 1 for clue in clue_values)
    else:
        sigma = None
        colors = random_permutation(rng)
        grid = [1] * 81
        for cell, color in zip(unit.cells, colors):
            grid[cell] = color
        values = tuple(grid)
    commitments = tuple(commit(values[index], salt_values[index])
                        for index in range(81))
    return Round(commitments=commitments, clues=clue_values, sigma=sigma,
                 values=values, salts=salt_values, guessed_challenge=challenge)


def simulate(clues=PUZZLE, rng=None):
    """完整模拟器：先均匀猜一个挑战，再用 simulate_for 造对应的承诺。"""
    return simulate_for(clues, random_challenge(rng), rng)


def _wipe_private(round):
    """丢掉本轮的 σ、盐和 81 个置换值（只是释放引用，不是内存清零）。"""
    round.sigma = None
    round.values = None
    round.salts = None


def _answer_again(round):
    if not round.answered:
        return None
    if not round.challenge:
        return (False, "本轮承诺已经作废，不能再回答；请开始新一轮重新提交承诺。")
    return (False, "本轮承诺已经回答过挑战 %s，一轮只能回答一个挑战；"
                   "请开始新一轮重新提交承诺。" % round.challenge)


def cancel_round(round):
    """作废一轮：不能再回答，并丢掉尚未公开的 σ、盐和置换值。"""
    round.answered = True
    round.challenge = ""
    round.answer = None
    _wipe_private(round)
    return round


def _cell_name(index):
    return "第 %d 行第 %d 列" % (index // 9 + 1, index % 9 + 1)


def _make_opening(round, challenge):
    cells = set(revealed_cells(challenge, round.clues))
    values = round.values
    salts = round.salts
    if values is None or salts is None:
        raise ValueError("本轮的私密材料已清空，无法再回答挑战。")
    opened_values = tuple(values[index] if index in cells else None
                          for index in range(81))
    opened_salts = tuple(salts[index] if index in cells else None
                         for index in range(81))
    sigma = None
    if challenge == CLUE_CHALLENGE and round.sigma is not None:
        sigma = tuple(round.sigma)
    return Opening(challenge=challenge, sigma=sigma,
                   values=opened_values, salts=opened_salts)


def verify(commitments, clues, opening):
    """验证一个挑战的回答，返回 (通过与否, 具体原因)。不修改任何输入。"""
    if not isinstance(opening, Opening):
        return False, "回答格式不对。"
    try:
        unit = _check_challenge(opening.challenge)
    except ValueError as exc:
        return False, str(exc)
    if not isinstance(commitments, (list, tuple)) or len(commitments) != 81:
        return False, "承诺必须有 81 个。"
    try:
        clue_values = _flatten_clues(clues)
    except ValueError as exc:
        return False, "线索无效：%s" % exc
    if (not isinstance(opening.values, (list, tuple))
            or not isinstance(opening.salts, (list, tuple))
            or len(opening.values) != 81 or len(opening.salts) != 81):
        return False, "回答的长度不对：需要 81 个值和 81 个盐。"

    if unit is None:
        if opening.sigma is None:
            return False, "线索核对必须公布 σ（1–9 的置换表），这次回答里没有。"
        try:
            sigma = _check_sigma(opening.sigma)
        except ValueError as exc:
            return False, "公布的 σ 无效：%s" % exc
        clue_count = 0
        for index, clue in enumerate(clue_values):
            if not clue:
                continue
            clue_count += 1
            value = opening.values[index]
            salt = opening.salts[index]
            if value is None or salt is None:
                return False, ("线索格（%s）没有同时公布值与盐，无法核对承诺。"
                               % _cell_name(index))
            try:
                expected = commit(value, salt)
            except ValueError as exc:
                return False, ("线索格（%s）的打开无效：%s"
                               % (_cell_name(index), exc))
            if expected != commitments[index]:
                return False, ("线索格（%s）的承诺不匹配：公布的值与盐重新哈希后"
                               "不等于原承诺。" % _cell_name(index))
            wanted = sigma[clue - 1]
            if value != wanted:
                return False, ("线索格（%s）与线索不一致：线索是 %d，应公布 "
                               "σ(%d)=%d，实际公布的是 %d。"
                               % (_cell_name(index), clue, clue, wanted, value))
        return True, ("线索核对通过：%d 个线索格全部等于 σ(线索)，承诺都匹配；"
                      "σ 与这 %d 个线索格已公布，其余 %d 格没有打开。"
                      % (clue_count, clue_count, 81 - clue_count))

    opened = []
    for index in unit.cells:
        value = opening.values[index]
        salt = opening.salts[index]
        if value is None or salt is None:
            return False, ("%s的%s没有打开：只给了承诺哈希，没有可核对的值和盐。"
                           % (unit.title, _cell_name(index)))
        try:
            expected = commit(value, salt)
        except ValueError as exc:
            return False, ("%s的%s打开无效：%s"
                           % (unit.title, _cell_name(index), exc))
        if expected != commitments[index]:
            return False, ("%s的%s承诺不匹配：公布的盐和值重新算出的 SHA-256 "
                           "不等于原承诺。" % (unit.title, _cell_name(index)))
        opened.append(value)
    if len(set(opened)) != 9:
        repeated = [digit for digit in DIGITS if opened.count(digit) > 1]
        return False, ("%s不合法：打开的 9 个置换值不是 1–9 各一次，"
                       "重复的数字有 %s。"
                       % (unit.title, "、".join(str(digit) for digit in repeated)))
    return True, ("%s通过：9 个承诺都匹配，且 9 个置换后的数字互不相同"
                  "（正好是 1–9 各一次）。σ 没有公布，其余 72 格也没有打开。"
                  % unit.title)


def answer(round, challenge):
    """回答一个挑战，返回 (通过与否, 具体原因)。

    一轮无论结果如何都只能用一次；回答后本轮的 σ、盐、置换值立即被丢掉，
    只留下承诺和这次真正公开的回答。
    """
    again = _answer_again(round)
    if again is not None:
        return again
    _check_challenge(challenge)
    opening = _make_opening(round, challenge)
    round.answered = True
    round.challenge = challenge
    round.answer = opening
    _wipe_private(round)
    return verify(round.commitments, round.clues, opening)


def run_rounds(solution, clues, rounds=1, rng=None):
    """诚实证明者连续跑 rounds 轮：每轮新 σ、新盐，验证者独立随机抽一个挑战。

    返回 ((挑战, 是否通过, 原因), ...)。它把 random_round、random_challenge、
    answer 串起来，方便演示 k 轮与 (27/28)^k；每一轮都重新承诺，不复用旧轮。
    rng 仅供测试复现，默认用 secrets 取随机数。
    """
    if isinstance(rounds, bool) or not isinstance(rounds, int) or rounds < 0:
        raise ValueError("轮数必须是非负整数。")
    transcript = []
    for _ in range(rounds):
        round_ = random_round(solution, clues, rng)
        challenge = random_challenge(rng)
        ok, reason = answer(round_, challenge)
        transcript.append((challenge, ok, reason))
    return tuple(transcript)


def cheating_success_probability(rounds):
    """k 轮独立抽签后作弊者仍蒙混过关的概率上界：(27/28)^k。"""
    if isinstance(rounds, bool) or not isinstance(rounds, int) or rounds < 0:
        raise ValueError("轮数必须是非负整数。")
    return ((CHALLENGE_COUNT - 1) / CHALLENGE_COUNT) ** rounds


def soundness_error(rounds):
    """可靠性误差（声不足概率）：重复 k 轮后的蒙混过关概率上界 (27/28)^k。"""
    return cheating_success_probability(rounds)


def sigma_text(sigma):
    """把 σ 写成「1→… 2→…」的一行文字，供页面显示。"""
    clean = _check_sigma(sigma)
    return "  ".join("%d→%d" % (digit, clean[digit - 1]) for digit in DIGITS)
