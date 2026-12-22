# -*- coding: utf-8 -*-
"""设计令牌：颜色、字体、间距、圆角。

所有界面从这里取样式，不在页面里写死颜色和字号。改这一份文件就能整体换肤。
"""

FONT_FAMILY = "Microsoft YaHei UI"
FONT_MONO_CANDIDATES = ("Cascadia Mono", "Consolas", "Courier New")


class C:
    """颜色。浅色主题，靛蓝主色。"""

    bg = "#F4F5F9"
    surface = "#FFFFFF"
    surface_muted = "#FAFBFD"
    border = "#E4E7EF"
    border_strong = "#D3D8E3"

    text = "#1A1F2B"
    text_muted = "#667085"
    text_faint = "#98A2B3"
    text_inverse = "#FFFFFF"

    accent = "#4F46E5"
    accent_hover = "#4338CA"
    accent_pressed = "#3730A3"
    accent_soft = "#EEF0FF"

    success = "#12805C"
    success_soft = "#E8F6F0"
    warning = "#B45309"
    warning_soft = "#FDF6E9"
    danger = "#C0392B"
    danger_soft = "#FDECEA"

    selection = "#E8EAFF"
    hover = "#F5F6FA"


CATEGORY_COLORS = (
    "#4F46E5",  # 非对称
    "#0E9384",  # 对称
    "#9333EA",  # 哈希与编码
    "#DB2777",  # 隐写
    "#CA8A04",  # 图像
    "#059669",  # 纠错
    "#475569",  # 同态
    "#7C3AED",  # 零知识证明
    "#64748B",  # 帮助
)

R = {
    "control": 6,
    "card": 10,
    "pill": 14,
}

SPACE = {
    "xs": 4,
    "sm": 8,
    "md": 12,
    "lg": 18,
    "xl": 28,
}

SIZE = {
    "h1": 19,
    "h2": 13,
    "body": 10,
    "small": 9,
    "mono": 9,
}
