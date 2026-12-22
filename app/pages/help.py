# -*- coding: utf-8 -*-
"""帮助主题目录：正文随仓库自带，文本与原 Tkinter 版一致。

HelpTexts.py 提供 27 段介绍；门限签名介绍原本是独立导航页，正文在
system_resource/MyThresholdSignature.py 的 INTRO_TEXT 里，这里也登记为一个主题；
格密码与数独零知识证明各占一段。
"""
from PySide6.QtWidgets import QPlainTextEdit

from app.core import helptexts, threshold
from app.pages.base import PageBase
from app.widgets import TextArea, hint

HELP = helptexts.load()

SUBTITLE = "正文来自仓库自带的 system_resource/HelpTexts.py，文本与原 Tkinter 版保持一致。"

TOPICS = {
    "intro": ("软件基本介绍", HELP.HELP_INTRO),
    "rsa": ("RSA 非对称加解密", HELP.HELP_RSA),
    "sign": ("RSA 数字签名", HELP.HELP_SIGN),
    "ecc": ("ECC 非对称加密", HELP.HELP_ECC),
    "ecc_sign": ("ECC 数字签名", HELP.HELP_ECC_SIGN),
    "tss": ("门限签名（t-of-n）", threshold.intro_text()),
    "dh": ("DH 密钥交换", HELP.HELP_DH),
    "shamir": ("Shamir 秘密分享", HELP.HELP_SHAMIR),
    "aes": ("AES 对称加解密", HELP.HELP_AES),
    "lattice": ("格密码与 LWE", HELP.HELP_LATTICE),
    "sudoku_zk": ("数独零知识证明", HELP.HELP_ZERO_KNOWLEDGE),
    "ckks": ("CKKS 同态加密", HELP.HELP_CKKS),
    "hash": ("哈希算法", HELP.HELP_HASH),
    "video_logo": ("视频 Logo 振动法", HELP.HELP_VIDEO_LOGO),
    "nearest": ("最近邻插值图像隐写", HELP.HELP_NEAREST),
    "hide_zip": ("图片隐藏压缩包", HELP.HELP_HIDE_ZIP),
    "zero_width": ("零宽度字符隐写", HELP.HELP_ZERO_WIDTH),
    "qr_confuse": ("隐藏二维码（人可见）", HELP.HELP_QR_CONFUSE),
    "invisible_qr": ("隐藏二维码（机器可见）", HELP.HELP_INVISIBLE_QR),
    "two_faces": ("幻影坦克（背景色）", HELP.HELP_TWO_FACES),
    "brightness": ("光棱坦克（亮度）", HELP.HELP_BRIGHTNESS),
    "fourier": ("图片盲水印", HELP.HELP_FOURIER),
    "hsv": ("像素 HSV 取值", HELP.HELP_HSV),
    "base64": ("Base64 转码", HELP.HELP_BASE64),
    "fancy": ("英文花式字体", HELP.HELP_FANCY),
    "anti": ("反查重与反和谐", HELP.HELP_ANTI),
    "vertical": ("文字纵向排列", HELP.HELP_VERTICAL),
    "rs": ("ReedSolomon 纠错码", HELP.HELP_RS),
}


class HelpPage(PageBase):
    def __init__(self, topic, parent=None):
        if topic not in TOPICS:
            raise KeyError("未知的帮助主题：%r；可选：%s" % (topic, "、".join(TOPICS)))
        title, text = TOPICS[topic]
        super().__init__(title, SUBTITLE, parent)
        self.topic = topic
        self.text = text

        card = self.add_card()
        self.view = TextArea(540, read_only=True, monospace=True)
        self.view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.view.setPlainText(text)
        card.add(self.view)
        card.add(hint("帮助正文文件：system_resource/HelpTexts.py（随仓库自带）。"))


def help_page(topic):
    """导航用的零参工厂：help_page("rsa") 返回一个构造 HelpPage 的可调用对象。"""
    if topic not in TOPICS:
        raise KeyError("未知的帮助主题：%r；可选：%s" % (topic, "、".join(TOPICS)))
    return lambda: HelpPage(topic)
