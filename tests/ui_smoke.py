# -*- coding: utf-8 -*-
"""界面冒烟：离屏渲染主窗口与每个已迁移页面，截图留证，并驱动多个页面跑一遍。

跑法：  cd PySide6重构版 && python tests\\ui_smoke.py
"""
import base64
import math
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QGridLayout, QLabel, QLineEdit, QPushButton,
    QRadioButton, QVBoxLayout, QWidget,
)

from app import preferences
from app.core import aes, ecc, lattice, rsa, sudoku_zk as zk, threshold
from app.login import LoginDialog
from app.nav import iter_features
from app.pages import ecc_sign as ecc_sign_page
from app.pages import lattice_sign as lattice_sign_page
from app.pages import rsa_sign as rsa_sign_page
from app.pages import tss_sign as tss_sign_page
from app.pages.about import AboutPage, SettingsPage
from app.pages.aes_file import AesFilePage
from app.pages.aes_word import AesWordPage
from app.pages.ckks_key import CkksPwdPage
from app.pages.ecc_file import EccFilePage
from app.pages.ecc_key import EccKeyPage, EccPwdPage
from app.pages.ecc_sign import EccSignPage
from app.pages.ecc_word import EccWordPage
from app.pages.hash_word import HashWordPage
from app.pages.help import TOPICS
from app.pages.help_index import HelpIndexPage
from app.pages.lattice_demo import LatticeDemoPage
from app.pages.lattice_sign import LatticeSignPage
from app.pages.lwe_file import LweFilePage
from app.pages.lwe_key import LweKeyPage
from app.pages.lwe_pwd import LwePwdPage
from app.pages.lwe_text import LweTextPage
from app.pages.mldsa_pwd import MlDsaPwdPage
from app.pages.mlkem import MlKemPage, PQC_AVAILABLE
from app.pages.rsa_file import RsaFilePage
from app.pages.rsa_key import RsaKeyPage
from app.pages.rsa_pwd import RsaPwdPage
from app.pages.rsa_sign import RsaSignPage
from app.pages.rsa_word import RsaWordPage
from app.pages.stego_zip import StegoZipPage
from app.pages.sudoku_zk import SudokuZkPage
from app.pages.tss_file import TssFilePage
from app.pages.tss_key import TssKeyPage
from app.pages.tss_sign import TssSignPage
from app.pages.tss_text import TssTextPage
from app.pages.zero_width import ZeroWidthPage
from app.shell import MainWindow
from app.styles import build_qss
import app.widgets as widgets

FAILS = []
COUNT = [0]
SHOT_DIR = os.path.join(tempfile.gettempdir(), "pyside_shots_" + str(int(time.time())))


def check(name, cond, detail=""):
    COUNT[0] += 1
    if cond:
        print("PASS  " + name)
    else:
        print("FAIL  " + name + ("  -> " + str(detail) if detail else ""))
        FAILS.append(name)


def process(app, rounds=3):
    for _ in range(rounds):
        app.processEvents()
        time.sleep(0.03)


def wait(app, seconds):
    deadline = time.time() + seconds
    while time.time() < deadline:
        app.processEvents()
        time.sleep(0.02)


def wait_until(app, condition, seconds=5.0):
    deadline = time.time() + seconds
    while time.time() < deadline:
        app.processEvents()
        time.sleep(0.02)
        if condition():
            return True
    app.processEvents()
    return bool(condition())


def grab(app, widget, name):
    process(app)
    pixmap = widget.grab()
    path = os.path.join(SHOT_DIR, name + ".png")
    pixmap.save(path)
    image = pixmap.toImage()
    return path, not is_blank(image)


def is_blank(image):
    """抽样判断是不是纯色空白：不同颜色少于 3 种就当作空白。"""
    if image.isNull() or image.width() == 0:
        return True
    colors = set()
    step_x = max(1, image.width() // 40)
    step_y = max(1, image.height() // 30)
    for y in range(0, image.height(), step_y):
        for x in range(0, image.width(), step_x):
            colors.add(image.pixelColor(x, y).rgb())
            if len(colors) >= 4:
                return False
    return True


def card_of(widget):
    while widget is not None and not isinstance(widget, widgets.Card):
        widget = widget.parentWidget()
    return widget


def card_with_title(page, title):
    for card in page.findChildren(widgets.Card):
        for label in card.findChildren(QLabel):
            if label.objectName() == "CardTitle" and label.text() == title:
                return card
    return None


def _near(color, target, tolerance):
    return all(abs(getattr(color, channel)() - target[index]) <= tolerance
               for index, channel in enumerate(("red", "green", "blue")))


def dark_pixels(image, left, top, width, height, threshold=420):
    """指定区域里暗像素的数量，用来确认文字真的画到了画布上。"""
    count = 0
    for y in range(max(0, top), min(image.height(), top + height)):
        for x in range(max(0, left), min(image.width(), left + width)):
            color = image.pixelColor(x, y)
            if color.red() + color.green() + color.blue() < threshold:
                count += 1
    return count


def indicator_pixels(widget):
    """选中态指示器里：(主色像素数, 主色包围盒内的白色像素数)。"""
    image = widget.grab().toImage()
    accent = (79, 70, 229)          # app/theme.py 的 C.accent = #4F46E5
    left = top = 10 ** 9
    right = bottom = -1
    accent_count = 0
    for y in range(image.height()):
        for x in range(image.width()):
            color = image.pixelColor(x, y)
            if _near(color, accent, 16):
                accent_count += 1
                left, top = min(left, x), min(top, y)
                right, bottom = max(right, x), max(bottom, y)
    white_count = 0
    if accent_count:
        for y in range(top, bottom + 1):
            for x in range(left, right + 1):
                color = image.pixelColor(x, y)
                if _near(color, (255, 255, 255), 4):
                    white_count += 1
    return accent_count, white_count


def main():
    os.makedirs(SHOT_DIR, exist_ok=True)
    settings_dir = os.path.join(tempfile.gettempdir(),
                                "pyside_settings_%d_%d" % (int(time.time()), os.getpid()))
    os.makedirs(settings_dir, exist_ok=True)
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, settings_dir)
    app = QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(build_qss())

    recorded = []
    widgets.show_error = lambda parent, title, message: recorded.append((title, str(message)))
    widgets.show_info = lambda parent, title, message: recorded.append((title, str(message)))

    window = MainWindow()
    window.move(-4200, 0)
    window.resize(1220, 800)
    window.show()
    process(app, 5)
    path, painted = grab(app, window, "00-home")
    check("主窗口能渲染", painted, path)
    check("侧边栏存在", window.sidebar.isVisible())

    # 两级导航：分类 → 分组 → 功能
    rows = window.sidebar._rows
    all_features = list(iter_features(window.catalog))
    check("共 9 个分类", len(window.catalog) == 9, len(window.catalog))
    check("两级目录已是 57 个页面", len(all_features) == 57, len(all_features))
    category_titles = [category.title for category in window.catalog]
    check("分类顺序为八个旧分类加独立的零知识证明，格密码仍不是顶级分类",
          category_titles == ["非对称加密", "对称加密", "哈希与编码", "隐写术", "图像处理",
                              "纠错与混淆", "同态加密", "零知识证明", "帮助"]
          and "格密码" not in category_titles, category_titles)
    asymmetric = window.catalog[0]
    asymmetric_groups = [group.title for group in asymmetric.groups]
    check("非对称加密只剩四组：RSA、ECC、门限签名、格密码（后量子）",
          asymmetric_groups == ["RSA", "ECC", "门限签名", "格密码（后量子）"],
          asymmetric_groups)
    lattice_group = next((group for group in asymmetric.groups
                          if group.title == "格密码（后量子）"), None)
    lattice_features = list(lattice_group.features) if lattice_group else []
    check("格密码（后量子）分组含 8 页且顺序正确",
          [feature.key for feature in lattice_features]
          == ["lwe_key", "lwe_pwd", "lwe_text", "lwe_file", "mlkem", "mldsa_sign",
              "mldsa_pwd", "lattice_demo"],
          [feature.key for feature in lattice_features])
    check("格密码八条页面都已接上", all(feature.ready for feature in lattice_features))
    zero_category = next((category for category in window.catalog
                          if category.title == "零知识证明"), None)
    zero_groups = list(zero_category.groups) if zero_category else []
    zero_features = list(zero_groups[0].features) if zero_groups else []
    check("零知识证明是独立顶级分类，下辖「数独」分组只有数独零知识证明页且页面已接上",
          zero_category is not None and zero_category is not asymmetric
          and [group.title for group in zero_groups] == ["数独"]
          and [feature.key for feature in zero_features] == ["sudoku_zk"]
          and zero_features[0].title == "数独零知识证明" and zero_features[0].ready,
          [(group.title, [feature.key for feature in group.features])
           for group in zero_groups])
    check("非对称加密下删除了零知识证明分组，不再出现同名分组",
          "零知识证明" not in asymmetric_groups
          and not any(group.title == "零知识证明" for group in asymmetric.groups),
          asymmetric_groups)
    check("零知识证明分类的侧边栏颜色徽标已同步：专属颜色 #7C3AED、徽标字「证」",
          zero_category is not None and zero_category.color == "#7C3AED"
          and zero_category.badge == "证"
          and len({category.color for category in window.catalog}) == 9
          and "证" in [label.text() for label in rows[7].block.findChildren(QLabel)],
          (zero_category.color if zero_category else None,
           zero_category.badge if zero_category else None))
    check("门限签名介绍不再单独占导航页",
          not any(feature.key in ("intro", "tss_intro") for feature in all_features),
          [feature.key for feature in all_features if "intro" in feature.key])
    check("侧边栏按分类建行", len(rows) == len(window.catalog), len(rows))
    check("每个分类都有分组", all(row.groups for row in rows))
    zero_size_groups = [(group.title, len(group.features)) for row in rows
                        for group, _caption, _items in row.groups
                        if len(group.features) < 2]
    check("只有零知识证明分类的「数独」组是单页分组，其余分组仍至少两页",
          zero_size_groups == [("数独", 1)], zero_size_groups)
    check("分组小标题都已显示", all(caption.isVisible()
                                   for row in rows for _group, caption, _items in row.groups))
    check("首页迁移进度显示 57 / 57 个页面",
          any("已迁移 57 / 57 个页面" in label.text()
              for label in window._page.findChildren(QLabel)),
          [label.text() for label in window._page.findChildren(QLabel)
           if "已迁移" in label.text()])
    check("状态栏显示已迁移 57 / 57 个页面",
          window.count_label.text() == "已迁移 57 / 57 个页面",
          window.count_label.text())

    first = rows[0]
    first.toggle.click()
    process(app)
    check("点击分类标题可以收起", not first.children.isVisible())
    first.toggle.click()
    process(app)
    check("再次点击可以展开", first.children.isVisible())

    for row in rows[1:]:
        row.toggle.click()
    process(app, 4)
    path, painted = grab(app, window, "20-nav-two-level")
    check("展开的两级菜单截图非空白", painted, path)
    for row in rows[1:]:
        row.toggle.click()
    process(app, 3)

    window.sidebar.search.setText("RSA")
    process(app, 3)
    hits = [button.text() for _feature, button in window.sidebar._buttons if button.isVisible()]
    check("搜索命中 5 个 RSA 条目", len(hits) == 5, hits)
    check("搜索时自动展开命中分类", rows[0].children.isVisible())
    check("搜索时隐藏没有命中的分类",
          all(not row.block.isVisible() for row in rows[1:]))
    rsa_caption = rows[0].groups[0][1]
    ecc_caption = rows[0].groups[1][1]
    lattice_caption = rows[0].groups[3][1]
    check("分组标题按命中隐藏", rsa_caption.isVisible() and not ecc_caption.isVisible())
    check("搜索 RSA 时格密码分组标题也隐藏", not lattice_caption.isVisible())
    path, painted = grab(app, window, "21-nav-search")
    check("搜索命中截图非空白", painted, path)
    window.sidebar.search.setText("格密码")
    process(app, 3)
    lattice_hits = [button.text() for _feature, button in window.sidebar._buttons
                    if button.isVisible()]
    check("搜索「格密码」命中 8 条", len(lattice_hits) == 8, lattice_hits)
    check("搜索「格密码」时只展开格密码（后量子）分组",
          lattice_caption.isVisible() and not rsa_caption.isVisible(),
          (lattice_caption.isVisible(), rsa_caption.isVisible()))
    window.sidebar.search.setText("数独")
    process(app, 3)
    sudoku_hits = [button.text() for _feature, button in window.sidebar._buttons
                   if button.isVisible()]
    zero_caption = rows[7].groups[0][1]
    check("搜索「数独」命中 1 条，只展开零知识证明顶级分类并显示「数独」分组标题",
          sudoku_hits == ["数独零知识证明"] and zero_caption.isVisible()
          and not lattice_caption.isVisible()
          and rows[7].children.isVisible() and not rows[0].block.isVisible(),
          (sudoku_hits, zero_caption.isVisible(), rows[7].children.isVisible()))
    path, painted = grab(app, window, "nav-zero-knowledge")
    check("搜索「数独」的零知识证明分类导航截图非空白", painted, path)
    window.sidebar.search.setText("")
    process(app, 3)
    check("清空搜索后分类全部恢复", all(row.block.isVisible() for row in rows))

    # 参数区两行布局：两侧窗口宽度下 sigma 都要完整落在窗口里
    for key in ("lwe_key", "lwe_text"):
        page_feature = next(feature for feature in all_features if feature.key == key)
        for width in (1220, 1000):
            window.resize(width, 800)
            window.open_feature(page_feature)
            process(app, 4)
            page = window._page
            n_pos = page.n_value.mapTo(page, QPoint(0, 0))
            m_pos = page.m_value.mapTo(page, QPoint(0, 0))
            q_pos = page.q_box.mapTo(page, QPoint(0, 0))
            sigma_pos = page.sigma_value.mapTo(page, QPoint(0, 0))
            check("%s 页参数分两行：n/m 一行、q/sigma 一行" % key,
                  n_pos.y() == m_pos.y()
                  and abs(q_pos.y() - sigma_pos.y()) <= 1
                  and min(q_pos.y(), sigma_pos.y())
                  >= n_pos.y() + page.n_value.height() + 8
                  and n_pos.x() < m_pos.x() and q_pos.x() < sigma_pos.x(),
                  (n_pos, m_pos, q_pos, sigma_pos))
            check("%s 页四个参数控件宽度固定" % key,
                  (page.n_value.width(), page.m_value.width(),
                   page.q_box.width(), page.sigma_value.width()) == (110, 110, 120, 110),
                  (page.n_value.width(), page.m_value.width(),
                   page.q_box.width(), page.sigma_value.width()))
            sigma_right = page.sigma_value.mapTo(
                window, QPoint(page.sigma_value.width(), 0)).x()
            check("%s 页 %d 宽窗口里 sigma 右边界不超出窗口" % (key, width),
                  sigma_right <= window.width(),
                  (sigma_right, window.width()))
    window.resize(1220, 800)
    window.open_home()
    process(app, 3)

    # 复制气泡
    toast_text = "复制气泡测试"
    widgets.copy_with_toast(window._page, toast_text)
    process(app, 6)
    toast = getattr(window.centralWidget(), "_copy_toast", None)
    check("复制后剪贴板内容正确", QApplication.clipboard().text() == toast_text,
          QApplication.clipboard().text())
    check("复制后出现「已复制」气泡",
          toast is not None and toast.isVisible() and toast.text() == "已复制")
    check("气泡在窗口中央下方", toast is not None and toast.y() > window.height() // 2,
          None if toast is None else (toast.x(), toast.y()))
    check("气泡不阻挡鼠标", toast is not None
          and toast.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))
    path, painted = grab(app, window, "22-copy-toast")
    check("复制气泡截图非空白", painted, path)
    wait(app, 1.2)
    check("气泡在 1 秒后仍在显示", toast is not None and toast.isVisible())
    wait(app, 1.0)
    check("气泡停留约 1.6 秒后消失", toast is not None and not toast.isVisible())

    ready = [feature for feature in all_features if feature.ready]
    check("至少有两个页面已迁移", len(ready) >= 2, len(ready))

    for index, feature in enumerate(ready, 1):
        window.open_feature(feature)
        process(app, 3)
        path, painted = grab(app, window, "%02d-%s" % (index, feature.key))
        check("页面可渲染：%s" % feature.title, painted and window._page is not None, path)

    # 未迁移页面给出占位说明
    pending = next((feature for feature in all_features if not feature.ready), None)
    if pending is not None:
        window.open_feature(pending)
        process(app, 2)
        path, painted = grab(app, window, "99-coming-soon")
        check("未迁移页面有占位说明", painted, path)

    # 哈希页真实计算
    window.resize(1220, 800)
    page = HashWordPage()
    page.move(-4200, 0)
    page.resize(900, 700)
    page.show()
    process(app)
    page.algorithm.setCurrentText("SHA-256")
    page.input.setPlainText("abc")
    page._compute()
    expected = ("ba7816bf8f01cfea414140de5dae2223"
                "b00361a396177a9cb410ff61f20015ad")
    check("哈希页算出 SHA-256(abc)", page.result.toPlainText().upper() == expected.upper(),
          page.result.toPlainText())
    page.check1.setPlainText(expected)
    page.check2.setPlainText(expected.upper())
    page._compare()
    check("比较功能判定一致", page.compare_label.text() == "一致", page.compare_label.text())
    page.algorithm.setCurrentText("CRC32")
    page._compute()
    check("切换算法重新计算", page.result.toPlainText().lower() == "352441c2", page.result.toPlainText())
    path, painted = grab(app, page, "10-hash-word")
    check("哈希页截图非空白", painted, path)
    page.close()

    # 零宽度页往返
    zw = ZeroWidthPage()
    zw.move(-4200, 0)
    zw.resize(900, 700)
    zw.show()
    process(app)
    zw.visible.setPlainText("你好世界，这是一段正文。")
    zw.hidden.setPlainText("secret-42")
    zw._encode()
    encoded = zw.encoded.toPlainText()
    check("零宽度页能生成", bool(encoded) and len(encoded) > 10)
    zw.carrier.setPlainText(encoded)
    zw._decode()
    check("零宽度页能解析", zw.decoded.toPlainText() == "secret-42", zw.decoded.toPlainText())
    check("零宽度页有模式说明文字",
          zw.mode_help.isVisible()
          and "隐写" in zw.mode_help.text()
          and "保护" in zw.mode_help.text()
          and "接缝" in zw.mode_help.text(), zw.mode_help.text()[:24])
    path, painted = grab(app, zw, "11-zero-width")
    check("零宽度页截图非空白", painted, path)
    zw.close()

    # 门限签名：创建页默认导出到程序目录的 keys
    tss_key = TssKeyPage()
    tss_key.move(-4200, 0)
    tss_key.resize(1100, 800)
    tss_key.show()
    process(app)
    export_path = tss_key.folder.path()
    check("门限创建页的导出路径默认以 keys 结尾",
          export_path.replace("\\", "/").rstrip("/").endswith("/keys"), export_path)
    check("门限创建页的默认导出文件夹已创建", os.path.isdir(export_path), export_path)
    path, painted = grab(app, tss_key, "30-tss-key")
    check("门限创建页截图非空白", painted, path)
    tss_key.close()

    # 门限签名：清除当前份额只清这一页的导入状态
    tss_text = TssTextPage()
    tss_text.move(-4200, 0)
    tss_text.resize(1100, 800)
    tss_text.show()
    process(app)
    check("门限文字页有「清除当前份额」按钮",
          hasattr(tss_text.panel, "clear_button")
          and tss_text.panel.clear_button.text() == "清除当前份额")
    group = threshold.generate_dealer_key(3, 5)
    threshold.remember_group(group)
    tss_text.panel.use_session()
    process(app)
    check("使用会话份额后份额栏显示已导入",
          "已导入" in tss_text.panel.status.text(), tss_text.panel.status.text())
    tss_text.panel.clear_button.click()
    process(app)
    check("点击清除后状态回到尚未导入份额",
          tss_text.panel.status.text() == "尚未导入份额", tss_text.panel.status.text())
    check("清除当前份额没有清掉会话里的密钥组",
          threshold.session_group() is group)
    path, painted = grab(app, tss_text, "31-tss-text-clear-share")
    check("门限文字页截图非空白", painted, path)
    tss_text.close()
    threshold.session["group"] = None

    # 门限文件页：加密大小控件、部分加密与斑马线往返
    tss_file = TssFilePage()
    tss_file.move(-4200, 0)
    tss_file.resize(1220, 940)
    tss_file.show()
    process(app)
    check("门限文件页加密大小选项与 LWE 文件页一致",
          [tss_file.size_choice.itemText(i)
           for i in range(tss_file.size_choice.count())]
          == list(lattice.FILE_SIZE_CHOICES),
          [tss_file.size_choice.itemText(i)
           for i in range(tss_file.size_choice.count())])
    check("门限文件页有自定义单位数与斑马线五个参数",
          hasattr(tss_file, "custom_units")
          and hasattr(tss_file, "zebra_unit")
          and hasattr(tss_file, "zebra_begin") and hasattr(tss_file, "zebra_end")
          and hasattr(tss_file, "zebra_width") and hasattr(tss_file, "zebra_number"))
    check("门限文件页默认隐藏自定义长度与斑马线参数",
          not tss_file.custom_row.isVisible() and not tss_file.zebra_holder.isVisible())
    file_buttons = [button.text() for button in tss_file.findChildren(QPushButton)]
    check("门限文件页保留打开结果所在文件夹与阅后即焚按钮",
          "打开结果所在文件夹" in file_buttons and "阅后即焚" in file_buttons,
          file_buttons)
    tss_decrypt_card = card_with_title(tss_file, "② 解密文件 / 文件夹")
    check("门限文件页解密侧有「解密完成后删除密文文件」复选框且默认不勾选",
          hasattr(tss_file, "delete_cipher")
          and isinstance(tss_file.delete_cipher, QCheckBox)
          and tss_file.delete_cipher.text() == "解密完成后删除密文文件"
          and tss_decrypt_card is not None
          and tss_decrypt_card.isAncestorOf(tss_file.delete_cipher)
          and not tss_file.delete_cipher.isChecked(),
          (getattr(tss_file, "delete_cipher", None), tss_decrypt_card))
    tss_file.size_choice.setCurrentText(threshold.CUSTOM_UNITS)
    process(app)
    check("门限文件页选其他长度时显示自定义单位输入", tss_file.custom_row.isVisible())
    tss_file.size_choice.setCurrentText(threshold.ZEBRA)
    process(app)
    check("门限文件页选斑马线时显示斑马线参数",
          tss_file.zebra_holder.isVisible() and not tss_file.custom_row.isVisible())
    tss_file.size_choice.setCurrentText(threshold.FULL_FILE)
    process(app)
    check("门限文件页切回完整文件后隐藏自定义参数",
          not tss_file.custom_row.isVisible() and not tss_file.zebra_holder.isVisible())

    tss_file_group = threshold.generate_dealer_key(3, 5)
    threshold.remember_group(tss_file_group)
    tss_file.panel.use_session()
    process(app)
    tss_root = tempfile.mkdtemp(prefix="tss-file-smoke-")
    tss_payload = bytes((i * 37 + 11) % 256 for i in range(4096))
    tss_source = os.path.join(tss_root, "tss-partial.bin")
    with open(tss_source, "wb") as stream:
        stream.write(tss_payload)
    tss_file.enc_target.file_field.set_path(tss_source)
    tss_file.size_choice.setCurrentText("10单位")
    process(app)
    tss_file._encrypt()
    wait(app, 6.0)
    process(app, 3)
    tss_partial_path = tss_source + ".tdec"
    check("门限文件页部分加密写出 .tdec", os.path.isfile(tss_partial_path), tss_partial_path)
    with open(tss_partial_path, "rb") as stream:
        tss_partial_raw = stream.read()
    tss_partial_doc = threshold.package_from_bytes(tss_partial_raw)
    check("门限部分加密头部记录 version 2、范围与单位",
          tss_partial_doc.get("version") == 2
          and tss_partial_doc.get("mode") == "prefix"
          and tss_partial_doc.get("units") == 10
          and tss_partial_doc.get("segments") == [[0, 10 * threshold.UNIT_BYTES]],
          {key: tss_partial_doc.get(key)
           for key in ("version", "mode", "units", "segments")})
    check("门限部分加密把未加密后缀原样留在密文里",
          tss_partial_raw.endswith(tss_payload[10 * threshold.UNIT_BYTES:]),
          tss_partial_raw[-16:])
    tss_file.dec_target.file_field.set_path(tss_partial_path)
    tss_file._decrypt()
    wait(app, 6.0)
    process(app, 3)
    tss_restored = os.path.join(tss_root, "tss-partial_TSS_Decrypted.bin")
    tss_restored_bytes = b""
    if os.path.isfile(tss_restored):
        with open(tss_restored, "rb") as stream:
            tss_restored_bytes = stream.read()
    check("门限部分加密解密后明文逐字节等于原文",
          os.path.isfile(tss_restored) and tss_restored_bytes == tss_payload,
          tss_restored)
    tss_file._burn()
    process(app)
    check("门限文件页阅后即焚只删刚解密的明文、保留密文",
          not os.path.exists(tss_restored) and os.path.isfile(tss_partial_path),
          (os.path.exists(tss_restored), os.path.isfile(tss_partial_path)))

    tss_zebra_source = os.path.join(tss_root, "tss-zebra.bin")
    with open(tss_zebra_source, "wb") as stream:
        stream.write(tss_payload)
    tss_file.enc_target.file_field.set_path(tss_zebra_source)
    tss_file.size_choice.setCurrentText(threshold.ZEBRA)
    tss_file.zebra_unit.setCurrentIndex(0)
    tss_file.zebra_begin.setText("0%")
    tss_file.zebra_end.setText("90%")
    tss_file.zebra_width.setText("1")
    tss_file.zebra_number.setText("2")
    process(app)
    tss_file._encrypt()
    wait(app, 6.0)
    process(app, 3)
    tss_zebra_path = tss_zebra_source + ".tdec"
    check("门限文件页斑马线加密写出 .tdec", os.path.isfile(tss_zebra_path), tss_zebra_path)
    with open(tss_zebra_path, "rb") as stream:
        tss_zebra_raw = stream.read()
    tss_zebra_doc = threshold.package_from_bytes(tss_zebra_raw)
    check("门限斑马线头部记录参数、布局与加密区间",
          tss_zebra_doc.get("version") == 2
          and tss_zebra_doc.get("mode") == "zebra"
          and tss_zebra_doc.get("zebra")
          == {"begin": "0%", "width": 1, "number": 2, "end": "90%"}
          and tss_zebra_doc.get("layout") == [0, 112, 3462, 2, 410]
          and tss_zebra_doc.get("segments") == [[0, 112], [3574, 112]],
          {key: tss_zebra_doc.get(key) for key in ("version", "mode", "zebra", "layout")})
    check("门限斑马线密文里保留两段未加密明文",
          tss_payload[112:3574] in tss_zebra_raw and tss_payload[3686:] in tss_zebra_raw)
    tss_file.dec_target.file_field.set_path(tss_zebra_path)
    tss_file._decrypt()
    wait(app, 6.0)
    process(app, 3)
    tss_zebra_restored = os.path.join(tss_root, "tss-zebra_TSS_Decrypted.bin")
    tss_zebra_restored_bytes = b""
    if os.path.isfile(tss_zebra_restored):
        with open(tss_zebra_restored, "rb") as stream:
            tss_zebra_restored_bytes = stream.read()
    check("门限斑马线解密后明文逐字节等于原文",
          os.path.isfile(tss_zebra_restored)
          and tss_zebra_restored_bytes == tss_payload,
          tss_zebra_restored)

    tss_delete_source = os.path.join(tss_root, "tss-delete-single.bin")
    tss_delete_payload = bytes((i * 13 + 7) % 256 for i in range(3000))
    with open(tss_delete_source, "wb") as stream:
        stream.write(tss_delete_payload)
    tss_file.enc_target.file_field.set_path(tss_delete_source)
    tss_file.size_choice.setCurrentText("10单位")
    tss_file.delete_cipher.setChecked(False)
    process(app)
    tss_file._encrypt()
    wait(app, 6.0)
    process(app, 3)
    tss_delete_cipher = tss_delete_source + ".tdec"
    tss_delete_plain = os.path.join(tss_root, "tss-delete-single_TSS_Decrypted.bin")
    check("门限文件页保留只加密开头若干单位并写出 .tdec",
          os.path.isfile(tss_delete_cipher), tss_delete_cipher)
    tss_file.dec_target.file_field.set_path(tss_delete_cipher)
    tss_file._decrypt()
    wait(app, 6.0)
    process(app, 3)
    tss_delete_bytes = b""
    if os.path.isfile(tss_delete_plain):
        with open(tss_delete_plain, "rb") as stream:
            tss_delete_bytes = stream.read()
    check("门限文件页未勾选时不删除密文且开头若干单位解密逐字节还原",
          os.path.isfile(tss_delete_plain) and tss_delete_bytes == tss_delete_payload
          and os.path.isfile(tss_delete_cipher) and "解密失败" not in tss_file.dec_status.text(),
          (tss_file.dec_status.text(), os.path.isfile(tss_delete_cipher)))
    tss_file._burn()
    process(app)
    tss_file.delete_cipher.setChecked(True)
    process(app)
    tss_file._decrypt()
    wait(app, 6.0)
    process(app, 3)
    tss_delete_bytes = b""
    if os.path.isfile(tss_delete_plain):
        with open(tss_delete_plain, "rb") as stream:
            tss_delete_bytes = stream.read()
    check("门限文件页勾选后单个文件解密成功即删除 .tdec",
          os.path.isfile(tss_delete_plain) and tss_delete_bytes == tss_delete_payload
          and not os.path.exists(tss_delete_cipher)
          and os.path.isfile(tss_delete_source),
          (tss_file.dec_status.text(), os.path.exists(tss_delete_cipher), tss_delete_plain))

    tss_bad_cipher = os.path.join(tss_root, "tss-corrupt.tdec")
    with open(tss_bad_cipher, "wb") as stream:
        stream.write(b"not a threshold ciphertext")
    tss_file.dec_target.file_field.set_path(tss_bad_cipher)
    tss_file.delete_cipher.setChecked(True)
    process(app)
    tss_file._decrypt()
    wait(app, 6.0)
    process(app, 3)
    check("门限文件页单个密文解密失败时不删除该密文",
          os.path.isfile(tss_bad_cipher) and "解密失败" in tss_file.dec_status.text(),
          (tss_file.dec_status.text(), os.path.isfile(tss_bad_cipher)))

    tss_zebra_folder = os.path.join(tss_root, "zebra-folder")
    os.makedirs(tss_zebra_folder)
    tss_folder_data = (("small.txt", 4096), ("medium.bin", 48000), ("large.bin", 65536))
    for name, size in tss_folder_data:
        with open(os.path.join(tss_zebra_folder, name), "wb") as stream:
            stream.write(bytes((i * 29 + len(name)) % 256 for i in range(size)))
    tss_file.enc_target.folder_radio.setChecked(True)
    tss_file.enc_target.folder_field.set_path(tss_zebra_folder)
    tss_file.size_choice.setCurrentText(threshold.ZEBRA)
    tss_file.zebra_unit.setCurrentIndex(0)
    tss_file.zebra_begin.setText("10")
    tss_file.zebra_end.setText("100")
    tss_file.zebra_width.setText("11")
    tss_file.zebra_number.setText("31")
    process(app)
    tss_file._encrypt()
    wait(app, 8.0)
    process(app, 3)
    tss_folder_out = tss_zebra_folder + "_TSS_Encrypted"
    tss_folder_names = sorted(name for name, _size in tss_folder_data)
    tss_folder_files = (sorted(os.listdir(tss_folder_out))
                        if os.path.isdir(tss_folder_out) else [])
    check("门限文件页按图一参数在文件夹上加密成功",
          os.path.isdir(tss_folder_out) and tss_folder_files == tss_folder_names
          and "已加密 3 个文件" in tss_file.enc_status.text()
          and "失败" not in tss_file.enc_status.text(),
          (tss_file.enc_status.text(), tss_folder_files))
    tss_folder_layouts = {}
    tss_folder_bad = []
    for name, size in tss_folder_data:
        with open(os.path.join(tss_folder_out, name), "rb") as stream:
            document = threshold.package_from_bytes(stream.read())
        if document.get("zebra") != {"begin": "10%", "width": 11, "number": 31,
                                     "end": "100%"}:
            tss_folder_bad.append((name, document.get("zebra")))
        previous = 0
        for offset, length in document.get("segments") or []:
            if (not isinstance(offset, int) or not isinstance(length, int)
                    or length <= 0 or offset < previous or offset + length > size):
                tss_folder_bad.append((name, offset, length, size))
                break
            previous = offset + length
        tss_folder_layouts[name] = document.get("layout")
    check("门限文件页百分比模式把裸数字 10/100 按百分比写头，范围合法不重叠",
          not tss_folder_bad
          and tss_folder_layouts == {"small.txt": [410, 3696, 0, 1, 0],
                                     "medium.bin": [4800, 1232, 166, 31, 28],
                                     "large.bin": [6554, 1232, 693, 31, 0]},
          (tss_folder_bad, tss_folder_layouts))
    with open(os.path.join(tss_folder_out, "broken.tdec"), "wb") as stream:
        stream.write(b"broken ciphertext")
    tss_file.dec_target.folder_radio.setChecked(True)
    tss_file.dec_target.folder_field.set_path(tss_folder_out)
    tss_file.delete_cipher.setChecked(True)
    process(app)
    tss_file._decrypt()
    wait(app, 8.0)
    process(app, 3)
    tss_folder_restored = os.path.join(tss_root, "zebra-folder_TSS_Decrypted")
    tss_folder_same = {}
    for name, size in tss_folder_data:
        restored_path = os.path.join(tss_folder_restored, name)
        same = False
        if os.path.isfile(restored_path):
            with open(restored_path, "rb") as stream:
                same = stream.read() == bytes((i * 29 + len(name)) % 256
                                              for i in range(size))
        tss_folder_same[name] = same
    check("门限文件夹按图一斑马线参数解密后每个文件逐字节等于原文",
          all(tss_folder_same.values()) and len(tss_folder_same) == 3
          and "已解密 3 个文件" in tss_file.dec_status.text(),
          (tss_folder_same, tss_file.dec_status.text()))
    tss_folder_left = (sorted(os.listdir(tss_folder_out))
                       if os.path.isdir(tss_folder_out) else [])
    check("门限文件夹模式仅删除成功解密的密文文件，失败密文保留",
          tss_folder_left == ["broken.tdec"]
          and os.path.isfile(os.path.join(tss_folder_out, "broken.tdec"))
          and "1 个跳过" in tss_file.dec_status.text(),
          (tss_folder_left, tss_file.dec_status.text()))
    path, painted = grab(app, tss_file, "32b-tss-file-zebra-delete-cipher")
    check("门限文件页斑马线文件夹与删除密文选项截图非空白", painted, path)
    path, painted = grab(app, tss_file, "32-tss-file-partial")
    check("门限文件页加密大小与斑马线截图非空白", painted, path)
    tss_file.close()
    threshold.session["group"] = None

    # AES 文字页：手动密钥与 emoji 密文
    aes_page = AesWordPage()
    aes_page.move(-4200, 0)
    aes_page.resize(1000, 760)
    aes_page.show()
    process(app)
    check("AES 页默认用密钥文件", not aes_page.keys.is_manual())
    aes_page.keys.source.setCurrentText("手动输入")
    aes_page.keys.manual.setText("00" * 32)
    check("AES 页手动十六进制识别为 32 字节密钥",
          aes_page.keys.manual_status.text() == "已识别为 32 字节密钥",
          aes_page.keys.manual_status.text())
    aes_page.keys.manual.setText(base64.b64encode(b"0123456789abcdef").decode("ascii"))
    check("AES 页手动 Base64 识别为 16 字节密钥",
          aes_page.keys.manual_status.text() == "已识别为 16 字节密钥",
          aes_page.keys.manual_status.text())
    aes_page.keys.manual.setText("too-short")
    check("AES 页手动密钥长度不对时说明 16/32 字节",
          "16" in aes_page.keys.manual_status.text()
          and "32" in aes_page.keys.manual_status.text(),
          aes_page.keys.manual_status.text())

    aes_page.keys.manual.setText("00112233445566778899aabbccddeeff")
    aes_page.cipher_encoding.setCurrentText("emoji")
    aes_page.plain.setPlainText("emoji 密文往返")
    aes_page._encrypt()
    emoji_cipher = aes_page.cipher_out.toPlainText()
    check("AES 页按 emoji 输出密文",
          bool(emoji_cipher) and not any(c in emoji_cipher for c in "ABCabc012+/="),
          emoji_cipher[:12])
    aes_page.cipher_encoding.setCurrentText("Base64")
    check("AES 页切换密文编码不清空已经加密的结果",
          aes_page.cipher_out.toPlainText() == emoji_cipher)
    aes_page.cipher_encoding.setCurrentText("emoji")
    aes_page.cipher_in.setPlainText(emoji_cipher)
    aes_page._decrypt()
    check("AES 页 emoji 密文能解密还原",
          aes_page.plain_out.toPlainText() == "emoji 密文往返",
          aes_page.plain_out.toPlainText())
    path, painted = grab(app, aes_page, "15-aes-word-manual")
    check("AES 文字页截图非空白", painted, path)
    aes_page.close()

    # LWE 密钥页：生成、截断展示、一次保存公钥私钥，私钥默认无口令
    lwe_key = LweKeyPage()
    lwe_key.move(-4200, 0)
    lwe_key.resize(1100, 860)
    lwe_key.show()
    process(app)
    check("LWE 密钥页默认参数是 128 / 256 / 12289",
          (lwe_key.n_value.value(), lwe_key.m_value.value(),
           lwe_key.q_box.currentText()) == (128, 256, "12289"))
    check("LWE 密钥页默认公钥私钥保存位置分开",
          lwe_key.public_field.path().endswith(".lwepub")
          and lwe_key.secret_field.path().endswith(".lwepk"),
          (lwe_key.public_field.path(), lwe_key.secret_field.path()))
    password_edits = [edit for edit in lwe_key.findChildren(QLineEdit)
                      if edit.echoMode() == QLineEdit.EchoMode.Password]
    check("LWE 创建密钥页没有私钥口令输入框", not password_edits,
          len(password_edits))
    save_buttons = [button.text() for button in lwe_key.findChildren(QPushButton)]
    check("LWE 创建密钥页只有一个「保存到文件」按钮",
          save_buttons.count("保存到文件") == 1
          and "保存公钥" not in save_buttons and "保存私钥" not in save_buttons,
          save_buttons)
    check("LWE 密钥页的保存按钮文字正确",
          lwe_key.save_button.text() == "保存到文件", lwe_key.save_button.text())
    lwe_key._generate()
    wait(app, 3.0)
    process(app, 3)
    check("LWE 密钥页能生成公私钥",
          lwe_key.params is not None and lwe_key.keys is not None)
    check("LWE 密钥页截断显示公钥与私钥",
          "A（256 行 × 128 列" in lwe_key.pub_view.toPlainText()
          and "s（128 个" in lwe_key.sec_view.toPlainText())
    key_dir = tempfile.mkdtemp(prefix="lwe-smoke-keys-")
    stamp = int(time.time())
    pub_path = os.path.join(key_dir, "lwe-smoke-%d.lwepub" % stamp)
    sec_path = os.path.join(key_dir, "lwe-smoke-%d.lwepk" % stamp)
    legacy_path = os.path.join(key_dir, "lwe-legacy-%d.lwekey" % stamp)
    lwe_key.public_field.set_path(pub_path)
    lwe_key.secret_field.set_path(sec_path)
    lwe_key.save_button.click()
    process(app, 3)
    check("LWE 密钥页一次保存写出 .lwepub 与 .lwepk 两个文件",
          os.path.isfile(pub_path) and os.path.isfile(sec_path),
          (pub_path, sec_path))
    check("LWE 密钥页保存结果同时写明两个文件路径与无口令状态",
          pub_path in lwe_key.save_message.text()
          and sec_path in lwe_key.save_message.text()
          and "未设置口令" in lwe_key.save_message.text(),
          lwe_key.save_message.text())
    check("LWE 创建密钥页保存的私钥默认没有口令",
          os.path.isfile(sec_path) and not lattice.secret_is_encrypted(sec_path))
    locked_path = os.path.join(key_dir, "lwe-smoke-%d-locked.lwepk" % stamp)
    lattice.save_secret(locked_path, lwe_key.params, lwe_key.keys, password="LWE-口令")
    with open(locked_path, "rb") as stream:
        locked_raw = stream.read()
    check("LWE 带口令私钥样本使用 Encrypted: 头",
          locked_raw.startswith(b"-----BEGIN LWE PRIVATE KEY-----\nEncrypted:"),
          locked_raw[:48])
    lwe_key.scroll.verticalScrollBar().setValue(lwe_key.scroll.verticalScrollBar().maximum())
    process(app)
    path, painted = grab(app, lwe_key, "45b-lwe-key-save")
    check("LWE 密钥页单保存按钮与结果截图非空白", painted, path)
    lwe_key.scroll.verticalScrollBar().setValue(0)
    process(app)
    saved_params, saved_public = lattice.load_public(pub_path)
    saved_secret_params, saved_secret = lattice.load_secret(sec_path)
    check("LWE 密钥文件能读回同一组公钥与私钥",
          saved_params == lwe_key.params and saved_secret_params == lwe_key.params
          and saved_public["A"].shape == (256, 128)
          and saved_secret["s"].shape == (128,))
    check("LWE 读取的公钥文件不含 s", "s" not in saved_public)
    with open(pub_path, "rb") as stream:
        public_raw = stream.read()
    check("LWE 公钥文件里搜不到私钥 s 的字节",
          lwe_key.keys["s"].astype(np.int32).tobytes() not in public_raw)
    lwe_key._copy_public()
    process(app)
    public_clip = QApplication.clipboard().text()
    check("LWE 复制公钥只给摘要并说明不含私钥",
          "公钥摘要" in public_clip and "没有私钥 s" in public_clip, public_clip[:80])
    with open(legacy_path, "wb") as stream:
        np.savez(stream,
                 params=np.array([lwe_key.params.n, lwe_key.params.m, lwe_key.params.q],
                                 dtype=np.int64),
                 sigma=np.float64(lwe_key.params.sigma),
                 A=lwe_key.keys["A"].astype(np.int32),
                 b=lwe_key.keys["b"].astype(np.int32),
                 s=lwe_key.keys["s"].astype(np.int32))
    path, painted = grab(app, lwe_key, "45-lwe-key")
    check("LWE 密钥页截图非空白", painted, path)
    lwe_key.close()

    # LWE 私钥设置使用密码页：预览、添加、去除、修改与两次输入校验
    lwe_pwd = LwePwdPage()
    lwe_pwd.move(-4200, 0)
    lwe_pwd.resize(1100, 860)
    lwe_pwd.show()
    process(app)
    cycle_path = os.path.join(key_dir, "lwe-smoke-%d-pwd.lwepk" % stamp)
    lattice.save_secret(cycle_path, lwe_key.params, lwe_key.keys)
    lwe_pwd.path_field.set_path(cycle_path)
    lwe_pwd._preview()
    process(app)
    check("LWE 口令页预览无口令私钥时显示参数与 s 摘要",
          "参数：" in lwe_pwd.view.toPlainText()
          and "s（128 个" in lwe_pwd.view.toPlainText()
          and "没有口令" in lwe_pwd.view.toPlainText(),
          lwe_pwd.view.toPlainText()[:120])
    pwd_buttons = [button.text() for button in lwe_pwd.findChildren(QPushButton)]
    check("LWE 口令页有添加、去除、修改三个按钮",
          all(text in pwd_buttons for text in ("添加口令", "去除口令", "修改口令")),
          pwd_buttons)
    check("LWE 口令页提示操作前备份",
          any("备份" in label.text() for label in lwe_pwd.findChildren(QLabel)))
    lwe_pwd.new_password.setText("LWE-新口令")
    lwe_pwd.confirm_new_password.setText("LWE-新口令-错")
    lwe_pwd._add()
    check("LWE 口令页两次新口令不一致时报错且不改文件",
          "不一致" in lwe_pwd.message.text()
          and not lattice.secret_is_encrypted(cycle_path),
          lwe_pwd.message.text())
    lwe_pwd.confirm_new_password.setText("LWE-新口令")
    lwe_pwd._add()
    process(app)
    with open(cycle_path, "rb") as stream:
        cycle_raw = stream.read()
    check("LWE 口令页添加口令后文件使用 Encrypted: 容器",
          lattice.secret_is_encrypted(cycle_path)
          and cycle_raw.startswith(b"-----BEGIN LWE PRIVATE KEY-----\nEncrypted:"),
          cycle_raw[:48])
    check("LWE 口令页添加成功后提示文件已更新",
          "已添加口令" in lwe_pwd.message.text()
          and "已更新" in lwe_pwd.message.text(),
          lwe_pwd.message.text())
    lwe_pwd.old_password.setText("错误口令")
    lwe_pwd._remove()
    check("LWE 口令页当前口令错误时拒绝去除",
          "口令错误" in lwe_pwd.message.text()
          and lattice.secret_is_encrypted(cycle_path),
          lwe_pwd.message.text())
    lwe_pwd.old_password.setText("LWE-新口令")
    lwe_pwd._remove()
    process(app)
    check("LWE 口令页去除口令后文件不再带口令且能读回",
          not lattice.secret_is_encrypted(cycle_path)
          and "已去除口令" in lwe_pwd.message.text()
          and np.array_equal(lattice.load_secret(cycle_path)[1]["s"], lwe_key.keys["s"]),
          lwe_pwd.message.text())
    lwe_pwd.new_password.setText("口令-1")
    lwe_pwd.confirm_new_password.setText("口令-1")
    lwe_pwd._add()
    process(app)
    lwe_pwd.old_password.setText("口令-1")
    lwe_pwd.new_password.setText("口令-2")
    lwe_pwd.confirm_new_password.setText("口令-2")
    lwe_pwd._change()
    process(app)
    old_failed = False
    try:
        lattice.load_secret(cycle_path, password="口令-1")
    except ValueError:
        old_failed = True
    check("LWE 口令页修改口令后旧口令失效、新口令可读",
          old_failed and "口令已修改" in lwe_pwd.message.text()
          and np.array_equal(
              lattice.load_secret(cycle_path, password="口令-2")[1]["s"],
              lwe_key.keys["s"]),
          lwe_pwd.message.text())
    lwe_pwd.old_password.setText("口令-2")
    lwe_pwd._preview()
    process(app, 3)
    check("LWE 口令页用当前口令预览带口令私钥",
          "已带口令" in lwe_pwd.status.text()
          and "参数：" in lwe_pwd.view.toPlainText(),
          (lwe_pwd.status.text(), lwe_pwd.view.toPlainText()[:80]))
    path, painted = grab(app, lwe_pwd, "45c-lwe-pwd")
    check("LWE 私钥设置使用密码页截图非空白", painted, path)
    lwe_pwd.new_password.setText("口令-3")
    lwe_pwd.confirm_new_password.setText("口令-4")
    lwe_pwd._change()
    check("LWE 口令页修改时两次新口令不一致则不执行",
          "不一致" in lwe_pwd.message.text()
          and np.array_equal(
              lattice.load_secret(cycle_path, password="口令-2")[1]["s"],
              lwe_key.keys["s"]),
          lwe_pwd.message.text())
    lwe_pwd.close()

    # LWE 文字页：临时密钥、Base64 往返、余量统计、sigma=2000 失败
    lwe_text = LweTextPage()
    lwe_text.move(-4200, 0)
    lwe_text.resize(1220, 900)
    lwe_text.show()
    process(app)
    lwe_text._temp_keypair()
    wait(app, 3.0)
    process(app, 3)
    check("LWE 文字页能临时生成密钥对",
          lwe_text.params is not None and lwe_text.secret is not None)
    lwe_text.plain.setPlainText("LWE 往返测试")
    lwe_text._encrypt()
    wait(app, 5.0)
    process(app, 3)
    lwe_cipher = lwe_text.cipher_out.toPlainText()
    check("LWE 文字页输出 Base64 密文",
          bool(lwe_cipher) and lwe_cipher.startswith("TFdFMQ"), lwe_cipher[:8])
    try:
        compact_ok = base64.b64decode(lwe_cipher, validate=True).startswith(b"LWE1")
    except Exception:                   # noqa: BLE001 - 坏 Base64 直接算失败
        compact_ok = False
    check("LWE 文字页密文是紧凑二进制头", compact_ok)
    check("LWE 文字页加密后试解成功并显示余量",
          "128/128" in lwe_text.encrypt_message.text()
          and "试解成功：128 / 128" in lwe_text.stats_view.toPlainText(),
          (lwe_text.encrypt_message.text(), lwe_text.stats_view.toPlainText()[:60]))
    lwe_text.cipher_in.setPlainText(lwe_cipher)
    lwe_text._decrypt()
    wait(app, 5.0)
    process(app, 3)
    check("LWE 文字页解密还原原文",
          lwe_text.plain_out.toPlainText() == "LWE 往返测试",
          lwe_text.plain_out.toPlainText())
    path, painted = grab(app, lwe_text, "46-lwe-text")
    check("LWE 文字页截图非空白", painted, path)

    lwe_text.pub_field.set_path(pub_path)
    lwe_text._load_public()
    process(app)
    check("LWE 文字页载入 .lwepub 后公钥就绪、私钥为空",
          lwe_text.public is not None and lwe_text.secret is None)
    lwe_text.plain.setPlainText("拆分密钥往返")
    lwe_text._encrypt()
    wait(app, 5.0)
    process(app, 3)
    only_public_cipher = lwe_text.cipher_out.toPlainText()
    check("LWE 文字页只有公钥时也能加密",
          bool(only_public_cipher)
          and "未载入私钥" in lwe_text.stats_view.toPlainText(),
          (only_public_cipher[:8], lwe_text.stats_view.toPlainText()[:40]))
    lwe_text.sec_field.set_path("")
    lwe_text.cipher_in.setPlainText(only_public_cipher)
    lwe_text._decrypt()
    process(app)
    check("LWE 文字页只有公钥时解密被拒绝",
          "解密只需要私钥" in lwe_text.decrypt_message.text(),
          lwe_text.decrypt_message.text())
    lwe_text.pub_field.set_path(sec_path)
    lwe_text._load_public()
    process(app)
    check("LWE 文字页把私钥文件当公钥载入时明确报错",
          "加密只需要公钥" in lwe_text.encrypt_message.text(),
          lwe_text.encrypt_message.text())
    lwe_text.pub_field.set_path(legacy_path)
    lwe_text._load_public()
    process(app)
    check("LWE 文字页载入旧 .lwekey 时提示旧格式且公钥不含 s",
          "旧格式" in lwe_text.encrypt_message.text() and "s" not in lwe_text.public,
          lwe_text.encrypt_message.text())
    path, painted = grab(app, lwe_text, "47-lwe-legacy")
    check("LWE 旧格式提示截图非空白", painted, path)
    lwe_text.pub_field.set_path(pub_path)
    lwe_text.sec_field.set_path(sec_path)
    lwe_text._load_public()
    lwe_text._load_private()
    process(app)
    check("LWE 文字页分别载入 .lwepub 与 .lwepk",
          lwe_text.public is not None and lwe_text.secret is not None)
    lwe_text.cipher_in.setPlainText(only_public_cipher)
    lwe_text._decrypt()
    wait(app, 5.0)
    process(app, 3)
    check("LWE 文字页用拆分后的私钥解回公钥密文",
          lwe_text.plain_out.toPlainText() == "拆分密钥往返",
          lwe_text.plain_out.toPlainText())
    lwe_text.pub_field.set_path("")
    lwe_text.public = None
    lwe_text._encrypt()
    process(app)
    check("LWE 文字页只有私钥时加密被拒绝并提示加密只需要公钥",
          "加密只需要公钥" in lwe_text.encrypt_message.text(),
          lwe_text.encrypt_message.text())

    lwe_text.sigma_value.setValue(2000)
    process(app)
    check("LWE 参数改动后要求重新生成密钥",
          "参数已修改" in lwe_text.key_status.text(), lwe_text.key_status.text())
    lwe_text._temp_keypair()
    wait(app, 3.0)
    lwe_text._encrypt()
    wait(app, 5.0)
    process(app, 3)
    check("LWE 文字页 sigma=2000 时试解开始出错",
          "只对" in lwe_text.encrypt_message.text(), lwe_text.encrypt_message.text())
    lwe_text.cipher_in.setPlainText(lwe_text.cipher_out.toPlainText())
    lwe_text._decrypt()
    wait(app, 5.0)
    process(app, 3)
    check("LWE 文字页噪声大时仍给出余量统计",
          "平均余量" in lwe_text.decrypt_stats.text(), lwe_text.decrypt_stats.text())
    path, painted = grab(app, lwe_text, "47-lwe-text-noise")
    check("LWE 噪声演示截图非空白", painted, path)

    lwe_text.pub_field.set_path(legacy_path)
    process(app)
    lwe_text.pub_field.set_path(pub_path)
    process(app)
    check("LWE 文字页公钥路径变化后自动载入",
          lwe_text.public is not None
          and np.array_equal(lwe_text.public["A"], lwe_key.keys["A"])
          and lwe_text._public_dirty is False,
          lwe_text.encrypt_message.text())
    lwe_text.sec_password.setText("错误口令")
    lwe_text.sec_field.set_path(locked_path)
    process(app)
    check("LWE 文字页带口令私钥口令错误时页内提示",
          "口令错误" in lwe_text.decrypt_message.text()
          and lwe_text.secret is None,
          (lwe_text.decrypt_message.text(), lwe_text.secret is None))
    lwe_text.sec_password.setText("LWE-口令")
    process(app)
    check("LWE 文字页输入正确口令后自动载入私钥",
          lwe_text.secret is not None
          and np.array_equal(lwe_text.secret, lwe_key.keys["s"])
          and lwe_text._secret_dirty is False,
          lwe_text.decrypt_message.text())
    path, painted = grab(app, lwe_text, "67-lwe-text-password")
    check("LWE 文字页私钥口令截图非空白", painted, path)
    lwe_text.public = None
    lwe_text._public_dirty = True
    lwe_text.plain.clear()
    lwe_text._encrypt()
    process(app)
    check("LWE 文字页点击加密前补载入公钥",
          lwe_text.public is not None
          and "请先输入要加密的文字" in lwe_text.encrypt_message.text(),
          lwe_text.encrypt_message.text())
    lwe_text.secret = None
    lwe_text._secret_dirty = True
    lwe_text.cipher_in.clear()
    lwe_text._decrypt()
    process(app)
    check("LWE 文字页点击解密前补载入带口令私钥",
          lwe_text.secret is not None
          and np.array_equal(lwe_text.secret, lwe_key.keys["s"])
          and "请先粘贴要解密的密文" in lwe_text.decrypt_message.text(),
          lwe_text.decrypt_message.text())
    lwe_text.close()

    # LWE 文件页：临时密钥、单文件往返、文件夹只处理第一层、密文头
    lwe_file = LweFilePage()
    lwe_file.move(-4200, 0)
    lwe_file.resize(1220, 940)
    lwe_file.show()
    process(app)
    check("LWE 文件页公钥输入在加密卡内",
          card_of(lwe_file.pub_field) is lwe_file.encrypt_card,
          card_of(lwe_file.pub_field))
    check("LWE 文件页私钥输入在解密卡内",
          card_of(lwe_file.sec_field) is lwe_file.decrypt_card,
          card_of(lwe_file.sec_field))
    key_viewport = lwe_file.scroll.viewport().rect()
    pub_corner = lwe_file.pub_field.mapTo(lwe_file.scroll.viewport(), QPoint(0, 0))
    sec_corner = lwe_file.sec_field.mapTo(lwe_file.scroll.viewport(), QPoint(0, 0))
    check("LWE 文件页打开时公钥与私钥输入都可见",
          lwe_file.pub_field.isVisible() and lwe_file.sec_field.isVisible()
          and key_viewport.contains(pub_corner)
          and key_viewport.contains(sec_corner),
          (pub_corner, sec_corner, key_viewport))
    lwe_file.resize(900, 940)
    process(app, 3)
    check("LWE 文件页 900 宽时左右两栏等宽且顶部对齐",
          lwe_file.encrypt_card.width() == lwe_file.decrypt_card.width()
          and lwe_file.encrypt_card.mapTo(lwe_file, QPoint(0, 0)).y()
          == lwe_file.decrypt_card.mapTo(lwe_file, QPoint(0, 0)).y(),
          (lwe_file.encrypt_card.width(), lwe_file.decrypt_card.width(),
           lwe_file.encrypt_card.mapTo(lwe_file, QPoint(0, 0)).y(),
           lwe_file.decrypt_card.mapTo(lwe_file, QPoint(0, 0)).y()))
    check("LWE 文件页 900 宽时没有横向滚动条",
          lwe_file.scroll.horizontalScrollBar().maximum() == 0
          and lwe_file.column.width() <= lwe_file.scroll.viewport().width(),
          (lwe_file.scroll.horizontalScrollBar().maximum(),
           lwe_file.column.width(), lwe_file.scroll.viewport().width()))
    path, painted = grab(app, lwe_file, "48b-lwe-file-900")
    check("LWE 文件页 900 宽截图非空白", painted, path)
    lwe_file.resize(1220, 940)
    process(app, 3)
    check("LWE 文件页有文件与文件夹两种目标",
          lwe_file.enc_target.file_radio.text() == "单个文件"
          and "整个文件夹" in lwe_file.enc_target.folder_radio.text(),
          lwe_file.enc_target.file_radio.text())
    check("LWE 文件页默认输出扩展名说明是 .lwefile",
          any(".lwefile" in label.text() for label in lwe_file.findChildren(QLabel)))
    check("LWE 文件页加密大小选项与斑马线参数齐全",
          [lwe_file.size_choice.itemText(i) for i in range(lwe_file.size_choice.count())]
          == list(lattice.FILE_SIZE_CHOICES)
          and hasattr(lwe_file, "custom_units")
          and hasattr(lwe_file, "zebra_begin") and hasattr(lwe_file, "zebra_end")
          and hasattr(lwe_file, "zebra_width") and hasattr(lwe_file, "zebra_number"),
          [lwe_file.size_choice.itemText(i) for i in range(lwe_file.size_choice.count())])
    check("LWE 文件页默认隐藏自定义长度与斑马线参数",
          not lwe_file.custom_row.isVisible() and not lwe_file.zebra_holder.isVisible())
    check("LWE 文件页没有载入公钥/载入私钥按钮",
          not any(button.text() in ("载入公钥", "载入私钥")
                  for button in lwe_file.findChildren(QPushButton)))
    lwe_file._temp_keypair()
    wait(app, 3.0)
    process(app, 3)
    check("LWE 文件页能临时生成密钥对",
          lwe_file.params is not None and lwe_file.secret is not None)
    file_root = tempfile.mkdtemp(prefix="lwe-file-smoke-")
    source_path = os.path.join(file_root, "payload.bin")
    payload = b"LWE file payload " * 4096
    with open(source_path, "wb") as stream:
        stream.write(payload)
    lwe_file.enc_target.file_field.set_path(source_path)
    lwe_file._encrypt()
    wait(app, 6.0)
    process(app, 3)
    encrypted_path = source_path + ".lwefile"
    check("LWE 文件页写出 .lwefile 密文", os.path.isfile(encrypted_path), encrypted_path)
    with open(encrypted_path, "rb") as stream:
        magic = stream.read(5)
    check("LWE 文件页密文以 LWEF1 头开始", magic == b"LWEF1", magic)
    check("LWE 文件页加密后进度条隐藏", not lwe_file.enc_bar.isVisible())
    check("LWE 文件页日志记录加密成功",
          "[加密成功]" in lwe_file.log.toPlainText(), lwe_file.log.toPlainText()[:60])
    lwe_file.dec_target.file_field.set_path(encrypted_path)
    lwe_file._decrypt()
    wait(app, 6.0)
    process(app, 3)
    restored_path = os.path.join(file_root, "payload_LWE_Decrypted.bin")
    check("LWE 文件页解密结果不覆盖原文件",
          os.path.isfile(restored_path) and os.path.isfile(source_path), restored_path)
    with open(restored_path, "rb") as stream:
        check("LWE 文件页解密还原内容", stream.read() == payload)
    check("LWE 文件页日志记录解密成功",
          "[解密成功]" in lwe_file.log.toPlainText(), lwe_file.log.toPlainText()[-80:])

    batch_dir = os.path.join(file_root, "batch")
    os.makedirs(os.path.join(batch_dir, "nested"))
    for name, content in (("one.txt", b"one" * 100), ("two.txt", b"two" * 100)):
        with open(os.path.join(batch_dir, name), "wb") as stream:
            stream.write(content)
    with open(os.path.join(batch_dir, "nested", "deep.txt"), "wb") as stream:
        stream.write(b"deep")
    lwe_file.enc_target.folder_radio.setChecked(True)
    lwe_file.enc_target.folder_field.set_path(batch_dir)
    lwe_file._encrypt()
    wait(app, 6.0)
    process(app, 3)
    encrypted_dir = os.path.join(batch_dir, "LWE_Encrypted")
    check("LWE 文件页文件夹只加密第一层",
          sorted(os.listdir(encrypted_dir)) == ["one.txt.lwefile", "two.txt.lwefile"],
          sorted(os.listdir(encrypted_dir)))
    check("LWE 文件页文件夹加密统计 2 个成功",
          "2 个成功" in lwe_file.enc_status.text(), lwe_file.enc_status.text())
    lwe_file.dec_target.folder_radio.setChecked(True)
    lwe_file.dec_target.folder_field.set_path(encrypted_dir)
    lwe_file._decrypt()
    wait(app, 6.0)
    process(app, 3)
    restored_dir = os.path.join(encrypted_dir, "LWE_Decrypted")
    check("LWE 文件页文件夹解密输出到 LWE_Decrypted",
          sorted(os.listdir(restored_dir))
          == ["one_LWE_Decrypted.txt", "two_LWE_Decrypted.txt"],
          sorted(os.listdir(restored_dir)))
    with open(os.path.join(restored_dir, "two_LWE_Decrypted.txt"), "rb") as stream:
        check("LWE 文件页文件夹解密内容一致", stream.read() == b"two" * 100)

    zebra_batch = os.path.join(file_root, "zebra-batch")
    os.makedirs(zebra_batch)
    zebra_payloads = {}
    for name, size in (("small.bin", 300), ("medium.bin", 2048),
                       ("large.bin", 20480), ("shuiyin.png", 1213)):
        content = bytes((i * 37 + 11) % 256 for i in range(size))
        zebra_payloads[name] = content
        with open(os.path.join(zebra_batch, name), "wb") as stream:
            stream.write(content)
    lwe_file.enc_target.folder_radio.setChecked(True)
    lwe_file.enc_target.folder_field.set_path(zebra_batch)
    lwe_file.size_choice.setCurrentText(lattice.ZEBRA)
    lwe_file.zebra_unit.setCurrentIndex(0)
    lwe_file.zebra_begin.setText("0")
    lwe_file.zebra_end.setText("100")
    lwe_file.zebra_width.setText("11")
    lwe_file.zebra_number.setText("31")
    process(app)
    lwe_file._encrypt()
    wait(app, 6.0)
    process(app, 3)
    lwe_zebra_out = os.path.join(zebra_batch, "LWE_Encrypted")
    lwe_zebra_names = sorted(zebra_payloads)
    lwe_zebra_files = (sorted(os.listdir(lwe_zebra_out))
                       if os.path.isdir(lwe_zebra_out) else [])
    check("LWE 文件页图一斑马线参数：文件夹里 300B/2KB/20KB/1213B 全部加密成功不截断",
          lwe_zebra_files == [name + ".lwefile" for name in lwe_zebra_names]
          and "4 个成功，0 个失败" in lwe_file.enc_status.text(),
          (lwe_file.enc_status.text(), lwe_zebra_files))
    lwe_file.dec_target.folder_radio.setChecked(True)
    lwe_file.dec_target.folder_field.set_path(lwe_zebra_out)
    lwe_file._decrypt()
    wait(app, 6.0)
    process(app, 3)
    lwe_zebra_restored_dir = os.path.join(lwe_zebra_out, "LWE_Decrypted")
    lwe_zebra_same = {}
    for name in lwe_zebra_names:
        stem, extension = os.path.splitext(name)
        restored_path = os.path.join(lwe_zebra_restored_dir,
                                     stem + "_LWE_Decrypted" + extension)
        same = False
        if os.path.isfile(restored_path):
            with open(restored_path, "rb") as stream:
                same = stream.read() == zebra_payloads[name]
        lwe_zebra_same[name] = same
    check("LWE 文件页图一斑马线参数：文件夹小文件解密逐字节一致",
          len(lwe_zebra_same) == 4 and all(lwe_zebra_same.values()),
          (lwe_zebra_same, lwe_file.dec_status.text()))
    lwe_file.size_choice.setCurrentText(lattice.FULL_FILE)
    process(app)

    lwe_file.pub_field.set_path(pub_path)
    process(app)
    check("LWE 文件页公钥路径变化后自动载入",
          lwe_file.public is not None
          and np.array_equal(lwe_file.public["A"], lwe_key.keys["A"])
          and lwe_file._public_dirty is False,
          lwe_file.key_status.text())
    lwe_file._load_public()
    lwe_file.sec_field.set_path(sec_path)
    process(app)
    check("LWE 文件页私钥路径变化后自动载入",
          lwe_file.secret is not None
          and np.array_equal(lwe_file.secret, lwe_key.keys["s"])
          and lwe_file._secret_dirty is False,
          lwe_file.key_status.text())
    lwe_file._load_secret()
    process(app)
    check("LWE 文件页分别载入 .lwepub 与 .lwepk",
          lwe_file.public is not None and lwe_file.secret is not None)
    lwe_file.pub_field.set_path(sec_path)
    lwe_file._load_public()
    process(app)
    check("LWE 文件页把私钥文件当公钥载入时明确报错",
          "加密只需要公钥" in lwe_file.key_status.text(), lwe_file.key_status.text())
    lwe_file.sec_field.set_path(pub_path)
    lwe_file._load_secret()
    process(app)
    check("LWE 文件页把公钥文件当私钥载入时明确报错",
          "解密需要私钥" in lwe_file.key_status.text(), lwe_file.key_status.text())
    lwe_file.pub_field.set_path(legacy_path)
    lwe_file._load_public()
    process(app)
    check("LWE 文件页载入旧 .lwekey 时提示旧格式且公钥不含 s",
          "旧格式" in lwe_file.key_status.text()
          and lwe_file.public is not None and "s" not in lwe_file.public,
          lwe_file.key_status.text())
    lwe_file.pub_field.set_path(pub_path)
    lwe_file.sec_field.set_path(sec_path)
    lwe_file._load_public()
    lwe_file._load_secret()
    process(app)
    path, painted = grab(app, lwe_file, "48-lwe-file")
    check("LWE 文件页截图非空白", painted, path)
    lwe_file.sec_field.set_path("")
    lwe_file.secret = None
    lwe_file._decrypt()
    process(app)
    check("LWE 文件页只有公钥时解密被拒绝",
          "解密只需要私钥" in lwe_file.dec_status.text(), lwe_file.dec_status.text())
    lwe_file.sec_field.set_path(sec_path)
    lwe_file.pub_field.set_path("")
    lwe_file.public = None
    lwe_file.secret = saved_secret["s"]
    lwe_file._encrypt()
    process(app)
    check("LWE 文件页只有私钥时加密被拒绝并提示加密只需要公钥",
          "加密只需要公钥" in lwe_file.enc_status.text(), lwe_file.enc_status.text())
    lwe_file.pub_field.set_path(pub_path)

    lwe_file.sec_password.setText("错误口令")
    lwe_file.sec_field.set_path(locked_path)
    process(app)
    check("LWE 文件页带口令私钥口令错误时页内提示",
          "口令错误" in lwe_file.key_status.text() and lwe_file._secret_dirty,
          lwe_file.key_status.text())
    lwe_file.sec_password.setText("LWE-口令")
    process(app)
    check("LWE 文件页输入正确口令后自动载入私钥",
          lwe_file.secret is not None
          and np.array_equal(lwe_file.secret, lwe_key.keys["s"])
          and lwe_file._secret_dirty is False,
          lwe_file.key_status.text())
    path, painted = grab(app, lwe_file, "69-lwe-file-password")
    check("LWE 文件页私钥口令截图非空白", painted, path)
    lwe_file.public = None
    lwe_file._public_dirty = True
    lwe_file.enc_target.clear()
    lwe_file._encrypt()
    process(app)
    check("LWE 文件页点击加密前补载入公钥",
          lwe_file.public is not None
          and "请先选择要加密的文件或文件夹" in lwe_file.enc_status.text(),
          lwe_file.enc_status.text())
    lwe_file.secret = None
    lwe_file._secret_dirty = True
    lwe_file.dec_target.clear()
    lwe_file._decrypt()
    process(app)
    check("LWE 文件页点击解密前补载入带口令私钥",
          lwe_file.secret is not None
          and np.array_equal(lwe_file.secret, lwe_key.keys["s"])
          and "请先选择要解密的文件或文件夹" in lwe_file.dec_status.text(),
          lwe_file.dec_status.text())
    lwe_file.close()

    # 二维格问题演示：滑块、点击设点、约减、Babai 与邻域最近
    demo = LatticeDemoPage()
    demo.move(-4200, 0)
    demo.resize(1160, 1020)
    demo.show()
    process(app, 3)
    check("格演示默认基是 (4, 1) 与 (1, 3)", demo.basis == [[4, 1], [1, 3]], demo.basis)
    check("格演示默认约减基是 (1, 3) 与 (3, -2)",
          demo.reduced == [[1, 3], [3, -2]], demo.reduced)
    check("格演示 Babai 结果在该格上", demo.nearest_is_on_lattice(demo.babai_point))
    check("格演示邻域最近点在该格上", demo.nearest_is_on_lattice(demo.nearest_point))
    check("格演示巴贝距离不小于穷举最近点",
          demo.nearest_distance <= demo.babai_distance + 1e-9,
          (demo.nearest_distance, demo.babai_distance))
    demo._set_target(5.5, -3.2)
    process(app)
    check("格演示点画布能设目标点", demo.target == (5.5, -3.2), demo.target)
    check("格演示目标点变化后结果跟着更新",
          demo.nearest_is_on_lattice(demo.nearest_point)
          and "目标点 t=(5.5, -3.2)" in demo.report_text.toPlainText(),
          demo.report_text.toPlainText()[:80])
    check("格演示图例包含六种元素",
          all(word in demo.legend.text()
              for word in ("格点", "原始基", "约减", "目标点", "Babai", "邻域最近")),
          demo.legend.text())
    demo.b1x_slider.setValue(1)
    demo.b1y_slider.setValue(2)
    demo.b2x_slider.setValue(2)
    demo.b2y_slider.setValue(4)
    process(app)
    check("格演示两向量共线时给出提示",
          "共线" in demo.basis_status.text(), demo.basis_status.text())
    path, painted = grab(app, demo, "49-lattice-demo-collinear")
    check("格演示共线状态截图非空白", painted, path)
    demo._reset()
    process(app)
    check("格演示重置回默认基", demo.basis == [[4, 1], [1, 3]], demo.basis)

    span = demo.canvas.view_span()
    check("格演示画布视野收到基向量附近", max(span) < 20, span)
    lattice_points = demo.canvas.visible_lattice_points()
    check("格演示画布上仍是斜网格", len(lattice_points) >= 9, len(lattice_points))
    first_vector = demo.canvas._to_scene(demo.basis[0])
    first_screen = math.hypot(first_vector.x(), first_vector.y()) * demo.canvas.transform().m11()
    check("格演示基向量占到画布高度的四成",
          first_screen / demo.canvas.viewport().height() >= 0.35,
          (round(first_screen, 1), demo.canvas.viewport().height()))
    determinant_line, length_line = demo.canvas.hud_lines()
    check("格演示左下角显示行列式绝对值", "11.00" in determinant_line, determinant_line)
    check("格演示左下角显示约减前后的基向量长度",
          all(token in length_line for token in ("|b₁|", "|b₂|", "|g₁|", "|g₂|", "→")),
          length_line)
    hud_image = demo.canvas.grab().toImage()
    hud_dark = dark_pixels(hud_image, 0, hud_image.height() - 90,
                           int(hud_image.width() * 0.45), 90)
    check("格演示左下角的两行小字真的画出来了", hud_dark >= 200, hud_dark)

    before_rect = demo.canvas.sceneRect()
    demo.b1x_slider.setValue(8)
    demo.b2x_slider.setValue(-8)
    process(app)
    after_rect = demo.canvas.sceneRect()
    check("格演示改基后视野重新适配",
          after_rect.width() > before_rect.width() and max(demo.canvas.view_span()) < 30,
          (before_rect.getRect(), after_rect.getRect()))
    demo._set_target(7.5, 6.5)
    process(app)
    check("格演示目标点挪远后视野跟着扩",
          demo.canvas.sceneRect().contains(demo.canvas._to_scene(demo.target)),
          demo.canvas.sceneRect().getRect())
    demo._reset()
    process(app)
    path, painted = grab(app, demo, "49-lattice-demo")
    check("格演示截图非空白", painted, path)
    demo.close()

    # ML-KEM 标准算法对照
    mlkem = MlKemPage()
    mlkem.move(-4200, 0)
    mlkem.resize(1220, 1020)
    mlkem.show()
    process(app, 3)
    check("ML-KEM 页有 768 与 1024 两种算法",
          [mlkem.algorithm.itemText(index) for index in range(mlkem.algorithm.count())]
          == ["ML-KEM-768", "ML-KEM-1024"])
    if PQC_AVAILABLE:
        check("ML-KEM 页检测到 pqcrypto", mlkem.keygen_button.isEnabled())
        mlkem._keygen()
        wait(app, 3.0)
        process(app, 3)
        check("ML-KEM 页生成 1184 字节公钥",
              mlkem.public_key is not None and len(mlkem.public_key) == 1184,
              None if mlkem.public_key is None else len(mlkem.public_key))
        check("ML-KEM 页显示 2400 字节私钥",
              "私钥 2400 B" in mlkem.sizes_label.text(), mlkem.sizes_label.text())
        check("ML-KEM 页密钥生成耗时已显示",
              "密钥生成" in mlkem.timing_label.text(), mlkem.timing_label.text())
        mlkem._encaps()
        wait(app, 3.0)
        process(app, 3)
        check("ML-KEM 页封装出 1088 字节密文",
              mlkem.ciphertext is not None and len(mlkem.ciphertext) == 1088,
              None if mlkem.ciphertext is None else len(mlkem.ciphertext))
        check("ML-KEM 页共享密钥是 32 字节",
              mlkem.shared_secret is not None and len(mlkem.shared_secret) == 32)
        mlkem._decaps()
        wait(app, 3.0)
        process(app, 3)
        check("ML-KEM 页解封装与封装一致",
              mlkem.shared_secret == mlkem.shared_secret2
              and "一致" in mlkem.status.text(), mlkem.status.text())
        mlkem.algorithm.setCurrentText("ML-KEM-1024")
        process(app, 3)
        check("切换算法清空上一把密钥", mlkem.public_key is None)
        mlkem._keygen()
        wait(app, 3.0)
        process(app, 3)
        check("ML-KEM-1024 生成 1568 字节公钥",
              mlkem.public_key is not None and len(mlkem.public_key) == 1568,
              None if mlkem.public_key is None else len(mlkem.public_key))
        mlkem._benchmark()
        wait(app, 10.0)
        process(app, 3)
        check("ML-KEM 对比表有三行", mlkem.table.rowCount() == 3, mlkem.table.rowCount())
        kem_cells = [mlkem.table.item(0, column).text() for column in range(1, 8)]
        check("ML-KEM-768 对比行的长度正确",
              kem_cells[:4] == ["1184 B", "2400 B", "1088 B", "32 B"], kem_cells)
        lwe_cells = [mlkem.table.item(2, column).text() for column in range(1, 8)]
        check("教学 LWE 对比行的公钥与密文长度正确",
              lwe_cells[0] == "132096 B" and lwe_cells[2] == "66070 B", lwe_cells)
        check("对比表记录了密钥生成、封装、解封装三步耗时",
              all(cell.endswith("ms") for cell in kem_cells[4:]),
              kem_cells[4:])
        check("对比说明给出体积倍数",
              "60.7 倍" in mlkem.bench_status.text(), mlkem.bench_status.text())
    else:
        check("没有 pqcrypto 时三个按钮被禁用",
              not mlkem.keygen_button.isEnabled()
              and not mlkem.encaps_button.isEnabled()
              and not mlkem.decaps_button.isEnabled())
    path, painted = grab(app, mlkem, "50-mlkem")
    check("ML-KEM 页截图非空白", painted, path)
    mlkem.close()

    # pqcrypto 缺失时页面要能打开、禁用按钮并给出中文提示
    import builtins
    import importlib
    import app.pages.mlkem as mlkem_module

    original_import = builtins.__import__

    def blocked_import(name, *args, **kwargs):
        if name == "pqcrypto" or name.startswith("pqcrypto."):
            raise ImportError("模拟未安装 pqcrypto")
        return original_import(name, *args, **kwargs)

    builtins.__import__ = blocked_import
    degraded_page = None
    try:
        degraded = importlib.reload(mlkem_module)
        degraded_page = degraded.MlKemPage()
        degraded_page.move(-4200, 0)
        degraded_page.resize(1100, 800)
        degraded_page.show()
        process(app, 3)
        check("没有 pqcrypto 时 ML-KEM 页仍能打开", degraded_page.isVisible())
        check("没有 pqcrypto 时三个按钮被禁用",
              not degraded_page.keygen_button.isEnabled()
              and not degraded_page.encaps_button.isEnabled()
              and not degraded_page.decaps_button.isEnabled())
        note = degraded_page.dependency_note.text()
        check("没有 pqcrypto 时给出中文依赖提示",
              "pqcrypto" in note and "禁用" in note, note)
    finally:
        builtins.__import__ = original_import
        if degraded_page is not None:
            degraded_page.close()
        importlib.reload(mlkem_module)

    # ML-DSA 数字签名与验签
    mldsa_save_dialog = lattice_sign_page.QFileDialog
    mldsa_dir = tempfile.mkdtemp(prefix="pyside_mldsa_")

    class _MldsaSaveDialog:
        target = ""

        @staticmethod
        def getSaveFileName(*args, **kwargs):
            return _MldsaSaveDialog.target, "ML-DSA 签名 (*.sign)"

    lattice_sign_page.QFileDialog = _MldsaSaveDialog
    mldsa_previous_cwd = os.getcwd()
    os.chdir(mldsa_dir)
    mldsa_page = LatticeSignPage()
    mldsa_page.move(-4200, 0)
    mldsa_page.resize(1220, 1120)
    mldsa_page.show()
    process(app, 3)
    try:
        check("ML-DSA 页能渲染并打开", mldsa_page.isVisible())
        check("ML-DSA 页默认 ML-DSA-65 且可选 44、65、87",
              mldsa_page.algorithm.currentText() == "ML-DSA-65"
              and [mldsa_page.algorithm.itemText(index)
                   for index in range(mldsa_page.algorithm.count())]
              == ["ML-DSA-44", "ML-DSA-65", "ML-DSA-87"])
        check("ML-DSA 页有数字签名与验证签名两栏",
              card_with_title(mldsa_page, "数字签名") is not None
              and card_with_title(mldsa_page, "验证签名") is not None)
        check("ML-DSA 页关键输入控件齐全",
              all(isinstance(field, widgets.PathField) for field in (
                  mldsa_page.private_field, mldsa_page.public_field,
                  mldsa_page.sign_target_field, mldsa_page.verify_target_field,
                  mldsa_page.signature_field))
              and all(isinstance(area, widgets.TextArea) for area in (
                  mldsa_page.sign_text, mldsa_page.verify_text,
                  mldsa_page.signature_out, mldsa_page.signature_text)))
        mldsa_buttons = [button.text() for button in mldsa_page.findChildren(QPushButton)]
        check("ML-DSA 页关键按钮齐全",
              mldsa_page.generate_button.text() == "生成密钥对并保存…"
              and mldsa_page.sign_button.text() == "生成签名"
              and mldsa_page.verify_button.text() == "验签"
              and mldsa_page.save_button.text() == "保存签名到文件"
              and "复制" in mldsa_buttons, mldsa_buttons)
        check("ML-DSA 页有生成口令、确认口令与签名口令三个密码输入框",
              all(isinstance(field, QLineEdit) for field in (
                  mldsa_page.generate_password,
                  mldsa_page.generate_password_confirm,
                  mldsa_page.sign_password))
              and all(field.echoMode() == QLineEdit.EchoMode.Password for field in (
                  mldsa_page.generate_password,
                  mldsa_page.generate_password_confirm,
                  mldsa_page.sign_password))
              and "留空" in mldsa_page.sign_password.placeholderText(),
              (mldsa_page.sign_password.echoMode(),
               mldsa_page.sign_password.placeholderText()))
        check("ML-DSA 页公私钥文件过滤器默认只显示 ML-DSA 扩展名",
              "*.mldsask" in mldsa_page.private_field.file_filter
              and "所有文件" not in mldsa_page.private_field.file_filter
              and "*.mldsapub" in mldsa_page.public_field.file_filter
              and "所有文件" not in mldsa_page.public_field.file_filter,
              (mldsa_page.private_field.file_filter,
               mldsa_page.public_field.file_filter))
        check("ML-DSA 页给参数集加了 FIPS 204 / 安全等级 / 默认 65 的中文说明",
              all(token in mldsa_page.parameter_help.text() for token in (
                  "NIST FIPS 204", "安全等级", "2 / 3 / 5", "越大", "越慢",
                  "默认 ML-DSA-65"))
              and "FIPS 204" in mldsa_page.algorithm.toolTip(),
              (mldsa_page.parameter_help.text(), mldsa_page.algorithm.toolTip()))
        check("ML-DSA 页在说明下方列出三组参数的公钥 / 私钥 / 签名字节数",
              all(token in mldsa_page.parameter_sizes_label.text() for token in (
                  "ML-DSA-44：公钥 1312 B｜私钥 2560 B｜签名 2420 B",
                  "ML-DSA-65：公钥 1952 B｜私钥 4032 B｜签名 3309 B",
                  "ML-DSA-87：公钥 2592 B｜私钥 4896 B｜签名 4627 B"))
              and mldsa_page.parameter_help.geometry().bottom()
              <= mldsa_page.parameter_sizes_label.geometry().top(),
              mldsa_page.parameter_sizes_label.text())
        check("ML-DSA 页初始显示 ML-DSA-65 公钥、私钥、签名长度",
              all(token in mldsa_page.sizes_label.text()
                  for token in ("ML-DSA-65", "公钥 1952 B", "私钥 4032 B", "签名 3309 B")),
              mldsa_page.sizes_label.text())
        check("ML-DSA 页初始耗时尚未运行", mldsa_page.timing_label.text() == "耗时：尚未运行")

        if lattice_sign_page.PQC_AVAILABLE:
            check("ML-DSA 页检测到 pqcrypto 并启用生成、签名、验签按钮",
                  mldsa_page.generate_button.isEnabled()
                  and mldsa_page.sign_button.isEnabled()
                  and mldsa_page.verify_button.isEnabled())
            ml_dsa_public = "demo.mldsapub"
            ml_dsa_private = "demo.mldsask"
            ml_dsa_signature_path = "demo.sign"
            _MldsaSaveDialog.target = ml_dsa_public
            mldsa_page._generate_keypair()
            generated = wait_until(app, lambda: not mldsa_page._busy, 5.0)
            process(app, 3)
            check("ML-DSA 页现场生成密钥对并保存",
                  generated and os.path.isfile(ml_dsa_public)
                  and os.path.isfile(ml_dsa_private)
                  and mldsa_page.public_field.path() == ml_dsa_public
                  and mldsa_page.private_field.path() == ml_dsa_private,
                  mldsa_page.sign_message.text())
            ml_dsa_public_key = lattice_sign_page.mldsa.read_public_key(ml_dsa_public)
            ml_dsa_private_key = lattice_sign_page.mldsa.read_private_key(ml_dsa_private)
            with open(ml_dsa_public, "r", encoding="ascii") as stream:
                ml_dsa_public_text = stream.read()
            with open(ml_dsa_private, "r", encoding="ascii") as stream:
                ml_dsa_private_text = stream.read()
            check("ML-DSA 页生成的公私钥是带参数集头的文本文件",
                  ml_dsa_public_text.startswith("-----BEGIN ML-DSA-65 PUBLIC KEY-----\n")
                  and ml_dsa_private_text.startswith("-----BEGIN ML-DSA-65 PRIVATE KEY-----\n")
                  and ml_dsa_public_key.algorithm == "ML-DSA-65"
                  and ml_dsa_private_key.algorithm == "ML-DSA-65"
                  and len(ml_dsa_public_key.key) == 1952
                  and len(ml_dsa_private_key.key) == 4032)
            check("ML-DSA 页显示密钥生成耗时与三段长度",
                  "密钥生成" in mldsa_page.timing_label.text()
                  and "ms" in mldsa_page.timing_label.text()
                  and all(token in mldsa_page.sizes_label.text()
                          for token in ("公钥 1952 B", "私钥 4032 B", "签名 3309 B")),
                  (mldsa_page.timing_label.text(), mldsa_page.sizes_label.text()))
            ml_dsa_message = "信安工具箱 ML-DSA 签名测试\n保留结尾换行"
            mldsa_page.sign_text.setPlainText(ml_dsa_message)
            mldsa_page._sign()
            signed = wait_until(app, lambda: not mldsa_page._busy, 5.0)
            process(app, 3)
            ml_dsa_signature = mldsa_page.signature_out.toPlainText()
            ml_dsa_raw = b""
            try:
                ml_dsa_raw = base64.b64decode(ml_dsa_signature, validate=True)
            except ValueError:
                pass
            check("ML-DSA 页生成 Base64 签名并提示成功",
                  signed and "签名成功" in mldsa_page.sign_message.text()
                  and "ML-DSA-65" in mldsa_page.sign_message.text()
                  and len(ml_dsa_raw) == 3309,
                  (len(ml_dsa_signature), mldsa_page.sign_message.text()))
            check("ML-DSA 页显示签名耗时",
                  "签名" in mldsa_page.timing_label.text()
                  and "ms" in mldsa_page.timing_label.text(),
                  mldsa_page.timing_label.text())
            check("ML-DSA 页签名成功后保存按钮可用", mldsa_page.save_button.isEnabled())
            _MldsaSaveDialog.target = ml_dsa_signature_path
            mldsa_page._save_signature()
            process(app, 4)
            with open(ml_dsa_signature_path, "r", encoding="ascii") as stream:
                ml_dsa_saved = stream.read()
            check("ML-DSA 保存按钮写出与界面一致的 Base64 .sign 文件",
                  ml_dsa_saved == ml_dsa_signature and "\n" not in ml_dsa_saved
                  and ml_dsa_saved.encode("ascii") == base64.b64encode(ml_dsa_raw),
                  len(ml_dsa_saved))
            check("ML-DSA 保存成功在页内提示已保存",
                  "已保存" in mldsa_page.sign_message.text(),
                  mldsa_page.sign_message.text())
            wait(app, 1.8)
            mldsa_page.signature_text.setPlainText(ml_dsa_signature)
            mldsa_page.verify_text.setPlainText(ml_dsa_message)
            mldsa_page._verify()
            verified = wait_until(app, lambda: not mldsa_page._busy, 5.0)
            process(app, 3)
            check("ML-DSA 页粘贴 Base64 签名验签通过",
                  verified and mldsa_page.verify_result.text() == "数字签名验证通过"
                  and "ML-DSA-65" in mldsa_page.verify_message.text(),
                  (mldsa_page.verify_result.text(), mldsa_page.verify_message.text()))
            check("ML-DSA 页显示验签耗时与公钥、签名长度",
                  "验签" in mldsa_page.timing_label.text()
                  and "ms" in mldsa_page.timing_label.text()
                  and "公钥 1952 B" in mldsa_page.sizes_label.text()
                  and "签名 3309 B" in mldsa_page.sizes_label.text(),
                  (mldsa_page.timing_label.text(), mldsa_page.sizes_label.text()))
            path, painted = grab(app, mldsa_page, "57-lattice-mldsa")
            check("ML-DSA 签名与验签结果页面截图非空白", painted, path)
            mldsa_page._copy_signature()
            process(app, 6)
            check("ML-DSA 复制按钮把 Base64 签名写入剪贴板",
                  QApplication.clipboard().text() == ml_dsa_signature
                  and "已复制" in mldsa_page.sign_message.text(),
                  mldsa_page.sign_message.text())
            wait(app, 1.8)

            mldsa_page.verify_text.setPlainText(ml_dsa_message[:-1])
            mldsa_page._verify()
            tampered = wait_until(app, lambda: not mldsa_page._busy, 5.0)
            process(app, 3)
            check("ML-DSA 页删掉待验文字结尾换行后显示未通过",
                  tampered
                  and mldsa_page.verify_result.text() == "数字签名验证未能通过"
                  and "验签未通过" in mldsa_page.verify_message.text(),
                  (mldsa_page.verify_result.text(), mldsa_page.verify_message.text()))

            mldsa_page.verify_text.setPlainText(ml_dsa_message)
            mldsa_page.signature_file_radio.setChecked(True)
            process(app, 2)
            check("ML-DSA 选择签名文件切换为 .sign 路径输入",
                  mldsa_page.signature_field.isVisible()
                  and not mldsa_page.signature_text.isVisible()
                  and "*.sign" in mldsa_page.signature_field.file_filter)
            mldsa_page.signature_field.set_path(ml_dsa_signature_path)
            mldsa_page._verify()
            verified_from_file = wait_until(
                app, lambda: not mldsa_page._busy, 5.0)
            process(app, 3)
            check("ML-DSA 页从 .sign 文件读取签名并验签通过",
                  verified_from_file
                  and mldsa_page.verify_result.text() == "数字签名验证通过",
                  (mldsa_page.verify_result.text(), mldsa_page.verify_message.text()))

            ml_dsa_source = "message.bin"
            with open(ml_dsa_source, "wb") as stream:
                stream.write(b"ML-DSA \xe4\xbf\xa1\xe5\xae\x89 file \x00\xff\r\n")
            mldsa_page.sign_file_radio.setChecked(True)
            mldsa_page.verify_file_radio.setChecked(True)
            process(app, 2)
            check("ML-DSA 页签文字/文件与验证文字/文件模式可以切换",
                  mldsa_page.sign_target_field.isVisible()
                  and not mldsa_page.sign_text.isVisible()
                  and mldsa_page.verify_target_field.isVisible()
                  and not mldsa_page.verify_text.isVisible())
            mldsa_page.sign_target_field.set_path(ml_dsa_source)
            check("ML-DSA 文件签名默认建议 <原文件名>.sign",
                  mldsa_page._suggested_signature_path()
                  == ml_dsa_source + lattice_sign_page.mldsa.SIGN_SUFFIX)
            mldsa_page._sign()
            file_signed = wait_until(app, lambda: not mldsa_page._busy, 5.0)
            process(app, 3)
            file_signature = mldsa_page.signature_out.toPlainText()
            check("ML-DSA 页签名文件并显示 Base64 签名",
                  file_signed and "签名成功" in mldsa_page.sign_message.text()
                  and len(base64.b64decode(file_signature, validate=True)) == 3309,
                  mldsa_page.sign_message.text())
            check("ML-DSA 文件签完不会自动写出 .sign",
                  not os.path.exists(ml_dsa_source
                                     + lattice_sign_page.mldsa.SIGN_SUFFIX))
            mldsa_page.signature_text_radio.setChecked(True)
            mldsa_page.signature_text.setPlainText(file_signature)
            mldsa_page.verify_target_field.set_path(ml_dsa_source)
            mldsa_page._verify()
            file_verified = wait_until(app, lambda: not mldsa_page._busy, 5.0)
            process(app, 3)
            check("ML-DSA 页对文件签名再验签通过",
                  file_verified
                  and mldsa_page.verify_result.text() == "数字签名验证通过",
                  (mldsa_page.verify_result.text(), mldsa_page.verify_message.text()))
            with open(ml_dsa_source, "ab") as stream:
                stream.write(b"!")
            mldsa_page._verify()
            file_tampered = wait_until(app, lambda: not mldsa_page._busy, 5.0)
            process(app, 3)
            check("ML-DSA 页文件改一字节后验签未通过",
                  file_tampered
                  and mldsa_page.verify_result.text() == "数字签名验证未能通过",
                  (mldsa_page.verify_result.text(), mldsa_page.verify_message.text()))
            mldsa_page._reset_verify()
            process(app, 2)
            check("ML-DSA 重置验签清空输入并回到等待验签",
                  mldsa_page.verify_result.text() == "等待验签"
                  and not mldsa_page.signature_text.toPlainText()
                  and not mldsa_page.signature_field.path()
                  and not mldsa_page.verify_target_field.path())

            mldsa_module = lattice_sign_page.mldsa
            secure_public = "secure.mldsapub"
            secure_private = "secure.mldsask"
            mldsa_page.generate_password.setText("ML-DSA-口令")
            mldsa_page.generate_password_confirm.setText("ML-DSA-口令-不一致")
            _MldsaSaveDialog.target = secure_public
            mldsa_page._generate_keypair()
            process(app, 2)
            check("ML-DSA 页生成口令两次不一致时报错且不生成密钥",
                  not mldsa_page._busy
                  and "不一致" in mldsa_page.sign_message.text()
                  and not os.path.exists(secure_public)
                  and not os.path.exists(secure_private),
                  (mldsa_page.sign_message.text(), os.path.exists(secure_public)))
            mldsa_page.generate_password_confirm.setText("ML-DSA-口令")
            mldsa_page._generate_keypair()
            secure_generated = wait_until(app, lambda: not mldsa_page._busy, 5.0)
            process(app, 3)
            check("ML-DSA 页现场生成带口令的密钥对并提示私钥已加密",
                  secure_generated and os.path.isfile(secure_public)
                  and os.path.isfile(secure_private)
                  and "口令" in mldsa_page.sign_message.text()
                  and "加密" in mldsa_page.sign_message.text(),
                  mldsa_page.sign_message.text())
            with open(secure_private, "r", encoding="ascii") as stream:
                secure_private_text = stream.read()
            check("ML-DSA 页带口令私钥保存为带参数集头的 Encrypted: 容器",
                  secure_private_text.splitlines()[0]
                  == "-----BEGIN ML-DSA-65 PRIVATE KEY-----"
                  and secure_private_text.splitlines()[1] == "Encrypted:"
                  and secure_private_text.rstrip().endswith(
                      "-----END ML-DSA-65 PRIVATE KEY-----")
                  and mldsa_module.is_encrypted_key(secure_private_text))
            secure_public_key = mldsa_module.read_public_key(secure_public)
            secure_missing_pw = ""
            try:
                mldsa_module.read_private_key(secure_private)
            except ValueError as exc:
                secure_missing_pw = str(exc)
            check("ML-DSA 页带口令私钥不输入口令时不能读出",
                  "带口令" in secure_missing_pw
                  and "请输入私钥口令" in secure_missing_pw, secure_missing_pw)
            mldsa_page.sign_word_radio.setChecked(True)
            mldsa_page.sign_text.setPlainText(ml_dsa_message)
            mldsa_page.sign_password.setText("")
            mldsa_page._sign()
            process(app, 2)
            check("ML-DSA 页签名带口令私钥不填口令时页内提示且不出签名",
                  "签名失败" in mldsa_page.sign_message.text()
                  and "口令" in mldsa_page.sign_message.text()
                  and not mldsa_page.signature_out.toPlainText()
                  and not mldsa_page._busy,
                  (mldsa_page.sign_message.text(),
                   len(mldsa_page.signature_out.toPlainText())))
            mldsa_page.sign_password.setText("错误口令")
            mldsa_page._sign()
            process(app, 2)
            check("ML-DSA 页签名带口令私钥输错口令时报口令错误且不出签名",
                  "签名失败" in mldsa_page.sign_message.text()
                  and "口令错误" in mldsa_page.sign_message.text()
                  and not mldsa_page.signature_out.toPlainText()
                  and not mldsa_page._busy,
                  mldsa_page.sign_message.text())
            mldsa_page.sign_password.setText("ML-DSA-口令")
            mldsa_page._sign()
            secure_signed = wait_until(app, lambda: not mldsa_page._busy, 5.0)
            process(app, 3)
            secure_signature = mldsa_page.signature_out.toPlainText()
            check("ML-DSA 页输入正确私钥口令后签名成功并能验签",
                  secure_signed and "签名成功" in mldsa_page.sign_message.text()
                  and len(base64.b64decode(secure_signature, validate=True)) == 3309
                  and mldsa_module.verify_text(
                      ml_dsa_message,
                      base64.b64decode(secure_signature, validate=True),
                      secure_public_key.key, secure_public_key.algorithm).ok is True,
                  (mldsa_page.sign_message.text(), len(secure_signature)))
            path, painted = grab(app, mldsa_page, "57b-lattice-mldsa-password")
            check("ML-DSA 带口令签名结果截图非空白", painted, path)

            mldsa_pwd_source = "pwd_demo.mldsask"
            shutil.copyfile(ml_dsa_private, mldsa_pwd_source)
            mldsa_pwd_page = MlDsaPwdPage()
            mldsa_pwd_page.move(-4200, 0)
            mldsa_pwd_page.resize(1100, 900)
            mldsa_pwd_page.show()
            process(app, 3)
            try:
                check("ML-DSA 口令页能渲染并打开", mldsa_pwd_page.isVisible())
                pwd_buttons = [button.text()
                               for button in mldsa_pwd_page.findChildren(QPushButton)]
                check("ML-DSA 口令页有添加、去除、修改三个按钮",
                      all(text in pwd_buttons
                          for text in ("添加口令", "去除口令", "修改口令")),
                      pwd_buttons)
                check("ML-DSA 口令页提示操作前备份",
                      any("备份" in label.text()
                          for label in mldsa_pwd_page.findChildren(QLabel)))
                check("ML-DSA 口令页的当前、新、确认口令都是密码框",
                      all(field.echoMode() == QLineEdit.EchoMode.Password for field in (
                          mldsa_pwd_page.old_password, mldsa_pwd_page.new_password,
                          mldsa_pwd_page.confirm_new_password)))
                mldsa_pwd_page.path_field.set_path(mldsa_pwd_source)
                mldsa_pwd_page._preview()
                process(app, 2)
                check("ML-DSA 口令页预览无口令私钥显示参数集与无口令状态",
                      "参数集：ML-DSA-65" in mldsa_pwd_page.view.toPlainText()
                      and "没有口令" in mldsa_pwd_page.view.toPlainText()
                      and "没有口令" in mldsa_pwd_page.status.text(),
                      (mldsa_pwd_page.status.text(),
                       mldsa_pwd_page.view.toPlainText()[:120]))
                mldsa_pwd_page.new_password.setText("MLDSA-口令-1")
                mldsa_pwd_page.confirm_new_password.setText("MLDSA-口令-1-错")
                mldsa_pwd_page._add()
                check("ML-DSA 口令页两次新口令不一致时报错且不改文件",
                      "不一致" in mldsa_pwd_page.message.text()
                      and not mldsa_module.is_encrypted_key(
                          mldsa_module.read_private_key_text(mldsa_pwd_source)),
                      mldsa_pwd_page.message.text())
                mldsa_pwd_page.confirm_new_password.setText("MLDSA-口令-1")
                mldsa_pwd_page._add()
                process(app, 2)
                check("ML-DSA 口令页添加口令后文件使用 Encrypted: 容器",
                      "已添加口令" in mldsa_pwd_page.message.text()
                      and mldsa_module.is_encrypted_key(
                          mldsa_module.read_private_key_text(mldsa_pwd_source)))
                check("ML-DSA 口令页添加口令后状态提示文件已更新",
                      "文件已更新" in mldsa_pwd_page.status.text()
                      and "口令：已带口令" in mldsa_pwd_page.view.toPlainText()
                      and "参数集：ML-DSA-65" in mldsa_pwd_page.view.toPlainText(),
                      (mldsa_pwd_page.status.text(),
                       mldsa_pwd_page.view.toPlainText()[:120]))
                mldsa_pwd_page.old_password.setText("错误口令")
                mldsa_pwd_page._remove()
                check("ML-DSA 口令页当前口令错误时拒绝去除",
                      "口令错误" in mldsa_pwd_page.message.text()
                      and mldsa_module.is_encrypted_key(
                          mldsa_module.read_private_key_text(mldsa_pwd_source)),
                      mldsa_pwd_page.message.text())
                mldsa_pwd_page.old_password.setText("MLDSA-口令-1")
                mldsa_pwd_page._remove()
                process(app, 2)
                check("ML-DSA 口令页去除口令后文件不再带口令且能无口令读回",
                      "已去除口令" in mldsa_pwd_page.message.text()
                      and not mldsa_module.is_encrypted_key(
                          mldsa_module.read_private_key_text(mldsa_pwd_source))
                      and mldsa_module.read_private_key(mldsa_pwd_source).algorithm
                      == "ML-DSA-65",
                      mldsa_pwd_page.message.text())
                mldsa_pwd_page.new_password.setText("口令-1")
                mldsa_pwd_page.confirm_new_password.setText("口令-1")
                mldsa_pwd_page._add()
                mldsa_pwd_page.old_password.setText("口令-1")
                mldsa_pwd_page.new_password.setText("口令-2")
                mldsa_pwd_page.confirm_new_password.setText("口令-2")
                mldsa_pwd_page._change()
                process(app, 2)
                old_failed = False
                try:
                    mldsa_module.read_private_key(mldsa_pwd_source, "口令-1")
                except ValueError:
                    old_failed = True
                check("ML-DSA 口令页修改口令后旧口令失效、新口令可读",
                      old_failed
                      and mldsa_module.read_private_key(
                          mldsa_pwd_source, "口令-2").algorithm == "ML-DSA-65"
                      and "口令已修改" in mldsa_pwd_page.message.text(),
                      mldsa_pwd_page.message.text())
                mldsa_pwd_page.old_password.setText("口令-2")
                mldsa_pwd_page._preview()
                process(app, 2)
                check("ML-DSA 口令页用当前口令预览带口令私钥",
                      "已带口令" in mldsa_pwd_page.status.text()
                      and "口令：已带口令" in mldsa_pwd_page.view.toPlainText()
                      and "当前口令未能解开" not in mldsa_pwd_page.status.text(),
                      mldsa_pwd_page.status.text())
                path, painted = grab(app, mldsa_pwd_page, "58-lattice-mldsa-pwd")
                check("ML-DSA 口令页截图非空白", painted, path)
                mldsa_pwd_page.new_password.setText("口令-3")
                mldsa_pwd_page.confirm_new_password.setText("口令-4")
                mldsa_pwd_page._change()
                check("ML-DSA 口令页修改时两次新口令不一致则不执行",
                      "不一致" in mldsa_pwd_page.message.text()
                      and mldsa_module.read_private_key(
                          mldsa_pwd_source, "口令-2").algorithm == "ML-DSA-65",
                      mldsa_pwd_page.message.text())
                mldsa_pwd_page._reset()
                process(app, 2)
                check("ML-DSA 口令页重置清空路径、口令与预览",
                      not mldsa_pwd_page.path_field.path()
                      and not mldsa_pwd_page.old_password.text()
                      and not mldsa_pwd_page.new_password.text()
                      and not mldsa_pwd_page.confirm_new_password.text()
                      and not mldsa_pwd_page.view.toPlainText())
            finally:
                mldsa_pwd_page.close()
        else:
            check("ML-DSA 缺 pqcrypto 时生成、签名、验签按钮禁用",
                  not mldsa_page.generate_button.isEnabled()
                  and not mldsa_page.sign_button.isEnabled()
                  and not mldsa_page.verify_button.isEnabled())
    finally:
        lattice_sign_page.QFileDialog = mldsa_save_dialog
        mldsa_page.close()
        os.chdir(mldsa_previous_cwd)
        shutil.rmtree(mldsa_dir, ignore_errors=True)

    lattice_original_import = builtins.__import__

    def blocked_lattice_import(name, *args, **kwargs):
        if name == "pqcrypto" or name.startswith("pqcrypto."):
            raise ImportError("模拟未安装 pqcrypto")
        return lattice_original_import(name, *args, **kwargs)

    builtins.__import__ = blocked_lattice_import
    degraded_lattice = None
    try:
        importlib.reload(lattice_sign_page)
        degraded_lattice = lattice_sign_page.LatticeSignPage()
        degraded_lattice.move(-4200, 0)
        degraded_lattice.resize(1100, 800)
        degraded_lattice.show()
        process(app, 3)
        check("没有 pqcrypto 时 ML-DSA 页仍能打开", degraded_lattice.isVisible())
        check("没有 pqcrypto 时 ML-DSA 页禁用生成、签名、验签、保存按钮与参数选择",
              not degraded_lattice.generate_button.isEnabled()
              and not degraded_lattice.sign_button.isEnabled()
              and not degraded_lattice.verify_button.isEnabled()
              and not degraded_lattice.save_button.isEnabled()
              and not degraded_lattice.algorithm.isEnabled())
        mldsa_note = degraded_lattice.dependency_note.text()
        check("没有 pqcrypto 时 ML-DSA 页给出中文依赖提示",
              "pqcrypto" in mldsa_note and "未安装" in mldsa_note
              and "禁用" in mldsa_note and "pip install pqcrypto" in mldsa_note
              and any("\u4e00" <= char <= "\u9fff" for char in mldsa_note),
              mldsa_note)
    finally:
        builtins.__import__ = lattice_original_import
        if degraded_lattice is not None:
            degraded_lattice.close()
        importlib.reload(lattice_sign_page)
    check("ML-DSA 缺库模拟结束后页面重新检测到 pqcrypto",
          lattice_sign_page.PQC_AVAILABLE)

    # 勾选、单选选中态：白勾与白点必须真的画出来
    toggles = QWidget()
    toggles.setStyleSheet("background: #FFFFFF;")
    toggle_layout = QVBoxLayout(toggles)
    checked_box = QCheckBox("整个文件夹")
    checked_box.setChecked(True)
    checked_radio = QRadioButton("签名文字")
    checked_radio.setChecked(True)
    toggle_layout.addWidget(checked_box)
    toggle_layout.addWidget(checked_radio)
    toggles.move(-4200, 0)
    toggles.resize(280, 76)
    toggles.show()
    process(app, 3)
    box_accent, box_white = indicator_pixels(checked_box)
    radio_accent, radio_white = indicator_pixels(checked_radio)
    check("勾选框选中态画出白色对勾", box_accent >= 60 and box_white >= 8,
          (box_accent, box_white))
    check("单选按钮选中态画出白色圆点", radio_accent >= 60 and radio_white >= 8,
          (radio_accent, radio_white))
    path, painted = grab(app, toggles, "16-checkbox-radio-checked")
    check("勾选框选中态截图非空白", painted, path)
    toggles.close()

    # RSA 创建密钥对页：自定义上限 4096，保存卡片在密钥内容上方
    rsa_key_page = RsaKeyPage()
    rsa_key_page.move(-4200, 0)
    rsa_key_page.resize(1100, 1200)
    rsa_key_page.show()
    process(app, 3)
    rsa_presets = [rsa_key_page.bits.itemText(i) for i in range(rsa_key_page.bits.count())]
    check("RSA 密钥长度预设保留 1024/2048/3072/4096",
          rsa_presets[:4] == ["1024", "2048", "3072", "4096"]
          and rsa_presets[-1] == "自定义", rsa_presets)
    check("RSA 自定义位数上限是 4096 位",
          rsa_key_page.custom_bits.minimum() == 1024
          and rsa_key_page.custom_bits.maximum() == 4096,
          (rsa_key_page.custom_bits.minimum(), rsa_key_page.custom_bits.maximum()))
    rsa_key_page.bits.setCurrentText("自定义")
    rsa_key_page.custom_bits.setValue(5000)
    check("RSA 自定义位数超过 4096 会被拒绝",
          rsa_key_page.custom_bits.value() <= 4096
          and rsa_key_page._selected_bits() <= 4096,
          rsa_key_page.custom_bits.value())
    rsa_key_page.custom_bits.lineEdit().setText("5000")
    process(app, 3)
    check("RSA 自定义位数超过 4096 有页内提示",
          "最多 4096 位" in rsa_key_page.status.text(), rsa_key_page.status.text())
    rsa_save_card = card_with_title(rsa_key_page, "保存到文件")
    rsa_content_card = card_with_title(rsa_key_page, "密钥内容")
    check("RSA 创建页保存卡片排在密钥内容上方",
          rsa_save_card is not None and rsa_content_card is not None
          and rsa_save_card.geometry().top() < rsa_content_card.geometry().top(),
          None if rsa_save_card is None or rsa_content_card is None else
          (rsa_save_card.geometry().top(), rsa_content_card.geometry().top()))
    path, painted = grab(app, rsa_key_page, "64-rsa-key-limits-save-first")
    check("RSA 创建页限制与顺序截图非空白", painted, path)
    rsa_key_page.close()

    # ECC 创建密钥对页：曲线固定显示，保存卡片在密钥内容上方
    ecc_key_page = EccKeyPage()
    ecc_key_page.move(-4200, 0)
    ecc_key_page.resize(1100, 1000)
    ecc_key_page.show()
    process(app, 3)
    check("ECC 创建页曲线不再提供下拉选择",
          not ecc_key_page.findChildren(QComboBox)
          and isinstance(ecc_key_page.curve, QLabel)
          and ecc_key_page.curve.text() == "SECP256K1",
          [combo.currentText() for combo in ecc_key_page.findChildren(QComboBox)])
    check("ECC 创建页仍固定生成 SECP256K1 密钥对",
          ecc_key_page.pair is not None and ecc_key_page.pair.curve == "SECP256K1",
          None if ecc_key_page.pair is None else ecc_key_page.pair.curve)
    ecc_save_card = card_with_title(ecc_key_page, "保存到文件")
    ecc_content_card = card_with_title(ecc_key_page, "密钥内容")
    check("ECC 创建页保存卡片排在密钥内容上方",
          ecc_save_card is not None and ecc_content_card is not None
          and ecc_save_card.geometry().top() < ecc_content_card.geometry().top(),
          None if ecc_save_card is None or ecc_content_card is None else
          (ecc_save_card.geometry().top(), ecc_content_card.geometry().top()))
    path, painted = grab(app, ecc_key_page, "65-ecc-key-static-curve-save-first")
    check("ECC 创建页曲线与顺序截图非空白", painted, path)
    ecc_key_page.close()

    # RSA 签名页：把签名结果另存为 .sign
    sign_page = RsaSignPage()
    sign_page.move(-4200, 0)
    sign_page.resize(1100, 800)
    sign_page.show()
    process(app)
    check("RSA 签名页有「保存签名到文件」按钮",
          hasattr(sign_page, "save_button")
          and sign_page.save_button.text() == "保存签名到文件")
    source_path = os.path.join(tempfile.gettempdir(), "sign-source-%d.txt" % int(time.time()))
    with open(source_path, "w", encoding="utf-8") as stream:
        stream.write("payload")
    sign_page.sign_file_radio.setChecked(True)
    sign_page.sign_target_field.set_path(source_path)
    check("文件签名的默认保存名是 <原文件名>.sign",
          sign_page._suggested_signature_path() == source_path + ".sign",
          sign_page._suggested_signature_path())
    sign_page.sign_word_radio.setChecked(True)
    check("文字签名的默认保存名以 .sign 结尾",
          sign_page._suggested_signature_path().endswith(".sign"),
          sign_page._suggested_signature_path())
    signature_text = base64.b64encode(b"signature-for-test").decode("ascii")
    sign_page.signature_out.setPlainText(signature_text)
    signature_path = os.path.join(tempfile.gettempdir(), "saved-%d.sign" % int(time.time()))

    class _SaveDialog:
        @staticmethod
        def getSaveFileName(*_args, **_kwargs):
            return signature_path, "签名文件 (*.sign)"

    original_dialog = rsa_sign_page.QFileDialog
    rsa_sign_page.QFileDialog = _SaveDialog
    try:
        sign_page._save_signature()
        process(app, 3)
    finally:
        rsa_sign_page.QFileDialog = original_dialog
    saved = b""
    if os.path.isfile(signature_path):
        with open(signature_path, "rb") as stream:
            saved = stream.read()
    check("保存按钮写出 .sign 文件", os.path.isfile(signature_path), signature_path)
    check("保存内容与复制文本一致且无多余换行", saved == signature_text.encode("ascii"),
          saved[:24])
    check("写出的 .sign 能被验签端读回",
          os.path.isfile(signature_path)
          and rsa.read_signature(signature_path) == signature_text)
    check("保存成功在页内提示已保存", "已保存" in sign_page.sign_message.text(),
          sign_page.sign_message.text())
    save_toast = getattr(sign_page, "_copy_toast", None)
    check("保存成功浮出「已保存」气泡",
          save_toast is not None and save_toast.isVisible()
          and save_toast.text() == "已保存")
    path, painted = grab(app, sign_page, "17-rsa-sign-save")
    check("签名页截图非空白", painted, path)

    rsa_pair = rsa.generate_key_pair(1024)
    rsa_private_path = os.path.join(tempfile.gettempdir(),
                                    "rsa-sign-key-%d.pem" % int(time.time()))
    with open(rsa_private_path, "wb") as stream:
        stream.write(rsa_pair.private_pem)
    rsa_sign_file = os.path.join(tempfile.gettempdir(),
                                 "rsa-sign-no-write-%d.txt" % int(time.time()))
    with open(rsa_sign_file, "w", encoding="utf-8") as stream:
        stream.write("rsa no auto save")
    if os.path.exists(rsa_sign_file + rsa.SIGN_SUFFIX):
        os.remove(rsa_sign_file + rsa.SIGN_SUFFIX)
    sign_page.private_field.set_path(rsa_private_path)
    sign_page.password.clear()
    sign_page.sign_file_radio.setChecked(True)
    sign_page.sign_target_field.set_path(rsa_sign_file)
    sign_page._sign()
    wait(app, 3.0)
    process(app, 3)
    rsa_file_signature = sign_page.signature_out.toPlainText()
    check("RSA 文件签名不再自动写 .sign",
          bool(rsa_file_signature)
          and not os.path.exists(rsa_sign_file + rsa.SIGN_SUFFIX),
          sign_page.sign_message.text())
    check("RSA 文件签名结果仍可验签",
          bool(rsa_file_signature)
          and rsa.verify_file(rsa_sign_file, rsa_file_signature, rsa_pair.public_pem),
          sign_page.sign_message.text())
    path, painted = grab(app, sign_page, "66-rsa-sign-file-no-write")
    check("RSA 文件签名不落盘截图非空白", painted, path)
    sign_page.sign_word_radio.setChecked(True)
    sign_page.sign_text.setPlainText("RSA 文字签名也不自动保存")
    sign_page._sign()
    wait(app, 3.0)
    process(app, 3)
    check("RSA 文字签名成功且结果可验签",
          bool(sign_page.signature_out.toPlainText())
          and rsa.verify_text("RSA 文字签名也不自动保存",
                              sign_page.signature_out.toPlainText(), rsa_pair.public_pem),
          sign_page.sign_message.text())
    sign_page.close()

    # ECC 签名页：把签名结果另存为 .sign
    ecc_sign = EccSignPage()
    ecc_sign.move(-4200, 0)
    ecc_sign.resize(1100, 800)
    ecc_sign.show()
    process(app)
    check("ECC 签名页有「保存签名到文件」按钮",
          hasattr(ecc_sign, "save_button")
          and ecc_sign.save_button.text() == "保存签名到文件")
    ecc_source = os.path.join(tempfile.gettempdir(),
                              "ecc-sign-source-%d.txt" % int(time.time()))
    with open(ecc_source, "w", encoding="utf-8") as stream:
        stream.write("ecc payload")
    ecc_sign.sign_file_radio.setChecked(True)
    ecc_sign.sign_target_field.set_path(ecc_source)
    check("ECC 文件签名的默认保存名是 <原文件名>.sign",
          ecc_sign._suggested_signature_path() == ecc_source + ".sign",
          ecc_sign._suggested_signature_path())
    ecc_sign.sign_word_radio.setChecked(True)
    check("ECC 文字签名的默认保存名以 .sign 结尾",
          ecc_sign._suggested_signature_path().endswith(".sign"),
          ecc_sign._suggested_signature_path())
    ecc_signature = base64.b64encode(b"ecc-signature-for-test").decode("ascii")
    ecc_sign.signature_out.setPlainText(ecc_signature)
    ecc_signature_path = os.path.join(tempfile.gettempdir(),
                                      "saved-ecc-%d.sign" % int(time.time()))

    class _EccSaveDialog:
        @staticmethod
        def getSaveFileName(*_args, **_kwargs):
            return ecc_signature_path, "签名文件 (*.sign)"

    original_dialog = ecc_sign_page.QFileDialog
    ecc_sign_page.QFileDialog = _EccSaveDialog
    try:
        ecc_sign._save_signature()
        process(app, 3)
    finally:
        ecc_sign_page.QFileDialog = original_dialog
    ecc_saved = b""
    if os.path.isfile(ecc_signature_path):
        with open(ecc_signature_path, "rb") as stream:
            ecc_saved = stream.read()
    check("ECC 保存按钮写出 .sign 文件", os.path.isfile(ecc_signature_path), ecc_signature_path)
    check("ECC 保存内容与复制文本一致且无多余换行",
          ecc_saved == ecc_signature.encode("ascii"), ecc_saved[:24])
    check("ECC 保存成功在页内提示已保存", "已保存" in ecc_sign.sign_message.text(),
          ecc_sign.sign_message.text())
    ecc_toast = getattr(ecc_sign, "_copy_toast", None)
    check("ECC 保存成功浮出「已保存」气泡",
          ecc_toast is not None and ecc_toast.isVisible() and ecc_toast.text() == "已保存")
    path, painted = grab(app, ecc_sign, "19-ecc-sign-save")
    check("ECC 签名页截图非空白", painted, path)

    ecc_pair = ecc.generate_key_pair()
    ecc_private_path = os.path.join(tempfile.gettempdir(),
                                    "ecc-sign-key-%d.pem" % int(time.time()))
    with open(ecc_private_path, "wb") as stream:
        stream.write(ecc_pair.private_pem)
    ecc_sign_file = os.path.join(tempfile.gettempdir(),
                                 "ecc-sign-no-write-%d.txt" % int(time.time()))
    with open(ecc_sign_file, "w", encoding="utf-8") as stream:
        stream.write("ecc no auto save")
    if os.path.exists(ecc_sign_file + ecc.SIGN_SUFFIX):
        os.remove(ecc_sign_file + ecc.SIGN_SUFFIX)
    ecc_sign.private_field.set_path(ecc_private_path)
    ecc_sign.password.clear()
    ecc_sign.sign_file_radio.setChecked(True)
    ecc_sign.sign_target_field.set_path(ecc_sign_file)
    ecc_sign._sign()
    wait(app, 3.0)
    process(app, 3)
    ecc_file_signature = ecc_sign.signature_out.toPlainText()
    check("ECC 文件签名不再自动写 .sign",
          bool(ecc_file_signature)
          and not os.path.exists(ecc_sign_file + ecc.SIGN_SUFFIX),
          ecc_sign.sign_message.text())
    check("ECC 文件签名结果仍可验签",
          bool(ecc_file_signature)
          and ecc.verify_file(ecc_sign_file, ecc_file_signature, ecc_pair.public_pem),
          ecc_sign.sign_message.text())
    path, painted = grab(app, ecc_sign, "67-ecc-sign-file-no-write")
    check("ECC 文件签名不落盘截图非空白", painted, path)
    ecc_sign.sign_word_radio.setChecked(True)
    ecc_sign.sign_text.setPlainText("ECC 文字签名也不自动保存")
    ecc_sign._sign()
    wait(app, 3.0)
    process(app, 3)
    check("ECC 文字签名成功且结果可验签",
          bool(ecc_sign.signature_out.toPlainText())
          and ecc.verify_text("ECC 文字签名也不自动保存",
                              ecc_sign.signature_out.toPlainText(), ecc_pair.public_pem),
          ecc_sign.sign_message.text())
    ecc_sign.close()

    # 门限签名页：文字/文件两种模式，以及把 130 位签名另存为 .sign
    tss_sign = TssSignPage()
    tss_sign.move(-4200, 0)
    tss_sign.resize(1100, 860)
    tss_sign.show()
    process(app)
    check("门限签名页有「签名文字 / 签名文件」单选",
          tss_sign.sign_word_radio.text() == "签名文字"
          and tss_sign.sign_file_radio.text() == "签名文件")
    check("门限签名页有「验证文字 / 验证文件」单选",
          tss_sign.verify_word_radio.text() == "验证文字"
          and tss_sign.verify_file_radio.text() == "验证文件")
    check("门限签名页默认文字模式、文件框隐藏",
          tss_sign.sign_word_radio.isChecked()
          and not tss_sign.sign_file_field.isVisible())
    check("门限验签页默认文字模式、文件框隐藏",
          tss_sign.verify_word_radio.isChecked()
          and not tss_sign.verify_file_field.isVisible())
    tss_hints = [label.text() for label in tss_sign.findChildren(QLabel)
                 if label.objectName() == "Faint"]
    check("门限页写明文件摘要规则是 SHA-384 且按 8 MiB 分块",
          any("SHA-384" in text and "8 MiB" in text for text in tss_hints), tss_hints)
    check("门限签名页有「保存签名到文件」按钮",
          hasattr(tss_sign, "save_button")
          and tss_sign.save_button.text() == "保存签名到文件")
    check("门限验签有「输入数字签名 / 选择签名文件」二选一且默认文字输入",
          hasattr(tss_sign, "signature_text_radio")
          and tss_sign.signature_text_radio.text() == "输入数字签名"
          and tss_sign.signature_file_radio.text() == "选择签名文件"
          and tss_sign.signature_text_radio.isChecked()
          and not tss_sign.signature_file_radio.isChecked()
          and tss_sign.signature_input.isVisible()
          and not tss_sign.signature_field.isVisible())
    check("门限验签保留签名文本框与只能选 .sign 的 PathField 文件框",
          isinstance(tss_sign.signature_field, widgets.PathField)
          and "*.sign" in tss_sign.signature_field.file_filter
          and hasattr(tss_sign, "signature_input"))
    tss_sign.signature_file_radio.setChecked(True)
    process(app)
    check("门限验签切到选择签名文件后隐藏文字框并显示文件框",
          tss_sign.signature_file_radio.isChecked()
          and not tss_sign.signature_text_radio.isChecked()
          and tss_sign.signature_field.isVisible()
          and not tss_sign.signature_input.isVisible())
    tss_sign.signature_text_radio.setChecked(True)
    process(app)
    check("门限验签切回输入数字签名后恢复文字框并隐藏文件框",
          tss_sign.signature_text_radio.isChecked()
          and tss_sign.signature_input.isVisible()
          and not tss_sign.signature_field.isVisible())
    check("门限验签签名框提示粘贴 130 个十六进制字符",
          "130" in tss_sign.signature_input.placeholderText()
          and "十六进制" in tss_sign.signature_input.placeholderText(),
          tss_sign.signature_input.placeholderText())

    tss_group = threshold.generate_dealer_key(3, 5)
    threshold.remember_group(tss_group)
    tss_sign.panel.use_session()
    process(app)
    tss_sign.message.setPlainText("门限签名页的界面冒烟消息")
    tss_sign._sign()
    wait(app, 2.0)
    process(app, 3)
    check("门限签名页能生成 130 位签名", len(tss_sign.signature_edit.text()) == 130,
          len(tss_sign.signature_edit.text()))

    tss_source = os.path.join(tempfile.gettempdir(),
                              "tss-sign-source-%d.bin" % int(time.time()))
    with open(tss_source, "wb") as stream:
        stream.write(b"threshold file source")
    tss_sign.sign_file_radio.setChecked(True)
    tss_sign.sign_file_field.set_path(tss_source)
    check("门限文件签名的默认保存名是 <原文件名>.sign",
          tss_sign._suggested_signature_path() == tss_source + ".sign",
          tss_sign._suggested_signature_path())
    tss_sign.sign_word_radio.setChecked(True)
    check("门限文字签名的默认保存名以 .sign 结尾",
          tss_sign._suggested_signature_path().endswith(".sign"),
          tss_sign._suggested_signature_path())

    tss_signature = "ab" * 65
    tss_sign.signature_edit.setText(tss_signature)
    tss_signature_path = os.path.join(tempfile.gettempdir(),
                                      "saved-tss-%d.sign" % int(time.time()))

    class _TssSaveDialog:
        @staticmethod
        def getSaveFileName(*_args, **_kwargs):
            return tss_signature_path, "签名文件 (*.sign)"

    original_dialog = tss_sign_page.QFileDialog
    tss_sign_page.QFileDialog = _TssSaveDialog
    try:
        tss_sign._save_signature()
        process(app, 3)
    finally:
        tss_sign_page.QFileDialog = original_dialog
    tss_saved = b""
    if os.path.isfile(tss_signature_path):
        with open(tss_signature_path, "rb") as stream:
            tss_saved = stream.read()
    check("门限保存按钮写出 .sign 文件", os.path.isfile(tss_signature_path), tss_signature_path)
    check("门限保存内容等于签名框文本且无多余换行",
          tss_saved == tss_signature.encode("ascii"), tss_saved[-8:])
    check("门限保存成功在页内提示已保存", "已保存" in tss_sign.sign_message.text(),
          tss_sign.sign_message.text())
    tss_toast = getattr(tss_sign, "_copy_toast", None)
    check("门限保存成功浮出「已保存」气泡",
          tss_toast is not None and tss_toast.isVisible() and tss_toast.text() == "已保存")
    path, painted = grab(app, tss_sign, "43-tss-sign-save")
    check("门限签名页截图非空白", painted, path)

    tss_sign.sign_file_radio.setChecked(True)
    tss_sign.sign_file_field.set_path(tss_source)
    tss_sign._sign()
    wait(app, 2.0)
    process(app, 3)
    check("门限签名页能对文件签名并列出 SHA-384 摘要",
          len(tss_sign.signature_edit.text()) == 130
          and "SHA-384(文件) =" in tss_sign.result_view.toPlainText(),
          tss_sign.result_view.toPlainText()[-80:])
    tss_sign.verify_file_radio.setChecked(True)
    tss_sign.verify_file_field.set_path(tss_source)
    tss_sign.signature_input.setPlainText(tss_sign.signature_edit.text())
    tss_sign._verify()
    wait(app, 2.0)
    process(app, 3)
    check("门限签名页对同一文件验签通过",
          tss_sign.verify_result.text() == "数字签名验证通过", tss_sign.verify_result.text())
    path, painted = grab(app, tss_sign, "44-tss-sign-file")
    check("门限文件签名截图非空白", painted, path)
    path, painted = grab(app, tss_sign, "68-tss-verify-text-only")
    check("门限验签只有签名文本框截图非空白", painted, path)

    tss_real_signature = tss_sign.signature_edit.text()
    tss_real_signature_path = tss_source + ".sign"
    threshold.save_signature(tss_real_signature_path, tss_real_signature)
    tss_sign.signature_file_radio.setChecked(True)
    tss_sign.signature_field.set_path(tss_real_signature_path)
    tss_sign.signature_input.clear()
    process(app)
    tss_sign._verify()
    wait(app, 2.0)
    process(app, 3)
    check("门限验签选择保存的 .sign 文件后验签通过（文字框已清空）",
          tss_sign.signature_file_radio.isChecked()
          and tss_sign.signature_input.toPlainText() == ""
          and tss_sign.verify_result.text() == "数字签名验证通过"
          and "文件的 SHA-384 摘要一致" in tss_sign.verify_message.text(),
          (tss_sign.verify_result.text(), tss_sign.verify_message.text()))
    path, painted = grab(app, tss_sign, "44b-tss-sign-signature-file")
    check("门限验签选择签名文件截图非空白", painted, path)

    tss_padded_signature_path = os.path.join(
        tempfile.gettempdir(), "tss-padded-%d.sign" % int(time.time()))
    with open(tss_padded_signature_path, "w", encoding="utf-8", newline="") as stream:
        stream.write("\r\n  " + tss_real_signature.upper() + " \t\n\n")
    tss_sign.signature_field.set_path(tss_padded_signature_path)
    tss_sign._verify()
    wait(app, 2.0)
    process(app, 3)
    check("门限验签 .sign 文件允许首尾换行与空白、大小写十六进制",
          tss_sign.verify_result.text() == "数字签名验证通过",
          (tss_sign.verify_result.text(), tss_sign.verify_message.text()))

    tss_bad_signature_path = os.path.join(
        tempfile.gettempdir(), "tss-bad-%d.sign" % int(time.time()))
    with open(tss_bad_signature_path, "w", encoding="utf-8", newline="") as stream:
        stream.write("ab" * 64 + "\n")
    tss_sign.signature_field.set_path(tss_bad_signature_path)
    tss_sign._verify()
    process(app)
    check("门限验签 .sign 文件不足 130 位时页内提示未完成且不执行验签",
          tss_sign.verify_result.text() == "验签未完成"
          and "验签失败" in tss_sign.verify_message.text()
          and "130" in tss_sign.verify_message.text(),
          (tss_sign.verify_result.text(), tss_sign.verify_message.text()))
    with open(tss_bad_signature_path, "w", encoding="utf-8", newline="") as stream:
        stream.write("zz" * 65)
    tss_sign._verify()
    process(app)
    check("门限验签 .sign 文件含非十六进制字符时页内提示",
          tss_sign.verify_result.text() == "验签未完成"
          and "非十六进制" in tss_sign.verify_message.text(),
          (tss_sign.verify_result.text(), tss_sign.verify_message.text()))
    tss_sign.signature_field.set_path("")
    tss_sign._verify()
    process(app)
    check("门限验签选择签名文件模式但未选文件时页内提示",
          tss_sign.verify_result.text() == "验签未完成"
          and "请先选择签名文件" in tss_sign.verify_message.text(),
          (tss_sign.verify_result.text(), tss_sign.verify_message.text()))

    tss_sign.signature_text_radio.setChecked(True)
    process(app)
    tss_sign.signature_input.setPlainText(tss_real_signature)
    tss_sign._verify()
    wait(app, 2.0)
    process(app, 3)
    check("门限验签保留的文字签名输入仍可验签通过",
          tss_sign.signature_text_radio.isChecked()
          and tss_sign.signature_input.isVisible()
          and tss_sign.verify_result.text() == "数字签名验证通过",
          (tss_sign.verify_result.text(), tss_sign.verify_message.text()))
    tss_sign._reset_verify()
    process(app)
    check("门限验签重置会清空签名文件路径与签名结果",
          tss_sign.signature_field.path() == ""
          and tss_sign.signature_input.toPlainText() == ""
          and tss_sign.verify_result.text() == "等待验签",
          (tss_sign.signature_field.path(), tss_sign.verify_result.text()))
    tss_sign.close()
    threshold.session["group"] = None

    # 从主窗口打开设置页时，self.window() 就是主窗口
    window.open_settings()
    process(app, 3)
    check("从主窗口打开设置页时能拿到顶层主窗口",
          window._page._main_window() is window)

    # 关于页与设置页
    about = AboutPage()
    about.move(-4200, 0)
    about.resize(1000, 760)
    about.show()
    process(app)
    check("关于页显示迁移进度", "已迁移" in about.progress_label.text(), about.progress_label.text())
    path, painted = grab(app, about, "13-about")
    check("关于页截图非空白", painted, path)
    about.close()

    settings = SettingsPage()
    settings.move(-4200, 0)
    settings.resize(1000, 760)
    settings.show()
    process(app)
    check("设置页显示登录密码状态", "密码" in settings.password_state.text(),
          settings.password_state.text())
    path, painted = grab(app, settings, "14-settings")
    check("设置页截图非空白", painted, path)
    check("设置页有窗口置顶开关",
          hasattr(settings, "always_on_top") and settings.always_on_top.text() == "窗口置顶")
    check("置顶开关默认不勾选", not settings.always_on_top.isChecked())
    settings.always_on_top.setChecked(True)
    process(app, 3)
    check("勾选置顶后主窗口带 WindowStaysOnTopHint",
          bool(window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint))
    check("置顶状态写入 QSettings 并能读回", preferences.always_on_top() is True)
    stored_top = preferences.store().value(preferences.ALWAYS_ON_TOP_KEY, None)
    check("QSettings 里保存的是真值", str(stored_top).strip().lower() in ("true", "1"),
          stored_top)
    settings.scroll.verticalScrollBar().setValue(
        settings.scroll.verticalScrollBar().maximum())
    process(app, 3)
    path, painted = grab(app, settings, "18-settings-topmost")
    check("设置页置顶开关截图非空白", painted, path)
    settings.always_on_top.setChecked(False)
    process(app, 3)
    check("取消置顶后主窗口去掉置顶标志",
          not (window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint))
    check("取消置顶后 QSettings 读回为假", preferences.always_on_top() is False)
    preferences.set_always_on_top(True)
    restarted = MainWindow()
    restarted.move(-4200, 0)
    check("下次启动按 QSettings 自动应用置顶",
          bool(restarted.windowFlags() & Qt.WindowType.WindowStaysOnTopHint))
    restarted.close()
    preferences.set_always_on_top(False)
    settings.close()

    # 帮助索引页：主题列表 + 右侧正文 + 搜索过滤
    index = HelpIndexPage()
    index.move(-4200, 0)
    index.resize(1100, 780)
    index.show()
    process(app)
    check("帮助索引页能构建", index.topic_list.count() > 0, index.topic_list.count())
    check("帮助主题共 28 个", len(TOPICS) == 28, len(TOPICS))
    check("帮助索引主题数等于 TOPICS", index.topic_list.count() == len(TOPICS),
          (index.topic_list.count(), len(TOPICS)))
    topic_keys = [topic.key for topic in index.topics]
    check("门限签名主题排在 ECC 数字签名之后",
          "tss" in topic_keys and "ecc_sign" in topic_keys
          and topic_keys.index("tss") == topic_keys.index("ecc_sign") + 1, topic_keys)
    check("门限签名主题正文与 INTRO_TEXT 一致",
          index.topics[topic_keys.index("tss")].text == threshold.intro_text())
    check("格密码主题排在 AES 对称加解密之后",
          "lattice" in topic_keys and "aes" in topic_keys
          and topic_keys.index("lattice") == topic_keys.index("aes") + 1, topic_keys)
    check("零知识证明主题排在格密码主题之后",
          "sudoku_zk" in topic_keys
          and topic_keys.index("sudoku_zk") == topic_keys.index("lattice") + 1,
          topic_keys)
    check("帮助索引默认选中第一个主题", index.topic_list.currentRow() == 0,
          index.topic_list.currentRow())
    first_text = index.text_view.toPlainText()
    index.topic_list.setCurrentRow(1)
    process(app)
    second_text = index.text_view.toPlainText()
    check("点击第二个主题后正文变化且非空",
          bool(second_text) and second_text != first_text,
          (len(first_text), len(second_text)))
    index.topic_list.setCurrentRow(topic_keys.index("lattice"))
    process(app)
    lattice_help = index.text_view.toPlainText()
    check("格密码帮助正文能在索引页显示",
          "SVP" in lattice_help and "q/4" in lattice_help and len(lattice_help) > 500,
          len(lattice_help))
    index.topic_list.setCurrentRow(topic_keys.index("sudoku_zk"))
    process(app)
    sudoku_help = index.text_view.toPlainText()
    check("零知识证明帮助正文能在索引页显示，并已改写成 28 挑战协议",
          "零知识" in sudoku_help and "承诺" in sudoku_help and "27/28" in sudoku_help
          and "28 种挑战" in sudoku_help and "模拟器" in sudoku_help
          and "教学边界" in sudoku_help and len(sudoku_help) > 500, len(sudoku_help))
    before = len(index.visible_topics())
    index.search.setText("RSA")
    process(app)
    after = len(index.visible_topics())
    check("搜索过滤后列表项减少", 0 < after < before, (before, after))
    index.search.setText("")
    process(app)
    check("清空搜索后主题全部恢复", len(index.visible_topics()) == len(TOPICS),
          len(index.visible_topics()))
    index.close()

    # 文件加解密与隐写页：上参数、下左右等宽两栏，窄窗口不漏出横向滚动条
    layout_pages = (
        ("AES 文件页", "aes-file", AesFilePage(), "encrypt_button", "decrypt_button"),
        ("RSA 文件页", "rsa-file", RsaFilePage(), "encrypt_button", "decrypt_button"),
        ("ECC 文件页", "ecc-file", EccFilePage(), "encrypt_button", "decrypt_button"),
        ("LWE 文件页", "lwe-file", LweFilePage(), "encrypt_button", "decrypt_button"),
        ("zip 隐写页", "stego-zip", StegoZipPage(), "hide_button", "extract_button"),
    )
    for name, key, page, left_name, right_name in layout_pages:
        page.move(-4200, 0)
        page.resize(1220, 900)
        page.show()
        process(app, 3)
        left_card = card_of(getattr(page, left_name))
        right_card = card_of(getattr(page, right_name))
        path, painted = grab(app, page, "60-%s-columns" % key)
        check("%s左右布局截图非空白" % name, painted, path)
        for width in (1220, 1000, 900):
            page.resize(width, 900)
            process(app, 3)
            left_pos = left_card.mapTo(page, QPoint(0, 0))
            right_pos = right_card.mapTo(page, QPoint(0, 0))
            bar = page.scroll.horizontalScrollBar()
            check("%s %d 宽时左右等宽并排且没有横向滚动" % (name, width),
                  abs(left_pos.y() - right_pos.y()) <= 1
                  and abs(left_card.width() - right_card.width()) <= 2
                  and left_pos.x() < right_pos.x()
                  and bar.maximum() == 0 and not bar.isVisible(),
                  (left_pos, right_pos, left_card.width(), right_card.width(),
                   bar.maximum(), bar.isVisible()))
        page.close()

    # 解密结果操作：AES/RSA/ECC/LWE 文件页共用「打开结果所在文件夹」与「阅后即焚」
    burn_root = tempfile.mkdtemp(prefix="decrypt-burn-smoke-")
    burn_source = os.path.join(burn_root, "payload.bin")
    burn_payload = b"decrypt-burn-payload " * 200
    with open(burn_source, "wb") as stream:
        stream.write(burn_payload)

    aes_key_path = os.path.join(burn_root, "burn.aes")
    aes.save_key(aes_key_path, b"0123456789abcdef")
    rsa_pair = rsa.generate_key_pair(1024)
    rsa_public_path = os.path.join(burn_root, "rsa_public.pem")
    rsa_private_path = os.path.join(burn_root, "rsa_private.pem")
    rsa.save_key(rsa_public_path, rsa_pair.public_pem)
    rsa.save_key(rsa_private_path, rsa_pair.private_pem)
    ecc_pair = ecc.generate_key_pair()
    ecc_public_path = os.path.join(burn_root, "ecc_public.pem")
    ecc_private_path = os.path.join(burn_root, "ecc_private.pem")
    ecc.save_key(ecc_public_path, ecc_pair.public_pem)
    ecc.save_key(ecc_private_path, ecc_pair.private_pem)

    def exercise_decrypt_burn(name, page, encrypted_path):
        page.move(-4200, 0)
        page.resize(1220, 900)
        page.show()
        process(app, 3)
        page.enc_target.file_field.set_path(burn_source)
        page._encrypt()
        wait(app, 5.0)
        process(app, 3)
        check("%s 页加密出密文" % name, os.path.isfile(encrypted_path), encrypted_path)
        page.dec_target.file_field.set_path(encrypted_path)
        page._decrypt()
        wait(app, 5.0)
        process(app, 3)
        check("%s 页有「打开结果所在文件夹」与「阅后即焚」按钮" % name,
              page.open_button.text() == "打开结果所在文件夹"
              and page.burn_button.text() == "阅后即焚"
              and page.open_button.isEnabled() and page.burn_button.isEnabled(),
              (page.open_button.text(), page.burn_button.text(),
               page.open_button.isEnabled(), page.burn_button.isEnabled()))
        files = list(page.decrypt_actions._plain_files)
        restored = files[0] if files else ""
        same = False
        if restored and os.path.isfile(restored):
            with open(restored, "rb") as stream:
                same = stream.read() == burn_payload
        check("%s 页解密结果逐字节一致" % name, len(files) == 1 and same,
              (files, same))
        page._burn()
        process(app, 2)
        check("%s 页阅后即焚只删除本次明文" % name,
              bool(restored) and not os.path.exists(restored)
              and os.path.isfile(encrypted_path)
              and "已销毁 1 个刚解密的明文" in page.dec_status.text()
              and page.decrypt_actions._plain_files == []
              and not page.burn_button.isEnabled(),
              (restored, page.dec_status.text()))
        page._burn()
        check("%s 页销毁后重复点击不会二次删除" % name,
              "没有可销毁的文件" in page.dec_status.text(),
              page.dec_status.text())
        page.close()

    aes_action = AesFilePage()
    aes_action.keys.key_field.set_path(aes_key_path)
    exercise_decrypt_burn(
        "AES 文件", aes_action,
        os.path.splitext(burn_source)[0] + aes.ENCRYPT_TAG + os.path.splitext(burn_source)[1])
    rsa_action = RsaFilePage()
    rsa_action.public_field.set_path(rsa_public_path)
    rsa_action.private_field.set_path(rsa_private_path)
    exercise_decrypt_burn(
        "RSA 文件", rsa_action,
        os.path.splitext(burn_source)[0] + rsa.ENCRYPT_TAG + os.path.splitext(burn_source)[1])
    ecc_action = EccFilePage()
    ecc_action.public_field.set_path(ecc_public_path)
    ecc_action.private_field.set_path(ecc_private_path)
    exercise_decrypt_burn(
        "ECC 文件", ecc_action,
        os.path.splitext(burn_source)[0] + ecc.ENCRYPT_TAG + os.path.splitext(burn_source)[1])

    lwe_action = LweFilePage()
    lwe_action.pub_field.set_path(pub_path)
    lwe_action.sec_field.set_path(sec_path)
    lwe_action._load_public()
    lwe_action._load_secret()
    exercise_decrypt_burn("LWE 文件", lwe_action, burn_source + ".lwefile")

    lwe_folder_action = LweFilePage()
    lwe_folder_action.pub_field.set_path(pub_path)
    lwe_folder_action.sec_field.set_path(sec_path)
    lwe_folder_action._load_public()
    lwe_folder_action._load_secret()
    lwe_folder_action.move(-4200, 0)
    lwe_folder_action.resize(1220, 900)
    lwe_folder_action.show()
    process(app, 3)
    lwe_folder_root = os.path.join(burn_root, "folder")
    os.makedirs(lwe_folder_root)
    with open(os.path.join(lwe_folder_root, "one.txt"), "wb") as stream:
        stream.write(b"folder burn")
    lwe_folder_action.enc_target.folder_radio.setChecked(True)
    lwe_folder_action.enc_target.folder_field.set_path(lwe_folder_root)
    lwe_folder_action._encrypt()
    wait(app, 5.0)
    process(app, 3)
    lwe_encrypted_folder = os.path.join(lwe_folder_root, "LWE_Encrypted")
    lwe_folder_action.dec_target.folder_radio.setChecked(True)
    lwe_folder_action.dec_target.folder_field.set_path(lwe_encrypted_folder)
    lwe_folder_action._decrypt()
    wait(app, 5.0)
    process(app, 3)
    lwe_restored_folder = os.path.join(lwe_encrypted_folder, "LWE_Decrypted")
    check("LWE 文件页文件夹解密结果可整体阅后即焚",
          lwe_folder_action.decrypt_actions._result is not None
          and lwe_folder_action.decrypt_actions._result["mode"] == "folder"
          and os.path.isfile(os.path.join(lwe_restored_folder,
                                          "one_LWE_Decrypted.txt")),
          lwe_folder_action.decrypt_actions._result)
    lwe_folder_action._burn()
    process(app, 2)
    check("LWE 文件页文件夹阅后即焚删明文并移除空目录",
          not os.path.exists(lwe_restored_folder)
          and os.path.isdir(lwe_encrypted_folder)
          and "已销毁 1 个刚解密的明文" in lwe_folder_action.dec_status.text(),
          (lwe_restored_folder, lwe_folder_action.dec_status.text()))
    lwe_folder_action.close()

    # 私钥设置口令页：确认新口令、两次不一致不执行、去除不检查确认
    for name, key, page in (
            ("RSA", "rsa", RsaPwdPage()),
            ("ECC", "ecc", EccPwdPage()),
            ("CKKS", "ckks", CkksPwdPage())):
        page.move(-4200, 0)
        page.resize(1000, 760)
        page.show()
        process(app, 3)
        check("%s 口令页有确认新口令输入框" % name,
              hasattr(page, "confirm_new_password")
              and page.confirm_new_password.placeholderText() == "再次输入新口令")
        page.new_password.setText("新口令甲")
        page.confirm_new_password.setText("新口令乙")
        page._add()
        check("%s 添加口令两次输入不一致时报错且不执行" % name,
              "不一致" in page.message.text() and page.key == b"",
              page.message.text())
        page._change()
        check("%s 修改口令两次输入不一致时报错" % name,
              "不一致" in page.message.text(), page.message.text())
        page._remove()
        check("%s 去除口令不检查确认新口令" % name,
              "不一致" not in page.message.text(), page.message.text())
        page.confirm_new_password.setText("新口令甲")
        page._add()
        check("%s 两次新口令一致时不再报不一致" % name,
              "不一致" not in page.message.text(), page.message.text())
        path, painted = grab(app, page, "62-%s-pwd-confirm" % key)
        check("%s 口令页确认框截图非空白" % name, painted, path)
        page.close()

    # RSA/ECC 文字页：密文编码与私钥口令同行
    for name, key, page in (("RSA", "rsa", RsaWordPage()), ("ECC", "ecc", EccWordPage())):
        page.move(-4200, 0)
        page.resize(1100, 800)
        page.show()
        process(app, 3)
        password_pos = page.password.mapTo(page, QPoint(0, 0))
        encoding_pos = page.encoding.mapTo(page, QPoint(0, 0))
        check("%s 文字页密文编码与私钥口令同一行两列" % name,
              abs(password_pos.y() - encoding_pos.y()) <= 1
              and password_pos.x() < encoding_pos.x(),
              (password_pos, encoding_pos))
        path, painted = grab(app, page, "63-%s-word-encoding-row" % key)
        check("%s 文字页密文编码行截图非空白" % name, painted, path)
        page.close()

    # 五个文件页：百分比模式把裸数字补成 %，KB 模式保留裸数字
    for name, page, module in (
            ("AES", AesFilePage(), aes),
            ("RSA", RsaFilePage(), rsa),
            ("ECC", EccFilePage(), ecc),
            ("LWE", LweFilePage(), lattice),
            ("TSS", TssFilePage(), threshold)):
        page.zebra_unit.setCurrentIndex(0)
        page.zebra_begin.setText("0")
        page.zebra_end.setText("100")
        page.zebra_width.setText("11")
        page.zebra_number.setText("31")
        percent_params = page._zebra_params()
        check("%s 文件页百分比模式把 0/100 补成 0%%/100%%" % name,
              percent_params == module.ZebraParams("0%", 11, 31, "100%"),
              percent_params)
        page.zebra_unit.setCurrentIndex(1)
        page.zebra_begin.setText("0")
        page.zebra_end.setText("100")
        kb_params = page._zebra_params()
        check("%s 文件页绝对值（KB）模式保留裸数字" % name,
              kb_params == module.ZebraParams("0", 11, 31, "100"), kb_params)
        page.close()

    # 数独零知识证明：四步亲手做（洗牌封箱 → 出题 → 开箱 → 验证）、4 道题、28 种挑战、三种身份
    from PySide6.QtTest import QTest
    from app.theme import C
    from app.pages.sudoku_zk import (
        PROVER_COLOR, VERIFIER_COLOR, VERIFIER_SOFT,
    )
    zk_page = SudokuZkPage()
    zk_page.move(-4200, 0)
    zk_page.resize(1160, 1000)
    zk_page.show()
    process(app, 3)

    check("数独 ZK 页能构建，左右两张卡片并排",
          isinstance(zk_page.sudoku_grid, QGridLayout)
          and zk_page.sudoku_card.x() < zk_page.control_card.x()
          and abs(zk_page.sudoku_card.y() - zk_page.control_card.y()) <= 1,
          (zk_page.sudoku_card.geometry().getRect(), zk_page.control_card.geometry().getRect()))
    check("数独 ZK 盘面是 QGridLayout 的 81 个只读小方格",
          zk_page.sudoku_grid.count() == 81 and len(zk_page.sudoku_cells) == 81
          and all(isinstance(cell, QLabel) for cell in zk_page.sudoku_cells))
    check("数独 ZK 初始显示第 1 题、入门、36 个线索",
          zk_page.puzzle_index == 0 and zk_page.puzzle.number == 1
          and zk_page.puzzle.clue_count == 36
          and "第 1 题" in zk_page.puzzle_info_label.text()
          and "36 个线索" in zk_page.puzzle_info_label.text()
          and "只有这一个解" in zk_page.sudoku_hint.text(),
          zk_page.puzzle_info_label.text())
    check("数独 ZK 第 1 题线索格深色、空格浅色",
          zk_page.sudoku_cells[4].text() == "4" and zk_page.sudoku_cells[0].text() == "·"
          and C.text in zk_page.sudoku_cells[4].styleSheet()
          and C.text_faint in zk_page.sudoku_cells[0].styleSheet(),
          (zk_page.sudoku_cells[4].text(), zk_page.sudoku_cells[0].text()))
    check("数独 ZK 用粗边框区分 3×3 宫",
          "border-left:2px solid" in zk_page.sudoku_cells[0].styleSheet()
          and "border-left:1px solid" in zk_page.sudoku_cells[1].styleSheet()
          and "border-top:2px solid" in zk_page.sudoku_cells[27].styleSheet()
          and "border-top:1px solid" in zk_page.sudoku_cells[9].styleSheet())
    zk_page.solution_toggle.setChecked(True)
    process(app)
    check("数独 ZK「我的解」开关显示第 1 题的完整解，线索不变",
          zk_page.sudoku_cells[0].text() == "8" and zk_page.sudoku_cells[4].text() == "4"
          and C.accent in zk_page.sudoku_cells[0].styleSheet()
          and zk_page.solution_toggle.isChecked())
    zk_page.solution_toggle.setChecked(False)
    process(app)
    check("数独 ZK 取消「我的解」后空格回到浅色占位",
          zk_page.sudoku_cells[0].text() == "·"
          and C.text_faint in zk_page.sudoku_cells[0].styleSheet())
    check("数独 ZK 三种身份选项文字完整",
          [button.text() for button in zk_page.mode_buttons.values()]
          == ["诚实证明者", "作弊证明者", "模拟器（先猜一个挑战）"])
    check("数独 ZK 顶部步骤条初始显示第 1 轮、第 1 步与证明者（紫色）",
          zk_page.phase == "shuffle"
          and zk_page.round_step_label.text() == "第 1 轮 · 第 1 步 / 共 4 步"
          and "证明者" in zk_page.turn_label.text()
          and PROVER_COLOR in zk_page.turn_label.styleSheet()
          and [chip["state"] for chip in zk_page.step_chips]
          == ["current", "todo", "todo", "todo"]
          and [chip["base_title"] for chip in zk_page.step_chips]
          == ["1  洗牌与封箱", "2  出题", "3  开箱", "4  验证"]
          and zk_page.instruction_label.text().startswith("你现在要做什么："),
          (zk_page.round_step_label.text(), zk_page.turn_label.text()))
    check("数独 ZK 四步动作按钮齐全，第 1 步只开放「随机洗牌（生成 σ）」",
          [zk_page.shuffle_button.text(), zk_page.seal_button.text(),
           zk_page.open_button.text(), zk_page.verify_button.text()]
          == ["随机洗牌（生成 σ）", "撒盐并封箱（生成 81 个承诺）", "按要求开箱", "验证本轮"]
          and zk_page.shuffle_button.isEnabled()
          and not zk_page.seal_button.isEnabled()
          and not zk_page.open_button.isEnabled()
          and not zk_page.verify_button.isEnabled())
    check("数独 ZK 默认诚实证明者，未承诺时抽签控件禁用",
          zk_page.mode_buttons["honest"].isChecked() and zk_page.new_button.isEnabled()
          and zk_page.next_puzzle_button.isEnabled()
          and not zk_page.random_button.isEnabled()
          and not zk_page.selected_button.isEnabled()
          and not zk_page.challenge_box.isEnabled()
          and not zk_page.clue_button.isEnabled()
          and all(not button.isEnabled() for button in zk_page.unit_mode_buttons.values())
          and not zk_page.sim_guess_holder.isVisible())
    check("数独 ZK 挑战下拉框列出全部 28 种：线索核对在前，然后 9 行、9 列、9 宫",
          zk_page.challenge_box.count() == 28
          and [zk_page.challenge_box.itemData(i) for i in range(28)] == list(zk.CHALLENGES)
          and "线索核对" in zk_page.challenge_box.itemText(0)
          and "第 1 行" in zk_page.challenge_box.itemText(1)
          and "第 1 宫" in zk_page.challenge_box.itemText(19))
    check("数独 ZK 承诺区初始是 81 个占位格",
          len(zk_page.commitment_cells) == 81
          and all(cell.text() == "--------" for cell in zk_page.commitment_cells))
    combined = zk_page.explanation_plain
    required_words = ("承诺", "证明者", "验证者", "28", "随机置换", "模拟器",
                      "27/28", "(27/28)^k", "加密", "教学边界", "严格零知识",
                      "隐藏性", "绑定")
    check("数独 ZK「看懂原理」写清承诺、双方、28 挑战、模拟器、概率、加密区别与边界",
          all(word in combined for word in required_words),
          [word for word in required_words if word not in combined])
    check("数独 ZK「看懂原理」按新的四步交互改写（洗牌、封箱、出题、开箱、验证）",
          all(word in combined for word in
              ("随机洗牌（生成 σ）", "撒盐并封箱", "按要求开箱", "验证本轮", "步骤条",
               "线索核对", "重算 SHA-256", "你现在要做什么")))
    zk_page.explain_toggle.click()
    process(app)
    collapsed = (not zk_page.explanation_holder.isVisible()
                 and zk_page.explain_toggle.text() == "展开")
    zk_page.explain_toggle.click()
    process(app)
    check("数独 ZK 原理讲解是默认展开的可折叠卡片，点按钮可收起再展开",
          collapsed and zk_page.explanation_holder.isVisible()
          and zk_page.explain_toggle.text() == "收起")
    check("数独 ZK 初始统计为 0 轮、通过 0、被抓 0、声不足 100%",
          zk_page.rounds_completed == 0 and zk_page.passed_count == 0
          and zk_page.caught_count == 0
          and "已完成轮次：0" in zk_page.round_label.text()
          and "累计通过：0 · 被抓：0" in zk_page.tally_label.text()
          and "(27/28)^0" in zk_page.soundness_label.text()
          and "100.000%" in zk_page.soundness_label.text(),
          (zk_page.round_label.text(), zk_page.soundness_label.text()))

    # 第 1 步：证明者洗牌、撒盐封箱
    zk_page.shuffle_button.click()
    process(app)
    pending_sigma = zk_page.pending_sigma
    check("数独 ZK 第 1 步：点「随机洗牌（生成 σ）」只生成 σ，1→? 对照表展开",
          zk_page.phase == "seal" and zk_page.round is None
          and pending_sigma is not None and sorted(pending_sigma) == list(range(1, 10))
          and [label.text() for label in zk_page.sigma_table_labels]
          == ["%d→%d" % (d, pending_sigma[d - 1]) for d in range(1, 10)]
          and zk_page.sigma_table_holder.isVisible()
          and zk_page.sigma_toggle.text() == "收起 σ 对照表"
          and zk_page.shuffle_button.isEnabled() and zk_page.seal_button.isEnabled()
          and not zk_page.open_button.isEnabled() and not zk_page.verify_button.isEnabled()
          and "还没有洗牌" not in zk_page.sigma_label.text(),
          (zk_page.phase, zk_page.sigma_toggle.text()))
    zk_page.sigma_toggle.click()
    process(app)
    collapsed_sigma = not zk_page.sigma_table_holder.isVisible()
    zk_page.sigma_toggle.click()
    process(app)
    check("数独 ZK σ 对照表可以收起再展开，σ 仍是同一个",
          collapsed_sigma and zk_page.sigma_table_holder.isVisible()
          and zk_page.pending_sigma == pending_sigma
          and zk_page.sigma_toggle.text() == "收起 σ 对照表")
    sigma_shot, sigma_painted = grab(app, zk_page.column, "90-zk-step1-shuffle")
    check("数独 ZK 第 1 步洗牌后整页截图非空白", sigma_painted, sigma_shot)

    zk_page.seal_button.click()
    process(app)
    first_round = zk_page.round
    first_sigma, first_salts = first_round.sigma, first_round.salts
    check("数独 ZK 第 1 步「撒盐并封箱」提交 81 个承诺并启用验证者出题控件",
          first_round is not None and len(first_round.commitments) == 81
          and first_round.guessed_challenge is None and first_sigma == pending_sigma
          and zk_page.phase == "challenge"
          and [chip["state"] for chip in zk_page.step_chips]
          == ["done", "current", "todo", "todo"]
          and zk_page.round_step_label.text() == "第 1 轮 · 第 2 步 / 共 4 步"
          and "验证者" in zk_page.turn_label.text()
          and VERIFIER_COLOR in zk_page.turn_label.styleSheet()
          and zk_page.random_button.isEnabled() and zk_page.selected_button.isEnabled()
          and zk_page.challenge_box.isEnabled() and zk_page.clue_button.isEnabled()
          and all(button.isEnabled() for button in zk_page.unit_mode_buttons.values())
          and zk_page.new_button.isEnabled()
          and not zk_page.shuffle_button.isEnabled()
          and not zk_page.seal_button.isEnabled()
          and not zk_page.open_button.isEnabled() and not zk_page.verify_button.isEnabled())
    check("数独 ZK 承诺格显示哈希前 8 位，悬停提示含完整哈希",
          all(cell.text() == first_round.commitments[i][:8]
              for i, cell in enumerate(zk_page.commitment_cells))
          and first_round.commitments[0] in zk_page.commitment_cells[0].toolTip())
    check("数独 ZK 每轮的 σ 是排列，81 个盐各不相同且至少 16 字节",
          first_sigma is not None and sorted(first_sigma) == list(range(1, 10))
          and len(set(first_salts)) == 81 and all(len(salt) >= 16 for salt in first_salts))
    check("数独 ZK 第 2 步网格可以点选：手形光标、青色虚线边框，提示整行/整列/整宫",
          all(cell.cursor().shape() == Qt.CursorShape.PointingHandCursor
              for cell in zk_page.commitment_cells)
          and VERIFIER_COLOR in zk_page.commitment_cells[0].styleSheet()
          and "点这一格" in zk_page.commitment_cells[0].toolTip()
          and "整行 / 整列 / 整宫" in zk_page.commitment_cells[0].toolTip()
          and "虚线" in zk_page.commitment_hint.text(),
          zk_page.commitment_cells[0].toolTip())
    challenge_shot, challenge_painted = grab(app, zk_page.column, "90-zk-step2-challenge")
    check("数独 ZK 第 2 步等待验证者出题时整页截图非空白", challenge_painted, challenge_shot)

    # 第 2 步：验证者直接在网格上点一行
    row_target = 3 * 9 + 2
    QTest.mouseClick(zk_page.commitment_cells[row_target], Qt.MouseButton.LeftButton)
    process(app)
    row_cells = zk.UNITS_BY_KEY["row-3"].cells
    check("数独 ZK 第 2 步：整行模式下点网格一格会选中第 4 行并高亮 9 格",
          zk_page.selected_challenge == "row-3" and zk_page.phase == "open"
          and "第 4 行" in zk_page.selected_challenge_label.text()
          and zk_page.challenge_box.currentData() == "row-3"
          and all(VERIFIER_SOFT in zk_page.commitment_cells[i].styleSheet() for i in row_cells)
          and not any(VERIFIER_SOFT in zk_page.commitment_cells[i].styleSheet()
                      for i in range(81) if i not in row_cells)
          and [chip["state"] for chip in zk_page.step_chips]
          == ["done", "done", "current", "todo"]
          and zk_page.round_step_label.text() == "第 1 轮 · 第 3 步 / 共 4 步"
          and PROVER_COLOR in zk_page.turn_label.styleSheet()
          and "第 4 行" in zk_page.instruction_label.text()
          and zk_page.round.answered is False
          and all(len(zk_page.commitment_cells[i].text()) == 8 for i in row_cells)
          and zk_page.open_button.isEnabled()
          and not zk_page.random_button.isEnabled(),
          (zk_page.selected_challenge, zk_page.round_step_label.text()))
    row_shot, row_painted = grab(app, zk_page.column, "90-zk-step2-select-row")
    check("数独 ZK 第 2 步点选第 4 行后高亮截图非空白", row_painted, row_shot)
    locked_challenge = zk_page.selected_challenge
    zk_page._on_commitment_clicked(0)
    process(app)
    check("数独 ZK 出题后网格和出题台锁定：再点别的格子不会改掉已选挑战",
          zk_page.selected_challenge == locked_challenge == "row-3"
          and zk_page.phase == "open"
          and not zk_page.random_button.isEnabled() and not zk_page.clue_button.isEnabled()
          and all(not button.isEnabled() for button in zk_page.unit_mode_buttons.values()))

    # 第 3 步：证明者按要求开箱，逐格显示重算结果
    zk_page.open_button.click()
    process(app)
    answer_row = first_round.answer
    evidence = zk_page.evidence_view.toPlainText()
    ev_lines = evidence.splitlines()
    first_cell = row_cells[0]
    expected_first_line = (
        "第 4 行第 1 列  值 %d  盐 %s…  SHA-256(…) = %s…  ✓ 与已提交一致"
        % (answer_row.values[first_cell], answer_row.salts[first_cell].hex()[:8],
           first_round.commitments[first_cell][:8]))
    check("数独 ZK 第 3 步「按要求开箱」只打开第 4 行的 9 格并逐格显示值、盐、重算哈希与 ✓",
          first_round.answered and answer_row is not None
          and answer_row.challenge == "row-3"
          and zk_page.phase == "verify"
          and zk_page.evidence_card.isVisible()
          and len(ev_lines) == 9 and ev_lines[0] == expected_first_line
          and all("与已提交一致" in line and "✓" in line for line in ev_lines)
          and all(("值 %d" % answer_row.values[i]) in evidence for i in row_cells)
          and all(("盐 " + answer_row.salts[i].hex()[:8]) in evidence for i in row_cells)
          and all(("SHA-256(…) = " + first_round.commitments[i][:8] + "…") in evidence
                  for i in row_cells),
          ev_lines[:1])
    check("数独 ZK 行挑战不公布 σ，界面明确说明只打开 9 格",
          answer_row.sigma is None and "不公布 σ" in zk_page.sigma_label.text()
          and "只打开了 9 格" in zk_page.sigma_label.text()
          and first_round.sigma is None and first_round.values is None
          and first_round.salts is None and first_round.answered
          and not zk_page.sigma_table_holder.isVisible()
          and not zk_page.sigma_toggle.isEnabled(),
          zk_page.sigma_label.text())
    check("数独 ZK 开箱后还没点「验证本轮」：统计仍是 0 轮、判定面板还没出现、验证按钮可点",
          zk_page.rounds_completed == 0
          and not zk_page.verdict_label.isVisible()
          and zk_page.verify_button.isEnabled()
          and zk_page.round_step_label.text() == "第 1 轮 · 第 4 步 / 共 4 步"
          and "验证者" in zk_page.turn_label.text()
          and not zk_page.open_button.isEnabled())
    open_shot, open_painted = grab(app, zk_page.column, "90-zk-step3-open")
    check("数独 ZK 第 3 步开箱明细截图非空白", open_painted, open_shot)

    # 第 4 步：验证者点「验证本轮」
    zk_page.verify_button.click()
    process(app)
    result_row = zk_page.result_label.text()
    verdict_row = zk_page.verdict_label.text()
    check("数独 ZK 第 4 步「验证本轮」展开检查项：哈希重算一致、9 个值互不相同、结论通过",
          zk_page.phase == "done" and zk_page.verdict_label.isVisible()
          and "哈希重算一致" in verdict_row and "9 个值互不相同" in verdict_row
          and "本轮通过" in verdict_row
          and result_row.startswith("第 4 行：通过")
          and "9 个承诺都匹配" in result_row and "互不相同" in result_row
          and [chip["state"] for chip in zk_page.step_chips] == ["done"] * 4
          and zk_page.round_step_label.text() == "第 1 轮 · 4 步全部完成"
          and "本轮完成" in zk_page.turn_label.text(), (result_row[:80], verdict_row[:120]))
    check("数独 ZK 诚实者过「第 4 行」挑战：结果文字和揭示 9 格",
          sum(len(cell.text()) == 1 for cell in zk_page.commitment_cells) == 9
          and sum(len(cell.text()) == 8 for cell in zk_page.commitment_cells) == 72
          and all(zk_page.commitment_cells[i].text() == str(answer_row.values[i])
                  for i in row_cells)
          and all(zk_page.commitment_cells[i].text() == first_round.commitments[i][:8]
                  for i in range(81) if i not in row_cells), result_row)
    check("数独 ZK 一轮结束提示 σ 和盐已作废、下一轮重新洗牌",
          "本轮结束" in zk_page.instruction_label.text()
          and "σ 和 81 个盐已作废" in zk_page.instruction_label.text()
          and "重新洗牌" in zk_page.instruction_label.text()
          and zk_page.new_button.text() == "开始下一轮（重新洗牌）"
          and "本轮已结束" in result_row)
    check("数独 ZK 第 1 轮后统计为通过 1、声不足 96.429%",
          zk_page.rounds_completed == 1 and zk_page.passed_count == 1
          and zk_page.caught_count == 0
          and "已完成轮次：1" in zk_page.round_label.text()
          and "累计通过：1 · 被抓：0" in zk_page.tally_label.text()
          and "(27/28)^1" in zk_page.soundness_label.text()
          and "96.429%" in zk_page.soundness_label.text(),
          (zk_page.tally_label.text(), zk_page.soundness_label.text()))
    verify_shot, verify_painted = grab(app, zk_page.column, "90-zk-step4-verify")
    check("数独 ZK 第 4 步验证通过后的检查项截图非空白", verify_painted, verify_shot)
    before_again = zk_page.result_label.text()
    zk_page._on_commitment_clicked(0)
    zk_page.open_answer()
    zk_page.verify_round()
    process(app)
    check("数独 ZK 界面不会再回答已结束的一轮",
          zk_page.round is first_round and zk_page.result_label.text() == before_again
          and zk_page.rounds_completed == 1)

    # 第 2 轮：线索核对，用右侧「线索核对」按钮出题
    zk_page.new_button.click()
    process(app)
    check("数独 ZK 一轮结束后点「开始下一轮（重新洗牌）」回到第 1 步，承诺清空但统计保留",
          zk_page.round is None and zk_page.phase == "shuffle"
          and zk_page.rounds_completed == 1
          and zk_page.round_step_label.text() == "第 2 轮 · 第 1 步 / 共 4 步"
          and PROVER_COLOR in zk_page.turn_label.styleSheet()
          and zk_page.shuffle_button.isEnabled() and not zk_page.seal_button.isEnabled()
          and all(cell.text() == "--------" for cell in zk_page.commitment_cells)
          and not zk_page.evidence_card.isVisible()
          and zk_page.selected_challenge is None)
    zk_page.shuffle_button.click()
    process(app)
    zk_page.seal_button.click()
    process(app)
    second_round = zk_page.round
    check("数独 ZK 新一轮换新的 σ、新盐和新承诺",
          second_round is not first_round and second_round.sigma != first_sigma
          and second_round.salts != first_salts
          and second_round.commitments != first_round.commitments
          and all(cell.text() == second_round.commitments[i][:8]
                  for i, cell in enumerate(zk_page.commitment_cells)))
    zk_page.clue_button.click()
    process(app)
    clue_cells = zk.revealed_cells("clue", zk_page.clues)
    check("数独 ZK 第 2 步：点右侧「线索核对（打开全部线索格）」选中线索挑战并高亮全部线索格",
          zk_page.selected_challenge == "clue" and zk_page.phase == "open"
          and "线索核对" in zk_page.selected_challenge_label.text()
          and all(VERIFIER_SOFT in zk_page.commitment_cells[i].styleSheet() for i in clue_cells)
          and sum(1 for cell in zk_page.commitment_cells
                  if VERIFIER_SOFT in cell.styleSheet()) == len(clue_cells) == 36)
    zk_page.open_button.click()
    process(app)
    answer_clue = second_round.answer
    evidence_clue = zk_page.evidence_view.toPlainText()
    clue_lines = evidence_clue.splitlines()
    clue_bad = []
    for i in clue_cells:
        clue_value = zk_page.clues[i]
        expected_text = "线索 %d → σ(%d) = %d  开出的值 %d  ✓" % (
            clue_value, clue_value, answer_clue.sigma[clue_value - 1],
            answer_clue.values[i])
        if expected_text not in evidence_clue:
            clue_bad.append(i)
    check("数独 ZK 第 3 步线索核对：公布 σ 对照表，36 行逐条写「线索 → σ(线索) = 开出的值 ✓」和哈希重算",
          answer_clue is not None and answer_clue.sigma is not None
          and len(clue_lines) == 36 and not clue_bad
          and all("与已提交一致" in line for line in clue_lines)
          and zk_page.sigma_table_holder.isVisible()
          and [label.text() for label in zk_page.sigma_table_labels]
          == ["%d→%d" % (d, answer_clue.sigma[d - 1]) for d in range(1, 10)]
          and "已公布的 σ：" in zk_page.evidence_sigma_label.text()
          and "已公布的 σ" in zk_page.sigma_label.text(), clue_bad[:3])
    zk_page.verify_button.click()
    process(app)
    result_clue = zk_page.result_label.text()
    revealed_clue = [cell.text() for cell in zk_page.commitment_cells]
    check("数独 ZK 诚实者过「线索核对」：公布 σ、打开 36 个线索格且值等于 σ(线索)",
          result_clue.startswith("线索核对：通过")
          and "36 个线索格" in result_clue and "45 格没有打开" in result_clue
          and second_round.answer.sigma is not None
          and sum(len(text) == 1 for text in revealed_clue) == 36
          and sum(len(text) == 8 for text in revealed_clue) == 45
          and all(second_round.answer.values[i]
                  == second_round.answer.sigma[zk_page.clues[i] - 1]
                  for i in range(81) if zk_page.clues[i]),
          result_clue)
    check("数独 ZK 线索核对的第 4 步判定列出「哈希重算一致」「线索逐条一致」并给出通过",
          "哈希重算一致" in zk_page.verdict_label.text()
          and "线索逐条一致" in zk_page.verdict_label.text()
          and "本轮通过" in zk_page.verdict_label.text()
          and "σ 已公布" in zk_page.verdict_label.text())
    check("数独 ZK 线索核对后列出 σ，统计第 2 轮为通过 2、声不足 92.985%",
          "已公布的 σ" in zk_page.sigma_label.text()
          and "1→" in zk_page.sigma_label.text()
          and zk_page.rounds_completed == 2 and zk_page.passed_count == 2
          and zk_page.caught_count == 0
          and "(27/28)^2" in zk_page.soundness_label.text()
          and "92.985%" in zk_page.soundness_label.text(),
          (zk_page.sigma_label.text(), zk_page.soundness_label.text()))
    zk_page.solution_toggle.setChecked(True)
    process(app)
    shot_path, shot_painted = grab(app, zk_page.column, "59-zeroknowledge-sudoku-zk")
    check("数独 ZK 整页截图（新协议、承诺网格与看懂原理）非空白", shot_painted, shot_path)

    # 作弊证明者：同样按四步走，线索核对会逐条抓出对不上的线索格
    zk_page.mode_buttons["cheater"].click()
    process(app)
    check("数独 ZK 切到作弊证明者会作废旧承诺并禁用抽签",
          zk_page.round is None and zk_page.phase == "shuffle"
          and not zk_page.random_button.isEnabled()
          and not zk_page.selected_button.isEnabled()
          and not zk_page.challenge_box.isEnabled()
          and not zk_page.clue_button.isEnabled()
          and "1 和 2 对调" in zk_page.mode_help.text()
          and all(cell.text() == "--------" for cell in zk_page.commitment_cells))
    zk_page.shuffle_button.click()
    process(app)
    zk_page.seal_button.click()
    process(app)
    cheat_round_1 = zk_page.round
    cheat_sigma_1, cheat_salts_1 = cheat_round_1.sigma, cheat_round_1.salts
    zk_page.challenge_box.setCurrentIndex(zk.CHALLENGES.index(zk.CLUE_CHALLENGE))
    zk_page.selected_button.click()
    process(app)
    zk_page.open_button.click()
    process(app)
    cheat_evidence = zk_page.evidence_view.toPlainText()
    cheat_bad_lines = [line for line in cheat_evidence.splitlines() if "✗ 对不上" in line]
    zk_page.verify_button.click()
    process(app)
    cheat_clue = zk_page.result_label.text()
    check("数独 ZK 作弊者在「线索核对」被线索不一致抓到",
          cheat_clue.startswith("线索核对：失败") and "与线索不一致" in cheat_clue, cheat_clue)
    check("数独 ZK 作弊者线索开箱明细逐条标出对不上的线索格，验证后格子标红并说明原因",
          len(cheat_bad_lines) >= 2 and len(cheat_bad_lines) < 36
          and "第 " in cheat_bad_lines[0] and "线索" in cheat_bad_lines[0]
          and "✗ 线索逐条一致" in zk_page.verdict_label.text()
          and "本轮失败" in zk_page.verdict_label.text()
          and "验证者指出的问题" in zk_page.verdict_label.text()
          and any(C.danger_soft in cell.styleSheet()
                  for cell in zk_page.commitment_cells),
          cheat_bad_lines[:2])
    cheat_shot, cheat_painted = grab(app, zk_page.column, "90-zk-cheater-caught")
    check("数独 ZK 作弊者被线索核对抓住的截图非空白", cheat_painted, cheat_shot)
    check("数独 ZK 作弊者被抓后统计第 3 轮为通过 2、被抓 1、声不足 89.664%",
          zk_page.rounds_completed == 3 and zk_page.passed_count == 2
          and zk_page.caught_count == 1
          and "(27/28)^3" in zk_page.soundness_label.text()
          and "89.664%" in zk_page.soundness_label.text(),
          zk_page.soundness_label.text())
    zk_page.new_button.click()
    process(app)
    zk_page.shuffle_button.click()
    process(app)
    zk_page.seal_button.click()
    process(app)
    cheat_round_2 = zk_page.round
    check("数独 ZK 作弊模式下一轮也换新 σ 和盐",
          cheat_round_2.sigma != cheat_sigma_1
          and cheat_round_2.salts != cheat_salts_1
          and cheat_round_2.commitments != cheat_round_1.commitments)
    QTest.mouseClick(zk_page.commitment_cells[0], Qt.MouseButton.LeftButton)
    process(app)
    check("数独 ZK 作弊者第 2 步也用网格点选出题：整行模式点第 1 行第 1 列选中第 1 行",
          zk_page.selected_challenge == "row-0" and zk_page.phase == "open")
    zk_page.open_button.click()
    process(app)
    zk_page.verify_button.click()
    process(app)
    cheat_unit = zk_page.result_label.text()
    check("数独 ZK 作弊者提交的另一张合法盘面能过「第 1 行」单元挑战",
          cheat_unit.startswith("第 1 行：通过") and "互不相同" in cheat_unit, cheat_unit)
    check("数独 ZK 作弊者过单元后统计第 4 轮为通过 3、被抓 1",
          zk_page.rounds_completed == 4 and zk_page.passed_count == 3
          and zk_page.caught_count == 1
          and "(27/28)^4" in zk_page.soundness_label.text()
          and "86.462%" in zk_page.soundness_label.text(),
          zk_page.soundness_label.text())

    # 模拟器：先押一个挑战再封箱，押中才过
    zk_page.mode_buttons["simulator"].click()
    process(app)
    check("数独 ZK 切到模拟器后作废旧承诺并提示它在押挑战",
          zk_page.round is None and zk_page.phase == "shuffle"
          and "押一个挑战" in zk_page.mode_help.text()
          and zk_page.sim_guess_holder.isVisible()
          and zk_page.sim_guess_box.isEnabled()
          and not zk_page.shuffle_button.isEnabled()
          and zk_page.seal_button.isEnabled()
          and "模拟器不知道答案" in zk_page.instruction_label.text())
    zk_page.sim_guess_box.setCurrentIndex(zk.CHALLENGES.index("row-0"))
    process(app)
    zk_page.seal_button.click()
    process(app)
    sim_round_1 = zk_page.round
    sim_guess = sim_round_1.guessed_challenge
    check("数独 ZK 模拟器每轮先押一个挑战，并在界面显示押的是什么",
          sim_guess in zk.CHALLENGES and sim_guess == "row-0"
          and "第 1 行" in zk_page.guess_label.text()
          and (sim_round_1.sigma is None if sim_guess != zk.CLUE_CHALLENGE
               else sim_round_1.sigma is not None)
          and zk_page.phase == "challenge"
          and not zk_page.sim_guess_box.isEnabled()
          and not zk_page.seal_button.isEnabled())
    sim_shot, sim_painted = grab(app, zk_page.column, "90-zk-simulator-guess")
    check("数独 ZK 模拟器押注界面截图非空白", sim_painted, sim_shot)
    zk_page.challenge_box.setCurrentIndex(zk.CHALLENGES.index(sim_guess))
    zk_page.selected_button.click()
    process(app)
    zk_page.open_button.click()
    process(app)
    zk_page.verify_button.click()
    process(app)
    sim_pass = zk_page.result_label.text()
    check("数独 ZK 模拟器押中自己押的挑战时能通过",
          sim_pass.startswith(zk.challenge_title(sim_guess) + "：通过"), sim_pass)
    check("数独 ZK 模拟器押中后统计第 5 轮为通过 4、被抓 1",
          zk_page.rounds_completed == 5 and zk_page.passed_count == 4
          and zk_page.caught_count == 1)
    zk_page.new_button.click()
    process(app)
    zk_page.sim_guess_box.setCurrentIndex(zk.CHALLENGES.index("row-0"))
    zk_page.seal_button.click()
    process(app)
    sim_round_2 = zk_page.round
    wrong_challenge = "clue" if sim_round_2.guessed_challenge != "clue" else "row-0"
    zk_page.challenge_box.setCurrentIndex(zk.CHALLENGES.index(wrong_challenge))
    zk_page.selected_button.click()
    process(app)
    zk_page.open_button.click()
    process(app)
    zk_page.verify_button.click()
    process(app)
    sim_fail = zk_page.result_label.text()
    check("数独 ZK 模拟器押错挑战时被决定性拒绝",
          sim_fail.startswith(zk.challenge_title(wrong_challenge) + "：失败"), sim_fail)
    check("数独 ZK 模拟器押错的判定逐条展开并指出没有公布 σ",
          "线索核对必须公布 σ" in sim_fail
          and "公布 σ" in zk_page.verdict_label.text()
          and "本轮失败" in zk_page.verdict_label.text()
          and "哈希重算一致" in zk_page.verdict_label.text())
    check("数独 ZK 模拟器押错后统计第 6 轮为通过 4、被抓 2、声不足 80.396%",
          zk_page.rounds_completed == 6 and zk_page.passed_count == 4
          and zk_page.caught_count == 2
          and "(27/28)^6" in zk_page.soundness_label.text()
          and "80.396%" in zk_page.soundness_label.text(),
          zk_page.soundness_label.text())

    # 诚实者 + 随机抽签：随机只选出挑战，仍要开箱和验证
    zk_page.mode_buttons["honest"].click()
    process(app)
    zk_page.shuffle_button.click()
    process(app)
    zk_page.seal_button.click()
    process(app)
    random_round = zk_page.round
    zk_page.random_button.click()
    process(app)
    check("数独 ZK「随机抽一个挑战」按钮会从 28 种里抽 1 种并高亮所选出题",
          zk_page.selected_challenge in zk.CHALLENGES
          and zk_page.phase == "open" and not random_round.answered
          and zk_page.round.answered is False
          and zk.challenge_title(zk_page.selected_challenge)
          in zk_page.selected_challenge_label.text()
          and sum(1 for i in range(81)
                  if VERIFIER_SOFT in zk_page.commitment_cells[i].styleSheet())
          == len(zk.revealed_cells(zk_page.selected_challenge, zk_page.clues)))
    zk_page.open_button.click()
    process(app)
    zk_page.verify_button.click()
    process(app)
    random_result = zk_page.result_label.text()
    check("数独 ZK「随机抽一个挑战」选中后开箱验证通过并计入统计",
          random_round.answered and random_round.challenge in zk.CHALLENGES
          and random_result.startswith(zk.challenge_title(random_round.challenge) + "：通过")
          and zk_page.rounds_completed == 7 and zk_page.passed_count == 5
          and zk_page.caught_count == 2
          and "(27/28)^7" in zk_page.soundness_label.text()
          and ("%.3f%%" % (zk.soundness_error(7) * 100)) in zk_page.soundness_label.text(),
          (random_round.challenge, random_result.splitlines()[0] if random_result else "",
           zk_page.soundness_label.text()))

    # 第 2 步另外两种点选：整宫、整列
    zk_page.new_button.click()
    process(app)
    zk_page.shuffle_button.click()
    process(app)
    zk_page.seal_button.click()
    process(app)
    zk_page.unit_mode_buttons["box"].click()
    process(app)
    QTest.mouseClick(zk_page.commitment_cells[4 * 9 + 4], Qt.MouseButton.LeftButton)
    process(app)
    box_challenge = "box-%d" % ((4 // 3) * 3 + 4 // 3)
    box_cells = zk.UNITS_BY_KEY[box_challenge].cells
    check("数独 ZK 第 2 步：整宫模式下点第 5 行第 5 列会选中第 5 宫并高亮它的 9 格",
          zk_page.selected_challenge == box_challenge == "box-4"
          and "第 5 宫" in zk_page.selected_challenge_label.text()
          and all(VERIFIER_SOFT in zk_page.commitment_cells[i].styleSheet() for i in box_cells)
          and sum(1 for cell in zk_page.commitment_cells
                  if VERIFIER_SOFT in cell.styleSheet()) == 9)
    zk_page.open_button.click()
    process(app)
    zk_page.verify_button.click()
    process(app)
    check("数独 ZK 诚实者过「第 5 宫」挑战后统计为 8 轮、通过 6",
          zk_page.result_label.text().startswith("第 5 宫：通过")
          and zk_page.rounds_completed == 8 and zk_page.passed_count == 6
          and zk_page.caught_count == 2
          and "(27/28)^8" in zk_page.soundness_label.text())
    zk_page.new_button.click()
    process(app)
    zk_page.shuffle_button.click()
    process(app)
    zk_page.seal_button.click()
    process(app)
    zk_page.unit_mode_buttons["col"].click()
    process(app)
    QTest.mouseClick(zk_page.commitment_cells[2], Qt.MouseButton.LeftButton)
    process(app)
    col_cells = zk.UNITS_BY_KEY["col-2"].cells
    check("数独 ZK 第 2 步：整列模式下点第 1 行第 3 列会选中第 3 列并高亮它的 9 格",
          zk_page.selected_challenge == "col-2" and zk_page.phase == "open"
          and "第 3 列" in zk_page.selected_challenge_label.text()
          and all(VERIFIER_SOFT in zk_page.commitment_cells[i].styleSheet() for i in col_cells)
          and sum(1 for cell in zk_page.commitment_cells
                  if VERIFIER_SOFT in cell.styleSheet()) == 9)
    zk_page.new_button.click()
    process(app)
    check("数独 ZK 第 2 步未验证就作废本轮：回到第 1 步、统计仍是 8 轮",
          zk_page.round is None and zk_page.phase == "shuffle"
          and zk_page.rounds_completed == 8 and zk_page.passed_count == 6
          and zk_page.selected_challenge is None
          and zk_page.round_step_label.text() == "第 9 轮 · 第 1 步 / 共 4 步"
          and zk_page.shuffle_button.isEnabled())
    QTest.mouseClick(zk_page.commitment_cells[0], Qt.MouseButton.LeftButton)
    process(app)
    check("数独 ZK 不在第 2 步时点承诺网格不会出题",
          zk_page.selected_challenge is None and zk_page.phase == "shuffle")

    # 换一道题：题面、四步状态、承诺、统计一起重置
    zk_page.solution_toggle.setChecked(True)
    process(app)
    zk_page.next_puzzle_button.click()
    process(app)
    check("数独 ZK「换一道题」切到第 2 题（简单、30 个线索），题面同步更新",
          zk_page.puzzle_index == 1 and zk_page.puzzle.number == 2
          and zk_page.puzzle.clue_count == 30
          and "第 2 题" in zk_page.puzzle_info_label.text()
          and "30 个线索" in zk_page.puzzle_info_label.text()
          and zk_page.sudoku_cells[0].text() == "5"
          and zk_page.sudoku_cells[2].text() == "·"
          and "30 个线索" in zk_page.sudoku_hint.text(),
          (zk_page.puzzle_info_label.text(), zk_page.sudoku_cells[0].text()))
    check("数独 ZK 换题重置所有状态：轮次统计清零、承诺清空、身份回诚实、我的解取消勾选",
          zk_page.round is None and zk_page.rounds_completed == 0
          and zk_page.passed_count == 0 and zk_page.caught_count == 0
          and all(cell.text() == "--------" for cell in zk_page.commitment_cells)
          and zk_page.mode_buttons["honest"].isChecked()
          and zk_page._mode == "honest"
          and not zk_page.solution_toggle.isChecked()
          and not zk_page.random_button.isEnabled()
          and not zk_page.selected_button.isEnabled()
          and not zk_page.challenge_box.isEnabled()
          and "已换到第 2 题" in zk_page.result_label.text()
          and "σ 尚未公布" in zk_page.sigma_label.text()
          and "(27/28)^0" in zk_page.soundness_label.text()
          and "100.000%" in zk_page.soundness_label.text(),
          (zk_page.round_label.text(), zk_page.result_label.text()))
    check("数独 ZK 换题后步骤条回到第 1 轮第 1 步，证据清空，出题台锁定",
          zk_page.phase == "shuffle"
          and zk_page.round_step_label.text() == "第 1 轮 · 第 1 步 / 共 4 步"
          and [chip["state"] for chip in zk_page.step_chips]
          == ["current", "todo", "todo", "todo"]
          and PROVER_COLOR in zk_page.turn_label.styleSheet()
          and zk_page.shuffle_button.isEnabled() and not zk_page.seal_button.isEnabled()
          and not zk_page.evidence_card.isVisible()
          and zk_page.selected_challenge is None
          and not zk_page.sim_guess_holder.isVisible()
          and zk_page.unit_mode_buttons["row"].isChecked())
    zk_page.solution_toggle.setChecked(True)
    process(app)
    check("数独 ZK 换题后「我的解」显示第 2 题对应的解",
          all(zk_page.sudoku_cells[i].text() == str(zk.PUZZLES[1].flat_solution[i])
              for i in range(81)))
    zk_page.solution_toggle.setChecked(False)
    process(app)
    remaining = []
    all_solutions_ok = True
    for expected_index in (2, 3, 0):
        zk_page.next_puzzle_button.click()
        process(app)
        state_ok = (zk_page.puzzle_index == expected_index
                    and zk_page.puzzle.clue_count == zk.PUZZLES[expected_index].clue_count
                    and ("第 %d 题" % (expected_index + 1)) in zk_page.puzzle_info_label.text()
                    and ("%d 个线索" % zk.PUZZLES[expected_index].clue_count)
                    in zk_page.puzzle_info_label.text()
                    and not zk_page.solution_toggle.isChecked()
                    and zk_page.phase == "shuffle"
                    and zk_page.round is None and zk_page.rounds_completed == 0)
        zk_page.solution_toggle.setChecked(True)
        process(app)
        all_solutions_ok = all_solutions_ok and all(
            zk_page.sudoku_cells[i].text() == str(zk.PUZZLES[expected_index].flat_solution[i])
            for i in range(81))
        zk_page.solution_toggle.setChecked(False)
        process(app)
        remaining.append((expected_index + 1, zk_page.puzzle.clue_count, state_ok))
    check("数独 ZK 连续换题按 3、4、1 循环并回到起点，编号与线索数每轮同步",
          [item[0] for item in remaining] == [3, 4, 1]
          and all(item[2] for item in remaining)
          and [item[1] for item in remaining] == [27, 24, 36], remaining)
    check("数独 ZK 第 3、4、1 题换题后「我的解」分别显示各自唯一解",
          all_solutions_ok and zk_page.puzzle_index == 0
          and zk_page.rounds_completed == 0)
    zk_page.close()
    process(app)
    # 登录窗口
    dialog = LoginDialog()
    dialog.move(-4200, 0)
    dialog.show()
    process(app)
    path, painted = grab(app, dialog, "12-login")
    check("登录窗口能渲染", painted, path)
    dialog.password.setText("")
    dialog._submit()
    check("空密码可以登录（初始密码为空）", dialog.result() == 1, dialog.result())
    dialog.close()

    check("打开页面时没有异常", not recorded, recorded[:2])
    window.close()
    process(app)
    check("窗口关闭后气泡不再显示", toast is not None and not toast.isVisible())
    print("\n共 %d 项检查，失败 %d 项。截图目录：%s" % (COUNT[0], len(FAILS), SHOT_DIR))
    for item in FAILS:
        print("  - " + item)
    print("ALL PASS" if not FAILS else "HAS FAILURES")
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
