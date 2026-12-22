# -*- coding: utf-8 -*-
"""导航目录：分类 → 分组 → 功能。factory 为 None 表示这一页还没迁移。"""
from dataclasses import dataclass, field
from typing import Callable, Optional

from app.theme import CATEGORY_COLORS


@dataclass(frozen=True)
class Feature:
    key: str
    title: str
    hint: str = ""
    factory: Optional[Callable[[], object]] = None
    keywords: str = ""

    @property
    def ready(self):
        return self.factory is not None


@dataclass(frozen=True)
class Group:
    """分类下的小标题；同一分类的功能页按业务分组。"""

    title: str
    features: tuple = field(default_factory=tuple)


@dataclass(frozen=True)
class Category:
    title: str
    badge: str
    color: str
    groups: tuple = field(default_factory=tuple)


def iter_features(catalog):
    """按导航顺序摊平全部功能。"""
    for category in catalog:
        for group in category.groups:
            yield from group.features


def _page(module_name, class_name):
    """延迟导入页面，避免导航模块互相引用。"""
    def build():
        module = __import__(module_name, fromlist=[class_name])
        return getattr(module, class_name)()
    return build


def build_catalog():
    blue, teal, purple, pink, amber, green, slate, violet, grey = CATEGORY_COLORS
    return (
        Category("非对称加密", "钥", blue, (
            Group("RSA", (
                Feature("rsa_keygen", "创建 RSA 密钥对", "生成公钥与私钥文件",
                        _page("app.pages.rsa_key", "RsaKeyPage"), keywords="RSA 密钥 生成"),
                Feature("rsa_pwd", "RSA 私钥设置密码", "给私钥加一层口令",
                        _page("app.pages.rsa_pwd", "RsaPwdPage"), keywords="RSA 密码"),
                Feature("rsa_word", "RSA 文字加解密", "公钥加密、私钥解密文字",
                        _page("app.pages.rsa_word", "RsaWordPage"), keywords="RSA 文字"),
                Feature("rsa_file", "RSA 文件（夹）加解密", "支持只加密文件的一部分",
                        _page("app.pages.rsa_file", "RsaFilePage"), keywords="RSA 文件 斑马线"),
                Feature("rsa_sign", "RSA 数字签名与验签", "私钥签名、公钥验证",
                        _page("app.pages.rsa_sign", "RsaSignPage"), keywords="RSA 签名 验签"),
            )),
            Group("ECC", (
                Feature("ecc_keygen", "创建 ECC 密钥对", "更短更快的椭圆曲线密钥",
                        _page("app.pages.ecc_key", "EccKeyPage"), keywords="ECC 密钥"),
                Feature("ecc_pwd", "ECC 私钥设置密码", "给 ECC 私钥加口令",
                        _page("app.pages.ecc_key", "EccPwdPage"), keywords="ECC 密码"),
                Feature("ecc_word", "ECC 文字加解密", "先协商再加密文字",
                        _page("app.pages.ecc_word", "EccWordPage"), keywords="ECC 文字"),
                Feature("ecc_file", "ECC 文件（夹）加解密", "文件与文件夹加解密",
                        _page("app.pages.ecc_file", "EccFilePage"), keywords="ECC 文件"),
                Feature("ecc_sign", "ECC 数字签名与验签", "私钥签名、公钥验证",
                        _page("app.pages.ecc_sign", "EccSignPage"), keywords="ECC 签名"),
            )),
            Group("门限签名", (
                Feature("tss_keygen", "创建密钥对", "生成组公钥与 n 份份额",
                        _page("app.pages.tss_key", "TssKeyPage"), keywords="门限 密钥"),
                Feature("tss_text", "文字加解密", "t 方协作解密文字",
                        _page("app.pages.tss_text", "TssTextPage"), keywords="门限 文字"),
                Feature("tss_file", "文件（夹）加解密", "t 方协作解密文件",
                        _page("app.pages.tss_file", "TssFilePage"), keywords="门限 文件"),
                Feature("tss_sign", "数字签名与验签", "t 方协作生成签名",
                        _page("app.pages.tss_sign", "TssSignPage"), keywords="门限 签名"),
            )),
            Group("格密码（后量子）", (
                Feature("lwe_key", "创建 LWE 密钥", "n、m、q、sigma 生成公钥与私钥",
                        _page("app.pages.lwe_key", "LweKeyPage"), keywords="格密码 LWE 密钥"),
                Feature("lwe_pwd", "LWE 私钥设置使用密码", "给 .lwepk 私钥加、去、改口令",
                        _page("app.pages.lwe_pwd", "LwePwdPage"),
                        keywords="格密码 LWE 私钥 口令 密码 .lwepk"),
                Feature("lwe_text", "LWE 文字加解密", "逐比特加密，观察噪声余量",
                        _page("app.pages.lwe_text", "LweTextPage"),
                        keywords="格密码 LWE 文字 噪声 余量"),
                Feature("lwe_file", "LWE 文件（夹）加解密", "KEM 封装会话密钥后 AES-GCM 加密",
                        _page("app.pages.lwe_file", "LweFilePage"),
                        keywords="格密码 LWE 文件 KEM AES GCM 分块"),
                Feature("mlkem", "ML-KEM 标准算法对照", "pqcrypto 的 ML-KEM 与教学 LWE 对比",
                        _page("app.pages.mlkem", "MlKemPage"),
                        keywords="格密码 ML-KEM Kyber 标准 pqcrypto 对照"),
                Feature("mldsa_sign", "ML-DSA 数字签名", "pqcrypto 的后量子签名与验签",
                        _page("app.pages.lattice_sign", "LatticeSignPage"),
                        keywords="格密码 ML-DSA 数字签名 验签 后量子 pqcrypto"),
                Feature("mldsa_pwd", "ML-DSA 私钥设置使用密码", "给 .mldsask 私钥加、去、改口令",
                        _page("app.pages.mldsa_pwd", "MlDsaPwdPage"),
                        keywords="格密码 ML-DSA 私钥 口令 密码 .mldsask"),
                Feature("lattice_demo", "二维格问题演示", "高斯约减、Babai 与最近格点",
                        _page("app.pages.lattice_demo", "LatticeDemoPage"),
                        keywords="格密码 格问题 约减 Babai SVP CVP"),
            )),
        )),
        Category("对称加密", "钥", teal, (
            Group("密钥与协商", (
                Feature("aes_key128", "创建 AES 密钥（128 位）", "随机生成 128 位密钥",
                        _page("app.pages.aes_key", "AesKey128Page"), keywords="AES 密钥 128"),
                Feature("aes_key256", "创建 AES 密钥（256 位）", "随机生成 256 位密钥",
                        _page("app.pages.aes_key", "AesKey256Page"), keywords="AES 密钥 256"),
                Feature("aes_key_digest", "由摘要生成 AES 密钥", "用文字或文件的 SHA-256 作密钥",
                        _page("app.pages.aes_key_digest", "DigestKeyPage"), keywords="AES 摘要"),
                Feature("dh", "DH 密钥交换", "双方协商临时会话密钥",
                        _page("app.pages.dh", "DhPage"), keywords="DH 协商"),
                Feature("shamir", "Shamir 秘密分享", "把密钥拆成多片",
                        _page("app.pages.shamir", "ShamirPage"), keywords="Shamir 分片"),
            )),
            Group("AES 加解密", (
                Feature("aes_word", "AES 文字加解密", "CBC/ECB 与三种填充",
                        _page("app.pages.aes_word", "AesWordPage"), keywords="AES 文字 加密"),
                Feature("aes_file", "AES 文件（夹）加解密", "支持部分加密",
                        _page("app.pages.aes_file", "AesFilePage"), keywords="AES 文件"),
            )),
        )),
        Category("哈希与编码", "#", purple, (
            Group("哈希", (
                Feature("hash_word", "哈希校验文字", "10 种算法，可对比两段摘要",
                        _page("app.pages.hash_word", "HashWordPage"), keywords="哈希 MD5 SHA CRC"),
                Feature("hash_file", "哈希校验文件", "校验文件是否被改动",
                        _page("app.pages.hash_file", "HashFilePage"), keywords="哈希 文件"),
            )),
            Group("转码与工具", (
                Feature("base64", "Base64 转码", "文字、base64、emoji 互转",
                        _page("app.pages.base64", "Base64Page"), keywords="base64 emoji"),
                Feature("fancy", "英文花式字体", "粗体、花体、哥特体",
                        _page("app.pages.fancy", "FancyPage"), keywords="花体 字体"),
                Feature("password", "强密码生成器", "批量生成高强度密码",
                        _page("app.pages.password", "PasswordPage"), keywords="密码 随机"),
            )),
        )),
        Category("隐写术", "隐", pink, (
            Group("视频", (
                Feature("video_hide", "视频 Logo 振动法 · 写入", "把信息藏进视频",
                        _page("app.pages.video_hide", "VideoHidePage"), keywords="视频 logo 隐写 写入"),
                Feature("video_read", "视频 Logo 振动法 · 读取", "从视频还原信息",
                        _page("app.pages.video_read", "VideoReadPage"), keywords="视频 读取 logo"),
            )),
            Group("图片", (
                Feature("nearest", "最近邻插值图像隐写", "缩小图片才显现的第二张图",
                        _page("app.pages.stego_nearest", "StegoNearestPage"), keywords="最近邻 隐藏"),
                Feature("hide_zip", "图片隐藏 zip 压缩包", "改后缀就能看到压缩包",
                        _page("app.pages.stego_zip", "StegoZipPage"), keywords="zip 隐藏"),
            )),
            Group("水印与字符", (
                Feature("zero_width", "零宽度字符隐写", "藏进看不见的字符里",
                        _page("app.pages.zero_width", "ZeroWidthPage"), keywords="零宽度 隐写"),
                Feature("fourier_word", "图片盲水印 · 文字", "频域水印，可提取文字",
                        _page("app.pages.stego_fourier", "StegoFourierPage"), keywords="盲水印 文字"),
                Feature("fourier_pic", "图片盲水印 · 图片", "把图片藏进另一张图",
                        _page("app.pages.stego_fourier_pic", "FourierPicPage"), keywords="盲水印 图片"),
            )),
        )),
        Category("图像处理", "图", amber, (
            Group("二维码", (
                Feature("qr_confuse", "二维码 · 逆透视变换", "人眼能扫、机器扫不出",
                        _page("app.pages.qr_confuse", "QrConfusePage"), keywords="二维码 透视"),
                Feature("qr_hide", "二维码 · 藏进载体图", "把二维码融进背景图",
                        _page("app.pages.qr_hide", "QrHidePage"), keywords="二维码 载体"),
                Feature("invisible_qr", "二维码 · 透明通道隐藏", "人眼看不出、机器能识别",
                        _page("app.pages.qr_invisible", "QrInvisiblePage"), keywords="二维码 隐形"),
            )),
            Group("视觉", (
                Feature("hsv", "像素 HSV 取值", "取色并得到 HSV 范围",
                        _page("app.pages.hsv", "HsvPage"), keywords="HSV 取色"),
                Feature("two_faces", "幻影坦克（背景色）", "不同背景显示不同图像",
                        _page("app.pages.two_faces", "TwoFacesPage"), keywords="幻影坦克"),
                Feature("brightness", "光棱坦克（亮度）", "不同亮度显示不同图像",
                        _page("app.pages.brightness", "BrightnessPage"), keywords="光棱坦克"),
            )),
        )),
        Category("纠错与混淆", "纠", green, (
            Group("纠错", (
                Feature("rs_word", "RS 纠错 · 文字", "给文字加纠错码",
                        _page("app.pages.rs_word", "RsWordPage"), keywords="RS 纠错"),
                Feature("rs_file", "RS 纠错 · 文件", "给文件加纠错码",
                        _page("app.pages.rs_file", "RsFilePage"), keywords="RS 文件"),
            )),
            Group("抗审查", (
                Feature("anti", "抗审查 · 零宽字符与近形字", "降低查重、规避匹配",
                        _page("app.pages.anti_censor", "AntiCensorPage"), keywords="抗审查 近形字"),
                Feature("vertical", "抗审查 · 文字纵向排列", "打散关键词",
                        _page("app.pages.vertical_text", "VerticalTextPage"), keywords="纵向 排列"),
            )),
        )),
        Category("同态加密", "∑", slate, (
            Group("密钥与计算", (
                Feature("ckks_keygen", "创建同态加密密钥", "生成 CKKS 公钥与私钥",
                        _page("app.pages.ckks_key", "CkksKeyPage"), keywords="CKKS 密钥 同态"),
                Feature("ckks_pwd", "同态私钥设置密码", "给 CKKS 私钥加口令",
                        _page("app.pages.ckks_key", "CkksPwdPage"), keywords="CKKS 密码 私钥"),
                Feature("ckks_word", "文字同态加密", "密文状态下做运算",
                        _page("app.pages.ckks_word", "CkksWordPage"), keywords="CKKS 计算 加密"),
            )),
        )),
        Category("零知识证明", "证", violet, (
            Group("数独", (
                Feature("sudoku_zk", "数独零知识证明",
                        "28 种挑战、模拟器与概率，理解严格零知识",
                        _page("app.pages.sudoku_zk", "SudokuZkPage"),
                        keywords="数独 零知识证明 承诺 挑战 模拟器 ZK 声不足 28 挑战"),
            )),
        )),
        Category("帮助", "?", grey, (
            Group("入门", (
                Feature("about", "关于本软件", "版本、环境与致谢",
                        _page("app.pages.about", "AboutPage"), keywords="关于 版本 致谢"),
                Feature("help_index", "使用说明", "27 个帮助主题的索引",
                        _page("app.pages.help_index", "HelpIndexPage"),
                        keywords="帮助 使用说明 索引 主题"),
            )),
        )),
    )
