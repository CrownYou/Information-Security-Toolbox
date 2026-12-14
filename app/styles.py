# -*- coding: utf-8 -*-
"""全局 QSS。由设计令牌生成，页面里只写 objectName 或 variant 属性。"""
import os

from app.theme import C, FONT_FAMILY, R

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
CHECK_ICON = os.path.join(ASSETS, "check-white.svg").replace("\\", "/")
DOT_ICON = os.path.join(ASSETS, "dot-white.svg").replace("\\", "/")


def build_qss() -> str:
    return f"""
* {{
    font-family: "{FONT_FAMILY}";
    font-size: 10pt;
    color: {C.text};
}}
QMainWindow, QWidget#ContentRoot, QWidget#PageBody {{
    background: {C.bg};
}}
QDialog, QWidget#LoginForm {{
    background: {C.surface};
}}
QWidget#Sidebar {{
    background: {C.surface};
    border-right: 1px solid {C.border};
}}
QScrollArea {{
    border: none;
    background: transparent;
}}
QScrollArea > QWidget > QWidget {{
    background: transparent;
}}

QLabel#H1 {{
    font-size: 19pt;
    font-weight: 600;
    color: {C.text};
}}
QLabel#Subtitle {{
    color: {C.text_muted};
    font-size: 10pt;
}}
QLabel#CardTitle {{
    font-size: 12pt;
    font-weight: 600;
    color: {C.text};
}}
QLabel#Muted {{
    color: {C.text_muted};
}}
QLabel#Faint {{
    color: {C.text_faint};
    font-size: 9pt;
}}
QLabel#SectionLabel {{
    color: {C.text_muted};
    font-size: 9pt;
}}
QLabel#Success {{
    color: {C.success};
}}
QLabel#Warning {{
    color: {C.warning};
}}
QLabel#Danger {{
    color: {C.danger};
}}

QFrame#Card {{
    background: {C.surface};
    border: 1px solid {C.border};
    border-radius: {R["card"]}px;
}}
QFrame#Divider {{
    background: {C.border};
    border: none;
    max-height: 1px;
}}
QFrame#Badge {{
    border-radius: {R["control"]}px;
}}

QPushButton {{
    background: {C.surface};
    border: 1px solid {C.border_strong};
    border-radius: {R["control"]}px;
    padding: 6px 14px;
    color: {C.text};
}}
QPushButton:hover {{
    background: {C.hover};
}}
QPushButton:pressed {{
    background: #ECEFF5;
}}
QPushButton:disabled {{
    color: {C.text_faint};
    background: {C.surface_muted};
    border-color: {C.border};
}}
QPushButton[variant="primary"] {{
    background: {C.accent};
    border: 1px solid {C.accent};
    color: {C.text_inverse};
    font-weight: 600;
}}
QPushButton[variant="primary"]:hover {{
    background: {C.accent_hover};
    border-color: {C.accent_hover};
}}
QPushButton[variant="primary"]:pressed {{
    background: {C.accent_pressed};
}}
QPushButton[variant="ghost"] {{
    background: transparent;
    border: none;
    color: {C.accent};
    padding: 4px 8px;
}}
QPushButton[variant="ghost"]:hover {{
    background: {C.accent_soft};
}}
QPushButton[variant="danger"] {{
    color: {C.danger};
    border-color: #E7BDB7;
}}
QPushButton[variant="danger"]:hover {{
    background: {C.danger_soft};
}}

QPushButton#NavItem {{
    text-align: left;
    border: none;
    border-radius: {R["control"]}px;
    padding: 6px 10px 6px 32px;
    background: transparent;
    color: #3A4254;
}}
QPushButton#NavItem:hover {{
    background: {C.hover};
}}
QPushButton#NavItem:checked {{
    background: {C.accent_soft};
    color: {C.accent};
    font-weight: 600;
}}
QPushButton#NavGroup {{
    text-align: left;
    border: none;
    background: transparent;
    font-weight: 600;
    color: {C.text};
    padding: 6px 8px;
}}
QPushButton#NavGroup:hover {{
    background: {C.hover};
    border-radius: {R["control"]}px;
}}
QLabel#NavGroupTitle {{
    color: {C.text_faint};
    font-size: 9pt;
    padding: 8px 8px 2px 18px;
}}

QLineEdit, QPlainTextEdit, QTextEdit {{
    background: {C.surface};
    border: 1px solid {C.border_strong};
    border-radius: {R["control"]}px;
    padding: 6px 8px;
    selection-background-color: {C.selection};
    selection-color: {C.text};
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus {{
    border: 1px solid {C.accent};
}}
QPlainTextEdit[readOnly="true"], QTextEdit[readOnly="true"], QLineEdit[readOnly="true"] {{
    background: {C.surface_muted};
}}
QListWidget#HelpTopicList {{
    background: {C.surface};
    border: 1px solid {C.border_strong};
    border-radius: {R["control"]}px;
    padding: 4px;
    outline: none;
}}
QListWidget#HelpTopicList::item {{
    padding: 7px 10px;
    border-radius: 4px;
    color: {C.text};
}}
QListWidget#HelpTopicList::item:hover {{
    background: {C.hover};
}}
QListWidget#HelpTopicList::item:selected {{
    background: {C.accent_soft};
    color: {C.accent};
    font-weight: 600;
}}
QComboBox {{
    background: {C.surface};
    border: 1px solid {C.border_strong};
    border-radius: {R["control"]}px;
    padding: 5px 10px;
    min-width: 120px;
}}
QComboBox:hover {{
    border-color: {C.accent};
}}
QSpinBox, QDoubleSpinBox {{
    background: {C.surface};
    border: 1px solid {C.border_strong};
    border-radius: {R["control"]}px;
    padding: 5px 8px;
    min-width: 120px;
}}
QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: {C.accent};
}}
QSpinBox:disabled, QDoubleSpinBox:disabled {{
    background: {C.surface_muted};
    color: {C.text_faint};
    border-color: {C.border};
}}
QSpinBox#ParamInput, QDoubleSpinBox#ParamInput {{
    min-width: 92px;
    max-width: 92px;
}}
QComboBox#ParamInput {{
    min-width: 98px;
    max-width: 98px;
}}
QSpinBox#CompactSpin {{
    min-width: 44px;
    max-width: 64px;
    padding: 5px 4px;
}}

QComboBox QAbstractItemView {{
    border: 1px solid {C.border};
    background: {C.surface};
    selection-background-color: {C.accent_soft};
    selection-color: {C.accent};
    outline: none;
}}
QCheckBox, QRadioButton {{
    spacing: 6px;
    color: {C.text};
}}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 15px;
    height: 15px;
    background: {C.surface};
    border: 1px solid {C.border_strong};
}}
QCheckBox::indicator {{
    border-radius: 4px;
}}
QRadioButton::indicator {{
    border-radius: 8px;
}}
QCheckBox::indicator:checked {{
    background: {C.accent};
    border-color: {C.accent};
    image: url("{CHECK_ICON}");
}}
QRadioButton::indicator:checked {{
    background: {C.accent};
    border-color: {C.accent};
    image: url("{DOT_ICON}");
}}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{
    background: {C.surface_muted};
    border-color: {C.border};
}}
QCheckBox::indicator:checked:disabled, QRadioButton::indicator:checked:disabled {{
    background: {C.text_faint};
    border-color: {C.text_faint};
}}
QSlider::groove:horizontal {{
    height: 4px;
    background: {C.border};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    width: 14px;
    margin: -6px 0;
    border-radius: 7px;
    background: {C.accent};
}}
QSlider::sub-page:horizontal {{
    background: {C.accent};
    border-radius: 2px;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {C.border_strong};
    border-radius: 5px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{
    background: {C.text_faint};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {C.border_strong};
    border-radius: 5px;
    min-width: 30px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0;
}}

QStatusBar {{
    background: {C.surface};
    border-top: 1px solid {C.border};
    color: {C.text_muted};
}}
QStatusBar QLabel {{
    color: {C.text_muted};
    font-size: 9pt;
}}
QToolTip {{
    background: {C.text};
    color: {C.text_inverse};
    border: none;
    padding: 6px 8px;
    border-radius: 4px;
}}
QMessageBox {{
    background: {C.surface};
}}
QSplitter::handle {{
    background: {C.border};
}}
"""
