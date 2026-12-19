# 信安工具箱 · PySide6 重构版

信安工具箱是一个完全离线运行的加解密与隐写工具集合。这个仓库承载 PySide6 重构版：界面换成 Qt，算法、文件格式和大部分常量沿用原 Tkinter 版。源码、帮助正文和门限签名算法都已随仓库自带，复制到任意目录即可运行。

导航是两级结构：8 个分类、17 个分组、56 个功能页，全部接上了页面工厂，没有「待迁移」占位页。程序不发起网络请求。

## 运行方式

### 环境

开发和测试使用的环境：

- Python 3.9.13
- PySide6 6.10.3
- pycryptodome、cryptography、numpy、opencv-python、Pillow
- jieba、zero_width_lib
- tenseal（同态加密页需要）
- pqcrypto（ML-KEM 对照页与 ML-DSA 数字签名页需要）
- imageio-ffmpeg 或系统 ffmpeg（视频写入时检查音轨并合并，没有它视频写不了）

安装依赖：

```powershell
pip install -r requirements.txt
```

PySide6 装 Essentials 就能启动。视频页的连续预览需要 QtMultimedia，它在 PySide6-Addons 里；没装也能预览静态帧和逐帧拖动。

### 依赖与许可

运行时和测试所需的依赖列在 [requirements.txt](requirements.txt)，版本是 Python 3.9.13 + Windows 下的实测版本，可用 `pip install -r requirements.txt` 安装。本项目使用 MIT 许可，条款见 [LICENSE](LICENSE)。

### 启动

```powershell
# 在仓库根目录执行
python main.py
```

也可以双击 `启动信安工具箱.cmd`。这个脚本会先 `cd` 到程序目录，再调用 `python main.py`，所以默认的密钥目录会落在程序目录下。

调试时跳过登录：

```powershell
python main.py --no-login
```

登录密码初始为空，直接点「登录」即可。密码摘要保存在 `system_resource/check_enc.dll`，格式沿用原 Tkinter 版；在「设置」页可以修改或清除。连续输错两次后密码框会被禁用，需要重启程序。

### 默认目录

大部分页面的默认保存路径按当前工作目录计算：

- `keys/`：RSA、ECC、AES、CKKS 密钥
- `CKKS_Vectors/`：同态密文
- `Shamir_Shares/`：Shamir 份额

在别的目录执行 `python main.py`，这些默认路径会跟着变。用启动脚本或在程序目录内执行就不会有这个问题。

门限签名的四个功能页读取仓库自带 `system_resource/ThresholdCrypto.py`，「使用说明」里的门限签名主题读取 `system_resource/MyThresholdSignature.py` 里的 `INTRO_TEXT`。帮助正文、门限算法和登录密码文件都在本地 `system_resource/` 里，所以整个目录可以直接复制到别处；本地文件缺失时才会回退到上一级目录的同名资源。

### 程序图标与快捷方式

窗口和任务栏图标来自 `app/assets/快捷方式图标.ico`，`main.py` 用 `QIcon` 设置，并用 `SetCurrentProcessExplicitAppUserModelID` 让 Windows 任务栏识别独立程序。给 `启动信安工具箱.cmd` 建桌面快捷方式后，可以在快捷方式属性里把图标改成 `app\assets\快捷方式图标.ico`。图标验证截图见 `docs/icon-check/`。

## 与原 Tkinter 版的关系

信安工具箱最早是 Tkinter 桌面程序，本项目是它的 PySide6 重构版。导航、页面和控件已经重写，加密与隐写算法、密钥格式和大部分文件格式沿用原版；能互通和不能互通的细节见「与原版的差异」。原 Tkinter 版的主程序不再包含在这个仓库里，帮助正文、门限签名算法等曾与它共用的模块已复制到 `system_resource/`，因此本仓库不依赖上一级目录，也没有 Tkinter 运行时依赖。

`测试用例/` 是原 Tkinter 版留下的图片、视频和二维码等手工测试素材，迁移时原样保留。自动化测试不会读取这个目录。

## 目录结构

```
Information-Security-Toolbox/
  main.py                    入口：QApplication、可选登录、主窗口
  启动信安工具箱.cmd          切到程序目录后启动
  快捷方式图标.ico            桌面快捷方式图标（与 app/assets 中的副本相同）
  README.md
  app/
    __init__.py              版本号
    icon.py                  程序图标与 Windows 任务栏 AppUserModelID
    assets/                  图标与界面 SVG 资源
    theme.py                 设计令牌：颜色、字体、间距、圆角
    styles.py                由令牌生成的全局 QSS
    widgets.py               卡片、路径选择、文本区、图片预览、按钮工厂等
    shell.py                 主窗口、侧边栏、搜索、页面切换、状态栏
    login.py                 登录窗口与密码摘要读写
    nav.py                   8 个分类、17 个分组、56 个功能的导航目录
    tasks.py                 后台任务封装
    core/                    纯逻辑，不 import Qt，可单独测试
    pages/                   一页一个模块，另有 base.py、about.py、home.py 等
  docs/
    screenshots/             功能页、登录、总览、设置、导航与复制气泡截图
    param-check/             LWE 参数区宽度验证截图
    icon-check/              图标验证截图
  system_resource/
    check_enc.dll            登录密码摘要
    dont_replace.txt         反查重默认保护字表
    HelpTexts.py             26 段帮助正文
    MyThresholdSignature.py  门限签名帮助正文 INTRO_TEXT
    ThresholdCrypto.py       门限签名与门限加解密算法
  tests/
    test_logic.py            纯逻辑测试
    ui_smoke.py              界面冒烟与截图
  测试用例/                   原 Tkinter 版留下的手工测试素材
```

### app/core 模块

| 模块 | 职责 |
| --- | --- |
| `aes.py` | AES 密钥生成、摘要派生、密钥文件读写、手动密钥解析、文字与文件加解密，含完整文件、开头部分、斑马线三种模式 |
| `anticensor.py` | 抗关键字审核：零宽字符/窄宽空格插入与去除、近形字替换与还原、文字纵向排列与还原 |
| `ckks.py` | CKKS 密钥生成与读写、私钥口令、文字/向量加解密、同态加减乘 |
| `dh.py` | DH 参数生成、发起方与参与方交换信息、HKDF-SHA256 会话密钥派生 |
| `ecc.py` | ECC 密钥生成、PEM 读写、私钥口令、ECDH、文字/文件加解密、ECDSA 签名 |
| `encoding.py` | Base64 与 emoji 的互转表，以及密文的 Base64/emoji 包装 |
| `fancy.py` | 8 套英文花式字体的 Unicode 映射 |
| `hashing.py` | 10 种哈希算法、CRC32 的三种格式、文字与文件摘要 |
| `imaging.py` | HSV 取色与区间、二维码逆透视、二维码藏载体、透明通道二维码、幻影坦克、光棱坦克 |
| `lattice.py` | 格密码教学：LWE 公钥 `.lwepub` / 私钥 `.lwepk` 的生成与读写、逐比特加解密、KEM 混合加密、`.lwefile` 分块文件（含开头部分与斑马线）、二维高斯约减与 Babai |
| `mldsa.py` | ML-DSA 后量子签名：封装 pqcrypto 1.0.0 的 ML-DSA-44/65/87 密钥生成、签名、验签、耗时与长度，读写 `.mldsapub` / `.mldsask` / `.sign` 文本文件；私钥可选口令（SHA-256 派生 AES-256-CBC、固定 IV、`Encrypted:` 容器加摘要校验），载入其他算法的密钥时给出中文提示，缺库时给出中文错误 |
| `password.py` | 强密码的字符集、排除字符、批量生成 |
| `reedsolomon.py` | GF(256) Reed-Solomon 编解码、文字与文件两种封装 |
| `rsa.py` | RSA 密钥生成、PEM 读写、私钥口令、文字/文件加解密、斑马线、PKCS#1 v1.5 签名 |
| `shamir.py` | Shamir 份额拆分、拼回、`.shamir` 文件读写，读取时用受限 Unpickler |
| `stego.py` | 图片隐藏 zip、最近邻插值隐写、DWT-DCT 盲水印，文字和图片两种 |
| `threshold.py` | 门限签名/解密的封装层，转调 `system_resource/ThresholdCrypto.py`，维护四个页面共享的会话缓存；`.tdec` 文件加密支持整文件、只加密开头若干单位和斑马线，version 2 头部记录加密范围与参数 |
| `unvcode_table.py` | 近形字候选表，预先算好的数据文件 |
| `video.py` | 视频 Logo 振动法：base64 编码、逐帧位移、定位读取、ffmpeg 合并音轨 |
| `zero_width.py` | `zero_width_lib` 的封装，含原版的「保护」模式 |

### app/pages

`base.py` 提供 `PageBase`，每个页面继承它。`home.py` 是总览，`about.py` 里同时放着「关于本软件」和「设置」两个页面，`help_index.py` 是「使用说明」索引页，`tss_common.py`、`video_common.py` 是同类页面共用的小部件，`aes_common.py` 是 AES 文字页与文件页共用的密钥来源控件。其余模块按功能命名，例如 `rsa_key.py`、`zero_width.py`、`stego_fourier.py`。格密码八页是 `lwe_key.py`（创建 LWE 密钥）、`lwe_pwd.py`（LWE 私钥设置使用密码）、`lwe_text.py`（逐比特加解密）、`lwe_file.py`（KEM+AES-GCM 文件加解密）、`mlkem.py`（pqcrypto 的 ML-KEM 对照）、`lattice_sign.py`（ML-DSA 数字签名与验签）、`mldsa_pwd.py`（ML-DSA 私钥设置使用密码）、`lattice_demo.py`（二维格问题演示）。

## 56 个页面

下表的编号与 `docs/screenshots/` 里的截图编号一一对应，点页面名可以直接打开对应截图。截图按分组调整前的顺序编号；侧边栏现在按 `app/nav.py` 的两级结构排列，顺序见下面这张分组表。门限签名介绍页已经下线、正文并入「使用说明」，编号 44 与 49 不再占用，其余编号保持不变。格密码页面是后补的截图，接在已有编号后面：原有五页用 51–55，新加的「LWE 私钥设置使用密码」用 56、「ML-DSA 数字签名」用 57、「ML-DSA 私钥设置使用密码」用 58，不打乱旧编号；现在这八页归在「非对称加密」分类下。

| 分类 | 分组 | 页数 |
| --- | --- | --- |
| 非对称加密 | RSA | 5 |
| | ECC | 5 |
| | 门限签名 | 4 |
| | 格密码（后量子） | 8 |
| 对称加密 | 密钥与协商 | 5 |
| | AES 加解密 | 2 |
| 哈希与编码 | 哈希 | 2 |
| | 转码与工具 | 3 |
| 隐写术 | 视频 | 2 |
| | 图片 | 2 |
| | 水印与字符 | 3 |
| 图像处理 | 二维码 | 3 |
| | 视觉 | 3 |
| 纠错与混淆 | 纠错 | 2 |
| | 抗审查 | 2 |
| 同态加密 | 密钥与计算 | 3 |
| 帮助 | 入门 | 2 |
| 合计 | 17 组 | 56 |

门限签名原来是一个独立分类，现在整体并入「非对称加密」。「格密码」也不再单独占一个顶级分类，原来的页面整体并入「非对称加密」，成为第四组「格密码（后量子）」，顺序是 LWE 密钥、LWE 私钥设置使用密码、LWE 文字、LWE 文件、ML-KEM 对照、ML-DSA 数字签名、ML-DSA 私钥设置使用密码、二维格问题演示。「门限签名」分类和「格密码」分类都不再存在。同态加密只有三个页面，合成一个分组，避免出现只有一页的分组；格密码八页放在同一组，也不再拆出单页的标准算法组。

### 非对称加密

| 编号 | 页面 | 对应原版菜单 | 说明 |
| --- | --- | --- | --- |
| 01 | [创建 RSA 密钥对](docs/screenshots/01-asymmetric-rsa-key.png) | 非对称加密与签名 > RSA算法 > 创建RSA密钥对 | 1024/2048/3072/4096 位或自定义长度，后台线程生成，分别保存 PEM 公私钥 |
| 02 | [RSA 私钥设置密码](docs/screenshots/02-asymmetric-rsa-pwd.png) | 非对称加密与签名 > RSA算法 > 设置私钥使用密码 | 给 PEM 私钥加、去、改外层口令，格式与原版一致 |
| 03 | [RSA 文字加解密](docs/screenshots/03-asymmetric-rsa-word.png) | 非对称加密与签名 > RSA算法 > 文字加解密 | 公钥加密、私钥解密，密文用 Base64 或 emoji，长文字按 112 字节分段 |
| 04 | [RSA 文件（夹）加解密](docs/screenshots/04-asymmetric-rsa-file.png) | 非对称加密与签名 > RSA算法 > 文件（夹）加解密 | 单文件或文件夹，整份加密、只加密开头若干段、斑马线间隔加密 |
| 05 | [RSA 数字签名与验签](docs/screenshots/05-asymmetric-rsa-sign.png) | 非对称加密与签名 > RSA算法 > 数字签名与验签 | 私钥对 SHA-384 摘要签名，公钥验签，文字和文件都支持 |
| 06 | [创建 ECC 密钥对](docs/screenshots/06-asymmetric-ecc-key.png) | 非对称加密与签名 > ECC算法（推荐） > 创建ECC密钥对 | secp256k1，PEM 公私钥，私钥本体固定用口令 1234 加密以兼容原版 |
| 07 | [ECC 私钥设置密码](docs/screenshots/07-asymmetric-ecc-pwd.png) | 非对称加密与签名 > ECC算法（推荐） > 设置私钥使用密码 | 在固定口令 1234 的本体外面再加一层可自定义的口令 |
| 08 | [ECC 文字加解密](docs/screenshots/08-asymmetric-ecc-word.png) | 非对称加密与签名 > ECC算法（推荐） > 文字加解密 | 先用 ECDH 协商会话密钥，再做 AES-256-CBC，密文 Base64 或 emoji |
| 09 | [ECC 文件（夹）加解密](docs/screenshots/09-asymmetric-ecc-file.png) | 非对称加密与签名 > ECC算法（推荐） > 文件（夹）加解密 | 文件格式与 AES 文件页相同，整份、部分、斑马线三种模式 |
| 10 | [ECC 数字签名与验签](docs/screenshots/10-asymmetric-ecc-sign.png) | 非对称加密与签名 > ECC算法（推荐） > 数字签名与验签 | ECDSA secp256k1，对 SHA-384 摘要签名，保持原版的双重摘要行为；签名结果可另存为 Base64 的 `.sign` |

### 对称加密

| 编号 | 页面 | 对应原版菜单 | 说明 |
| --- | --- | --- | --- |
| 11 | [创建 AES 密钥（128 位）](docs/screenshots/11-symmetric-aes-key-128.png) | AES对称加解密 > 创建AES密钥 > 随机生成128位 | 随机生成 16 个可见 ASCII 字符，保存成 16 字节 `.aes` |
| 12 | [创建 AES 密钥（256 位）](docs/screenshots/12-symmetric-aes-key-256.png) | AES对称加解密 > 创建AES密钥 > 随机生成256位 | 随机生成 32 个可见 ASCII 字符，保存成 32 字节 `.aes` |
| 13 | [由摘要生成 AES 密钥](docs/screenshots/13-symmetric-aes-key-digest.png) | AES对称加解密 > 创建AES密钥 > 通过信息摘要创建 | 对文件或文字算 SHA-256，取 32 字节原文当 AES-256 密钥 |
| 14 | [DH 密钥交换](docs/screenshots/14-symmetric-dh.png) | AES对称加解密 > 创建AES密钥 > 通过DH密钥交换算法创建 | 弱/中/强三档参数，两栏扮演发起方和参与方，派生 30 字节会话密钥文本 |
| 15 | [Shamir 秘密分享](docs/screenshots/15-symmetric-shamir.png) | AES对称加解密 > 创建AES密钥 > 通过Shamir秘密分享算法创建 | 把 16 字节会话密钥拆成 n 片，任意 t 片拼回，份额文件与原版互通 |
| 16 | [AES 文字加解密](docs/screenshots/16-symmetric-aes-word.png) | AES对称加解密 > 文字加解密 | CBC/ECB，pkcs7/iso 10126/zero padding，密钥可来自文件或手动输入，密文 Base64 或 emoji |
| 17 | [AES 文件（夹）加解密](docs/screenshots/17-symmetric-aes-file.png) | AES对称加解密 > 文件（夹）加解密 | 整份、开头若干块、斑马线三种模式，解密时自动识别；密钥可来自文件或手动输入 |

### 哈希与编码

| 编号 | 页面 | 对应原版菜单 | 说明 |
| --- | --- | --- | --- |
| 18 | [哈希校验文字](docs/screenshots/18-hash-word.png) | 哈希计算 > 哈希校验文字 | 10 种算法，UTF-8/GBK，CRC32 三种格式，MD5 16/32 位，可对比两段摘要 |
| 19 | [哈希校验文件](docs/screenshots/19-hash-file.png) | 哈希计算 > 哈希校验文件 | 分块读取大文件，可选两个文件并排对比摘要 |
| 20 | [Base64 转码](docs/screenshots/20-hash-base64.png) | 工具箱 > base64转码器 | UTF-8/GBK/字节码，Base64 与 emoji 双向转换 |
| 21 | [英文花式字体](docs/screenshots/21-hash-fancy.png) | 工具箱 > 英文花式字体转换器 | 8 套 Unicode 艺术字，只转换英文字母和数字 |
| 22 | [强密码生成器](docs/screenshots/22-hash-password.png) | 工具箱 > 强密码生成器 | 数字、大小写英文、希腊字母、俄文字母、符号、自定义字符集，一次生成 5 条 |

### 隐写术

| 编号 | 页面 | 对应原版菜单 | 说明 |
| --- | --- | --- | --- |
| 23 | [视频 Logo 振动法 · 写入](docs/screenshots/23-stego-video-hide.png) | 隐写术 > 视频logo振动法 > 隐写信息 | 文字或整份文件编成 base64，按 9 个方向逐帧抖动 logo；音轨用 ffmpeg 搬过去 |
| 24 | [视频 Logo 振动法 · 读取](docs/screenshots/24-stego-video-read.png) | 隐写术 > 视频logo振动法 > 读取信息 | 框选 logo 区域，逐帧识别方向，还原 base64 后按编码解码 |
| 25 | [最近邻插值图像隐写](docs/screenshots/25-stego-nearest.png) | 隐写术 > 最近邻插值法图像隐写 | 把小图分散进大图，缩到小图尺寸才能看出来，密码是「宽*高」 |
| 26 | [图片隐藏 zip 压缩包](docs/screenshots/26-stego-hide-zip.png) | 隐写术 > 图片隐藏.zip压缩包 | zip 追加在图片末尾，改后缀能打开；也能从图片里把 zip 提出来 |
| 27 | [零宽度字符隐写](docs/screenshots/27-stego-zero-width.png) | 隐写术 > 零宽度字符隐写术 | 隐写/保护两种模式，把信息编成零宽字符插进正文，再解析回来 |
| 28 | [图片盲水印 · 文字](docs/screenshots/28-stego-fourier-word.png) | 隐写术 > 图片盲水印 > 图片隐写/读取文字 | DWT-DCT 频域写文字，提取时填写入后得到的位数 |
| 29 | [图片盲水印 · 图片](docs/screenshots/29-stego-fourier-pic.png) | 隐写术 > 图片盲水印 > 图片隐写/读取图片 | 小图先转黑白，再写进载体图频域，密码是「高*宽」 |

### 图像处理

| 编号 | 页面 | 对应原版菜单 | 说明 |
| --- | --- | --- | --- |
| 30 | [像素 HSV 取值](docs/screenshots/30-image-hsv.png) | 工具箱 > 获取像素点的HSV值/范围 | 在图上点选取色，显示 HSV 范围，并判断两个范围是否重合 |
| 31 | [二维码 · 逆透视变换](docs/screenshots/31-image-qr-confuse.png) | 隐写术 > 隐藏二维码（人可见，机器不可见） > 第一步：逆透视变换 | 按观察距离、高度、方向生成只有特定角度能扫的二维码图 |
| 32 | [二维码 · 藏进载体图](docs/screenshots/32-image-qr-hide.png) | 隐写术 > 隐藏二维码（人可见，机器不可见） > 第二步：藏于载体图片 | 把上一步的二维码融进背景图，可调位置、大小和对比度 |
| 33 | [二维码 · 透明通道隐藏](docs/screenshots/33-image-invisible-qr.png) | 隐写术 > 隐藏二维码（机器可见，人不可见） | 借 alpha 通道隐藏二维码，指定背景色下肉眼看不见，机器能识别 |
| 34 | [幻影坦克（背景色）](docs/screenshots/34-image-two-faces.png) | 隐写术 > 基于背景颜色的幻影坦克图像隐写术 | 一张带透明通道的 PNG，在不同背景色下显示不同图像 |
| 35 | [光棱坦克（亮度）](docs/screenshots/35-image-brightness.png) | 隐写术 > 基于亮度、曝光度的光棱坦克图像隐写术 | 同一张图在不同亮度或曝光下显示不同图像，强度分三档 |

### 格密码（后量子）

侧边栏里这一组位于「非对称加密」分类的第四组，排在 RSA、ECC、门限签名之后。格密码是公钥加密，属于非对称密码，密钥分公私两半。

LWE 的公钥存 `.lwepub`，私钥存 `.lwepk`，两个文件的内容严格分开：公钥文件只有 params、sigma、A、b，私钥文件只有 params、sigma、s。把公钥发给别人就是发 `.lwepub`，不会带出 s；「复制公钥」给出的也是 A、b 的摘要，没有 s。旧版 `.lwekey` 把 A、b、s 放在同一个文件里，现在只按公钥兼容读取，读入时把 s 丢掉并提示「旧格式，建议重新导出」；它不再作为私钥载入。

创建密钥页把保存合并成「保存到文件」一个按钮，点一次按两个路径分别写出 `.lwepub` 与 `.lwepk`，私钥默认不带口令。需要给私钥加、去、改口令时到「LWE 私钥设置使用密码」页：选 `.lwepk` 后显示文件内容摘要，填当前口令、新口令和确认新口令，再点「添加口令」「去除口令」或「修改口令」。两次新口令不一致会报错且不改文件，口令页会提醒操作前先备份；LWE 文字页与文件页载入私钥时仍保留口令输入，用来读带口令的私钥。

「ML-DSA 数字签名」用 pqcrypto 1.0.0 的 ML-DSA-44 / 65 / 87，默认 ML-DSA-65，左侧「数字签名」和右侧「验证签名」在同一页。参数集下拉框下方写明 ML-DSA-44 / 65 / 87 是 NIST FIPS 204 的三组标准参数，分别对应 NIST 安全等级 2 / 3 / 5，等级越高越安全、密钥和签名越大也越慢，并列出三组的公钥 / 私钥 / 签名字节数；下拉框本身也有同样的 tooltip。左侧的「私钥口令」「确认私钥口令」属于马上要生成的密钥对：两行都留空时私钥仍是原来的无口令 .mldsask 文本；两次一致且非空时，私钥保存为带参数集头的 Encrypted: 容器（口令的 SHA-256 作 AES-256 密钥，固定 IV 做 AES-256-CBC，明文带口令摘要校验），两种格式都能读。两次不一致或口令只有空白时页内报错，不会生成密钥。签名时在下方的「私钥口令」填所选私钥的口令：无口令留空即可，带口令的私钥没填或填错都会在页内提示，填对才能签出签名。公钥扩展名是 .mldsapub，私钥是 .mldsask；密钥文件过滤器默认只显示 ML-DSA 的扩展名。ML-DSA 与 LWE 是两套不同的算法，选中 LWE 的 .lwepk 或 RSA/ECC 的 PEM 私钥时会明确提示「这是 LWE 私钥，不能用于 ML-DSA 签名。ML-DSA 需要自己的密钥对，请点「生成密钥对并保存」重新生成。」（PEM 私钥换成对应的 RSA/ECC 提示），不会再说成参数集无法识别。生成签名后显示 Base64、字节长度和耗时，可以复制或另存 .sign。右侧选验证文字或文件，读公钥路径，粘贴 Base64 签名或选 .sign 文件后验签，显示通过或未通过。公钥与私钥文件都是 ASCII 文本：首尾是带参数集的 BEGIN/END 行，无口令私钥中间是每行 64 字符的 Base64 原始密钥。.sign 是无换行的 Base64 原始签名字节，内容与界面复制、保存的完全一致。文字按 UTF-8 编码并保留换行，文件直接读完整字节，ML-DSA 签的是消息本身，不做摘要；原文、签名或公钥任一不匹配都会验签失败。验签按公钥文件头里的参数集自动选择，不依赖左侧下拉框；当前参数集只用于生成新密钥。pqcrypto 缺失时页面能打开，生成、签名、验签与保存按钮禁用并给出中文提示。

「ML-DSA 私钥设置使用密码」页在导航里排在「ML-DSA 数字签名」之后，用来给已有的 .mldsask 添加、去除或修改口令：选 .mldsask 后显示参数集与口令状态，填当前口令、新口令和确认新口令，再点「添加口令」「去除口令」或「修改口令」。两次新口令不一致会报错且不改文件，口令页会提醒操作前先备份；口令写法与 RSA/ECC 的口令做法一致。口令只保护本地私钥文件的存储，ML-DSA 与 LWE 的密钥仍然不能互相代用。

| 编号 | 页面 | 对应原版菜单 | 说明 |
| --- | --- | --- | --- |
| 51 | [创建 LWE 密钥](docs/screenshots/51-lattice-lwe-key.png) | 新增（重构版） | n、m、q、sigma 生成 A、b、s；「保存到文件」一次按两个路径写出 `.lwepub` 与 `.lwepk`，私钥默认不带口令；参数区分两行，n/m 一行、q/sigma 一行 |
| 52 | [LWE 文字加解密](docs/screenshots/52-lattice-lwe-text.png) | 新增（重构版） | 逐比特加密，显示每个比特的余量与试解成功率 |
| 53 | [LWE 文件（夹）加解密](docs/screenshots/53-lattice-lwe-file.png) | 新增（重构版） | LWE-KEM 封装 32 字节会话密钥后 AES-256-GCM 按 8 MiB 分块加密，输出 `.lwefile`，支持文件夹第一层；可以整份、只加密开头 1/10/516/5160 单位、自定义单位数或斑马线加密 |
| 54 | [ML-KEM 标准算法对照](docs/screenshots/54-lattice-mlkem.png) | 新增（重构版） | pqcrypto 的 ML-KEM-768/1024 生成、封装、解封装，显示长度与耗时，并与教学 LWE 排一张对比表 |
| 55 | [二维格问题演示](docs/screenshots/55-lattice-demo.png) | 新增（重构版） | 拖滑块改基向量、点击画布设目标点，显示原始基、高斯约减后的基、Babai 结果与邻域最近格点；视野跟着基向量走，左下角标出行列式绝对值与约减前后的向量长度 |
| 56 | [LWE 私钥设置使用密码](docs/screenshots/56-lattice-lwe-pwd.png) | 新增（重构版） | 选 `.lwepk` 显示文件内容摘要，填当前口令、新口令、确认新口令，用「添加口令」「去除口令」「修改口令」直接更新文件；两次新口令不一致报错不执行，操作前提醒备份 |
| 57 | [ML-DSA 数字签名](docs/screenshots/57-lattice-mldsa.png) | 新增（重构版） | pqcrypto 1.0.0 的 ML-DSA-44/65/87，默认 65；参数集下方说明 FIPS 204、安全等级与默认值，并列出三组公钥 / 私钥 / 签名长度；生成时可用两次输入给私钥设口令，签名时输入私钥口令，其他算法私钥有友好提示；左签名、右验签，文字或文件，显示各步耗时，Base64 签名可复制、保存 `.sign` 或选文件验签 |
| 58 | [ML-DSA 私钥设置使用密码](docs/screenshots/58-lattice-mldsa-pwd.png) | 新增（重构版） | 选 `.mldsask` 显示参数集与口令状态，填当前口令、新口令、确认新口令，用「添加口令」「去除口令」「修改口令」直接更新文件；两次新口令不一致报错不执行，操作前提醒备份 |

#### LWE 文件（.lwefile）格式

文件头以 ASCII `LWEF1` 开头，后面依次是：

1. 4 字节大端头部长度，接着是 UTF-8 JSON。
2. 4 字节大端 KEM 长度，接着是 LWE-KEM 密文（`LWE1` 头的紧凑逐比特密文，封装 32 字节会话密钥）。
3. 正文：若干分块，每块是 4 字节大端长度 + AES-GCM 密文 + 16 字节 tag。第 i 块用的 nonce 是头部 nonce 的后 8 字节与 i 异或。

JSON 头部的公共字段是 `scheme`（`LWE-KEM+AES-256-GCM`）、`version`、`n`、`m`、`q`、`sigma`、`chunk_size`（默认 8 MiB）、`bytes`（原始字节数）和 `nonce`。

- `version 1`：整文件加密，与旧版 `.lwefile` 相同；正文是按 8 MiB 顺序写出的分块。旧密文照常能解，新选「完整文件」时仍写这个版本。
- `version 2`：部分加密或斑马线。头部另有 `mode`（`prefix` 或 `zebra`）、`size_choice`、`units`（`prefix`，1 单位 = 16 字节）或 `zebra`（`begin` / `width` / `number` / `end`）与 `layout`（换算后的起始、黑线宽度、白线宽度、根数、末尾），以及 `segments`：`[[起始字节, 长度], ...]`，也就是所有被加密区间在明文里的偏移。正文按 `segments` 顺序排列：未加密的间隔原样写明文，每个加密区间写成上面的分块（按 8 MiB 切分）。解密按头部 `segments` 还原，未加密部分直接从密文流复制，最后核对总字节数。
- `version 2` 的每个 AES-GCM 分块都把「除 `nonce` 外的整个 JSON 头」的规范化 JSON 作为 AAD，改动头部参数会导致校验失败；未加密的明文区间没有做完整性校验，这是只加密开头或斑马线的设计使然。

斑马线的黑线宽度 1 单位 = 112 字节，与 AES 文件页一致；位置支持百分比或 KB，KB 可以填负数从末尾倒数。

### 纠错与混淆

| 编号 | 页面 | 对应原版菜单 | 说明 |
| --- | --- | --- | --- |
| 36 | [RS 纠错 · 文字](docs/screenshots/36-correction-rs-word.png) | 工具箱 > ReedSolomon纠错码 > 纠错文字 | 整段文字按编码取字节，做 RS 编码后输出 Base64，可还原 |
| 37 | [RS 纠错 · 文件](docs/screenshots/37-correction-rs-file.png) | 工具箱 > ReedSolomon纠错码 > 纠错文件 | 按 64 字节分块，校验码追加到文件末尾，文件名标注块数与每块校验字节 |
| 38 | [抗审查 · 零宽字符与近形字](docs/screenshots/38-correction-anti.png) | 工具箱 > 抗关键字审核工具-零宽度字符、近形字法 | 插入零宽/窄宽空格，或把字替换成近形字；可以去除和还原 |
| 39 | [抗审查 · 文字纵向排列](docs/screenshots/39-correction-vertical.png) | 工具箱 > 抗关键字审核工具-文字纵向排列法 | 按每行字数切块、补空格、转置，用分隔符连接；可按相同参数还原 |

### 门限签名

| 编号 | 页面 | 对应原版菜单 | 说明 |
| --- | --- | --- | --- |
| 40 | [创建密钥对](docs/screenshots/40-threshold-keygen.png) | 非对称加密与签名 > 门限签名（t-of-n） > 创建密钥对 | 填 t 和 n，Feldman VSS 生成组公钥与 n 份份额，逐份自校验，导出 `.tshare` |
| 41 | [文字加解密](docs/screenshots/41-threshold-text.png) | 非对称加密与签名 > 门限签名（t-of-n） > 文字加解密 | 组公钥加密，t 份份额协作解密，页面列出每方的 D_i；密文 Base64 或 emoji |
| 42 | [文件（夹）加解密](docs/screenshots/42-threshold-file.png) | 非对称加密与签名 > 门限签名（t-of-n） > 文件（夹）加解密 | 输出 `.tdec`，文件夹只处理第一层；可以整份、只加密开头 1/10/516/5160 单位、自定义单位数或斑马线，version 2 头部记录加密范围与参数，未加密区间保持明文；「阅后即焚」只删刚还原的明文 |
| 43 | [数字签名与验签](docs/screenshots/43-threshold-sign.png) | 非对称加密与签名 > 门限签名（t-of-n） > 数字签名与验签 | t 份份额生成 Schnorr 部分签名，聚合成 130 个十六进制字符，组公钥验签；文字和文件都支持，文件按 8 MiB 分块算 SHA-384，签名可存 `.sign` |

#### 门限文件（.tdec）格式

- `version 1`：整文件加密，沿用原来的 JSON 数据包：`ok`、`version`、`type`、`curve`、`group_public_key`、`size`、`chunk_size`、`chunks`，页面另加 `name`。每块用各自的 `u`、`nonce`、`ciphertext`、`tag` 做 AES-GCM，旧密文照常能解。
- `version 2`：部分加密或斑马线。文件以 ASCII `TSSDEC2` 开头，后接 4 字节大端头长度和 UTF-8 JSON 头；头部有 `version`、`mode`（`prefix` 或 `zebra`）、`size_choice`、`segments`，`prefix` 另有 `units`，`zebra` 另有 `zebra` 与 `layout`，页面另加 `name`。正文按 `segments` 排列：未加密的间隔原样写明文，加密区间按 `chunk_size` 切成「4 字节大端长度 + JSON 块」，最后核对总字节数。
- `version 2` 的每个 AES-GCM 分块把「除 `chunks`、`plain`、`name` 外的整个头部」的规范化 JSON 作为 AAD，改动头部参数会校验失败；未加密的明文区间没有做完整性校验，这是只加密开头或斑马线的设计使然。加密函数返回的 Python 数据包为了能写 JSON，会把未加密区间以 Base64 放在 `plain` 里；`.tdec` 文件里存的是原样明文。
- 1 单位 = 16 字节，斑马线 1 单位 = 112 字节，与 LWE 文件页一致；位置支持百分比或 KB，KB 可以填负数从末尾倒数。

### 同态加密

| 编号 | 页面 | 对应原版菜单 | 说明 |
| --- | --- | --- | --- |
| 45 | [创建同态加密密钥](docs/screenshots/45-homomorphic-ckks-keygen.png) | CKKS同态加密 > 创建CKKS密钥 | 对称 `.he` 或非对称 `.hepk`/`.hesk`，缩放因子可选 20/25/30/35/40 |
| 46 | [同态私钥设置密码](docs/screenshots/46-homomorphic-ckks-pwd.png) | CKKS同态加密 > 设置私钥使用密码 | 给 CKKS 私钥加、去、改口令，AES-256-CBC 固定 IV，格式与原版一致 |
| 47 | [文字同态加密](docs/screenshots/47-homomorphic-ckks-word.png) | CKKS同态加密 > 文字同态加密 | 文字或向量加密成 V1/V2，密文相加、相减、乘明文数，再解密还原 |

### 帮助

| 编号 | 页面 | 对应原版菜单 | 说明 |
| --- | --- | --- | --- |
| 48 | [关于本软件](docs/screenshots/48-help-about.png) | 帮助 > 软件基本介绍 | 版本、迁移进度、运行环境、作者与致谢、程序与资源目录 |
| 50 | [使用说明](docs/screenshots/50-help-index.png) | 帮助 > 使用说明（新增） | 27 个帮助主题的索引：左侧列表按原版菜单顺序排列，右侧显示选中主题的正文，顶部搜索框按主题名过滤 |

「使用说明」是新增的索引页。原 Tkinter 版「帮助」菜单里的 25 个介绍主题，加上从导航并入的门限签名介绍，再加上格密码与 LWE 一段，共 27 个主题都收进这一页。正文与 `app/pages/help.py` 的 `TOPICS` 同源：26 段仍由 `system_resource/HelpTexts.py` 提供，门限签名那一段直接读 `system_resource/MyThresholdSignature.py` 的 `INTRO_TEXT`，没有复制文本。格密码那段末尾新加了「ML-KEM 与教学 LWE 的对比」。「关于本软件」入口保留；「门限签名介绍」的单独入口已删除，避免和「使用说明」里的主题重复。

另有三个不计入 56 个功能页的界面：登录窗口 `00-login.png`、总览页 `00-overview.png`、设置页 `00-settings.png`。

## 截图

`docs/screenshots/` 下有 67 张 PNG：56 个功能页的截图、两张已下线入口（编号 44 与 49）的历史截图、登录、总览、设置、一张填了示例内容的零宽度字符页、两张格密码补充示例（`90-lwe-key-save.png` 是公钥私钥分开保存的界面，`90-lwe-legacy-warning.png` 是旧 `.lwekey` 载入提示），以及三张导航与复制气泡的截图。功能页编号与上面的清单一致，44 与 49 已空出，格密码八页用 51–58；文件名格式是 `编号-分类-页面.png`，00 开头的是应用外壳，90 开头的是补充示例，`nav-two-level.png`、`nav-search.png`、`copy-toast.png` 用文字命名，不占编号。

截图由 `tests/ui_smoke.py` 在 1220×800 窗口下渲染，测试机系统缩放是 175%，所以普通页面截图的实际像素是 2135×1400，登录窗口是 1365×753。格密码八页取的是整页渲染，不带侧边栏，宽度 1100–1220，高度随内容长度变化：这几页比 800 高的窗口长，二维格问题演示页的画布和另外几页的结果区只有整页渲染才看得全。换一台缩放比例不同的机器重跑，图片尺寸会变，内容不受影响。

参数区分两行之后的宽度验证图另放在 `docs/param-check/`：`lwe-key-1220.png`、`lwe-key-1000.png`、`lwe-text-1220.png`、`lwe-text-1000.png`，四张都截自主窗口，用来确认 sigma 输入框及其标签完整落在窗口内。

下面挑 11 张：

![登录窗口](docs/screenshots/00-login.png)

登录窗口。初始密码为空，直接点「登录」即可。改密码在登录后的「设置」页。

![总览页](docs/screenshots/00-overview.png)

总览页。左侧是两级导航，先分类、再分组，顶部搜索框按标题、说明和关键词过滤。

![AES 文字加解密](docs/screenshots/16-symmetric-aes-word.png)

AES 文字加解密。左边加密、右边解密，上方是密钥来源、模式、填充方式和密文编码；密钥可以选文件，也可以直接粘十六进制、Base64 或 16/32 字节文本。

![零宽度字符隐写](docs/screenshots/90-demo-zero-width.png)

零宽度字符隐写，填入示例后的结果。左侧生成，右侧解析，解析结果是 `secret-42`。

![门限签名](docs/screenshots/43-threshold-sign.png)

门限签名分类里的签名页。上方是本次会话或导入的份额，左下用 t 份份额签名，右下用组公钥验签。

![文字同态加密](docs/screenshots/47-homomorphic-ckks-word.png)

文字同态加密。两路密文可以相加、相减或乘一个明文数，再解密看结果。

![两级导航](docs/screenshots/nav-two-level.png)

侧边栏的两级结构。「非对称加密」展开后是 RSA、ECC、门限签名、格密码（后量子）四个灰色小标题，点分类标题可以收起。

![搜索命中](docs/screenshots/nav-search.png)

搜索 `RSA`：只留下命中的分类和功能项，没有命中的分组标题自动隐藏，命中的分类自动展开。

![复制气泡](docs/screenshots/copy-toast.png)

点复制按钮后，窗口中央下方浮出「已复制」气泡，约 1.6 秒后淡出。

![使用说明](docs/screenshots/50-help-index.png)

「使用说明」索引页。左侧是 27 个帮助主题，按原版菜单顺序排列，默认选中第一个，门限签名主题紧跟在 ECC 数字签名之后；右侧是只读正文，可以滚动。顶部搜索框按主题名过滤左侧列表，当前选中项被过滤掉时自动跳到第一个命中项。

![二维格问题演示](docs/screenshots/55-lattice-demo.png)

二维格问题演示。视野按基向量自适应，两个基向量、约减后的基和目标点都在画布里，左下角标出行列式绝对值与约减前后的向量长度。

## 测试

两个测试脚本都用简单的断言函数，不依赖 pytest 等测试框架；失败时打印 `FAIL`，最后汇总项数。

```powershell
# 在仓库根目录执行
python tests\test_logic.py     # 594 项
python tests\ui_smoke.py       # 519 项
```

本次迁移后的实跑结果：

- `test_logic.py`：594 项检查，失败 0 项，`ALL PASS`
- `ui_smoke.py`：519 项检查，失败 0 项，`ALL PASS`

`test_logic.py` 不依赖 Qt，覆盖哈希与编码、AES、RSA、ECC、门限签名、图像隐写、图像处理、RS 纠错、抗审查、CKKS、视频、DH、Shamir、格密码、ML-KEM 与 ML-DSA，以及 AES 手动密钥的三种格式与 emoji 密文往返。门限签名部分另用一个 32 MiB 的临时文件检查文件摘要与 `hashlib.sha384` 一致、8 MiB 分块读取的峰值内存、同文件签名后验签通过、改一个字节后验签失败，以及保存的 `.sign` 内容等于 130 位签名文本。格密码部分检查逐比特往返、sigma=2000 时比特翻转、`.lwepub` 与 `.lwepk` 拆分读写（公钥文件里搜不到 s 的字节，同一扫描在私钥文件里能找到，作为对照）、只有公钥不能解密、只有私钥不能加密、拆分后公钥加密私钥解密往返、旧 `.lwekey` 兼容读入并剔除 s、KEM 信封、12 MiB 文件按 8 MiB 分块加解密的峰值内存与内容一致、`.lwefile` 头部参数、Babai 结果在格上、`gauss_reduce` 让基变短，以及 ML-KEM-768 的 1184 / 2400 / 1088 字节和 ML-KEM-1024 的 1568 / 3168 / 1568 字节、封装解封装共享密钥一致。ML-DSA 段实际生成 44/65/87 三组密钥，核对公钥、私钥、签名长度 1312/2560/2420、1952/4032/3309、2592/4896/4627 字节；对默认 ML-DSA-65 验证密钥生成→签名→验签通过、原文改一字节失败、签名改一字节失败、另一把合法公钥失败，检查文字按 UTF-8 保留换行、文件逐字节签名、`.mldsapub` / `.mldsask` / `.sign` 文本往返，以及缺 pqcrypto 时 keygen/sign/verify 抛中文错误。帮助索引的主题表直接读页面模块的常量，没装 PySide6 时那一段打印 `SKIP`。视频部分在 OpenCV 和 ffmpeg 都可用时会真的创建临时 mp4，写入再读回；缺依赖时打印 `SKIP`，项数会少于 594。CKKS 段落在没装 TenSEAL 时也会跳过，ML-KEM 段落在没装 pqcrypto 时打印 `SKIP`，ML-DSA 段落检查缺库中文提示，以及带口令私钥的保存/读回/签名/解密往返、错误口令与未填口令失败、口令两次不一致、Encrypted: 容器和 SHA-256 摘要约定，还检查 LWE 私钥、RSA/ECC PEM 私钥和把公钥当私钥时的中文提示。门限文件加解密会检查部分加密与斑马线的 version 2 头部、未加密区间原样保存、往返字节一致、AES-GCM 与 AAD 校验，以及旧 JSON 整文件密文的兼容；LWE 口令页的读写逻辑会检查添加、修改、去除口令后文件的口令状态与读回。

`ui_smoke.py` 会创建主窗口，先检查两级导航（8 个分类、17 个分组、没有单页分组、门限签名介绍不再单独占页、非对称加密下四组的顺序、格密码（后量子）分组含 8 页且顺序正确）、点击分类标题的收起与展开、搜索 `RSA` 和 `格密码` 时的命中数与分组标题隐藏，并抓导航截图；再在 1220 和 1000 两种窗口宽度下打开 LWE 密钥页与 LWE 文字页，检查参数区是 n/m 一行、q/sigma 一行、两行间距至少 8px、四个控件宽度固定，且 sigma 的右边界不超出窗口；接着验证复制气泡（剪贴板内容、文字、位置、鼠标穿透、约 1.6 秒后消失）并抓一张气泡截图；然后把 56 个功能页逐个渲染并截图，检查截图不是纯色空白；接着驱动哈希页算 `SHA-256(abc)`、对比摘要、切换算法，驱动零宽度页做一次隐写和解析，驱动 AES 文字页改用 64 位十六进制与 Base64 手动密钥、检查识别结果与错误提示、加密成 emoji 密文再解密，驱动 LWE 密钥页用单个「保存到文件」按钮一次写出 `.lwepub` 与 `.lwepk`、检查创建页没有私钥口令输入且私钥默认无口令、公钥文件里没有 s、复制公钥只给摘要，驱动 LWE 私钥设置使用密码页添加、去除、修改口令并检查两次新口令不一致时不执行，驱动 LWE 文字页与 LWE 文件页分别载入公钥私钥、检查只有公钥时解密被拒、只有私钥时加密被拒并提示「加密只需要公钥」、把私钥文件当公钥载入会报错、旧 `.lwekey` 载入时提示旧格式，驱动 LWE 文件页做单文件与文件夹往返并检查 `.lwefile` 头与日志，驱动门限文件页检查加密大小与斑马线控件、部分加密和斑马线往返并核对 `.tdec` 头与阅后即焚，驱动格演示页检查约减基、Babai 在格上、点击设目标点与共线提示，改基和目标点后视野重新适配、基向量占画布高度四成、格点仍是斜网格，以及左下角的行列式与长度小字确实画了出来，驱动 ML-KEM 页生成密钥、封装、解封装并核对对比表的长度与耗时，再模拟 pqcrypto 缺失确认页面能打开、按钮被禁用并给出中文提示，驱动 ML-DSA 页确认左右两栏与关键控件、默认 ML-DSA-65 及三组参数、初始三段长度，现场生成并保存密钥对后核对 `.mldsapub` / `.mldsask` 的参数集头与 1952 / 4032 字节密钥，输入带结尾换行的文字签出 3309 字节签名并核对三段长度、各步耗时、`.sign` 保存内容与剪贴板，验证粘贴 Base64 通过、删掉结尾换行未通过、从 `.sign` 文件验签通过，再切到文件模式验证签名文件、验签通过、文件改一字节后未通过与重置验签，再检查生成口令两次不一致时不生成、带口令密钥的 Encrypted: 头、未填或填错口令的页内提示、带口令签名成功、口令页添加/去除/修改/预览与重置并截口令页图，最后模拟 pqcrypto 缺失确认 ML-DSA 页仍能打开、参数选择和生成／签名／验签／保存按钮禁用并给出中文提示，检查帮助索引页的 27 个主题、门限签名主题排在 ECC 数字签名之后、默认选中与切换正文、搜索过滤，检查 RSA、ECC 两个签名页的「保存签名到文件」按钮、默认文件名、写出的 `.sign` 内容与页内提示，再检查门限签名页的文字/文件模式单选、SHA-384 与 8 MiB 分块说明、130 位签名的保存内容，以及对文件签名后再验签的完整路径，最后检查关于页、设置页与登录窗口，以及关窗后气泡不残留。截图目录是 `%TEMP%\pyside_shots_<Unix 时间戳>`，每次运行都会新建一个。

`docs/screenshots/` 里的是从一次完整运行的结果复制并按分类重命名的，不是测试脚本直接写入的位置。导航顺序变了要重新跑 `ui_smoke.py` 再复制一遍，编号才对得上。

测试没有覆盖的部分：文件选择对话框、异步任务的进度回调、大部分页面的错误分支、GB 级大文件、跨版本的文件互通。这些目前靠手工验证。

## 设计系统

界面样式集中在三个文件，页面里不写死颜色和字号。

### theme.py

设计令牌：

- `C`：浅色主题的颜色。背景 `#F4F5F9`，卡片白色，主色靛蓝 `#4F46E5`，另有成功、警告、危险三组状态色。
- `CATEGORY_COLORS`：8 个分类的徽标色。
- `R`：圆角，控件 6、卡片 10、胶囊 14。
- `SPACE`：间距，从 4 到 28。
- `SIZE`：字号，标题 19、二级标题 13、正文 10、辅助 9。
- `FONT_FAMILY` 是 `Microsoft YaHei UI`，等宽字体按 Cascadia Mono、Consolas、Courier New 的顺序找。

改 `theme.py` 一处就能整体换色和换字号。页面里只引用 `C.xxx`、`SPACE["md"]` 这类名字。

### styles.py

`build_qss()` 用令牌拼出一份全局 QSS，在 `main.py` 里 `app.setStyleSheet(build_qss())` 应用一次。控件靠两种方式选中：

- `objectName`：`H1`、`Subtitle`、`CardTitle`、`Muted`、`Faint`、`Card`、`NavItem`、`Sidebar` 等。
- 动态属性 `variant`：`primary`、`ghost`、`danger`。`make_button("保存", "primary", fn)` 就是设这个属性。

QSS 覆盖了输入框、下拉框、数字框、复选/单选、滑块、列表、滚动条、状态栏、提示框。`QApplication.setStyle("Fusion")` 保证在 Windows 默认主题下也按这份样式画。

### widgets.py

通用控件和工厂：

- `Card`：白底圆角卡片，内容加到 `card.body`，或调 `card.add(widget)`。
- `PathField`：文件/目录选择，支持拖放，带「浏览」按钮。
- `TextArea`：等宽字体的多行文本框，可设只读。
- `ImagePreview`：按比例缩放显示图片。
- `PickImageView`：在图上点击取点，视频页用来设 logo 中心。
- `make_button`、`badge`、`muted`、`hint`、`divider`、`form_row`、`form_grid`、`slider_row`。
- `copy_with_toast`：写入剪贴板并在窗口中央下方浮出「已复制」气泡，约 1.6 秒后淡出；`show_error`、`show_info`、`confirm`。

### 页面骨架

所有功能页继承 `PageBase`。它生成标题栏、可滚动区域和最大宽度 1060 的内容列，并提供：

- `add_card(title)`：追加一张卡片。
- `add_row(left, right)`：两栏布局。
- `add_widget(widget)`：追加一个现成控件。
- `add_layout(layout)`：追加一行或一列布局。

一个最小页面：

```python
class ExamplePage(PageBase):
    def __init__(self):
        super().__init__("示例页", "一句话说明")
        card = self.add_card("参数")
        card.add(make_button("执行", "primary", self.run))
```

主窗口在 `shell.py`。侧边栏固定 258 像素，分类行可折叠；展开后先显示灰色分组小标题，再显示功能项。搜索框按 `title`、`hint`、`keywords` 过滤，命中时自动展开所属分类、隐藏没有命中的分组标题，底部状态栏显示当前功能和「已迁移 56 / 56 个页面」。页面用 `nav.py` 里的 `factory` 延迟创建，打开时才 import 对应模块。

## 与原版的差异

下面这些是迁移过程中做过的取舍，按主题列出。

| 主题 | 这一版的做法 | 影响 |
| --- | --- | --- |
| AES 密钥来源与密文编码 | 原版 AES 文字页只认 `.aes` 密钥文件和 Base64 密文；这一版密钥也能手动输入（64 位十六进制 / Base64 / 16 或 32 字节文本），密文可输出 Base64 或 emoji | 算法、偏移量和填充不变；emoji 外观的 AES 密文原版不认，要先在 Base64 转码页还原成 Base64 再粘过去 |
| 连续生成密钥对 | 原版 RSA/ECC 密钥页可以连续生成多对，按编号目录保存；这一版一次生成一对，保存位置自己选 | 批量生成要重复操作，已有 PEM 格式不变 |
| 视频写入的「部分文件」 | 原版可以指定文件起止字节，只把一段藏进视频；这一版只支持文字或整份文件 | 大文件只能整份藏，受视频容量限制 |
| 阅后即焚 | 原版 RSA、ECC、AES 文件页和部分隐写页有；这一版在门限文件页和 AES、RSA、ECC、LWE 文件（夹）加解密页都提供，四个文件页共用「打开结果所在文件夹」与「阅后即焚」 | 只删除本次解密产出的明文，密文保留；这是普通删除，没有安全擦除 |
| 斑马线单位 | RSA 文件与斑马线按原版固定 112 字节一段 | 1024/3072/4096 位密钥也能用，但段数仍按 112 字节换算；原版密文可解 |
| 门限文件签名 | 原版门限签名页只对文字签名；这一版加了「签名文件 / 验证文件」：文件内容按 8 MiB 分块算 SHA-384，取 48 字节原始摘要作为消息 | 同一文件在签名与验签两侧按同一规则算摘要；原版没有文件模式，这类签名只在重构版内部互通 |
| 门限签名结果保存 | 签名结果可以另存为 `.sign`，内容就是界面上那 130 个十六进制字符，末尾不加换行 | 默认文件名是 `<原文件名>.sign` 或 `签名.sign`；原版只能复制文本 |
| ML-DSA 数字签名（新增） | 原版没有，只在新版提供；用 pqcrypto 1.0.0 的 ML-DSA-44/65/87，默认 65，密钥与签名使用自定义文本格式；生成和签名时可输入私钥口令，也可到「ML-DSA 私钥设置使用密码」页改口令 | 与原版及其他签名页的格式不互通；不设口令时仍是旧的 `.mldsask` 文本，设口令后是自定义的 `Encrypted:` 容器，不是标准加密格式，要自己保管好口令 |
| LWE 密钥文件 | 旧版把 params、A、b、s 全写进一个 `.lwekey`，把公钥发给别人等于把私钥 s 也发出去。这一版拆成公钥 `.lwepub`（只有 params、sigma、A、b）与私钥 `.lwepk`（只有 params、sigma、s） | 分享公钥不再泄露私钥；旧 `.lwekey` 只能当公钥读，读入时丢弃 s 并提示「旧格式，建议重新导出」，其私钥半边不再载入，要用旧私钥得重新生成密钥 |
| CKKS 缩放 | 加密时 `global_scale` 固定 2^40，密钥文件仍记录生成时选的缩放因子 | 乘法和加法能解回正确量级；与原版 2^30 密文混做加法会报 scale mismatch |
| 盲水印互通 | DWT-DCT 结构照原版，Haar 小波和矩阵运算用 numpy/cv2 重写 | 不保证与原版 blind_watermark 的二进制结果互通，跨版本提取可能失败；同版本往返通过测试 |
| 视频预览 | 装了 QtMultimedia 就用 `QMediaPlayer`，没装退回 `QLabel` 加静态帧和帧滑块 | Essentials 环境也能预览和选帧，不能连续播放 |
| DH 交换 | 直接交换 p、g、y1、y2 文本，去掉原版的 RSA 包装开关 | 交换信息更短，也不再需要 RSA 密钥；原版 RSA 包装后的 Base64 不能直接粘进来 |
| 错误提示 | 大多数页面把校验错误放在按钮附近的标签里，不弹 messagebox | 不打断操作，但错误不会进日志，离开页面就看不到 |
| 帮助与介绍 | 原版「帮助」菜单的 25 个介绍主题，加上并入门限签名介绍与格密码一段，共 27 个收进「使用说明」索引页，左侧列表、右侧正文 | 正文仍是原版的纯文本，没有做图文排版；「与我联系」窗口还没迁 |
| 界面缩放 | 跟随 Windows DPI，没有原版的「更改界面大小」 | 高 DPI 下不用手调，跨机器截图尺寸可能不同 |
| 文件夹处理 | 只处理第一层文件，子文件夹不递归，和原版一致 | 深层目录要逐层处理 |
| 大文件 | AES/RSA/ECC 文件页分块流式处理；门限文件页和 CKKS 把内容读进内存 | 门限/CKKS 超大文件需要先分卷 |

文件格式方面：

- 能互通：RSA/ECC 的 PEM 公私钥、AES `.aes` 密钥、LWE 拆分后的 `.lwepub` 与 `.lwepk`、RSA/ECC/AES 的文字与文件密文、RSA/ECC 签名文件、Shamir `.shamir` 份额、门限 `.tshare` 与 `.tdec`、CKKS 密钥与密文、RS 纠错文件、图片隐藏 zip。
- 不能直接互通：DH 的 RSA 包装报文；盲水印的跨版本提取不保证。旧 `.lwekey` 只能作为公钥读入，不再能当私钥用。
- 登录密码沿用 `system_resource/check_enc.dll` 的文件格式。

## 已知问题

1. 总览页还留着「待迁移」「按使用频率迁移」的旧文案，和当前 56/56 的状态不一致，功能不受影响。
2. 设置页写着「删除密码文件会恢复为空密码」，实际 `login.py` 读不到 `check_enc.dll` 时会直接拒绝登录。以代码行为为准，这句文案需要改。
3. 哈希页的 SHA-224 沿用原版，实际算的是 SHA3-224，和标准 SHA-224 的摘要不同。
4. ECC 私钥本体固定用口令 1234 加密，页面上的「私钥密码」是外面再加的一层。用其他工具打开 ECC 私钥时要输入 1234。
5. 带口令的 RSA/ECC/CKKS/ML-DSA 私钥都用自定义的 `Encrypted:` 封装。RSA/ECC 的内层是 PEM，外层不是标准的 PKCS#8 加密；原版和本版能读，OpenSSL 不能直接读。ML-DSA 的口令容器是本版自定义格式，只在重构版内互通。
6. 门限份额 `.tshare` 是明文 JSON，里面有私密标量，只适合教学和演示；门限文件加解密会把整份文件读进内存。
7. 盲水印要用 PNG 等无损格式，JPEG 的有损压缩会破坏水印；提取位数或「高*宽」密码丢了就无法恢复。
8. 视频 Logo 法对转码、裁剪、缩放敏感，读取时要在原视频上重新框选 logo。没有 ffmpeg 时视频写入无法完成，即使源视频没有音轨，代码也会先检查 ffmpeg。
9. RSA 自定义密钥长度上限是 8192 位，原版没有显式上限。
10. 登录密码连续输错两次会禁用输入框，只能重启程序。

## 后续可做

- 补上 RSA/ECC 的连续密钥生成，以及视频写入的「部分文件」模式。
- 用原版 `blind_watermark` 做跨版本互通测试，必要时固定浮点运算的中间步骤。
- 原版「帮助」菜单里的「与我联系」窗口还没迁；27 个介绍主题已经收进「使用说明」。
- 增加界面自动化测试，覆盖文件选择、异步进度、错误分支和大文件。
- 修掉总览页、设置页里和现状不符的文案。
- 评估用 PyInstaller 打包，减少用户装依赖的步骤。
- 给门限文件加解密做分块，降低大文件的内存占用；CKKS 则评估向量长度上限。
