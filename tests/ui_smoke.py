# -*- coding: utf-8 -*-
"""界面冒烟：离屏渲染主窗口与每个已迁移页面，截图留证，并驱动多个页面跑一遍。

跑法：  cd PySide6重构版 && python tests\\ui_smoke.py
"""
import base64
import math
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QLabel, QRadioButton, QVBoxLayout, QWidget,
)

from app import preferences
from app.core import lattice, rsa, threshold
from app.login import LoginDialog
from app.nav import iter_features
from app.pages import ecc_sign as ecc_sign_page
from app.pages import rsa_sign as rsa_sign_page
from app.pages import tss_sign as tss_sign_page
from app.pages.about import AboutPage, SettingsPage
from app.pages.aes_file import AesFilePage
from app.pages.aes_word import AesWordPage
from app.pages.ckks_key import CkksPwdPage
from app.pages.ecc_file import EccFilePage
from app.pages.ecc_key import EccPwdPage
from app.pages.ecc_sign import EccSignPage
from app.pages.ecc_word import EccWordPage
from app.pages.hash_word import HashWordPage
from app.pages.help import TOPICS
from app.pages.help_index import HelpIndexPage
from app.pages.lattice_demo import LatticeDemoPage
from app.pages.lwe_file import LweFilePage
from app.pages.lwe_key import LweKeyPage
from app.pages.lwe_text import LweTextPage
from app.pages.mlkem import MlKemPage, PQC_AVAILABLE
from app.pages.rsa_file import RsaFilePage
from app.pages.rsa_pwd import RsaPwdPage
from app.pages.rsa_sign import RsaSignPage
from app.pages.rsa_word import RsaWordPage
from app.pages.stego_zip import StegoZipPage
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
    check("共 8 个分类", len(window.catalog) == 8, len(window.catalog))
    check("两级目录仍是 53 个页面", len(all_features) == 53, len(all_features))
    category_titles = [category.title for category in window.catalog]
    check("格密码不再是独立分类", "格密码" not in category_titles, category_titles)
    asymmetric = window.catalog[0]
    asymmetric_groups = [group.title for group in asymmetric.groups]
    check("非对称加密四组顺序为 RSA、ECC、门限签名、格密码（后量子）",
          asymmetric_groups == ["RSA", "ECC", "门限签名", "格密码（后量子）"],
          asymmetric_groups)
    lattice_group = next((group for group in asymmetric.groups
                          if group.title == "格密码（后量子）"), None)
    lattice_features = list(lattice_group.features) if lattice_group else []
    check("格密码（后量子）分组含 5 页且顺序正确",
          [feature.key for feature in lattice_features]
          == ["lwe_key", "lwe_text", "lwe_file", "mlkem", "lattice_demo"],
          [feature.key for feature in lattice_features])
    check("格密码五条页面都已接上", all(feature.ready for feature in lattice_features))
    check("门限签名介绍不再单独占导航页",
          not any(feature.key in ("intro", "tss_intro") for feature in all_features),
          [feature.key for feature in all_features if "intro" in feature.key])
    check("侧边栏按分类建行", len(rows) == len(window.catalog), len(rows))
    check("每个分类都有分组", all(row.groups for row in rows))
    check("没有单页成组", all(len(group.features) >= 2
                             for row in rows for group, _caption, _items in row.groups),
          [(group.title, len(group.features)) for row in rows
           for group, _caption, _items in row.groups if len(group.features) < 2])
    check("分组小标题都已显示", all(caption.isVisible()
                                   for row in rows for _group, caption, _items in row.groups))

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
    check("搜索「格密码」命中 5 条", len(lattice_hits) == 5, lattice_hits)
    check("搜索「格密码」时只展开格密码（后量子）分组",
          lattice_caption.isVisible() and not rsa_caption.isVisible(),
          (lattice_caption.isVisible(), rsa_caption.isVisible()))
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

    # LWE 密钥页：生成、截断展示、公钥私钥分开保存与读回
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
    lwe_key._save_public()
    lwe_key._save_secret()
    check("LWE 密钥页写出 .lwepub 与 .lwepk 两个文件",
          os.path.isfile(pub_path) and os.path.isfile(sec_path),
          (pub_path, sec_path))
    check("LWE 密钥页保存公钥后提示已保存",
          "已保存" in lwe_key.pub_message.text(), lwe_key.pub_message.text())
    check("LWE 密钥页保存私钥后提示这是敏感内容",
          "敏感" in lwe_key.sec_message.text(), lwe_key.sec_message.text())
    locked_path = os.path.join(key_dir, "lwe-smoke-%d-locked.lwepk" % stamp)
    lwe_key.secret_field.set_path(locked_path)
    lwe_key.secret_password.setText("LWE-口令")
    lwe_key.secret_password_confirm.setText("LWE-口令-错")
    lwe_key._save_secret()
    check("LWE 密钥页两次私钥口令不一致时拒绝保存",
          "不一致" in lwe_key.sec_message.text() and not os.path.exists(locked_path),
          lwe_key.sec_message.text())
    lwe_key.secret_password_confirm.setText("LWE-口令")
    lwe_key._save_secret()
    with open(locked_path, "rb") as stream:
        locked_raw = stream.read()
    check("LWE 密钥页带口令保存使用 Encrypted: 头",
          os.path.isfile(locked_path)
          and locked_raw.startswith(b"-----BEGIN LWE PRIVATE KEY-----\nEncrypted:"),
          locked_raw[:48])
    locked_params, locked_secret = lattice.load_secret(locked_path, password="LWE-口令")
    check("LWE 密钥页带口令保存后用正确口令读回",
          locked_params == lwe_key.params and np.array_equal(locked_secret["s"], lwe_key.keys["s"]))
    lwe_key.secret_field.set_path(sec_path)
    lwe_key.secret_password.clear()
    lwe_key.secret_password_confirm.clear()
    lwe_key.scroll.verticalScrollBar().setValue(lwe_key.scroll.verticalScrollBar().maximum())
    process(app)
    path, painted = grab(app, lwe_key, "45b-lwe-key-password")
    check("LWE 密钥页私钥口令输入区截图非空白", painted, path)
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
    check("LWE 文件页有文件与文件夹两种目标",
          lwe_file.enc_target.file_radio.text() == "单个文件"
          and "整个文件夹" in lwe_file.enc_target.folder_radio.text(),
          lwe_file.enc_target.file_radio.text())
    check("LWE 文件页默认输出扩展名说明是 .lwefile",
          any(".lwefile" in label.text() for label in lwe_file.findChildren(QLabel)))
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
    lwe_file.secret = None
    lwe_file._decrypt()
    process(app)
    check("LWE 文件页只有公钥时解密被拒绝",
          "解密只需要私钥" in lwe_file.dec_status.text(), lwe_file.dec_status.text())
    lwe_file.public = None
    lwe_file.secret = saved_secret["s"]
    lwe_file._encrypt()
    process(app)
    check("LWE 文件页只有私钥时加密被拒绝并提示加密只需要公钥",
          "加密只需要公钥" in lwe_file.enc_status.text(), lwe_file.enc_status.text())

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
    check("帮助主题共 27 个", len(TOPICS) == 27, len(TOPICS))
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
