# -*- coding: utf-8 -*-
"""纯逻辑测试：哈希、编码、加解密、签名、图像隐写、格密码与帮助主题表。不依赖 Qt。

帮助索引的主题表直接读页面模块的常量，没装 PySide6 时那一段会打印 SKIP。

跑法：  cd PySide6重构版 && python tests\\test_logic.py
"""
import base64
import hashlib
import json
import os
import pickle
import shutil
import struct
import sys
import tracemalloc
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import tempfile

from app.core import (
    aes, anticensor, ckks, dh, ecc, encoding, fancy, hashing, helptexts, imaging,
    lattice, mldsa, password, reedsolomon, rsa, shamir, stego, sudoku_zk, threshold,
    video, zero_width,
)

FAILS = []
COUNT = [0]


def check(name, cond, detail=""):
    COUNT[0] += 1
    if cond:
        print("PASS  " + name)
    else:
        print("FAIL  " + name + ("  -> " + str(detail) if detail else ""))
        FAILS.append(name)


def test_hash():
    abc = b"abc"
    check("SHA-256(abc)", hashing.format_digest("SHA-256", abc, True)
          == hashlib.sha256(abc).hexdigest().upper())
    check("SHA-1(abc)", hashing.format_digest("SHA-1", abc, False)
          == hashlib.sha1(abc).hexdigest())
    check("MD5 32 位", len(hashing.format_digest("MD5", abc)) == 32)
    sixteen = hashing.format_digest("MD5", abc, False, "16位")
    check("MD5 16 位取中间", sixteen == hashlib.md5(abc).hexdigest()[8:-8], sixteen)
    check("CRC32 十六进制无前缀", hashing.format_digest("CRC32", abc, False, "十六进制") == "352441c2")
    check("CRC32 十进制", hashing.format_digest("CRC32", abc, False, "十进制") == "891568578")
    check("CRC32 二进制", hashing.format_digest("CRC32", abc, False, "二进制") == bin(0x352441C2)[2:])
    check("CRC32 值为 0 时的怪癖（空串）", hashing.format_digest("CRC32", b"", False, "十六进制") == "")
    check("SHA-224 实际是 SHA3-224",
          hashing.format_digest("SHA-224", abc, False) == hashlib.sha3_224(abc).hexdigest())
    check("BLAKE2B 长度", len(hashing.format_digest("BLAKE2B", abc)) == 128)
    check("RipeMD160 长度", len(hashing.format_digest("RipeMD160", abc)) == 40)
    check("MD4(abc) 已知值",
          hashing.format_digest("MD4", abc, False) == "a448017aaf21d8525fc10ae87aa6729d")
    check("大写开关", hashing.format_digest("SHA-256", abc, True).isupper())
    check("GBK 编码", hashing.encode_text("中文", "gbk") == "中文".encode("gbk"))


def test_zero_width():
    visible = "你好世界，这是一段正文。"
    hidden = "secret-42"
    encoded = zero_width.encode(visible, hidden)
    check("隐写结果包含原文", visible[0] in encoded and visible[-1] in encoded)
    check("隐写结果变长", len(encoded) > len(visible))
    check("能解出隐藏内容", zero_width.decode(encoded) == hidden, zero_width.decode(encoded))
    check("普通文字解析为未发现", zero_width.decode("这是一段普通文字") == "未发现隐写信息",
          zero_width.decode("这是一段普通文字"))
    check("前面多一段文字仍能解析", zero_width.decode("前缀文字" + encoded) == hidden,
          zero_width.decode("前缀文字" + encoded))
    protected = zero_width.encode_protect("第一组词汇 第二组词汇 第三组词汇 第四组词汇", hidden)
    check("保护模式输出非空", len(protected) >= len(hidden))


def test_encoding():
    text = "信息安全 abc 123"
    b64 = encoding.encode(text, "utf-8")
    check("base64 往返", encoding.decode(b64, "utf-8") == text)
    import base64 as std
    check("base64 与标准库一致", b64 == std.b64encode(text.encode()).decode())
    gbk = encoding.encode("中文", "gbk")
    check("GBK 往返", encoding.decode(gbk, "gbk") == "中文")
    emoji = encoding.encode(text, "utf-8", emoji=True)
    check("emoji 编码不含 base64 字符", not any(c in emoji for c in "ABCabc012+/="))
    check("emoji 往返", encoding.decode(emoji, "utf-8", emoji=True) == text)
    check("字节码往返", encoding.decode(encoding.encode("b'hi'", "字节码"), "字节码") == "b'hi'")
    check("emoji 未知字符变问号", encoding.from_emoji("😃?") == "A?")


def test_fancy():
    check("粗体转换", fancy.convert("abc", "bold") == "𝐚𝐛𝐜")
    check("花体转换", fancy.convert("abc", "cursive") == "𝒶𝒷𝒸")
    check("中文保持不变", fancy.convert("中a", "bold") == "中𝐚")
    check("数字转换", fancy.convert("012", "double_struck") == "𝟘𝟙𝟚")
    check("八种字体都有表", len(fancy.STYLES) == 8 and all(len(v) == len(fancy.ORIGIN) for v in fancy.STYLES.values()))


def test_file_hash():
    path = os.path.join(tempfile.gettempdir(), "tss_hash_test.bin")
    with open(path, "wb") as stream:
        stream.write(b"abc")
    check("文件 SHA-256", hashing.format_file_digest(path, "SHA-256") == hashlib.sha256(b"abc").hexdigest().upper())
    check("文件 MD5 16 位", hashing.format_file_digest(path, "MD5", False, "16位")
          == hashlib.md5(b"abc").hexdigest()[8:-8])
    check("文件 CRC32", hashing.format_file_digest(path, "CRC32", False, "十进制") == "891568578")
    os.remove(path)


def test_aes_digest():
    abc = b"abc"
    expected_text = hashlib.sha256(abc + b"\n").digest()
    check("文字模式派生密钥 = sha256(abc + 换行)",
          aes.key_from_digest(aes.sha256_of_text("abc")) == expected_text,
          aes.hex_text(aes.sha256_of_text("abc")))
    path = os.path.join(tempfile.gettempdir(), "tss_aes_digest_test.bin")
    with open(path, "wb") as stream:
        stream.write(abc)
    file_digest = aes.sha256_of_file(path)
    os.remove(path)
    check("文件模式仍是 sha256(文件字节)",
          aes.key_from_digest(file_digest) == hashlib.sha256(abc).digest(),
          aes.hex_text(file_digest))
    check("两种模式的密钥十六进制都是 64 位",
          len(aes.hex_text(aes.key_from_digest(expected_text))) == 64
          and len(aes.hex_text(aes.key_from_digest(file_digest))) == 64)


def test_password():
    char_set = password.build_charset({"digits": True, "upper_en": True}, "", "")
    check("字符集只含数字与大写", set(char_set) == set(password.DIGITS + password.UPPER_EN))
    check("排除字符生效", "A" not in password.build_charset({"upper_en": True}, "", "A"))
    values = password.generate("ab", 8)
    check("生成 5 条", len(values) == 5 and all(len(v) == 8 for v in values))
    check("只用候选字符", all(set(v) <= set("ab") for v in values))
    try:
        password.generate("ab", 0)
        check("长度 0 报错", False)
    except ValueError:
        check("长度 0 报错", True)


def test_manual_key():
    raw16 = b"0123456789abcdef"
    raw32 = raw16 * 2
    check("手动密钥：64 位十六进制识别为 32 字节",
          aes.parse_manual_key(raw32.hex()) == raw32)
    check("手动密钥：大写十六进制也能识别",
          aes.parse_manual_key(raw32.hex().upper()) == raw32)
    check("手动密钥：Base64 识别为 16 字节",
          aes.parse_manual_key(base64.b64encode(raw16).decode("ascii")) == raw16)
    check("手动密钥：16 字节文本原样当密钥", aes.parse_manual_key(raw16.decode("ascii")) == raw16)
    check("手动密钥：32 字节文本原样当密钥", aes.parse_manual_key(raw32.decode("ascii")) == raw32)

    text = "手动密钥参与 AES 往返"
    emoji = aes.encrypt_text(text, aes.parse_manual_key(raw16.hex()), "CBC", encoding="emoji")
    check("手动密钥加密的密文能用同一把密钥解回",
          aes.decrypt_text(emoji, aes.parse_manual_key(raw16.hex()), "CBC",
                           encoding="emoji") == text)

    for bad in ("short", base64.b64encode(b"x" * 20).decode("ascii")):
        try:
            aes.parse_manual_key(bad)
            check("长度不对的手动密钥报错：%s" % bad[:8], False)
        except ValueError as exc:
            message = str(exc)
            check("长度不对的手动密钥报错并说明 16/32 字节：%s" % bad[:8],
                  "16" in message and "32" in message, message)


def test_aes_word():
    path = os.path.join(tempfile.gettempdir(), "tss_aes_word_key.aes")
    aes.save_key(path, b"0123456789abcdef")
    try:
        key = aes.key_from_file(path)
        text = "信安工具箱 AES 往返 abc"
        ecb = aes.encrypt_text(text, key, "ECB", padding="pkcs7 padding")
        check("AES ECB 往返", aes.decrypt_text(ecb, key, "ECB", padding="pkcs7 padding") == text)
        cbc = aes.encrypt_text(text, key, "CBC", iv_text="偏移量-42", padding="zero padding")
        check("AES CBC 往返（带偏移量）",
              aes.decrypt_text(cbc, key, "CBC", iv_text="偏移量-42", padding="zero padding") == text)
        emoji = aes.encrypt_text(text, key, "CBC", iv_text="偏移量-42", padding="zero padding",
                                 encoding="emoji")
        check("AES emoji 密文不含 Base64 字符", not any(c in emoji for c in "ABCabc012+/="))
        check("AES emoji 密文解回原文",
              aes.decrypt_text(emoji, key, "CBC", iv_text="偏移量-42", padding="zero padding",
                               encoding="emoji") == text)
        wrong_encoding = False
        try:
            aes.decrypt_text(emoji, key, "CBC", iv_text="偏移量-42", padding="zero padding")
        except ValueError:
            wrong_encoding = True
        check("AES 用错密文编码会报错", wrong_encoding)
        failed = False
        try:
            aes.decrypt_text(ecb, b"fedcba9876543210", "ECB", padding="pkcs7 padding")
        except ValueError:
            failed = True
        check("错误密钥解密失败", failed)
        check("三种填充与去填充往返",
              all(aes.de_padding(aes.pad(b"abc", name), name) == b"abc" for name in aes.PADDINGS))
    finally:
        os.remove(path)


def test_aes_file():
    root = tempfile.mkdtemp(prefix="tss_aes_file_")
    key = b"0123456789abcdef"
    try:
        payload = bytes((i * 37 + 11) % 256 for i in range(1234))
        source = os.path.join(root, "sample.bin")
        with open(source, "wb") as stream:
            stream.write(payload)
        encrypted = aes.encrypt_target(source, key).results[0].output
        decrypted = aes.decrypt_target(encrypted, key).results[0].output
        with open(decrypted, "rb") as stream:
            check("AES 文件整体加密再解密字节一致", stream.read() == payload,
                  os.path.basename(encrypted))

        folder = os.path.join(root, "folder")
        os.makedirs(os.path.join(folder, "sub"))
        with open(os.path.join(folder, "a.txt"), "wb") as stream:
            stream.write(b"hello aes")
        with open(os.path.join(folder, "sub", "b.txt"), "wb") as stream:
            stream.write(b"should stay")
        folder_report = aes.encrypt_target(folder, key, folder=True)
        names = [item.name for item in folder_report.results]
        check("文件夹模式只处理第一层",
              names == ["a.txt"]
              and os.path.isfile(os.path.join(folder, "AES_Encrypted", "a.txt"))
              and not os.path.exists(os.path.join(folder, "sub", "AES_Encrypted")),
              names)

        partial_payload = bytes((i * 37 + 11) % 256 for i in range(4096))
        partial = os.path.join(root, "partial.bin")
        with open(partial, "wb") as stream:
            stream.write(partial_payload)
        prefix_report = aes.encrypt_target(partial, key, size_choice="10单位")
        with open(prefix_report.results[0].output, "rb") as stream:
            raw_prefix = stream.read()
        prefix_roundtrip = aes.decrypt_target(prefix_report.results[0].output, key).results[0].output
        with open(prefix_roundtrip, "rb") as stream:
            prefix_bytes = stream.read()
        zebra = aes.ZebraParams("0%", 1, 2, "90%")
        zebra_report = aes.encrypt_target(partial, key, size_choice=aes.ZEBRA, zebra=zebra)
        layout = aes.read_zebra_suffix(zebra_report.results[0].output)
        zebra_roundtrip = aes.decrypt_target(zebra_report.results[0].output, key).results[0].output
        with open(zebra_roundtrip, "rb") as stream:
            zebra_bytes = stream.read()
        check("部分加密参数生效",
              raw_prefix[:3] == b"10|"
              and raw_prefix[3:163] != partial_payload[:160]
              and raw_prefix[163:] == partial_payload[160:]
              and prefix_bytes == partial_payload
              and layout == aes.ZebraLayout(0, 112, 3462, 2, 410)
              and zebra_bytes == partial_payload,
              (raw_prefix[:3], layout))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_rsa():
    pair = rsa.generate_key_pair(1024)
    check("生成 1024 位密钥对",
          pair.bits == 1024
          and pair.public_pem.startswith(b"-----BEGIN PUBLIC KEY-----")
          and pair.private_pem.startswith(b"-----BEGIN RSA PRIVATE KEY-----"))
    check("公钥是 1024 位", rsa.load_public(pair.public_pem).size_in_bits() == 1024)

    root = tempfile.mkdtemp(prefix="tss_rsa_")
    public_path = os.path.join(root, "RSA_public_key_1024.pem")
    private_path = os.path.join(root, "RSA_private_key_1024.pem")
    try:
        rsa.save_key(public_path, pair.public_pem)
        rsa.save_key(private_path, pair.private_pem)
        check("PEM 保存后原样读回",
              rsa.read_public(public_path) == pair.public_pem
              and rsa.read_private(private_path) == pair.private_pem)
        check("读回的密钥能解析出同一对",
              rsa.load_public(rsa.read_public(public_path)).n
              == rsa.load_private(rsa.read_private(private_path)).n)

        encrypted = rsa.encrypt_private(rsa.read_private(private_path), "口令-42")
        check("带口令私钥是原版的 Encrypted: 格式",
              encrypted.startswith(b"-----BEGIN RSA PRIVATE KEY-----\nEncrypted:")
              and encrypted.rstrip().endswith(b"-----END RSA PRIVATE KEY-----"))
        check("口令加解密往返",
              rsa.decrypt_private(encrypted, "口令-42").splitlines() == pair.private_pem.splitlines())
        failed = False
        try:
            rsa.decrypt_private(encrypted, "错误口令")
        except ValueError:
            failed = True
        check("错误口令解不开", failed)

        text = "信安工具箱 RSA 文字加解密，超长文字要按原版每 112 字节切块。" * 8
        cipher = rsa.encrypt_text(text, rsa.read_public(public_path))
        check("密文带 0|块长| 分段前缀", base64.b64decode(cipher).startswith(b"0|128|"))
        check("文字加解密往返", rsa.decrypt_text(cipher, rsa.read_private(private_path)) == text)
        check("带口令私钥也能解文字",
              rsa.decrypt_text(cipher, encrypted, "口令-42") == text)
        check("emoji 编码往返",
              rsa.decrypt_text(rsa.encrypt_text(text, pair.public_pem, "emoji"),
                               pair.private_pem, encoding="emoji") == text)
        other = rsa.generate_key_pair(1024)
        # 全零块一定能通过长度检查、但必然通不过 PKCS#1 v1.5 填充校验。
        bad_padding = base64.b64encode(b"0|128|" + bytes(128)).decode("ascii")
        failed = True
        for key_pem, data in ((other.private_pem, cipher), (pair.private_pem, bad_padding)):
            try:
                rsa.decrypt_text(data, key_pem)
            except ValueError:
                pass
            else:
                failed = False
        check("错误私钥解密失败", failed)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_rsa_file():
    pair = rsa.generate_key_pair(1024)
    other = rsa.generate_key_pair(1024)
    root = tempfile.mkdtemp(prefix="tss_rsa_file_")
    try:
        payload = bytes((i * 53 + 7) % 256 for i in range(4096))
        source = os.path.join(root, "sample.bin")
        with open(source, "wb") as stream:
            stream.write(payload)

        full = rsa.encrypt_target(source, pair.public_pem).results[0]
        with open(full.output, "rb") as stream:
            full_raw = stream.read()
        full_roundtrip = rsa.decrypt_target(full.output, pair.private_pem).results[0]
        with open(full_roundtrip.output, "rb") as stream:
            full_bytes = stream.read()
        check("RSA 文件整体加密再解密字节一致", full.ok and full_roundtrip.ok
              and full_bytes == payload, full.detail or full_roundtrip.detail)
        check("RSA 文件密文带 次数|块长| 前缀",
              full_raw.startswith(b"0|128|"), full_raw[:12])

        partial = rsa.encrypt_target(source, pair.public_pem, size_choice="10单位").results[0]
        with open(partial.output, "rb") as stream:
            partial_raw = stream.read()
        partial_roundtrip = rsa.decrypt_target(partial.output, pair.private_pem).results[0]
        with open(partial_roundtrip.output, "rb") as stream:
            partial_bytes = stream.read()
        check("部分加密参数生效",
              partial_raw.startswith(b"10|128|")
              and partial_raw[7:7 + 10 * 128] != payload[:1120]
              and partial_raw[7 + 10 * 128:] == payload[1120:]
              and partial_bytes == payload,
              (partial_raw[:12], len(partial_raw)))

        custom = rsa.encrypt_target(source, pair.public_pem, size_choice=rsa.CUSTOM_UNITS,
                                    custom_units=3).results[0]
        with open(custom.output, "rb") as stream:
            custom_raw = stream.read()
        custom_roundtrip = rsa.decrypt_target(custom.output, pair.private_pem).results[0]
        with open(custom_roundtrip.output, "rb") as stream:
            custom_bytes = stream.read()
        check("自定义段数生效",
              custom_raw.startswith(b"3|128|")
              and custom_raw[6 + 3 * 128:] == payload[3 * 112:]
              and custom_bytes == payload,
              custom_raw[:12])

        small = os.path.join(root, "small.bin")
        with open(small, "wb") as stream:
            stream.write(payload[:300])
        over = rsa.encrypt_target(small, pair.public_pem, size_choice="5160单位").results[0]
        over_roundtrip = rsa.decrypt_target(over.output, pair.private_pem).results[0]
        with open(over_roundtrip.output, "rb") as stream:
            over_bytes = stream.read()
        check("段数超过文件长度仍能解密（原版行为）",
              over_roundtrip.ok and over_bytes == payload[:300], over.detail)

        zebra = rsa.ZebraParams("0%", 1, 2, "90%")
        zebra_report = rsa.encrypt_target(source, pair.public_pem, size_choice=rsa.ZEBRA,
                                          zebra=zebra)
        layout = rsa.read_zebra_suffix(zebra_report.results[0].output)
        zebra_roundtrip = rsa.decrypt_target(zebra_report.results[0].output,
                                            pair.private_pem).results[0]
        with open(zebra_roundtrip.output, "rb") as stream:
            zebra_bytes = stream.read()
        check("斑马线参数与解密往返",
              layout == rsa.ZebraFileLayout(0, 128, 3462, 2, 410, 128)
              and zebra_bytes == payload, layout)

        wrong_report = rsa.decrypt_target(full.output, other.private_pem)
        check("错误私钥解密文件失败",
              not wrong_report.results[0].ok
              and not os.path.isfile(wrong_report.results[0].output),
              wrong_report.results[0].detail)

        folder = os.path.join(root, "folder")
        os.makedirs(os.path.join(folder, "sub"))
        with open(os.path.join(folder, "a.txt"), "wb") as stream:
            stream.write(b"hello rsa file")
        with open(os.path.join(folder, "sub", "b.txt"), "wb") as stream:
            stream.write(b"should stay")
        folder_report = rsa.encrypt_target(folder, pair.public_pem, folder=True)
        names = [item.name for item in folder_report.results]
        encrypted_one = os.path.join(folder, rsa.FOLDER_ENCRYPTED, "a.txt")
        folder_decrypted = rsa.decrypt_target(os.path.join(folder, rsa.FOLDER_ENCRYPTED),
                                              pair.private_pem, folder=True)
        with open(folder_decrypted.results[0].output, "rb") as stream:
            folder_bytes = stream.read()
        check("文件夹模式只处理第一层",
              names == ["a.txt"] and os.path.isfile(encrypted_one)
              and not os.path.exists(os.path.join(folder, "sub", rsa.FOLDER_ENCRYPTED))
              and folder_bytes == b"hello rsa file",
              names)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_rsa_sign():
    pair = rsa.generate_key_pair(1024)
    other = rsa.generate_key_pair(1024)
    root = tempfile.mkdtemp(prefix="tss_rsa_sign_")
    try:
        text = "信安工具箱 RSA 数字签名，摘要算法 SHA-384。"
        signature = rsa.sign_text(text, pair.private_pem)
        check("文字签名验签通过", rsa.verify_text(text, signature, pair.public_pem))
        check("签名是 Base64",
              bool(base64.b64decode(signature, validate=True)))
        check("篡改文字后验签失败",
              not rsa.verify_text(text + "改", signature, pair.public_pem))
        check("错误公钥验签失败",
              not rsa.verify_text(text, signature, other.public_pem))
        check("文字签名忽略结尾换行",
              rsa.sign_text(text + "\n\n", pair.private_pem) == signature)
        encrypted_private = rsa.encrypt_private(pair.private_pem, "口令-42")
        check("带口令私钥也能签名",
              rsa.verify_text(text, rsa.sign_text(text, encrypted_private, "口令-42"),
                              pair.public_pem))
        failed = False
        try:
            rsa.verify_text(text, "不是 base64", pair.public_pem)
        except ValueError:
            failed = True
        check("签名编码错误会报错", failed)

        source = os.path.join(root, "doc.bin")
        payload = bytes((i * 17 + 3) % 256 for i in range(9000))
        with open(source, "wb") as stream:
            stream.write(payload)
        signed = rsa.sign_file(source, pair.private_pem)
        check("文件签名写到 .sign 且内容一致",
              signed.path == source + ".sign"
              and os.path.isfile(signed.path)
              and rsa.read_signature(signed.path) == signed.signature)
        check("文件签名验签通过",
              rsa.verify_file(source, signed.signature, pair.public_pem))
        check("错误公钥验签文件失败",
              not rsa.verify_file(source, signed.signature, other.public_pem))
        os.remove(signed.path)
        direct = rsa.signature_for_file(source, pair.private_pem)
        check("只计算文件签名时不写 .sign 且能验签",
              bool(direct) and not os.path.exists(source + ".sign")
              and rsa.verify_file(source, direct, pair.public_pem))
        with open(source, "ab") as stream:
            stream.write(b"tampered")
        check("文件被改动后验签失败",
              not rsa.verify_file(source, signed.signature, pair.public_pem))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_ecc_key():
    pair = ecc.generate_key_pair()
    check("生成 SECP256K1 密钥对",
          pair.curve == "SECP256K1"
          and pair.public_pem.startswith(b"-----BEGIN PUBLIC KEY-----")
          and pair.private_pem.startswith(b"-----BEGIN EC PRIVATE KEY-----"))
    public_key = ecc.load_public(pair.public_pem)
    private_key = ecc.load_private(pair.private_pem)
    check("公钥是 secp256k1 的 256 位",
          public_key.curve.name == "secp256k1" and public_key.key_size == 256)
    check("私钥本体带原版的 1234 口令",
          b"Proc-Type: 4,ENCRYPTED" in pair.private_pem
          and not ecc.is_encrypted(pair.private_pem)
          and private_key.curve.name == "secp256k1")

    root = tempfile.mkdtemp(prefix="tss_ecc_")
    public_path = os.path.join(root, "ECC_public_key_SECP256K1.pem")
    private_path = os.path.join(root, "ECC_private_key_SECP256K1.pem")
    try:
        ecc.save_key(public_path, pair.public_pem)
        ecc.save_key(private_path, pair.private_pem)
        check("PEM 保存后原样读回",
              ecc.read_public(public_path) == pair.public_pem
              and ecc.read_private(private_path) == pair.private_pem)
        check("读回的密钥能解析出同一对",
              ecc.load_public(ecc.read_public(public_path)).public_numbers()
              == ecc.load_private(ecc.read_private(private_path)).public_key().public_numbers())
        check("默认文件名与原版一致",
              os.path.basename(ecc.default_public_path("SECP256K1")) == "ECC_public_key_SECP256K1.pem"
              and os.path.basename(ecc.default_private_path("SECP256K1"))
              == "ECC_private_key_SECP256K1.pem")

        encrypted = ecc.encrypt_private(pair.private_pem, "口令-42")
        check("带口令私钥是原版的 Encrypted: 格式",
              encrypted.startswith(b"-----BEGIN EC PRIVATE KEY-----\nEncrypted:")
              and encrypted.rstrip().endswith(b"-----END EC PRIVATE KEY-----"))
        check("口令加解密往返",
              ecc.decrypt_private(encrypted, "口令-42").splitlines() == pair.private_pem.splitlines())
        check("带口令私钥能还原成同一把",
              ecc.load_private(encrypted, "口令-42").private_numbers()
              == ecc.load_private(pair.private_pem).private_numbers())
        failed = False
        try:
            ecc.decrypt_private(encrypted, "错误口令")
        except ValueError:
            failed = True
        check("错误口令解不开", failed)
        failed = False
        try:
            ecc.encrypt_private(encrypted, "再来一次")
        except ValueError:
            failed = True
        check("不能重复加口令", failed)
        failed = False
        try:
            ecc.load_private(encrypted, "")
        except ValueError:
            failed = True
        check("不填使用密码读不了带口令私钥", failed)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_ecc_word():
    alice = ecc.generate_key_pair()
    bob = ecc.generate_key_pair()
    carol = ecc.generate_key_pair()
    alice_secret = ecc.shared_key(bob.public_pem, alice.private_pem)
    bob_secret = ecc.shared_key(alice.public_pem, bob.private_pem)
    check("双方 ECDH 得到同一个 32 字节会话密钥",
          alice_secret == bob_secret and len(alice_secret) == 32)

    text = "信安工具箱 ECC 文字加解密，双方先协商再加密。\n第二行带 emoji 😀"
    cipher = ecc.encrypt_text(text, bob.public_pem, alice.private_pem)
    raw = base64.b64decode(cipher)
    check("密文是 16 字节整数倍的 Base64", bool(raw) and len(raw) % 16 == 0, len(raw))
    check("文字加解密往返",
          ecc.decrypt_text(cipher, alice.public_pem, bob.private_pem) == text)
    check("emoji 编码往返",
          ecc.decrypt_text(
              ecc.encrypt_text(text, bob.public_pem, alice.private_pem, encoding="emoji"),
              alice.public_pem, bob.private_pem, encoding="emoji") == text)

    protected = ecc.encrypt_private(alice.private_pem, "口令-42")
    check("带使用口令的私钥也能参与协商",
          ecc.decrypt_text(
              ecc.encrypt_text(text, bob.public_pem, protected, "口令-42"),
              alice.public_pem, bob.private_pem) == text)
    failed = False
    try:
        result = ecc.decrypt_text(cipher, alice.public_pem, carol.private_pem)
    except ValueError:
        failed = True
    else:
        failed = result != text
    check("第三方私钥解不开", failed)


def test_ecc_file():
    alice = ecc.generate_key_pair()
    bob = ecc.generate_key_pair()
    root = tempfile.mkdtemp(prefix="tss_ecc_file_")
    try:
        payload = bytes((i * 53 + 7) % 256 for i in range(4096))
        source = os.path.join(root, "sample.bin")
        with open(source, "wb") as stream:
            stream.write(payload)

        full = ecc.encrypt_target(source, bob.public_pem, alice.private_pem).results[0]
        with open(full.output, "rb") as stream:
            full_raw = stream.read()
        full_roundtrip = ecc.decrypt_target(full.output, alice.public_pem,
                                            bob.private_pem).results[0]
        with open(full_roundtrip.output, "rb") as stream:
            full_bytes = stream.read()
        check("ECC 文件整体加密再解密字节一致",
              full.ok and full_roundtrip.ok and full_bytes == payload,
              full.detail or full_roundtrip.detail)
        check("ECC 文件密文带 0| 前缀且与原文字节不同",
              full_raw.startswith(b"0|") and full_raw[2:] != payload, full_raw[:4])

        partial = ecc.encrypt_target(source, bob.public_pem, alice.private_pem,
                                     size_choice="10单位").results[0]
        with open(partial.output, "rb") as stream:
            partial_raw = stream.read()
        partial_roundtrip = ecc.decrypt_target(partial.output, alice.public_pem,
                                               bob.private_pem).results[0]
        with open(partial_roundtrip.output, "rb") as stream:
            partial_bytes = stream.read()
        check("ECC 部分加密参数生效",
              partial_raw.startswith(b"10|")
              and partial_raw[3:3 + 10 * 16] != payload[:160]
              and partial_raw[3 + 10 * 16:] == payload[160:]
              and partial_bytes == payload,
              (partial_raw[:4], len(partial_raw)))

        zebra = ecc.ZebraParams("0%", 1, 2, "90%")
        zebra_report = ecc.encrypt_target(source, bob.public_pem, alice.private_pem,
                                          size_choice=ecc.ZEBRA, zebra=zebra)
        layout = ecc.read_zebra_suffix(zebra_report.results[0].output)
        zebra_roundtrip = ecc.decrypt_target(zebra_report.results[0].output, alice.public_pem,
                                             bob.private_pem).results[0]
        with open(zebra_roundtrip.output, "rb") as stream:
            zebra_bytes = stream.read()
        check("ECC 斑马线参数与解密往返",
              layout == ecc.ZebraLayout(0, 112, 3462, 2, 410) and zebra_bytes == payload,
              layout)

        damaged = os.path.join(root, "damaged.bin")
        with open(damaged, "wb") as stream:
            stream.write(full_raw[:-1])
        damaged_report = ecc.decrypt_target(damaged, alice.public_pem, bob.private_pem)
        check("截断的密文会被判成失败",
              not damaged_report.results[0].ok
              and not os.path.isfile(damaged_report.results[0].output),
              damaged_report.results[0].detail)

        folder = os.path.join(root, "folder")
        os.makedirs(os.path.join(folder, "sub"))
        with open(os.path.join(folder, "a.txt"), "wb") as stream:
            stream.write(b"hello ecc file")
        with open(os.path.join(folder, "sub", "b.txt"), "wb") as stream:
            stream.write(b"should stay")
        folder_report = ecc.encrypt_target(folder, bob.public_pem, alice.private_pem,
                                           folder=True)
        names = [item.name for item in folder_report.results]
        encrypted_one = os.path.join(folder, ecc.FOLDER_ENCRYPTED, "a.txt")
        folder_decrypted = ecc.decrypt_target(
            os.path.join(folder, ecc.FOLDER_ENCRYPTED), alice.public_pem, bob.private_pem,
            folder=True)
        with open(folder_decrypted.results[0].output, "rb") as stream:
            folder_bytes = stream.read()
        check("ECC 文件夹模式只处理第一层",
              names == ["a.txt"] and os.path.isfile(encrypted_one)
              and not os.path.exists(os.path.join(folder, "sub", ecc.FOLDER_ENCRYPTED))
              and folder_bytes == b"hello ecc file",
              names)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_ecc_sign():
    alice = ecc.generate_key_pair()
    carol = ecc.generate_key_pair()
    root = tempfile.mkdtemp(prefix="tss_ecc_sign_")
    try:
        text = "信安工具箱 ECC 数字签名，摘要算法 SHA-384。"
        signature = ecc.sign_text(text, alice.private_pem)
        check("ECC 文字签名验签通过", ecc.verify_text(text, signature, alice.public_pem))
        check("ECC 签名是 Base64", bool(base64.b64decode(signature, validate=True)))
        check("篡改文字后验签失败",
              not ecc.verify_text(text + "改", signature, alice.public_pem))
        check("错误公钥验签失败",
              not ecc.verify_text(text, signature, carol.public_pem))
        check("ECC 文字签名忽略结尾换行",
              ecc.verify_text(text, ecc.sign_text(text + "\n\n", alice.private_pem),
                              alice.public_pem))
        protected = ecc.encrypt_private(alice.private_pem, "口令-42")
        check("带使用口令的私钥也能签名",
              ecc.verify_text(text, ecc.sign_text(text, protected, "口令-42"),
                              alice.public_pem))
        failed = False
        try:
            ecc.verify_text(text, "不是 base64", alice.public_pem)
        except ValueError:
            failed = True
        check("ECC 签名编码错误会报错", failed)

        source = os.path.join(root, "doc.bin")
        payload = bytes((i * 17 + 3) % 256 for i in range(9000))
        with open(source, "wb") as stream:
            stream.write(payload)
        signed = ecc.sign_file(source, alice.private_pem)
        check("ECC 文件签名写到 .sign 且内容一致",
              signed.path == source + ".sign"
              and os.path.isfile(signed.path)
              and ecc.read_signature(signed.path) == signed.signature)
        check("ECC 文件签名验签通过",
              ecc.verify_file(source, signed.signature, alice.public_pem))
        check("ECC 错误公钥验签文件失败",
              not ecc.verify_file(source, signed.signature, carol.public_pem))
        os.remove(signed.path)
        direct = ecc.signature_for_file(source, alice.private_pem)
        check("ECC 只计算文件签名时不写 .sign 且能验签",
              bool(direct) and not os.path.exists(source + ".sign")
              and ecc.verify_file(source, direct, alice.public_pem))
        with open(source, "ab") as stream:
            stream.write(b"tampered")
        check("ECC 文件被改动后验签失败",
              not ecc.verify_file(source, signed.signature, alice.public_pem))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_threshold():
    group = threshold.generate_dealer_key(3, 5)
    shares = group["shares"]
    public_key = group["group_public_key"]
    message = "信安工具箱 3-of-5 门限签名".encode("utf-8")

    signed = threshold.threshold_sign(message, shares[:3])
    check("门限 3-of-5 签名成功", signed.get("ok") is True, signed.get("error"))
    if signed.get("ok"):
        check("门限签名是 r+z 的 130 个十六进制字符",
              len(signed["signature"]) == 130 and signed["signature"] == signed["r"] + signed["z"],
              len(signed["signature"]))
        check("门限签名独立验签通过",
              threshold.threshold_verify(public_key, message, signed["signature"]) is True)
        check("换消息后门限验签失败",
              threshold.threshold_verify(public_key, b"other", signed["signature"]) is False)

    short = threshold.threshold_sign(message, shares[:2])
    check("t-1 份份额签名失败", short.get("ok") is False)
    check("失败原因说明需要 3 份",
          "3" in short.get("error", "") and ("至少" in short.get("error", "")
                                             or "差" in short.get("error", "")),
          short.get("error"))

    text = "门限文字加解密往返：中文、ASCII、emoji 🔐"
    package = threshold.threshold_encrypt(public_key, text)
    check("门限文字加密成功", package.get("ok") is True, package.get("error"))
    decoded = threshold.threshold_decrypt(
        threshold.package_from_text(threshold.package_to_text(package)), shares[:3])
    check("文字密文 Base64 往返并解密还原",
          decoded.get("ok") is True and decoded["plaintext"].decode("utf-8") == text,
          decoded.get("error"))

    emoji_code = threshold.package_to_text(package, "emoji")
    check("门限 emoji 密文不含 Base64 字符", not any(c in emoji_code for c in "ABCabc012+/="))
    emoji_decoded = threshold.threshold_decrypt(
        threshold.package_from_text(emoji_code, "emoji"), shares[:3])
    check("门限 emoji 密文往返并解密还原",
          emoji_decoded.get("ok") is True
          and emoji_decoded["plaintext"].decode("utf-8") == text,
          emoji_decoded.get("error"))

    data = bytes((i * 37 + 11) % 256 for i in range(150000))
    file_package = threshold.encrypt_data(public_key, data, chunk_size=65536)
    check("文件分包按 64 KiB 切成 3 块",
          file_package.get("ok") is True and len(file_package.get("chunks") or []) == 3,
          file_package.get("error") or len(file_package.get("chunks") or []))
    restored = threshold.decrypt_data(file_package, shares[:3])
    check("文件分包往返字节一致",
          restored.get("ok") is True and restored.get("data") == data, restored.get("error"))

    legacy_package = threshold.encrypt_data(public_key, data, chunk_size=65536)
    legacy_raw = threshold.package_to_bytes(dict(legacy_package, name="legacy.bin"))
    legacy_loaded = threshold.package_from_bytes(legacy_raw)
    legacy_restored = threshold.decrypt_data(legacy_loaded, shares[:3])
    check("门限完整文件仍是 version 1 且不含 mode/segments 新字段",
          legacy_package.get("version") == 1
          and "mode" not in legacy_package and "segments" not in legacy_package
          and "plain" not in legacy_package,
          legacy_package.get("version"))
    check("旧整文件 .tdec 的 JSON 数据包仍能读回并解密",
          legacy_raw.startswith(b"{")
          and legacy_loaded.get("name") == "legacy.bin"
          and legacy_restored.get("ok") is True
          and legacy_restored.get("data") == data,
          legacy_restored.get("error"))

    partial_data = bytes((i * 37 + 11) % 256 for i in range(4096))
    partial_package = threshold.encrypt_data(
        public_key, partial_data, chunk_size=64, size_choice="10单位")
    check("门限部分加密头部记录 version 2、mode、单位与范围",
          partial_package.get("version") == 2
          and partial_package.get("mode") == "prefix"
          and partial_package.get("units") == 10
          and partial_package.get("segments") == [[0, 10 * threshold.UNIT_BYTES]],
          {key: partial_package.get(key)
           for key in ("version", "mode", "units", "segments")})
    partial_restored = threshold.decrypt_data(partial_package, shares[:3])
    check("门限部分加密往返逐字节等于原文",
          partial_restored.get("ok") is True
          and partial_restored.get("data") == partial_data,
          partial_restored.get("error"))
    partial_raw = threshold.package_to_bytes(partial_package)
    check("门限部分加密密文以 TSSDEC2 开头并原样保留未加密后缀",
          partial_raw.startswith(threshold.FILE_MAGIC)
          and partial_raw.endswith(partial_data[10 * threshold.UNIT_BYTES:]),
          partial_raw[:16])
    partial_loaded = threshold.package_from_bytes(partial_raw)
    check("门限部分加密密文按头部还原并解密",
          partial_loaded.get("segments") == [[0, 10 * threshold.UNIT_BYTES]]
          and threshold.decrypt_data(partial_loaded, shares[:3]).get("data")
          == partial_data)
    partial_json = json.loads(json.dumps(partial_package, ensure_ascii=False))
    check("门限部分加密数据包可以 JSON 往返（未加密区间用 Base64 承载）",
          threshold.decrypt_data(partial_json, shares[:3]).get("data") == partial_data)

    custom_package = threshold.encrypt_data(
        public_key, partial_data, chunk_size=64,
        size_choice=threshold.CUSTOM_UNITS, custom_units=3)
    custom_raw = threshold.package_to_bytes(custom_package)
    check("门限其他长度：自定义 3 单位写进头部并往返一致",
          custom_package.get("units") == 3
          and custom_package.get("segments") == [[0, 3 * threshold.UNIT_BYTES]]
          and custom_raw.endswith(partial_data[3 * threshold.UNIT_BYTES:])
          and threshold.decrypt_data(
              threshold.package_from_bytes(custom_raw), shares[:3]).get("data")
          == partial_data,
          custom_package.get("segments"))

    zebra = threshold.ZebraParams("0%", 1, 2, "90%")
    zebra_package = threshold.encrypt_data(
        public_key, partial_data, chunk_size=64,
        size_choice=threshold.ZEBRA, zebra=zebra)
    zebra_restored = threshold.decrypt_data(zebra_package, shares[:3])
    check("门限斑马线头部记录参数、布局与范围",
          zebra_package.get("version") == 2
          and zebra_package.get("mode") == "zebra"
          and zebra_package.get("zebra")
          == {"begin": "0%", "width": 1, "number": 2, "end": "90%"}
          and zebra_package.get("layout") == [0, 112, 3462, 2, 410]
          and zebra_package.get("segments") == [[0, 112], [3574, 112]],
          {key: zebra_package.get(key)
           for key in ("version", "mode", "zebra", "layout")})
    check("门限斑马线往返逐字节等于原文",
          zebra_restored.get("ok") is True
          and zebra_restored.get("data") == partial_data,
          zebra_restored.get("error"))
    zebra_raw = threshold.package_to_bytes(zebra_package)
    check("门限斑马线密文里两段未加密明文仍是原文",
          partial_data[112:3574] in zebra_raw and partial_data[3686:] in zebra_raw
          and threshold.decrypt_data(
              threshold.package_from_bytes(zebra_raw), shares[:3]).get("data")
          == partial_data)
    tampered_package = json.loads(json.dumps(partial_package, ensure_ascii=False))
    tampered_ciphertext = bytearray.fromhex(
        tampered_package["chunks"][0]["ciphertext"])
    tampered_ciphertext[0] ^= 0x01
    tampered_package["chunks"][0]["ciphertext"] = tampered_ciphertext.hex()
    tampered_result = threshold.decrypt_data(tampered_package, shares[:3])
    check("门限部分加密改动密文块会被 AES-GCM 拒绝",
          tampered_result.get("ok") is False
          and "AES-GCM" in tampered_result.get("error", ""),
          tampered_result.get("error"))
    header_tampered = json.loads(json.dumps(zebra_package, ensure_ascii=False))
    header_tampered["size_choice"] = "10单位"
    header_result = threshold.decrypt_data(header_tampered, shares[:3])
    check("门限部分加密改动头部参数会被 AES-GCM 的 AAD 拒绝",
          header_result.get("ok") is False
          and "AES-GCM" in header_result.get("error", ""),
          header_result.get("error"))
    raised = False
    try:
        threshold.decrypt_data(
            dict(partial_package, segments=[[0, 4096]], units=10), shares[:3])
    except Exception:
        raised = True
    bad_header = threshold.decrypt_data(
        dict(partial_package, segments=[[0, 4096]], units=10), shares[:3])
    check("门限部分加密头部范围被改动后拒绝解密",
          not raised and bad_header.get("ok") is False,
          bad_header.get("error"))

    folder = tempfile.mkdtemp(prefix="tss_threshold_")
    try:
        paths = threshold.export_group(folder, group)
        check("导出 5 个 .tshare 份额文件",
              len(paths) == 5 and all(os.path.isfile(path) for path in paths),
              len(paths))
        loaded = threshold.load_shares(paths[:3])
        check("导入 3 份份额且编号正确", sorted(loaded) == [1, 2, 3], sorted(loaded))
        check("导入的份额自校验通过",
              all(threshold.verify_share(share) for share in loaded.values()))
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def test_threshold_sign_file():
    group = threshold.generate_dealer_key(3, 5)
    shares = group["shares"][:3]
    public_key = group["group_public_key"]
    root = tempfile.mkdtemp(prefix="tss_sign_file_")
    try:
        path = os.path.join(root, "big.bin")
        payload = bytes(range(256)) * (128 * 1024)
        with open(path, "wb") as stream:
            stream.write(payload)
        size = os.path.getsize(path)
        check("门限文件签名的测试文件大于 10 MiB", size > 10 * 1024 * 1024, size)
        check("文件摘要按 8 MiB 分块", threshold.DIGEST_CHUNK == 8 * 1024 * 1024,
              threshold.DIGEST_CHUNK)

        tracemalloc.start()
        digest = threshold.file_digest(path)
        _current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        check("文件摘要就是 hashlib.sha384 的 48 字节原始摘要",
              digest == hashlib.sha384(payload).digest() and len(digest) == 48, len(digest))
        check("大文件分块读取的峰值内存小于文件大小且不超过三个分块",
              peak < size and peak < 3 * threshold.DIGEST_CHUNK, (peak, size))

        signed = threshold.sign_file(path, shares)
        check("门限文件签名成功", signed.get("ok") is True, signed.get("error"))
        if signed.get("ok"):
            check("门限文件签名是 130 个十六进制字符", len(signed["signature"]) == 130,
                  len(signed["signature"]))
            check("签名结果附带摘要十六进制", signed.get("digest") == digest.hex())
            check("同一文件门限验签通过",
                  threshold.verify_file(public_key, path, signed["signature"]) is True)
            tampered = os.path.join(root, "tampered.bin")
            with open(path, "rb") as source, open(tampered, "wb") as target:
                target.write(source.read())
            with open(tampered, "r+b") as stream:
                stream.seek(size // 2)
                byte = stream.read(1)
                stream.seek(size // 2)
                stream.write(bytes([byte[0] ^ 0x01]))
            check("改一个字节后门限验签失败",
                  threshold.verify_file(public_key, tampered, signed["signature"]) is False)

            sign_path = threshold.signature_path(os.path.join(root, "big.bin"))
            check("文件签名的默认名是 <原文件名>.sign", sign_path.endswith("big.bin.sign"))
            threshold.save_signature(sign_path, signed["signature"])
            with open(sign_path, "rb") as stream:
                saved = stream.read()
            check("保存的 .sign 内容等于签名文本且没有多余换行",
                  saved == signed["signature"].encode("ascii"), saved[-4:])
            check("保存的 .sign 是 130 个十六进制字符",
                  len(saved) == 130 and saved.decode("ascii") == signed["signature"])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_threshold_zebra_ranges_and_signature_file():
    group = threshold.generate_dealer_key(3, 5)
    shares = group["shares"][:3]
    public_key = group["group_public_key"]
    params = threshold.ZebraParams("10%", 11, 31, "100%")

    def material(size):
        return bytes((i * 37 + 11) % 256 for i in range(size))

    def valid_segments(segments, size):
        previous = 0
        for item in segments:
            if not isinstance(item, list) or len(item) != 2:
                return False
            offset, length = item
            if (not isinstance(offset, int) or not isinstance(length, int)
                    or length <= 0 or offset < previous or offset + length > size):
                return False
            previous = offset + length
        return True

    expected = (
        ("小", 4096, [410, 3696, 0, 1, 0], [[410, 3686]]),
        ("中", 48000, [4800, 1232, 166, 31, 28], 31),
        ("大", 1048576, [104858, 1232, 30184, 31, 6], 31),
    )
    for label, size, layout, shape in expected:
        data = material(size)
        package = threshold.encrypt_data(
            public_key, data, chunk_size=8192,
            size_choice=threshold.ZEBRA, zebra=params)
        segments = package.get("segments") or []
        shape_ok = segments == shape if isinstance(shape, list) else len(segments) == shape
        check("%s文件 %d 字节：图一参数加密成功且范围合法不重叠" % (label, size),
              package.get("ok") is True and package.get("layout") == layout
              and valid_segments(segments, size) and shape_ok,
              package.get("error") or (package.get("layout"), segments[:3]))
        if package.get("ok") is not True:
            continue
        raw = threshold.package_to_bytes(package)
        loaded = threshold.package_from_bytes(raw)
        restored = threshold.decrypt_data(loaded, shares)
        gaps = threshold._gaps(size, segments)
        check("%s文件 %d 字节：斑马线 .tdec 往返逐字节还原且未加密区间保持原文" % (label, size),
              restored.get("ok") is True and restored.get("data") == data
              and loaded.get("segments") == segments
              and all(data[offset:offset + length] in raw for offset, length in gaps),
              restored.get("error") or (loaded.get("segments"), len(gaps)))
    check("小文件放不下 31 根 1232 字节黑线时压成一根 3696 字节黑线并裁到文件末尾",
          threshold.encrypt_data(
              public_key, material(4096), chunk_size=8192,
              size_choice=threshold.ZEBRA, zebra=params).get("segments")
          == [[410, 3686]])

    eof_data = material(4096)
    eof_package = threshold.encrypt_data(
        public_key, eof_data, chunk_size=512, size_choice=threshold.ZEBRA,
        zebra=threshold.ZebraParams("0%", 1, 2, "100%"))
    check("边界：最后一根黑线恰好结束在文件末尾",
          eof_package.get("ok") is True
          and eof_package.get("layout") == [0, 112, 3872, 2, 0]
          and eof_package.get("segments") == [[0, 112], [3984, 112]]
          and eof_package["segments"][-1][0] + eof_package["segments"][-1][1] == 4096,
          eof_package.get("error") or eof_package.get("segments"))
    eof_restored = threshold.decrypt_data(
        threshold.package_from_bytes(threshold.package_to_bytes(eof_package)), shares)
    check("边界：末尾黑线贴住 EOF 时仍逐字节还原",
          eof_restored.get("ok") is True and eof_restored.get("data") == eof_data,
          eof_restored.get("error"))

    clipped_data = material(4096)
    clipped_package = threshold.encrypt_data(
        public_key, clipped_data, chunk_size=512, size_choice=threshold.ZEBRA,
        zebra=threshold.ZebraParams("0%", 1, 1, "1%"))
    clipped_raw = b""
    if clipped_package.get("ok") is True:
        clipped_raw = threshold.package_to_bytes(clipped_package)
    clipped_restored = threshold.decrypt_data(
        threshold.package_from_bytes(clipped_raw), shares) if clipped_raw else {}
    check("边界：单黑线放不下时按原版向上取整到 112 字节，不裁到请求的 1% 末尾（41 字节）",
          clipped_package.get("ok") is True
          and clipped_package.get("segments") == [[0, 112]]
          and clipped_package.get("layout") == [0, 112, 0, 1, 3984]
          and clipped_raw.endswith(clipped_data[112:]),
          clipped_package.get("error") or (clipped_package.get("layout"),
                                            clipped_package.get("segments")))
    check("边界：回退黑线按原版取整到 112 字节后仍逐字节还原",
          clipped_restored.get("ok") is True and clipped_restored.get("data") == clipped_data,
          clipped_restored.get("error"))

    tiny_data = material(20)
    tiny_package = threshold.encrypt_data(
        public_key, tiny_data, chunk_size=4, size_choice=threshold.ZEBRA,
        zebra=threshold.ZebraParams("10%", 1, 1, "100%"))
    tiny_restored = threshold.decrypt_data(
        threshold.package_from_bytes(threshold.package_to_bytes(tiny_package)), shares)
    check("边界：20 字节极小文件从 10% 起的 112 字节回退黑线裁到 18 字节并往返一致",
          tiny_package.get("ok") is True
          and tiny_package.get("layout") == [2, 112, 0, 1, 0]
          and tiny_package.get("segments") == [[2, 18]]
          and tiny_restored.get("ok") is True and tiny_restored.get("data") == tiny_data,
          tiny_package.get("error") or tiny_restored.get("error"))

    missing = threshold.encrypt_data(
        public_key, material(4096), size_choice=threshold.ZEBRA, zebra=None)
    check("斑马线缺少参数时给出说明而不是越界打包",
          missing.get("ok") is False and "斑马线加密法需要" in missing.get("error", ""),
          missing.get("error"))
    empty = threshold.encrypt_data(
        public_key, b"", size_choice=threshold.ZEBRA, zebra=params)
    check("空文件做斑马线加密时明确说明不支持",
          empty.get("ok") is False and "空文件" in empty.get("error", ""),
          empty.get("error"))
    same = threshold.encrypt_data(
        public_key, material(4096), size_choice=threshold.ZEBRA,
        zebra=threshold.ZebraParams("50%", 1, 1, "50%"))
    check("起始与末尾位置相同导致没有加密区间时给出说明",
          same.get("ok") is False and "没有可加密的空间" in same.get("error", ""),
          same.get("error"))
    outside = threshold.encrypt_data(
        public_key, material(4096), size_choice=threshold.ZEBRA,
        zebra=threshold.ZebraParams("0%", 1, 1, "120%"))
    check("百分比位置超出 0~100 时给出说明",
          outside.get("ok") is False and "0 到 100" in outside.get("error", ""),
          outside.get("error"))
    zero_width = threshold.encrypt_data(
        public_key, material(4096), size_choice=threshold.ZEBRA,
        zebra=threshold.ZebraParams("0%", 0, 1, "100%"))
    check("黑线宽度为 0 时给出说明",
          zero_width.get("ok") is False and "至少为 1" in zero_width.get("error", ""),
          zero_width.get("error"))

    sign_message = b"threshold .sign read"
    signed = threshold.threshold_sign(sign_message, shares)
    signature = signed["signature"]
    root = tempfile.mkdtemp(prefix="tss_zebra_sign_")
    try:
        plain_path = os.path.join(root, "plain.sign")
        threshold.save_signature(plain_path, signature)
        check("threshold.read_signature 读回保存的 .sign 与原签名一致",
              threshold.read_signature(plain_path) == signature)
        padded_path = os.path.join(root, "padded.sign")
        with open(padded_path, "w", encoding="utf-8-sig", newline="") as stream:
            stream.write("\r\n  " + signature.upper() + " \t\r\n\n")
        padded = threshold.read_signature(padded_path)
        check(".sign 允许首尾换行、空白与 BOM，规范化后验签通过",
              padded == signature
              and threshold.threshold_verify(public_key, sign_message, padded) is True)
        bad_cases = (
            ("short.sign", "ab" * 64, "130"),
            ("nonhex.sign", "zz" * 65, "非十六进制"),
            ("empty.sign", " \r\n\t", "130"),
            ("binary.sign", b"\xff\xfe\x00", "UTF-8"),
        )
        bad_results = []
        for name, content, expected_word in bad_cases:
            bad_path = os.path.join(root, name)
            if isinstance(content, bytes):
                with open(bad_path, "wb") as stream:
                    stream.write(content)
            else:
                with open(bad_path, "w", encoding="utf-8", newline="") as stream:
                    stream.write(content)
            try:
                threshold.read_signature(bad_path)
                bad_results.append((name, "没有拒绝"))
            except ValueError as exc:
                bad_results.append((name, str(exc)))
                if expected_word not in str(exc):
                    bad_results.append((name, "原因没提到 " + expected_word))
        check("非法 .sign 内容（长度、非十六进制、空白、非文本）被拒绝并说明原因",
              len(bad_results) == len(bad_cases)
              and all(isinstance(item[1], str) and "没有拒绝" not in item[1]
                      and "原因没提到" not in item[1] for item in bad_results),
              bad_results)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_stego():
    import cv2
    import numpy as np

    root = tempfile.mkdtemp(prefix="tss_stego_")
    try:
        secret = np.zeros((60, 80, 3), np.uint8)
        secret[:, :40] = (20, 60, 200)
        secret[:, 40:] = (200, 80, 20)
        secret_path = os.path.join(root, "secret.png")
        cv2.imwrite(secret_path, secret)

        carrier = np.zeros((180, 240, 3), np.uint8)
        for row in range(180):
            carrier[row, :] = (row % 256, 128, 255 - row % 256)
        carrier_path = os.path.join(root, "carrier.png")
        cv2.imwrite(carrier_path, carrier)

        nearest = stego.embed_nearest(secret_path, carrier_path)
        check("最近邻隐藏写出文件", os.path.isfile(nearest.output))
        revealed = stego.extract_nearest(nearest.output, 80, 60)
        restored = cv2.imread(str(revealed))
        check("最近邻提取尺寸一致", restored.shape == secret.shape, restored.shape)
        difference = float(np.abs(restored.astype(np.int16) - secret.astype(np.int16)).mean())
        check("最近邻提取像素一致", difference < 1.0, difference)
        check("最近邻密码往返",
              stego.parse_nearest_password(stego.nearest_password(80, 60)) == (80, 60))

        zip_path = os.path.join(root, "payload.zip")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("hello.txt", "hidden zip payload")
            archive.writestr("folder/data.bin", bytes(range(64)))
        hidden = stego.hide_zip(carrier_path, zip_path)
        check("隐藏 zip 后文件仍是图片", cv2.imread(str(hidden.output)) is not None)
        extracted = stego.extract_zip(hidden.output)
        with open(extracted, "rb") as left, open(zip_path, "rb") as right:
            check("图片隐藏 zip 提取字节一致", left.read() == right.read(), extracted)

        text = "信安工具箱盲水印"
        watermark = stego.embed_watermark_text(carrier_path, text)
        check("盲水印写出文件", os.path.isfile(watermark.output))
        decoded = stego.extract_watermark_text(watermark.output, watermark.bit_length)
        check("盲水印文字往返", decoded == text, repr(decoded))
        check("盲水印位数就是 UTF-8 字节数乘 8",
              watermark.bit_length == len(text.encode("utf-8")) * 8, watermark.bit_length)

        pattern = np.zeros((20, 20, 3), np.uint8)
        pattern[4:16, 4:16] = 255
        pattern[2:6, 2:6] = 128
        pattern_path = os.path.join(root, "mark.png")
        cv2.imwrite(pattern_path, pattern)
        image_mark = stego.embed_watermark_image(carrier_path, pattern_path)
        check("图片盲水印写出文件", os.path.isfile(image_mark.output))
        check("图片盲水印密码是 高*宽", image_mark.password == "20*20", image_mark.password)
        check("图片盲水印位数就是像素数", image_mark.bit_length == 20 * 20,
              image_mark.bit_length)
        extracted_mark = stego.extract_watermark_image(image_mark.output, 20, 20)
        restored_mark = cv2.imread(str(extracted_mark), cv2.IMREAD_GRAYSCALE)
        source_mark = cv2.imread(pattern_path, cv2.IMREAD_GRAYSCALE) > 128
        check("图片盲水印提取尺寸一致", restored_mark.shape == (20, 20), restored_mark.shape)
        check("图片盲水印黑白图案往返",
              np.array_equal(restored_mark > 128, source_mark),
              int(((restored_mark > 128) != source_mark).sum()))
        check("图片盲水印密码往返",
              stego.parse_watermark_password(image_mark.password) == (20, 20))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_imaging():
    import cv2
    import numpy as np

    hsv_image = np.zeros((2, 2, 3), np.uint8)
    hsv_image[0, 0] = (0, 0, 255)      # 红
    hsv_image[0, 1] = (0, 255, 0)      # 绿
    hsv_image[1, 0] = (255, 0, 0)      # 蓝
    hsv_image[1, 1] = (255, 255, 255)  # 白
    expected = {
        (0, 0): (0, 255, 255),
        (1, 0): (60, 255, 255),
        (0, 1): (120, 255, 255),
        (1, 1): (0, 0, 255),
    }
    samples = {point: imaging.sample_hsv(hsv_image, *point) for point in expected}
    check("HSV 取色与 cv2.cvtColor 一致", samples == expected, samples)

    collected = imaging.HsvRange()
    collected.add(*samples[(0, 0)])
    collected.add(*samples[(1, 0)])
    check("HSV 采集范围文本", collected.text() == "0,255,255~60,255,255", collected.text())
    discarded = imaging.HsvRange()
    discarded.add(120, 10, 50)
    check("HSV 三个轴都分开时判为不重合",
          imaging.hsv_ranges_disjoint(collected, discarded))
    check("空范围不给出重合结论", imaging.hsv_relation_text(collected, imaging.HsvRange()) == "")
    same = imaging.HsvRange()
    same.add(30, 100, 200)
    check("同一个点不算区间不重合", not imaging.hsv_ranges_disjoint(same, same))
    small = np.zeros((40, 50, 3), np.uint8)
    big = np.zeros((1200, 600, 3), np.uint8)
    check("HSV 取色不放大原图", imaging.fit_picture(small).shape == small.shape)
    check("HSV 取色把超过 900 的图缩小",
          max(imaging.fit_picture(big).shape[:2]) == 900, imaging.fit_picture(big).shape)

    root = tempfile.mkdtemp(prefix="tss_imaging_")
    try:
        rows, cols = 60, 80
        outer = np.zeros((rows, cols, 3), np.uint8)
        inner = np.zeros((rows, cols, 3), np.uint8)
        for y in range(rows):
            outer[y, :] = 160 + y * 95 // (rows - 1)
            inner[y, :] = y * 100 // (rows - 1)

        composite = imaging.compose_two_faces(outer, inner, (255, 255, 255), (0, 0, 0))
        expected_shape = imaging.resize_pic(outer).shape[:2]
        check("幻影坦克输出四通道且尺寸按 900 缩放",
              composite.ndim == 3 and composite.shape[2] == 4
              and composite.shape[:2] == expected_shape, composite.shape)
        height, width = composite.shape[:2]
        outer_big = cv2.resize(outer, (width, height), interpolation=cv2.INTER_LINEAR)
        inner_big = cv2.resize(inner, (width, height), interpolation=cv2.INTER_LINEAR)
        on_white = imaging.render_on_background(composite, (255, 255, 255))
        on_black = imaging.render_on_background(composite, (0, 0, 0))
        white_error = float(np.abs(on_white.astype(np.int16) - outer_big.astype(np.int16)).mean())
        black_error = float(np.abs(on_black.astype(np.int16) - inner_big.astype(np.int16)).mean())
        check("幻影坦克铺回表图背景色还原表图", white_error < 1.0, white_error)
        check("幻影坦克铺回里图背景色还原里图", black_error < 2.5, black_error)

        composite_path = os.path.join(root, "two_faces.png")
        imaging.write_image(composite_path, composite)
        loaded = imaging.read_image(composite_path, keep_alpha=True)
        check("幻影坦克 PNG 存盘后保留透明通道",
              loaded.shape == composite.shape
              and int(np.abs(loaded.astype(np.int16) - composite.astype(np.int16)).max()) <= 1,
              loaded.shape)

        outer_bright = np.zeros((rows, cols, 3), np.uint8)
        inner_bright = np.zeros((rows, cols, 3), np.uint8)
        outer_bright[:, :, :] = np.linspace(0, 255, cols, dtype=np.uint8)[None, :, None]
        inner_bright[:, :, :] = np.linspace(0, 255, rows, dtype=np.uint8)[:, None, None]
        expected_outer = cv2.resize(outer_bright, (cols, rows), interpolation=cv2.INTER_LINEAR)
        expected_inner = cv2.resize(inner_bright, (cols, rows), interpolation=cv2.INTER_LINEAR)
        for mode, strength in (("improve", "强"), ("reduce", "弱")):
            mixed = imaging.compose_brightness(outer_bright, inner_bright, mode, strength)
            restored_outer, restored_inner, mask = imaging.restore_brightness(mixed, mode, strength)
            outer_error = float(np.abs(restored_outer[mask].astype(np.int16)
                                       - expected_outer[mask].astype(np.int16)).mean())
            inner_error = float(np.abs(restored_inner[~mask].astype(np.int16)
                                       - expected_inner[~mask].astype(np.int16)).mean())
            check("光棱坦克还原表图（%s/%s）" % (mode, strength), outer_error < 4.0, outer_error)
            check("光棱坦克还原里图（%s/%s）" % (mode, strength), inner_error < 4.0, inner_error)

        qr_rows = (
            "1111111000000010001111111",
            "1000001001001000101000001",
            "1011101001101011001011101",
            "1011101000100100101011101",
            "1011101000111000001011101",
            "1000001011111001101000001",
            "1111111010101010101111111",
            "0000000000000101100000000",
            "1001011010110010110100000",
            "1100110001011101100011111",
            "1011101001010111000001101",
            "1111010000010100101011000",
            "1000001011010011011100100",
            "0010100110110111100110001",
            "1010101010110110001001100",
            "0110100010110001011101000",
            "1101111111001100111110110",
            "0000000011101111100011110",
            "1111111001011010101011111",
            "1000001010001010100011010",
            "1011101001100001111110110",
            "1011101010010011111100110",
            "1011101001100001101010001",
            "1000001001000011000010001",
            "1111111010101000101100101",
        )
        module, border = 10, 4
        side = (len(qr_rows) + 2 * border) * module
        qr_picture = np.full((side, side), 255, np.uint8)
        for y, line in enumerate(qr_rows):
            for x, char in enumerate(line):
                if char == "1":
                    qr_picture[(y + border) * module:(y + border + 1) * module,
                               (x + border) * module:(x + border + 1) * module] = 0
        qr_image = cv2.cvtColor(qr_picture, cv2.COLOR_GRAY2BGR)
        payload = "XINAN-TOOLBOX-QR"
        direct, _, _ = cv2.QRCodeDetector().detectAndDecode(qr_image)
        check("测试用二维码能被 cv2.QRCodeDetector 读出", direct == payload, direct)

        carrier = np.zeros((300, 400, 3), np.uint8)
        for y in range(300):
            carrier[y, :] = (90 + y // 5, 120, 140)

        hidden = imaging.compose_hidden_qr(qr_image, carrier, scale=0.5, contrast=0.05)
        hidden_path = os.path.join(root, "hidden_qr.png")
        imaging.write_image(hidden_path, hidden)
        decoded, points, _ = cv2.QRCodeDetector().detectAndDecode(
            imaging.read_image(hidden_path))
        check("二维码藏进载体后仍能被 cv2.QRCodeDetector 识别", decoded == payload, decoded)
        check("藏入后的载体与原始载体不同",
              not np.array_equal(hidden, imaging.resize_pic(carrier)))

        invisible = imaging.compose_invisible_qr(qr_image, carrier, None, None,
                                                 scale=0.5, background="白色",
                                                 transparency=60)
        check("透明通道隐藏输出四通道且 alpha 不全不透明",
              invisible.ndim == 3 and invisible.shape[2] == 4
              and int(invisible[:, :, 3].min()) < 255, invisible.shape)
        invisible_path = os.path.join(root, "invisible_qr.png")
        imaging.write_image(invisible_path, invisible)
        invisible_loaded = imaging.read_image(invisible_path, keep_alpha=True)
        hidden_on_white = imaging.render_on_background(invisible_loaded, (255, 255, 255))
        white_decode, _, _ = cv2.QRCodeDetector().detectAndDecode(hidden_on_white)
        check("透明通道隐藏后在设定的白色背景下识别不出",
              white_decode != payload, white_decode)
        revealed_on_black = imaging.render_on_background(invisible_loaded, (0, 0, 0))
        black_decode, _, _ = cv2.QRCodeDetector().detectAndDecode(revealed_on_black)
        check("透明通道隐藏后换成黑色背景能识别出二维码",
              black_decode == payload, black_decode)

        perspective = imaging.inverse_perspective(qr_image, 70, 35, "上方", False)
        check("逆透视输出三通道图像并给出观察点",
              perspective.image.ndim == 3 and perspective.image.shape[2] == 3
              and perspective.image.size > 0 and 0 < perspective.angle <= 90
              and perspective.true_width > 0, (perspective.angle, perspective.true_width))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_reedsolomon():
    text = "RS 纠错：这段文字会加一层纠错码。"
    for encoding in ("utf-8", "gbk"):
        encoded, nsym = reedsolomon.encode_text(text, encoding, 20)
        check("RS 文字往返（%s）" % encoding,
              reedsolomon.decode_text(encoded, encoding, nsym) == text)
        check("RS 文字结果比原文长（%s）" % encoding, len(encoded) > len(text))

    encoded, nsym = reedsolomon.encode_text("5L2g5aW9", "base64", 20)
    check("RS base64 模式往返",
          reedsolomon.decode_text(encoded, "base64", nsym) == "5L2g5aW9")

    check("文件纠错比例 10% 得到 12 字节", reedsolomon.length_for_file(10) == 12)
    check("文件纠错比例 100% 得到 128 字节", reedsolomon.length_for_file(100) == 128)

    try:
        import reedsolo as reference
    except ImportError:
        reference = None
    if reference is not None:
        data = bytes(range(60))
        check("RS 编码与 reedsolo 逐字节一致",
              reedsolomon.encode(data, 12) == bytes(reference.RSCodec(12).encode(data)))

    payload = b"reedsolo payload 0123456789"
    nsym = 10
    codeword = bytearray(reedsolomon.encode(payload, nsym))
    for position in (0, 7, len(codeword) - 1):
        codeword[position] ^= 0x5A
    check("RS 纠正 3 个错误字节", reedsolomon.decode(bytes(codeword), nsym) == payload)

    too_bad = bytearray(reedsolomon.encode(payload, nsym))
    for position in range(8):
        too_bad[position] ^= 0xFF
    try:
        reedsolomon.decode(bytes(too_bad), nsym)
        raised = False
    except reedsolomon.ReedSolomonError:
        raised = True
    check("RS 错误过多时拒绝解码", raised)

    root = tempfile.mkdtemp(prefix="rs_logic_")
    try:
        data = bytes((i * 37 + 11) % 256 for i in range(300))
        source = os.path.join(root, "sample.bin")
        with open(source, "wb") as stream:
            stream.write(data)
        report = reedsolomon.add_file_parity(source, percent=10)
        check("RS 文件按 64 字节分块", (report.blocks, report.nsym) == (5, 12))
        check("RS 文件大小 = 原文 + 纠错码",
              os.path.getsize(report.output) == len(data) + report.blocks * report.nsym)
        check("RS 文件名可解析出 a x b",
              reedsolomon.parse_code_length(report.output) == (5, 12))

        with open(report.output, "rb") as stream:
            damaged = bytearray(stream.read())
        for position in (0, 10, 63, 64, len(data) - 1):
            damaged[position] ^= 0x5A
        broken = os.path.join(root, "broken.bin")
        with open(broken, "wb") as stream:
            stream.write(damaged)
        repaired = reedsolomon.repair_file(broken, blocks=report.blocks, nsym=report.nsym)
        with open(repaired.output, "rb") as stream:
            fixed = stream.read()
        check("RS 文件损坏 5 个字节后仍能还原", fixed == data)
        with open(broken, "rb") as stream:
            still = stream.read()
        check("RS 纠错不修改输入文件", still == bytes(damaged))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_anticensor():
    text = "你好世界，这是一段需要打散的文字abc123"
    for kind in ("mix", "zero", "half"):
        inserted = anticensor.insert_special(text, 2, 3, kind)
        check("特殊字符往返（%s）" % kind, anticensor.remove_special(inserted) == text)
        check("特殊字符确实插入（%s）" % kind, anticensor.count_special(inserted) > 0)

    original = "一丁七三上下中天"
    replaced, count = anticensor.replace_near_form(original, 0.9)
    check("近形字替换发生", count > 0 and replaced != original, (replaced, count))
    check("近形字替换后能还原", anticensor.restore_near_form(replaced) == original, replaced)

    protected = anticensor.replace_near_form(original, 0.9, protect="一天")[0]
    check("保护字不替换", protected.startswith("一") and "天" in protected, protected)

    ascii_replaced, ascii_count = anticensor.replace_near_form("A1", 0.5, skip_ascii=False)
    check("ASCII 近形字替换与还原",
          ascii_count == 2 and anticensor.restore_near_form(ascii_replaced, skip_ascii=False) == "A1",
          (ascii_replaced, ascii_count))
    check("默认跳过 ASCII", anticensor.replace_near_form("A1", 0.9)[1] == 0)
    check("普通全角标点不会被还原改动",
          anticensor.restore_near_form("你好，世界") == "你好，世界")


def test_vertical():
    text = "信息安全工具箱纵向排列测试"
    for per_line in (1, 3, 5, 20):
        arranged = anticensor.arrange_vertical(text, per_line)
        check("纵向排列往返（每行 %d 字）" % per_line,
              anticensor.restore_vertical(arranged, per_line, length=len(text)) == text)

    rtl = anticensor.arrange_vertical(text, 4, True, "I")
    check("从右往左排列能还原",
          anticensor.restore_vertical(rtl, 4, True, "I", len(text)) == text)

    ascii_text = "abc123XYZ"
    arranged = anticensor.arrange_vertical(ascii_text, 4)
    check("英文数字补空格后能还原",
          anticensor.restore_vertical(arranged, 4, length=len(ascii_text)) == ascii_text)

    try:
        anticensor.arrange_vertical(text, 0)
        raised = False
    except ValueError:
        raised = True
    check("每行字数必须为正整数", raised)

    try:
        anticensor.restore_vertical(arranged, 4, separator=" ")
        raised = False
    except ValueError:
        raised = True
    check("空格分隔符拒绝还原", raised)


def test_ckks():
    """缺失 TenSEAL 的报错路径先跑；真装了 TenSEAL 才做加解密与同态运算。"""
    saved_tenseal, saved_error = ckks._tenseal, ckks._import_error
    ckks._tenseal = None
    ckks._import_error = ImportError("模拟：没有安装 tenseal")
    try:
        try:
            ckks.generate_keys(30)
            raised = False
        except ckks.TenSEALUnavailable as exc:
            raised = "TenSEAL" in str(exc) and "pip install tenseal" in str(exc)
    finally:
        ckks._tenseal, ckks._import_error = saved_tenseal, saved_error
    check("TenSEAL 缺失时给出中文安装提示", raised)

    try:
        import tenseal  # noqa: F401 - 只是为了判断本机有没有装
    except ImportError:
        print("SKIP  TenSEAL 未安装，跳过 CKKS 用例。%s" % ckks.INSTALL_HINT)
        return

    root = tempfile.mkdtemp(prefix="tss_ckks_")
    try:
        keys = ckks.generate_keys(30)
        check("生成对称密钥、公钥、私钥三种内容",
              keys.scale_bits == 30
              and keys.symmetric.startswith(b"-----BEGIN CKKS KEY-----")
              and keys.symmetric.rstrip().endswith(b"-----END CKKS KEY-----")
              and keys.public.startswith(b"-----BEGIN CKKS PUBLIC KEY-----")
              and keys.public.rstrip().endswith(b"-----END CKKS PUBLIC KEY-----")
              and keys.private.startswith(b"-----BEGIN CKKS PRIVATE KEY-----")
              and keys.private.rstrip().endswith(b"-----END CKKS PRIVATE KEY-----"))
        check("默认文件名与原版一致",
              os.path.basename(ckks.default_symmetric_path(30)) == "CKKS_key_30.he"
              and os.path.basename(ckks.default_public_path(30))
              == "CKKS_public_key_30.hepk"
              and os.path.basename(ckks.default_private_path(30))
              == "CKKS_private_key_30.hesk")

        symmetric_path = os.path.join(root, "CKKS_key_30.he")
        public_path = os.path.join(root, "CKKS_public_key_30.hepk")
        private_path = os.path.join(root, "CKKS_private_key_30.hesk")
        ckks.save_key(symmetric_path, keys.symmetric)
        ckks.save_key(public_path, keys.public)
        ckks.save_key(private_path, keys.private)
        check("密钥保存后原样读回",
              ckks.read_key(symmetric_path) == keys.symmetric
              and ckks.read_key(public_path) == keys.public
              and ckks.read_key(private_path) == keys.private)

        symmetric = ckks.load_symmetric_context(ckks.read_key(symmetric_path))
        public = ckks.load_public_context(ckks.read_key(public_path))
        secret_context, secret_key = ckks.load_private_context(ckks.read_key(private_path))
        check("公钥上下文里没有私钥", not public.has_secret_key())
        check("私钥上下文里能取到私钥", secret_context.has_secret_key())

        text = "信安工具箱 CKKS 同态加密 🔐"
        vector = ckks.text_to_vector(text)
        check("文字转成 [-16, 16] 的整数向量",
              bool(vector) and all(-16 <= value <= 16 for value in vector))
        check("向量还原文字", ckks.vector_to_text(vector) == text)

        payload = ckks.encrypt_vector(vector, symmetric)
        check("密文是原版的 Base85 文本",
              bool(payload) and all(32 < byte < 127 for byte in payload)
              and base64.b85encode(base64.b85decode(payload)) == payload, payload[:16])
        check("加密后解密还原文字",
              ckks.vector_to_text(ckks.round_vector(
                  ckks.decrypt_vector(payload, symmetric))) == text)

        first = ckks.encrypt_vector([1, 2, 3, 4], symmetric)
        second = ckks.encrypt_vector([10, 20, 30, 40], symmetric)
        check("密文相加后解密等于明文相加",
              ckks.round_vector(ckks.decrypt_vector(
                  ckks.add(first, second, symmetric), symmetric)) == [11, 22, 33, 44])
        check("密文相减后解密等于明文相减",
              ckks.round_vector(ckks.decrypt_vector(
                  ckks.subtract(second, first, symmetric), symmetric)) == [9, 18, 27, 36])
        check("密文乘标量后解密等于明文乘标量",
              ckks.round_vector(ckks.decrypt_vector(
                  ckks.multiply(first, 2, symmetric), symmetric)) == [2, 4, 6, 8])
        check("密文点积后解密等于明文点积",
              ckks.round_vector(ckks.decrypt_vector(
                  ckks.dot(first, [1, 1, 1, 1], symmetric), symmetric)) == [10])
        check("密文乘矩阵后解密等于明文乘矩阵",
              ckks.round_vector(ckks.decrypt_vector(
                  ckks.matmul(first, [[1, 0], [0, 1], [1, 1], [2, 0]], symmetric),
                  symmetric)) == [12, 5])

        total = ckks.add(first, second, symmetric)
        cipher_path = os.path.join(root, "HE(V1)_plus_HE(V2).txt")
        ckks.save_key(cipher_path, total)
        check("密文文件读回后仍能解密",
              ckks.round_vector(ckks.decrypt_vector(
                  ckks.read_key(cipher_path), symmetric)) == [11, 22, 33, 44])

        public_cipher = ckks.encrypt_vector([5, 6, 7], public)
        check("公钥加密、私钥解密还原",
              ckks.round_vector(ckks.decrypt_vector(
                  public_cipher, secret_context, secret_key)) == [5, 6, 7])
        check("密文相加在非对称方式下也能解",
              ckks.round_vector(ckks.decrypt_vector(
                  ckks.add(public_cipher, public_cipher, public),
                  secret_context, secret_key)) == [10, 12, 14])

        encrypted_key = ckks.encrypt_private_key(keys.private, "口令-42")
        check("带口令私钥是原版的 Encrypted: 格式",
              encrypted_key.startswith(b"-----BEGIN CKKS PRIVATE KEY-----\nEncrypted:")
              and encrypted_key.rstrip().endswith(b"-----END CKKS PRIVATE KEY-----"))
        check("口令加解密往返",
              ckks.decrypt_private_key(encrypted_key, "口令-42") == keys.private)
        encrypted_context, encrypted_secret = ckks.load_private_context(encrypted_key, "口令-42")
        check("带口令私钥能解密密文",
              ckks.round_vector(ckks.decrypt_vector(
                  total, encrypted_context, encrypted_secret)) == [11, 22, 33, 44])
        failed = False
        try:
            ckks.decrypt_private_key(encrypted_key, "错误口令")
        except ValueError:
            failed = True
        check("错误口令解不开", failed)

        failed = False
        try:
            ckks.load_symmetric_context(keys.public)
        except ValueError:
            failed = True
        check("拿公钥当对称密钥会报错", failed)

        failed = False
        try:
            ckks.parse_plain_vector("不是向量")
        except ValueError:
            failed = True
        check("向量格式错误会报错", failed)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_video():
    """视频 logo 振动法：先用帧序列走一遍完整往返，再用临时 mp4 跑真实读写。"""
    import numpy as np

    raw = "视频隐写：你好 hello".encode("utf-8")
    payload = video.encode_bytes(raw)
    check("视频：文字编成 base64", payload == base64.b64encode(raw).decode("ascii"), payload)
    check("视频：base64 还原成文字", video.decode_payload(payload) == raw.decode("utf-8"),
          video.decode_payload(payload))
    check("视频：容量公式与原版一致（前 36 帧标定，每字符 2 帧）",
          video.capacity(60) == 12 and video.capacity(36) == 0 and video.capacity(35) == 0)
    check("视频：按字节数预估 base64 长度",
          video.payload_chars_for_bytes(600) == 800 and video.payload_chars_for_bytes(1) == 4)

    schedule = video.build_schedule("aGVsbG8=", 2)
    check("视频：位移序列是 36 帧标定 + 每字符 2 帧", len(schedule) == 36 + 2 * 8, len(schedule))
    check("视频：前 9 帧就是 9 个方位",
          schedule[:9] == [(dx * 2, dy * 2) for dx, dy in video.CALIBRATION_DIRECTIONS])
    check("视频：标定循环 4 次", schedule[9] == schedule[0] and schedule[27] == schedule[0])

    raised = False
    try:
        video.build_schedule("aGVsbG8=", 0)
    except video.VideoError:
        raised = True
    check("视频：振幅为 0 时明确报错", raised)

    raised = False
    try:
        video.build_schedule("中文", 2)
    except video.VideoError:
        raised = True
    check("视频：非 base64 字符明确报错", raised)

    if video.cv2 is None:
        print("SKIP  视频隐写帧序列：%s" % video.OPENCV_HINT)
        return

    cv = video.cv2
    logo = np.full((24, 24, 3), 255, np.uint8)
    cv.rectangle(logo, (6, 5), (18, 19), (30, 30, 200), -1)
    foreground, mask = video.process_logo(logo, 1.0, video.MODE_THRESHOLD, 230)
    check("视频：背景阈值把浅色背景抠掉，深色主体保留",
          int(mask[0, 0]) == 255 and int(mask[12, 12]) == 0
          and int(foreground[0, 0].sum()) == 0 and int(foreground[12, 12].sum()) > 0)

    height, width = 240, 320
    yy, xx = np.mgrid[0:height, 0:width]
    background = np.dstack([
        (xx * 255 // width).astype(np.uint8),
        (yy * 255 // height).astype(np.uint8),
        np.full((height, width), 90, np.uint8),
    ])
    center = (160, 120)

    def frame_roundtrip(content, amplitude=2, zoom=1.0, mode=video.MODE_THRESHOLD):
        fg, logo_mask = video.process_logo(logo, zoom, mode, 230)
        logo_height, logo_width = fg.shape[:2]
        region = (center[0] - logo_width // 2 - 4, center[1] - logo_height // 2 - 4,
                  logo_width + 8, logo_height + 8)
        steps = video.build_schedule(content, amplitude)
        frames = []
        for index in range(60):
            frame = background.copy()
            dx, dy = steps[index] if index < len(steps) else (0, 0)
            video.paste_logo(frame, fg, logo_mask, center[0] + dx, center[1] + dy)
            frames.append(frame)
        template = frames[0][region[1]:region[1] + region[3],
                             region[0]:region[0] + region[2]].copy()
        positions = [video.find_logo_position(frame, template, region) for frame in frames]
        return positions, region

    positions, _region = frame_roundtrip("aGVsbG8=")
    check("视频：60 帧里每帧都能找到 logo", all(point is not None for point in positions))
    check("视频：标定帧按 2 像素振幅振动",
          positions[0] == (center[0], center[1])
          and positions[1][1] == center[1] - 2 and positions[3][0] == center[0] - 2,
          (positions[0], positions[1], positions[3]))
    decoded, unknown = video.payload_from_positions(positions)
    check("视频：帧序列往返还原 base64", decoded == "aGVsbG8=" and unknown == 0,
          (decoded, unknown))
    check("视频：帧序列往返解码出原文",
          video.decode_payload(decoded) == "hello", video.decode_payload(decoded))

    binary = b"\x00\x01\xfe\xff\x7f"
    binary_payload = video.encode_bytes(binary)
    positions, _region = frame_roundtrip(binary_payload, amplitude=3, zoom=1.5,
                                         mode=video.MODE_OTSU_DARK)
    decoded, unknown = video.payload_from_positions(positions)
    check("视频：换振幅、缩放和 Otsu 抠图后仍能还原",
          decoded == binary_payload and unknown == 0, (decoded, unknown))
    check("视频：二进制内容按字节还原",
          video.decode_payload(decoded, None) == binary)

    ok, reason = video.encoder_available()
    if not ok:
        print("SKIP  视频文件往返：%s" % reason)
        return
    if not video.ffmpeg_path():
        print("SKIP  视频文件往返：%s" % video.FFMPEG_HINT)
        return

    root = tempfile.mkdtemp(prefix="video_rt_")
    try:
        source = os.path.join(root, "carrier.mp4")
        writer = cv.VideoWriter(source, cv.VideoWriter_fourcc(*"mp4v"), 30, (width, height))
        check("视频：测试用的 2 秒小视频创建成功", writer.isOpened())
        for index in range(60):
            frame = background.copy()
            cv.circle(frame, (30 + index * 2, 200), 12, (200, 80, 40), -1)
            writer.write(frame)
        writer.release()
        check("视频：小视频有 60 帧、30 fps",
              video.probe(source).frames == 60 and abs(video.probe(source).fps - 30) < 0.5)

        payload = video.encode_bytes("hello".encode("utf-8"))
        result = video.write_video(source, logo, payload, os.path.join(root, "out.mp4"),
                                   center, amplitude=2)
        check("视频：写入 mp4 成功", os.path.isfile(str(result.output)) and result.frames == 60,
              (result.output, result.frames))
        check("视频：无声源视频不合并音轨", result.audio is False)
        read = video.read_video_payload(result.output, (142, 102, 36, 36))
        check("视频：从真实 mp4 读回 base64", read.payload == payload and read.unknown == 0,
              (read.payload, read.unknown))
        check("视频：真实 mp4 往返解码出原文", video.decode_payload(read.payload) == "hello")
        check("视频：读到结束标记后提前停止", read.frames_read < result.frames,
              (read.frames_read, result.frames))

        empty = cv.VideoWriter(os.path.join(root, "short.mp4"),
                               cv.VideoWriter_fourcc(*"mp4v"), 30, (width, height))
        for _index in range(40):
            empty.write(background)
        empty.release()
        raised = False
        try:
            video.write_video(os.path.join(root, "short.mp4"), logo, payload,
                              os.path.join(root, "short_out.mp4"), center)
        except video.VideoError as exc:
            raised = "容量" in str(exc) or "太短" in str(exc)
        check("视频：视频太短时给出中文容量提示", raised)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_dh():
    left = dh.generate_keypair("弱")
    info = dh.parse_initiator_info(dh.initiator_info(left))
    check("DH：发起方信息含 p、g、y1", info.p == left.p and info.g == 2 and info.y == left.y)
    right = dh.join_keypair(info)
    reply = dh.parse_participant_info(dh.participant_info(right.y))
    check("DH：参与方回复里只有 y2", reply == right.y)

    left_key = dh.derive_key(left, reply)
    right_key = dh.derive_key(right, info.y)
    check("DH：双方协商出同一密钥", left_key == right_key, (left_key, right_key))
    check("DH：会话密钥是 30 字节的 Base64", len(base64.b64decode(left_key)) == 30)

    rejected = False
    try:
        dh.parse_initiator_info("{'p': 1, 'g': 2}")
    except ValueError:
        rejected = True
    check("DH：缺字段的交换信息被拒绝", rejected)


def test_shamir():
    root = tempfile.mkdtemp(prefix="shamir_")
    try:
        key = shamir.new_key_text()
        raw = shamir.key_bytes(key)
        check("Shamir：会话密钥是 16 字节的 Base64", len(raw) == 16)
        check("Shamir：密钥文本往返", shamir.key_text(raw) == key)

        shares = shamir.split(raw, 3, 5)
        check("Shamir：拆成 5 片，序号 1 到 5",
              [index for index, _share in shares] == [1, 2, 3, 4, 5])
        paths = shamir.save_shares(shares, root)
        check("Shamir：写出 5 个 .shamir 文件",
              len(paths) == 5 and all(path.endswith(".shamir") for path in paths))
        with open(paths[0], "rb") as stream:
            saved = pickle.load(stream)
        check("Shamir：碎片文件是 (序号, 16 字节) 元组",
              isinstance(saved, tuple) and saved[0] == 1 and len(saved[1]) == 16)

        text = "{}，{}\n{}".format(paths[0], paths[2], paths[4])
        loaded = shamir.load_shares(shamir.parse_share_paths(text))
        check("Shamir：任意 3 片拼回原密钥", shamir.combine(loaded) == raw)
        few = shamir.load_shares(paths[:2])
        check("Shamir：少于门限拼不回原密钥", shamir.combine(few) != raw)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_lattice():
    """格密码：小参数比特往返、噪声过大出错、密钥与文件读写、二维高斯约减。"""
    import numpy as np

    params = lattice.LweParams(128, 256, 12289, 3.2)
    check("LWE：默认参数是 n=128、m=256、q=12289",
          (params.n, params.m, params.q, params.sigma) == (128, 256, 12289, 3.2))

    for name, build in (
        ("n 越界", lambda: lattice.LweParams(64, 256, 12289, 3.2)),
        ("m 小于 2n", lambda: lattice.LweParams(128, 200, 12289, 3.2)),
        ("m 大于 4n", lambda: lattice.LweParams(128, 600, 12289, 3.2)),
        ("q 不在候选里", lambda: lattice.LweParams(128, 256, 1000, 3.2)),
        ("sigma 太小", lambda: lattice.LweParams(128, 256, 12289, 0.1)),
        ("sigma 太大", lambda: lattice.LweParams(128, 256, 12289, 3000)),
    ):
        raised = False
        try:
            build()
        except ValueError:
            raised = True
        check("LWE：%s 时明确报错" % name, raised)

    rng = np.random.default_rng(2026)
    keys = lattice.keygen(params, rng)
    check("LWE：公钥 A 是 m×n 矩阵，b 是 m 个，私钥 s 是 n 个",
          keys["A"].shape == (256, 128) and keys["b"].shape == (256,)
          and keys["s"].shape == (128,))
    check("LWE：密钥都用 int64 存储",
          keys["A"].dtype == np.int64 and keys["b"].dtype == np.int64
          and keys["s"].dtype == np.int64)
    check("LWE：b 落在 0 到 q-1 之间",
          int(keys["b"].min()) >= 0 and int(keys["b"].max()) < params.q)
    check("LWE：A 与 s 也在 0 到 q-1 之间",
          int(keys["A"].min()) >= 0 and int(keys["A"].max()) < params.q
          and int(keys["s"].min()) >= 0 and int(keys["s"].max()) < params.q)

    bits_ok = []
    for bit in (0, 1, 0, 1, 1, 0, 0, 1):
        a_value, c_value = lattice.encrypt_bit(params, keys, bit, rng)
        got, margin = lattice.decrypt_bit(params, keys["s"], a_value, c_value)
        bits_ok.append(got == bit and 0 <= margin < params.q // 4)
    check("LWE：小参数下单比特 0 与 1 都能解回且在安全区", all(bits_ok), bits_ok)

    data = "格密码 LWE 往返".encode("utf-8")
    ciphertexts, info = lattice.encrypt_bytes(params, keys, data, rng)
    plain, stats = lattice.decrypt_bytes(params, keys["s"], ciphertexts,
                                         length=len(data), expected=data)
    check("LWE：字节往返还原原文", plain == data, plain)
    check("LWE：密文按 8 倍字节数逐比特展开",
          len(ciphertexts) == len(data) * 8 and info["bits"] == len(data) * 8)
    check("LWE：正常噪声下每个比特都解密成功",
          stats["success_bits"] == stats["bits"] and stats["success_rate"] == 1.0,
          (stats["success_bits"], stats["bits"]))
    check("LWE：正常噪声的平均余量远小于 q/4",
          0 <= stats["avg_margin"] < params.q // 4 and stats["min_margin"] >= 0,
          (stats["avg_margin"], stats["min_margin"]))

    blob = lattice.pack_ciphertext(params, ciphertexts, len(data))
    packed_params, packed_ciphertexts, packed_length = lattice.unpack_ciphertext(blob)
    check("LWE：紧凑二进制往返保留参数与长度",
          packed_params == params and packed_length == len(data)
          and len(packed_ciphertexts) == len(ciphertexts))
    check("LWE：紧凑二进制往返保留首尾系数",
          np.array_equal(packed_ciphertexts[0][0], ciphertexts[0][0])
          and packed_ciphertexts[-1][1] == ciphertexts[-1][1])
    encoded = lattice.ciphertext_to_base64(params, ciphertexts, len(data))
    encoded_params, encoded_ciphertexts, encoded_length = \
        lattice.ciphertext_from_base64(encoded)
    check("LWE：Base64 密文往返",
          encoded_params == params and encoded_length == len(data)
          and np.array_equal(encoded_ciphertexts[1][0], ciphertexts[1][0]))
    raised = False
    try:
        lattice.ciphertext_from_base64("这不是 base64")
    except ValueError:
        raised = True
    check("LWE：坏 Base64 明确报错", raised)

    root = tempfile.mkdtemp(prefix="lwe_")
    try:
        public_path = os.path.join(root, "roundtrip.lwepub")
        secret_path = os.path.join(root, "roundtrip.lwepk")
        saved_public = lattice.save_public(public_path, params, keys)
        saved_secret = lattice.save_secret(secret_path, params, keys)
        check("LWE：公钥存 .lwepub、私钥存 .lwepk",
              saved_public.endswith(".lwepub") and saved_secret.endswith(".lwepk"),
              (saved_public, saved_secret))

        with open(saved_public, "rb") as stream:
            public_raw = stream.read()
        with open(saved_secret, "rb") as stream:
            secret_raw = stream.read()
        with np.load(saved_public) as stored:
            public_fields = set(stored.files)
        with np.load(saved_secret) as stored:
            secret_fields = set(stored.files)
        check("LWE：公钥文件只有 params、sigma、A、b",
              public_fields == {"params", "sigma", "A", "b"}, sorted(public_fields))
        check("LWE：私钥文件只有 params、sigma、s",
              secret_fields == {"params", "sigma", "s"}, sorted(secret_fields))
        check("LWE：公钥文件里不含 s 的字节",
              keys["s"].astype(np.int32).tobytes() not in public_raw
              and keys["s"].astype(np.int64).tobytes() not in public_raw)
        check("LWE：同样的扫描能在私钥文件里找到 s 的字节（对照）",
              keys["s"].astype(np.int32).tobytes() in secret_raw)

        loaded_params, loaded_public = lattice.load_public(saved_public)
        loaded_secret_params, loaded_secret = lattice.load_secret(saved_secret)
        check("LWE：.lwepub 读回参数与 A、b",
              loaded_params == params
              and np.array_equal(loaded_public["A"], keys["A"])
              and np.array_equal(loaded_public["b"], keys["b"]))
        check("LWE：.lwepub 读回的公钥不含 s，且不是 legacy 格式",
              "s" not in loaded_public and loaded_public["legacy"] is False)
        check("LWE：.lwepk 读回参数与 s",
              loaded_secret_params == params
              and np.array_equal(loaded_secret["s"], keys["s"]))
        check("LWE：.lwepk 读回的内容不含 A、b",
              "A" not in loaded_secret and "b" not in loaded_secret)

        locked_path = os.path.join(root, "locked.lwepk")
        saved_locked = lattice.save_secret(locked_path, params, keys, password="口令-42")
        with open(saved_locked, "rb") as stream:
            locked_raw = stream.read()
        check("LWE：带口令私钥使用 Encrypted: 头与固定 CBC 格式",
              locked_raw.startswith(b"-----BEGIN LWE PRIVATE KEY-----\nEncrypted:"),
              locked_raw[:48])
        check("LWE：带口令私钥文件里搜不到 s 的字节",
              keys["s"].astype(np.int32).tobytes() not in locked_raw)
        locked_params, locked_keys = lattice.load_secret(saved_locked, password="口令-42")
        check("LWE：带口令私钥输入正确口令后读回参数与 s",
              locked_params == params and np.array_equal(locked_keys["s"], keys["s"]))
        for label, password in (("缺少口令", ""), ("错误口令", "口令-41")):
            raised = False
            try:
                lattice.load_secret(saved_locked, password=password)
            except ValueError:
                raised = True
            check("LWE：带口令私钥%s时明确报错" % label, raised)
        raised = False
        try:
            lattice.save_secret(os.path.join(root, "blank.lwepk"), params, keys,
                                password="   ")
        except ValueError:
            raised = True
        check("LWE：只含空白的私钥口令被拒绝", raised)
        lattice.check_password_pair("口令-42", "口令-42")
        raised = False
        try:
            lattice.check_password_pair("口令-42", "口令-41")
        except ValueError:
            raised = True
        check("LWE：两次输入的新口令不一致时明确报错", raised)

        pwd_path = os.path.join(root, "pwd-page.lwepk")
        saved_plain = lattice.save_secret(pwd_path, params, keys)
        check("LWE 口令页：写出的无口令私钥判定为没有口令",
              lattice.secret_is_encrypted(saved_plain) is False)
        saved_locked2 = lattice.save_secret(pwd_path, params, keys, password="旧口令")
        check("LWE 口令页：添加口令后文件判定为带口令",
              lattice.secret_is_encrypted(saved_locked2) is True)
        pwd_params, pwd_keys = lattice.load_secret(pwd_path, password="旧口令")
        rotated_target = lattice.save_secret(pwd_path, pwd_params, pwd_keys, password="新口令")
        wrong_old = False
        try:
            lattice.load_secret(pwd_path, password="旧口令")
        except ValueError:
            wrong_old = True
        check("LWE 口令页：修改口令后旧口令失效、新口令可读",
              rotated_target == pwd_path and wrong_old
              and np.array_equal(
                  lattice.load_secret(pwd_path, password="新口令")[1]["s"], keys["s"]))
        lattice.save_secret(pwd_path, pwd_params, pwd_keys, password="")
        check("LWE 口令页：去除口令后文件不再带口令并能无口令读回",
              lattice.secret_is_encrypted(pwd_path) is False
              and np.array_equal(lattice.load_secret(pwd_path)[1]["s"], keys["s"]))
        raised = False
        try:
            lattice.secret_is_encrypted(saved_public)
        except ValueError:
            raised = True
        check("LWE 口令页：公钥文件不能当作私钥判断口令", raised)

        raised = False
        try:
            lattice.load_secret(saved_public)
        except ValueError:
            raised = True
        check("LWE：只有公钥时无法解密（公钥文件不能当私钥载入）", raised)
        public_ciphertexts, _public_info = lattice.encrypt_bytes(
            params, loaded_public, data, np.random.default_rng(61))
        check("LWE：只有公钥也能加密",
              len(public_ciphertexts) == len(data) * 8)
        raised = False
        try:
            lattice.decrypt_bytes(params, loaded_public["s"], public_ciphertexts,
                                  length=len(data))
        except KeyError:
            raised = True
        check("LWE：公钥字典里取不到 s，解密拿不到私钥", raised)

        raised = False
        try:
            lattice.load_public(saved_secret)
        except ValueError:
            raised = True
        check("LWE：只有私钥时无法加密（私钥文件不能当公钥载入）", raised)
        raised = False
        try:
            lattice.encrypt_bit(params, loaded_secret, 1, np.random.default_rng(62))
        except ValueError:
            raised = True
        check("LWE：只给私钥字典加密会报错，缺 A、b", raised)

        split_ciphertexts, split_info = lattice.encrypt_bytes(
            params, loaded_public, data, np.random.default_rng(63))
        split_plain, split_stats = lattice.decrypt_bytes(
            params, loaded_secret["s"], split_ciphertexts,
            length=len(data), expected=data)
        check("LWE：拆分后公钥加密、私钥解密往返成功",
              split_plain == data and split_stats["success_bits"] == split_stats["bits"],
              (split_plain, split_stats["success_bits"], split_stats["bits"]))
        check("LWE：拆分后的密文比特数与明文一致",
              len(split_ciphertexts) == len(data) * 8 and split_info["bytes"] == len(data))

        legacy_path = os.path.join(root, "legacy.lwekey")
        with open(legacy_path, "wb") as stream:
            np.savez(stream,
                     params=np.array([params.n, params.m, params.q], dtype=np.int64),
                     sigma=np.float64(params.sigma),
                     A=keys["A"].astype(np.int32),
                     b=keys["b"].astype(np.int32),
                     s=keys["s"].astype(np.int32))
        legacy_params, legacy_public = lattice.load_public(legacy_path)
        check("LWE：旧 .lwekey 能当公钥读入并标记 legacy",
              legacy_params == params and legacy_public["legacy"] is True)
        check("LWE：旧 .lwekey 读出的公钥已剔除 s",
              "s" not in legacy_public
              and np.array_equal(legacy_public["A"], keys["A"])
              and np.array_equal(legacy_public["b"], keys["b"]))
        legacy_ciphertexts, _legacy_info = lattice.encrypt_bytes(
            params, legacy_public, data, np.random.default_rng(64))
        legacy_plain, _legacy_stats = lattice.decrypt_bytes(
            params, keys["s"], legacy_ciphertexts, length=len(data), expected=data)
        check("LWE：旧 .lwekey 的公钥仍能加密并由原 s 解回", legacy_plain == data)
        raised = False
        try:
            lattice.load_secret(legacy_path)
        except ValueError:
            raised = True
        check("LWE：旧 .lwekey 不再作为私钥载入并明确报错", raised)
        with np.load(legacy_path) as stored:
            legacy_fields = set(stored.files)
        check("LWE：旧 .lwekey 文件本身仍含 A、b、s（只作为历史文件）",
              {"params", "sigma", "A", "b", "s"} == legacy_fields)

        noisy = lattice.LweParams(128, 256, 12289, 2000.0)
        noisy_keys = lattice.keygen(noisy, np.random.default_rng(55))
        noisy_ciphertexts, _noisy_info = lattice.encrypt_bytes(
            noisy, noisy_keys, data, np.random.default_rng(56))
        wrong, noisy_stats = lattice.decrypt_bytes(
            noisy, noisy_keys["s"], noisy_ciphertexts, length=len(data), expected=data)
        check("LWE：sigma=2000 时解密确实出错",
              wrong != data and noisy_stats["success_bits"] < noisy_stats["bits"],
              (noisy_stats["success_bits"], noisy_stats["bits"]))
        check("LWE：sigma=2000 时平均余量明显变大",
              noisy_stats["avg_margin"] > 10 * max(stats["avg_margin"], 1.0),
              (stats["avg_margin"], noisy_stats["avg_margin"]))

        envelope = lattice.kem_encapsulate(params, keys, b"hello LWE",
                                           np.random.default_rng(57))
        check("LWE-KEM：信封里有加密头、KEM 密文与 AES 密文",
              "header" in envelope and "kem" in envelope and "ciphertext" in envelope
              and envelope["header"]["scheme"] == "LWE-KEM+AES-256-GCM")
        check("LWE-KEM：同一私钥解回原文",
              lattice.kem_decapsulate(keys["s"], envelope) == b"hello LWE")
        other_keys = lattice.keygen(params, np.random.default_rng(58))
        raised = False
        try:
            lattice.kem_decapsulate(other_keys["s"], envelope)
        except ValueError:
            raised = True
        check("LWE-KEM：错误私钥被 AES-GCM 拒绝", raised)

        source = os.path.join(root, "source.bin")
        encrypted = os.path.join(root, "source.lwefile")
        restored = os.path.join(root, "restored.bin")
        with open(source, "wb") as stream:
            stream.write(b"\x00\xff" * (4 * 1024 * 1024) + b"tail")
        result = lattice.kem_encrypt_file(params, keys, source, encrypted)
        check("LWE 文件：8 MiB 分块，多出 4 字节时写成 2 块",
              result["chunks"] == 2, result["chunks"])
        written = lattice.kem_decrypt_file(keys["s"], encrypted, restored)
        with open(source, "rb") as first, open(restored, "rb") as second:
            same = first.read() == second.read()
        check("LWE 文件：KEM+AES-GCM 文件往返一致",
              written == os.path.getsize(source) and same, (written, same))

        with open(encrypted, "rb") as stream:
            tampered = bytearray(stream.read())
        tampered[-20] ^= 0x01
        bad_path = os.path.join(root, "tampered.lwefile")
        with open(bad_path, "wb") as stream:
            stream.write(tampered)
        raised = False
        try:
            lattice.kem_decrypt_file(keys["s"], bad_path, os.path.join(root, "bad.bin"))
        except ValueError:
            raised = True
        check("LWE 文件：改动密文后 AES-GCM 报错", raised)
        check("LWE 旧 LWEF1：整文件密文仍是 version 1 头且不含新字段",
              result["header"]["version"] == 1
              and "segments" not in result["header"]
              and "mode" not in result["header"]
              and same, result["header"].get("version"))

        partial_payload = bytes((i * 37 + 11) % 256 for i in range(4096))
        partial_source = os.path.join(root, "partial.bin")
        with open(partial_source, "wb") as stream:
            stream.write(partial_payload)
        partial_encrypted = os.path.join(root, "partial.lwefile")
        partial_result = lattice.kem_encrypt_file(
            params, keys, partial_source, partial_encrypted, size_choice="10单位")
        partial_restored = os.path.join(root, "partial.out")
        partial_written = lattice.kem_decrypt_file(
            keys["s"], partial_encrypted, partial_restored)
        with open(partial_restored, "rb") as stream:
            partial_bytes = stream.read()
        with open(partial_encrypted, "rb") as stream:
            partial_raw = stream.read()
        check("LWE 部分加密：头部记录范围、后半段保持明文、解密逐字节一致",
              partial_result["header"]["version"] == 2
              and partial_result["header"]["mode"] == "prefix"
              and partial_result["header"]["segments"]
              == [[0, 10 * lattice.UNIT_BYTES]]
              and partial_raw.endswith(partial_payload[10 * lattice.UNIT_BYTES:])
              and partial_bytes == partial_payload
              and partial_written == len(partial_payload),
              partial_result["header"])

        custom_encrypted = os.path.join(root, "custom.lwefile")
        custom_result = lattice.kem_encrypt_file(
            params, keys, partial_source, custom_encrypted,
            size_choice=lattice.CUSTOM_UNITS, custom_units=3)
        custom_restored = os.path.join(root, "custom.out")
        lattice.kem_decrypt_file(keys["s"], custom_encrypted, custom_restored)
        with open(custom_restored, "rb") as stream:
            custom_bytes = stream.read()
        check("LWE 其他长度：自定义 3 单位写进头部并解密一致",
              custom_result["header"]["units"] == 3
              and custom_result["header"]["segments"] == [[0, 3 * lattice.UNIT_BYTES]]
              and custom_bytes == partial_payload,
              custom_result["header"]["segments"])

        zebra = lattice.ZebraParams("0%", 1, 2, "90%")
        zebra_encrypted = os.path.join(root, "zebra.lwefile")
        zebra_result = lattice.kem_encrypt_file(
            params, keys, partial_source, zebra_encrypted,
            size_choice=lattice.ZEBRA, zebra=zebra)
        zebra_restored = os.path.join(root, "zebra.out")
        lattice.kem_decrypt_file(keys["s"], zebra_encrypted, zebra_restored)
        with open(zebra_restored, "rb") as stream:
            zebra_bytes = stream.read()
        check("LWE 斑马线：头部记录参数与范围、解密逐字节一致",
              zebra_result["header"]["version"] == 2
              and zebra_result["header"]["mode"] == "zebra"
              and zebra_result["header"]["zebra"]
              == {"begin": "0%", "width": 1, "number": 2, "end": "90%"}
              and zebra_result["header"]["layout"] == [0, 112, 3462, 2, 410]
              and zebra_result["header"]["segments"] == [[0, 112], [3574, 112]]
              and zebra_bytes == partial_payload,
              zebra_result["header"])

        with open(partial_encrypted, "rb") as stream:
            partial_tampered = bytearray(stream.read())
        offset = 5
        offset += 4 + struct.unpack(">I", partial_tampered[offset:offset + 4])[0]
        offset += 4 + struct.unpack(">I", partial_tampered[offset:offset + 4])[0]
        partial_tampered[offset + 4] ^= 0x01
        partial_bad = os.path.join(root, "partial-bad.lwefile")
        with open(partial_bad, "wb") as stream:
            stream.write(partial_tampered)
        partial_bad_out = os.path.join(root, "partial-bad.out")
        raised = False
        try:
            lattice.kem_decrypt_file(keys["s"], partial_bad, partial_bad_out)
        except ValueError:
            raised = True
        check("LWE 部分加密：改动加密段会被 AES-GCM 拒绝且不留下明文",
              raised and not os.path.exists(partial_bad_out))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    big_root = tempfile.mkdtemp(prefix="lwe_big_")
    try:
        big_source = os.path.join(big_root, "twelve.bin")
        payload = bytes(range(256)) * (12 * 1024 * 1024 // 256)
        with open(big_source, "wb") as stream:
            stream.write(payload)
        size = os.path.getsize(big_source)
        check("LWE 文件：造出的测试文件是 12 MiB", size == 12 * 1024 * 1024, size)
        big_encrypted = os.path.join(big_root, "twelve.lwefile")
        big_restored = os.path.join(big_root, "twelve.out")

        tracemalloc.start()
        encrypted_result = lattice.kem_encrypt_file(params, keys, big_source, big_encrypted)
        written = lattice.kem_decrypt_file(keys["s"], big_encrypted, big_restored)
        _current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        check("LWE 文件：12 MiB 按 8 MiB 切成 2 块",
              encrypted_result["chunks"] == 2, encrypted_result["chunks"])
        check("LWE 文件：12 MiB 往返字节数一致", written == size, (written, size))
        with open(big_source, "rb") as first, open(big_restored, "rb") as second:
            same = hashlib.sha256(first.read()).digest() == hashlib.sha256(second.read()).digest()
        check("LWE 文件：12 MiB 往返内容一致", same)
        check("LWE 文件：12 MiB 分块加解密的峰值内存低于 4 个分块",
              peak < 4 * lattice.CHUNK_SIZE, (peak, 4 * lattice.CHUNK_SIZE))

        with open(big_encrypted, "rb") as stream:
            magic = stream.read(5)
            header_length = struct.unpack(">I", stream.read(4))[0]
            header = json.loads(stream.read(header_length).decode("utf-8"))
        check("LWE 文件：密文以 LWEF1 头开始", magic == b"LWEF1", magic)
        check("LWE 文件：头部记录 n、m、q、sigma 与分块大小",
              (header["n"], header["m"], header["q"], header["sigma"],
               header["chunk_size"], header["bytes"])
              == (128, 256, 12289, 3.2, lattice.CHUNK_SIZE, size), header)
    finally:
        shutil.rmtree(big_root, ignore_errors=True)

    for basis_values, target_value in (([[4, 1], [1, 3]], [3.4, 2.7]),
                                       ([[137, 31], [63, 14]], [20.5, -7.2]),
                                       ([[3, 0], [0, 4]], [7.4, 9.6])):
        base = np.array(basis_values, dtype=np.int64)
        shortened = lattice.gauss_reduce(base)
        for candidate in (base, shortened):
            point = lattice.babai_closest(candidate, target_value)
            coefficients = (np.asarray(point, dtype=float)
                            @ np.linalg.inv(np.asarray(candidate, dtype=float)))
            check("LWE：Babai 结果在基 %s 张成的格上" % candidate.tolist(),
                  np.allclose(coefficients, np.rint(coefficients), atol=1e-9),
                  coefficients)
        check("LWE：基 %s 约减后不比原来长" % base.tolist(),
              int((shortened * shortened).sum()) <= int((base * base).sum()))

    basis = np.array([[137, 31], [63, 14]], dtype=np.int64)
    original = basis.copy()
    reduced = lattice.gauss_reduce(basis)
    check("LWE：gauss_reduce 让二维基明显变短",
          int((reduced * reduced).sum()) < int((original * original).sum()),
          (int((original * original).sum()), int((reduced * reduced).sum())))
    check("LWE：gauss_reduce 不修改传入的基", np.array_equal(basis, original))
    check("LWE：约减前后行列式绝对值不变",
          abs(int(round(np.linalg.det(reduced)))) == abs(int(round(np.linalg.det(original)))))
    raised = False
    try:
        lattice.gauss_reduce([[1, 2], [2, 4]])
    except ValueError:
        raised = True
    check("LWE：共线的二维基明确报错", raised)
    closest = lattice.babai_closest([[3, 0], [0, 4]], [7.4, 9.6])
    check("LWE：Babai 在正交基上给出最近格点",
          np.array_equal(closest, np.array([6, 8])), closest)


def test_zebra_small_file_parity():
    """原版回退：斑马线放不下时压成一根黑线，宽度向上取整到 112 的倍数。"""
    import numpy as np

    check("原版回退保留向上取整的黑线宽度且尾部归零",
          aes.zebra_layout(300, "0%", "100%", 11, 31)
          == aes.ZebraLayout(0, 336, 0, 1, 0))
    check("原版回退 begin>0 时只从 begin 连续加密到文件尾",
          aes.zebra_layout(300, "20%", "100%", 11, 31)
          == aes.ZebraLayout(60, 336, 0, 1, 0))
    check("原版回退宽度可越过请求末尾但仍留在文件内",
          aes.zebra_layout(4096, "0%", "1%", 1, 1)
          == aes.ZebraLayout(0, 112, 0, 1, 3984))

    cases = (
        ("300B 0%/100% width11 count31", 300, "0%", "100%", 11, 31,
         [0, 336, 0, 1, 0], [[0, 300]]),
        ("300B 20%/100% width11 count31", 300, "20%", "100%", 11, 31,
         [60, 336, 0, 1, 0], [[60, 240]]),
        ("1213B(_水印.png 同尺寸) 0%/100% width11 count31", 1213, "0%", "100%", 11, 31,
         [0, 1232, 0, 1, 0], [[0, 1213]]),
        ("2KB 0%/100% width11 count31", 2048, "0%", "100%", 11, 31,
         [0, 2128, 0, 1, 0], [[0, 2048]]),
        ("20KB 0%/100% width11 count31", 20480, "0%", "100%", 11, 31,
         [0, 20496, 0, 1, 0], [[0, 20480]]),
        ("4096B 10%/100% width11 count31", 4096, "10%", "100%", 11, 31,
         [410, 3696, 0, 1, 0], [[410, 3686]]),
        ("4096B 0%/1% width1 count1 向上取整越过请求末尾", 4096, "0%", "1%", 1, 1,
         [0, 112, 0, 1, 3984], [[0, 112]]),
        ("4096B 10%/50% width11 count31 向上取整越过请求末尾", 4096, "10%", "50%", 11, 31,
         [410, 1680, 0, 1, 2006], [[410, 1680]]),
        ("20B 10%/100% width1 count1 回退黑线超过文件尾", 20, "10%", "100%", 1, 1,
         [2, 112, 0, 1, 0], [[2, 18]]),
        ("4096B 0%/90% width1 count2 正常多根黑线不走回退", 4096, "0%", "90%", 1, 2,
         [0, 112, 3462, 2, 410], [[0, 112], [3574, 112]]),
    )

    root = tempfile.mkdtemp(prefix="zebra_parity_")
    try:
        key = b"0123456789abcdef"
        rsa_pair = rsa.generate_key_pair(1024)
        rsa_unit = rsa_pair.bits // 8
        alice = ecc.generate_key_pair()
        bob = ecc.generate_key_pair()
        lwe_params = lattice.LweParams(128, 256, 12289, 3.2)
        lwe_keys = lattice.keygen(lwe_params, np.random.default_rng(2026))
        group = threshold.generate_dealer_key(3, 5)
        shares = group["shares"][:3]
        group_public = group["group_public_key"]

        for index, (label, size, begin, end, width, number,
                    layout_values, spans) in enumerate(cases):
            data = bytes((i * 37 + 11) % 256 for i in range(size))
            source = os.path.join(root, "case_%d.bin" % index)
            with open(source, "wb") as stream:
                stream.write(data)
            original = aes.zebra_layout(size, begin, end, width, number)
            rsa_original = rsa.zebra_layout(size, begin, end, width, number)
            check("%s：原版 tag 布局" % label,
                  list(original) == layout_values
                  and list(rsa_original) == layout_values
                  and original == aes.ZebraLayout(*layout_values),
                  (original, rsa_original, layout_values))

            aes_report = aes.encrypt_target(
                source, key, size_choice=aes.ZEBRA,
                zebra=aes.ZebraParams(begin, width, number, end))
            aes_result = aes_report.results[0]
            aes_out = (aes.decrypt_target(aes_result.output, key).results[0]
                       if aes_result.ok else None)
            aes_bytes = b""
            if aes_out is not None and aes_out.ok:
                with open(aes_out.output, "rb") as stream:
                    aes_bytes = stream.read()
            check("%s：AES 斑马线往返逐字节一致且后缀保留原版布局"
                  % label,
                  aes_result.ok and aes_out is not None and aes_out.ok
                  and aes_bytes == data
                  and aes.read_zebra_suffix(aes_result.output) == original,
                  aes_result.detail or (aes_out.detail if aes_out else None)
                  or aes.read_zebra_suffix(aes_result.output))

            rsa_report = rsa.encrypt_target(
                source, rsa_pair.public_pem, size_choice=rsa.ZEBRA,
                zebra=rsa.ZebraParams(begin, width, number, end))
            rsa_result = rsa_report.results[0]
            rsa_out = (rsa.decrypt_target(rsa_result.output, rsa_pair.private_pem).results[0]
                       if rsa_result.ok else None)
            rsa_bytes = b""
            if rsa_out is not None and rsa_out.ok:
                with open(rsa_out.output, "rb") as stream:
                    rsa_bytes = stream.read()
            encrypted_plain = min(original.black_width, size - original.begin)
            expected_rsa_cipher = ((encrypted_plain + rsa.BLOCK_SIZE - 1)
                                   // rsa.BLOCK_SIZE) * rsa_unit
            expected_rsa_layout = rsa.ZebraFileLayout(
                original.begin, expected_rsa_cipher, original.white_width,
                original.number, original.end, rsa_unit)
            check("%s：RSA 斑马线往返逐字节一致且后缀记录实际密文宽度"
                  % label,
                  rsa_result.ok and rsa_out is not None and rsa_out.ok
                  and rsa_bytes == data
                  and rsa.read_zebra_suffix(rsa_result.output) == expected_rsa_layout,
                  rsa_result.detail or (rsa_out.detail if rsa_out else None)
                  or rsa.read_zebra_suffix(rsa_result.output))

            ecc_report = ecc.encrypt_target(
                source, bob.public_pem, alice.private_pem, size_choice=ecc.ZEBRA,
                zebra=ecc.ZebraParams(begin, width, number, end))
            ecc_result = ecc_report.results[0]
            ecc_out = (ecc.decrypt_target(ecc_result.output, alice.public_pem,
                                          bob.private_pem).results[0]
                       if ecc_result.ok else None)
            ecc_bytes = b""
            if ecc_out is not None and ecc_out.ok:
                with open(ecc_out.output, "rb") as stream:
                    ecc_bytes = stream.read()
            check("%s：ECC 斑马线往返逐字节一致且后缀保留原版布局" % label,
                  ecc_result.ok and ecc_out is not None and ecc_out.ok
                  and ecc_bytes == data
                  and ecc.read_zebra_suffix(ecc_result.output) == original,
                  ecc_result.detail or (ecc_out.detail if ecc_out else None)
                  or ecc.read_zebra_suffix(ecc_result.output))

            lwe_encrypted = os.path.join(root, "case_%d.lwefile" % index)
            lwe_restored = os.path.join(root, "case_%d.lwe.out" % index)
            lwe_result = lattice.kem_encrypt_file(
                lwe_params, lwe_keys, source, lwe_encrypted,
                size_choice=lattice.ZEBRA,
                zebra=lattice.ZebraParams(begin, width, number, end))
            lattice.kem_decrypt_file(lwe_keys["s"], lwe_encrypted, lwe_restored)
            with open(lwe_restored, "rb") as stream:
                lwe_bytes = stream.read()
            lwe_header = lwe_result["header"]
            check("%s：LWE 斑马线往返逐字节一致，layout 同原版、segments 裁在文件内" % label,
                  lwe_bytes == data
                  and lwe_header.get("layout") == layout_values
                  and lwe_header.get("segments") == spans,
                  (lwe_header.get("layout"), lwe_header.get("segments"), spans))

            tss_package = threshold.encrypt_data(
                group_public, data, chunk_size=8192, size_choice=threshold.ZEBRA,
                zebra=threshold.ZebraParams(begin, width, number, end))
            tss_bytes = b""
            if tss_package.get("ok") is True:
                tss_bytes = threshold.package_to_bytes(tss_package)
                tss_restored = threshold.decrypt_data(
                    threshold.package_from_bytes(tss_bytes), shares)
            else:
                tss_restored = {}
            check("%s：TSS 斑马线往返逐字节一致，layout 同原版、segments 裁在文件内" % label,
                  tss_package.get("ok") is True
                  and tss_package.get("layout") == layout_values
                  and tss_package.get("segments") == spans
                  and tss_package.get("zebra") == {
                      "begin": str(begin), "width": int(width),
                      "number": int(number), "end": str(end)}
                  and tss_restored.get("ok") is True
                  and tss_restored.get("data") == data,
                  tss_package.get("error") or tss_restored.get("error")
                  or (tss_package.get("layout"), tss_package.get("segments"), spans))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_mlkem():
    """ML-KEM 标准算法：pqcrypto 的封装解封装一致性与密钥、密文长度。"""
    try:
        from pqcrypto.kem import ml_kem_768, ml_kem_1024
    except Exception as exc:            # noqa: BLE001 - 没装 pqcrypto 时跳过这一段
        print("SKIP  ML-KEM：%s" % exc)
        return

    for name, kem, public_length, secret_length, cipher_length in (
        ("ML-KEM-768", ml_kem_768, 1184, 2400, 1088),
        ("ML-KEM-1024", ml_kem_1024, 1568, 3168, 1568),
    ):
        public_key, secret_key = kem.keygen()
        check("%s：公钥与私钥长度是 %d / %d" % (name, public_length, secret_length),
              len(public_key) == public_length and len(secret_key) == secret_length,
              (len(public_key), len(secret_key)))
        ciphertext, shared = kem.encaps(public_key)
        check("%s：密文长度是 %d" % (name, cipher_length),
              len(ciphertext) == cipher_length, len(ciphertext))
        check("%s：共享密钥是 32 字节" % name,
              isinstance(shared, bytes) and len(shared) == 32, len(shared))
        check("%s：封装解封装得到同一个共享密钥" % name,
              kem.decaps(secret_key, ciphertext) == shared)

    public_key, _secret_key = ml_kem_768.keygen()
    ciphertext, shared = ml_kem_768.encaps(public_key)
    wrong_secret = ml_kem_768.keygen()[1]
    check("ML-KEM：错误私钥解封装得到不同的共享密钥",
          ml_kem_768.decaps(wrong_secret, ciphertext) != shared)


def test_mldsa():
    """ML-DSA 标准签名：三组参数的长度、签名验签、篡改失败、文本格式与缺库错误。"""
    from app.core import mldsa as module
    if not module.available():
        error = None
        try:
            module.keygen()
        except module.MlDsaUnavailableError as exc:
            error = exc
        check("ML-DSA：缺 pqcrypto 时抛出的中文错误",
              error is not None and "pqcrypto" in str(error)
              and any("\u4e00" <= char <= "\u9fff" for char in str(error)), error)
        return

    check("ML-DSA：默认参数集是 ML-DSA-65", module.DEFAULT_ALGORITHM == "ML-DSA-65")
    check("ML-DSA：可选 ML-DSA-44、65、87",
          module.ALGORITHMS == ("ML-DSA-44", "ML-DSA-65", "ML-DSA-87"),
          module.ALGORITHMS)
    pairs = {}
    signed = {}
    for name, public_length, secret_length, signature_length in (
            ("ML-DSA-44", 1312, 2560, 2420),
            ("ML-DSA-65", 1952, 4032, 3309),
            ("ML-DSA-87", 2592, 4896, 4627)):
        sizes = module.PARAMETERS[name]
        pair = module.keygen(name)
        pairs[name] = pair
        check("%s：公钥、私钥长度是 %d / %d 字节"
              % (name, public_length, secret_length),
              (len(pair.public_key), len(pair.secret_key),
               pair.public_bytes, pair.secret_bytes)
              == (public_length, secret_length, public_length, secret_length),
              (len(pair.public_key), len(pair.secret_key)))
        check("%s：参数长度表与实测一致" % name,
              sizes == module.ParameterSizes(public_length, secret_length,
                                             signature_length), sizes)
        message = ("ML-DSA 逻辑测试 " + name).encode("utf-8") + b"\x00\xff"
        result = module.sign(pair.secret_key, message, name)
        signed[name] = result
        check("%s：签名长度 %d 字节且 Base64 可还原"
              % (name, signature_length),
              len(result.signature) == result.signature_bytes == signature_length
              and base64.b64decode(result.signature_b64) == result.signature,
              (len(result.signature), result.signature_bytes))
        check("%s：密钥生成与签名耗时是非负毫秒数" % name,
              pair.elapsed_ms >= 0 and result.elapsed_ms >= 0,
              (pair.elapsed_ms, result.elapsed_ms))
        verdict = module.verify(pair.public_key, message, result.signature, name)
        check("%s：密钥生成→签名→验签通过" % name,
              verdict.ok is True and verdict.elapsed_ms >= 0, verdict)
        check("%s：验签报告公钥、签名长度与耗时" % name,
              verdict.public_bytes == public_length
              and verdict.signature_bytes == signature_length
              and verdict.elapsed_ms >= 0, verdict)

    pair = pairs["ML-DSA-65"]
    result = signed["ML-DSA-65"]
    message = "ML-DSA 逻辑测试 ML-DSA-65".encode("utf-8") + b"\x00\xff"
    tampered_message = bytes([message[0] ^ 0x01]) + message[1:]
    tampered_signature = bytes([result.signature[0] ^ 0x01]) + result.signature[1:]
    check("ML-DSA-65：原文改一个字节后验签失败",
          module.verify(pair.public_key, tampered_message,
                        result.signature).ok is False)
    check("ML-DSA-65：签名改一个字节后验签失败",
          module.verify(pair.public_key, message,
                        tampered_signature).ok is False)
    wrong_public = module.keygen("ML-DSA-65").public_key
    check("ML-DSA-65：另一把合法公钥验签失败",
          module.verify(wrong_public, message, result.signature).ok is False)

    text_result = module.sign_text("第一行\n第二行\n", pair.secret_key)
    check("ML-DSA-65：文字按 UTF-8 原文签名且保留结尾换行",
          module.verify_text("第一行\n第二行\n", text_result.signature,
                             pair.public_key).ok is True
          and module.verify_text("第一行\n第二行", text_result.signature,
                                 pair.public_key).ok is False)

    with tempfile.TemporaryDirectory() as root:
        public_path = os.path.join(root, "demo.mldsapub")
        private_path = os.path.join(root, "demo.mldsask")
        signature_path = os.path.join(root, "demo.sign")
        file_path = os.path.join(root, "message.bin")
        module.save_public_key(public_path, pair.algorithm, pair.public_key)
        module.save_private_key(private_path, pair.algorithm, pair.secret_key)
        with open(public_path, "r", encoding="ascii") as stream:
            public_text = stream.read()
        with open(private_path, "r", encoding="ascii") as stream:
            private_text = stream.read()
        loaded_public = module.read_public_key(public_path)
        loaded_private = module.read_private_key(private_path)
        check("ML-DSA：公钥保存为带参数集头的 ASCII 文本",
              "-----BEGIN ML-DSA-65 PUBLIC KEY-----" in public_text
              and loaded_public.algorithm == "ML-DSA-65"
              and loaded_public.key == pair.public_key)
        check("ML-DSA：私钥保存为带参数集头的 ASCII 文本",
              "-----BEGIN ML-DSA-65 PRIVATE KEY-----" in private_text
              and loaded_private.algorithm == "ML-DSA-65"
              and loaded_private.key == pair.secret_key)
        check("ML-DSA：重新载入公钥私钥后仍能签名验签",
              module.verify(loaded_public.key, message,
                            module.sign(loaded_private.key, message,
                                        loaded_private.algorithm).signature,
                            loaded_public.algorithm).ok is True)
        module.save_signature(signature_path, result.signature_b64)
        with open(signature_path, "r", encoding="ascii") as stream:
            saved_signature = stream.read()
        check("ML-DSA：.sign 文件是无换行的 Base64 文本",
              saved_signature == result.signature_b64
              and "\n" not in saved_signature
              and module.read_signature(signature_path) == result.signature)
        with open(file_path, "wb") as stream:
            stream.write(message)
        file_result = module.sign_file(file_path, loaded_private.key,
                                       loaded_private.algorithm)
        check("ML-DSA：文件签名验签通过，改一字节后失败",
              module.verify_file(file_path, file_result.signature,
                                 loaded_public.key, loaded_public.algorithm).ok is True)
        with open(file_path, "wb") as stream:
            stream.write(tampered_message)
        check("ML-DSA：文件改一个字节后验签失败",
              module.verify_file(file_path, file_result.signature,
                                 loaded_public.key, loaded_public.algorithm).ok is False)
        try:
            module.decode_public_key(private_text)
        except ValueError as exc:
            wrong_kind_rejected = "公钥" in str(exc)
        else:
            wrong_kind_rejected = False
        check("ML-DSA：把私钥文本当公钥读入会被拒绝", wrong_kind_rejected)

    with tempfile.TemporaryDirectory() as root:
        password = "ML-DSA-口令-2026"
        locked_private = os.path.join(root, "locked.mldsask")
        locked_public = os.path.join(root, "locked.mldsapub")
        plain_text = module.format_private_key(pair.algorithm, pair.secret_key)
        check("ML-DSA：不设口令时私钥格式与旧版兼容（仍是纯 Base64 文本）",
              plain_text == module.format_private_key(
                  pair.algorithm, pair.secret_key, password="")
              and not module.is_encrypted_key(plain_text)
              and plain_text.startswith("-----BEGIN ML-DSA-65 PRIVATE KEY-----\n"))
        locked_text = module.format_private_key(pair.algorithm, pair.secret_key,
                                                password=password)
        check("ML-DSA：带口令私钥沿用 Encrypted: 头与参数集头",
              locked_text.splitlines()[0] == "-----BEGIN ML-DSA-65 PRIVATE KEY-----"
              and locked_text.splitlines()[1] == "Encrypted:"
              and locked_text.strip().splitlines()[-1]
              == "-----END ML-DSA-65 PRIVATE KEY-----"
              and module.is_encrypted_key(locked_text)
              and base64.b64encode(pair.secret_key).decode("ascii")[:64] not in locked_text)
        check("ML-DSA：口令摘要与固定 IV 沿用项目约定",
              module.password_digest(password)
              == hashlib.sha256(password.encode("utf-8")).digest()
              and module.KEY_IV == b"1234567890abcdef"
              and module.ENCRYPTED_MARK == "Encrypted:")
        module.save_private_key(locked_private, pair.algorithm, pair.secret_key,
                                password=password)
        module.save_public_key(locked_public, pair.algorithm, pair.public_key)
        loaded_locked = module.read_private_key(locked_private, password)
        check("ML-DSA：带口令私钥输入正确口令后读回并签名验签通过",
              loaded_locked.algorithm == "ML-DSA-65"
              and loaded_locked.key == pair.secret_key
              and module.verify(module.read_public_key(locked_public).key, message,
                                module.sign(loaded_locked.key, message,
                                            loaded_locked.algorithm).signature,
                                loaded_locked.algorithm).ok is True)
        check("ML-DSA：带口令私钥保存的是密文，文件里没有原始私钥 Base64",
              module.is_encrypted_key(module.read_private_key_text(locked_private))
              and base64.b64encode(pair.secret_key).decode("ascii")[:64]
              not in module.read_private_key_text(locked_private))
        check("ML-DSA：解密后还原成原来的无口令私钥",
              module.decrypt_private_key(locked_text, password) == plain_text
              and not module.is_encrypted_key(
                  module.decrypt_private_key(locked_text, password)))
        wrong_password_error = ""
        try:
            module.read_private_key(locked_private, "错误口令")
        except ValueError as exc:
            wrong_password_error = str(exc)
        check("ML-DSA：带口令私钥输错口令时失败并提示口令错误",
              "口令错误" in wrong_password_error, wrong_password_error)
        missing_password_error = ""
        try:
            module.read_private_key(locked_private)
        except ValueError as exc:
            missing_password_error = str(exc)
        check("ML-DSA：带口令私钥不输入口令时失败并提示要输入口令",
              "带口令" in missing_password_error
              and "请输入私钥口令" in missing_password_error, missing_password_error)
        mismatch_error = ""
        try:
            module.check_password_pair("alice", "bob")
        except ValueError as exc:
            mismatch_error = str(exc)
        check("ML-DSA：生成口令两次输入不一致会被拒绝",
              "不一致" in mismatch_error, mismatch_error)
        check("ML-DSA：生成口令两次输入一致时校验通过",
              module.check_password_pair("alice", "alice") is None)
        double_error = ""
        try:
            module.encrypt_private_key(locked_text, password)
        except ValueError as exc:
            double_error = str(exc)
        check("ML-DSA：已带口令的私钥不能重复加密",
              "已经加过口令" in double_error, double_error)
        no_password_error = ""
        try:
            module.decrypt_private_key(plain_text, password)
        except ValueError as exc:
            no_password_error = str(exc)
        check("ML-DSA：无口令私钥不需要解密",
              "没有口令" in no_password_error, no_password_error)

        lwe_text = ("-----BEGIN LWE PRIVATE KEY-----\nEncrypted:\n"
                    + base64.b64encode(b"demo").decode("ascii")
                    + "\n-----END LWE PRIVATE KEY-----\n")
        expected_lwe = ("这是 LWE 私钥，不能用于 ML-DSA 签名。"
                        "ML-DSA 需要自己的密钥对，请点「生成密钥对并保存」重新生成。")
        lwe_error = ""
        try:
            module.decode_private_key(lwe_text)
        except ValueError as exc:
            lwe_error = str(exc)
        check("ML-DSA：载入 LWE 私钥时提示这是 LWE 私钥并给出重新生成指引",
              lwe_error == expected_lwe, lwe_error)
        lwe_path = os.path.join(root, "lwe_secret.lwepk")
        with open(lwe_path, "w", encoding="ascii", newline="\n") as stream:
            stream.write(lwe_text)
        lwe_file_error = ""
        try:
            module.read_private_key(lwe_path)
        except ValueError as exc:
            lwe_file_error = str(exc)
        check("ML-DSA：从 .lwepk 文件载入也给出同样的友好提示",
              lwe_file_error == expected_lwe, lwe_file_error)
        binary_lwe_path = os.path.join(root, "binary_lwe.lwepk")
        with open(binary_lwe_path, "wb") as stream:
            stream.write(b"PK\x03\x04\x00\xff\xfe")
        binary_lwe_error = ""
        try:
            module.read_private_key(binary_lwe_path)
        except ValueError as exc:
            binary_lwe_error = str(exc)
        check("ML-DSA：无口令的二进制 .lwepk 也识别为 LWE 私钥",
              binary_lwe_error == expected_lwe, binary_lwe_error)

        rsa_pair = rsa.generate_key_pair(1024)
        rsa_path = os.path.join(root, "rsa_private.pem")
        with open(rsa_path, "wb") as stream:
            stream.write(rsa_pair.private_pem)
        rsa_error = ""
        try:
            module.read_private_key(rsa_path)
        except ValueError as exc:
            rsa_error = str(exc)
        check("ML-DSA：载入 RSA PEM 私钥时提示不能用于 ML-DSA 签名并指引重新生成",
              rsa_error.startswith("这是 RSA/ECC 的 PEM 私钥，不能用于 ML-DSA 签名。")
              and "生成密钥对并保存" in rsa_error, rsa_error)
        ecc_pair = ecc.generate_key_pair()
        ecc_error = ""
        try:
            module.decode_private_key(ecc_pair.private_pem)
        except ValueError as exc:
            ecc_error = str(exc)
        check("ML-DSA：载入 ECC PEM 私钥时也给出不能用于 ML-DSA 签名的提示",
              "RSA/ECC 的 PEM 私钥" in ecc_error
              and "不能用于 ML-DSA 签名" in ecc_error
              and "生成密钥对并保存" in ecc_error, ecc_error)
        wrong_kind_error = ""
        try:
            module.decode_private_key(module.format_public_key(
                pair.algorithm, pair.public_key))
        except ValueError as exc:
            wrong_kind_error = str(exc)
        check("ML-DSA：把 ML-DSA 公钥当私钥时会提示应选 .mldsask",
              "公钥，不是私钥" in wrong_kind_error and ".mldsask" in wrong_kind_error,
              wrong_kind_error)

    import builtins
    import importlib

    original_import = builtins.__import__

    def blocked_import(name, *args, **kwargs):
        if name == "pqcrypto" or name.startswith("pqcrypto."):
            raise ImportError("模拟未安装 pqcrypto")
        return original_import(name, *args, **kwargs)

    builtins.__import__ = blocked_import
    try:
        importlib.reload(module)
        check("ML-DSA：缺 pqcrypto 时模块仍可导入且标记不可用",
              not module.available(), module.available())
        errors = []
        for call in (module.keygen,
                     lambda: module.sign(b"", b""),
                     lambda: module.verify(b"", b"", b"")):
            try:
                call()
            except module.MlDsaUnavailableError as exc:
                errors.append(str(exc))
        note = module.dependency_error()
        check("ML-DSA：缺 pqcrypto 时 keygen/sign/verify 都抛中文错误",
              len(errors) == 3
              and all("pqcrypto" in item and "pip install pqcrypto" in item
                      and any("\u4e00" <= char <= "\u9fff" for char in item)
                      for item in errors), errors)
        check("ML-DSA：缺库提示说明未安装及安装方法",
              "未安装" in note and "pip install pqcrypto" in note, note)
    finally:
        builtins.__import__ = original_import
        importlib.reload(module)
    check("ML-DSA：恢复 pqcrypto 后后端重新可用", module.available())


def test_sudoku_zk():
    import random
    zk = sudoku_zk

    check("数独 ZK：内置至少 4 道题，编号连续、难度从易到难、线索数各不相同",
          len(zk.PUZZLES) >= 4
          and [p.number for p in zk.PUZZLES] == list(range(1, len(zk.PUZZLES) + 1))
          and [p.level for p in zk.PUZZLES] == ["入门", "简单", "中等", "困难"]
          and all(a.clue_count > b.clue_count
                  for a, b in zip(zk.PUZZLES, zk.PUZZLES[1:]))
          and len({p.clues for p in zk.PUZZLES}) == len(zk.PUZZLES),
          [(p.number, p.level, p.clue_count) for p in zk.PUZZLES])
    for puzzle in zk.PUZZLES:
        clues_ok = (len(puzzle.clues) == 9 and all(len(row) == 9 for row in puzzle.clues)
                    and puzzle.clue_count == sum(1 for row in puzzle.clues for v in row if v)
                    and all(not clue or clue == puzzle.solution[r][c]
                            for r, row in enumerate(puzzle.clues)
                            for c, clue in enumerate(row))
                    and len({v for row in puzzle.clues for v in row if v}) == 9)
        check("数独 ZK：第 %d 题「%s」%d 个线索、与解一致、线索覆盖 1–9、完整解合法"
              % (puzzle.number, puzzle.level, puzzle.clue_count),
              clues_ok and puzzle.clue_count > 0 and zk.is_valid_solution(puzzle.solution)
              and zk.validate_solution(puzzle.solution)[0],
              (puzzle.level, puzzle.clue_count))
        check("数独 ZK：第 %d 题「%s」只有一个解（回溯求解器）" % (puzzle.number, puzzle.level),
              zk.count_solutions(puzzle.clues, 2) == 1,
              zk.count_solutions(puzzle.clues, 2))
    check("数独 ZK：默认别名指向第一题",
          zk.PUZZLE == zk.PUZZLES[0].clues and zk.SOLUTION == zk.PUZZLES[0].solution
          and zk.CLUE_COUNT == zk.PUZZLES[0].clue_count)

    broken = zk.swap_cells(zk.SOLUTION, (0, 0), (0, 1))
    ok, why = zk.validate_solution(broken)
    check("数独 ZK：对调同一行的两格仍是合法行，但列重复被判错",
          not ok and "第 1 列" in why and "出现了 2 次" in why and "缺少数字" in why, why)
    row_broken = zk.swap_cells(zk.SOLUTION, (0, 0), (1, 0))
    ok, why = zk.validate_solution(row_broken)
    check("数独 ZK：同列两格交换被校验抓到并指出第 1 行", not ok and "第 1 行" in why, why)
    latin = tuple(tuple((r + c) % 9 + 1 for c in range(9)) for r in range(9))
    ok, why = zk.validate_solution(latin)
    check("数独 ZK：行、列都合法的拉丁方仍因 3×3 宫被拒绝",
          not ok and "第 1 宫" in why, why)
    check("数独 ZK：带空格或越界、形状不对的盘面返回 False 不抛异常",
          not zk.is_valid_solution([list(row) for row in zk.PUZZLE])
          and not zk.is_valid_solution([[0] * 9] * 9)
          and not zk.is_valid_solution([[1, 2]]))
    alt = zk.swap_digits(zk.SOLUTION, 1, 2)
    check("数独 ZK：全盘互换 1 和 2 仍是合法数独，但不再是本题的解",
          zk.is_valid_solution(alt) and alt != zk.SOLUTION
          and any(clue and alt[r][c] != clue
                  for r, row in enumerate(zk.PUZZLE) for c, clue in enumerate(row) if clue))

    salt = bytes(range(16))
    expected = hashlib.sha256(b"sudoku-zk-v2" + salt + b"\x05").hexdigest()
    digest = zk.commit(5, salt)
    check("数独 ZK：承诺 = SHA-256(域分隔 || 盐 || 单字节值) 的小写十六进制",
          digest == expected and len(digest) == 64 and digest == digest.lower(), digest)
    check("数独 ZK：同一值和盐可重算；换值或换盐都会变（同值不同盐哈希不同）",
          digest == zk.commit(5, salt) and digest != zk.commit(6, salt)
          and digest != zk.commit(5, bytes(range(1, 17))))
    check("数独 ZK：承诺用了 v2 域分隔，不是裸的 SHA-256(盐 || 值)",
          digest != hashlib.sha256(salt + b"\x05").hexdigest()
          and digest != hashlib.sha256(b"\x05" + salt).hexdigest()
          and zk.DOMAIN == b"sudoku-zk-v2")
    for label, action in (("16 字节以下的盐", lambda: zk.commit(5, b"short")),
                          ("值 0", lambda: zk.commit(0, salt)),
                          ("值 10", lambda: zk.commit(10, salt))):
        try:
            action()
        except ValueError:
            rejected = True
        else:
            rejected = False
        check("数独 ZK：承诺拒绝%s" % label, rejected)

    sigma = (2, 3, 4, 5, 6, 7, 8, 9, 1)
    salts = tuple(bytes([index]) + b"S" * 15 for index in range(81))
    r = zk.new_round(zk.SOLUTION, zk.PUZZLE, sigma, salts)
    check("数独 ZK：new_round 产生 81 个 64 位十六进制承诺",
          len(r.commitments) == 81 and all(len(c) == 64 for c in r.commitments)
          and len(set(r.commitments)) == 81)
    expected_values = tuple(sigma[v - 1] for row in zk.SOLUTION for v in row)
    check("数独 ZK：承诺值是 σ(solution)（按 σ[d-1] 取像）",
          r.values == expected_values and len(r.values) == 81)
    check("数独 ZK：逐格承诺等于 commit(σ(solution), salt)",
          all(r.commitments[i] == zk.commit(expected_values[i], salts[i])
              for i in range(81)))
    fresh1, fresh2 = zk.random_round(), zk.random_round()
    check("数独 ZK：每轮随机 σ 都是 1–9 的排列",
          sorted(fresh1.sigma) == list(range(1, 10))
          and sorted(fresh2.sigma) == list(range(1, 10)))
    check("数独 ZK：每轮 81 个盐各不相同且至少 16 字节",
          len(set(fresh1.salts)) == 81 and all(len(s) >= 16 for s in fresh1.salts))
    check("数独 ZK：两次新轮的 σ、盐与承诺都不同（同值不同轮不同哈希）",
          fresh1.sigma != fresh2.sigma and fresh1.salts != fresh2.salts
          and fresh1.commitments != fresh2.commitments
          and all(a != b for a, b in zip(fresh1.commitments, fresh2.commitments)))
    check("数独 ZK：new_round 不替作弊者校验错解，错解也能先承诺",
          len(zk.new_round(broken, zk.PUZZLE, sigma, salts).commitments) == 81)
    for label, bad_sigma, bad_salts in (
            ("重复数字的 σ", (1, 1, 2, 3, 4, 5, 6, 7, 8), salts),
            ("只有 80 个盐", sigma, salts[:80]),
            ("某个盐不足 16 字节", sigma, (b"x" * 15,) + salts[1:])):
        try:
            zk.new_round(zk.SOLUTION, zk.PUZZLE, bad_sigma, bad_salts)
        except ValueError:
            rejected = True
        else:
            rejected = False
        check("数独 ZK：new_round 拒绝%s" % label, rejected)

    check("数独 ZK：27 个单元 + 线索核对 = 28 种挑战，名称互不重复",
          len(zk.UNITS) == 27 and zk.CHALLENGE_COUNT == 28
          and len(zk.CHALLENGES) == 28 and len(set(zk.CHALLENGES)) == 28
          and zk.CHALLENGES[0] == zk.CLUE_CHALLENGE
          and [u.key for u in zk.UNITS[:9]] == ["row-%d" % i for i in range(9)]
          and [u.key for u in zk.UNITS[9:18]] == ["col-%d" % i for i in range(9)]
          and [u.key for u in zk.UNITS[18:]] == ["box-%d" % i for i in range(9)])
    check("数独 ZK：每个单元 9 格；每格恰好属于所在的行、列、宫 3 个单元",
          all(len(u.cells) == 9 and len(set(u.cells)) == 9 for u in zk.UNITS)
          and all(sum(index in u.cells for u in zk.UNITS) == 3 for index in range(81))
          and tuple(zk.UNITS[0].cells) == tuple(range(9))
          and tuple(zk.UNITS[9].cells) == tuple(range(0, 81, 9))
          and tuple(zk.UNITS[18].cells) == (0, 1, 2, 9, 10, 11, 18, 19, 20))
    clues_cells = zk.revealed_cells(zk.CLUE_CHALLENGE, zk.PUZZLE)
    check("数独 ZK：revealed_cells 对线索核对此题给出全部线索格，对单元给 9 格",
          len(clues_cells) == zk.CLUE_COUNT == 36
          and all(zk.PUZZLE[i // 9][i % 9] for i in clues_cells)
          and zk.revealed_cells("row-0", zk.PUZZLE) == tuple(range(9)))
    check("数独 ZK：挑战名和说明覆盖线索核对、行、列、宫",
          zk.challenge_title(zk.CLUE_CHALLENGE) == "线索核对"
          and zk.challenge_title("box-0") == "第 1 宫"
          and "σ" in zk.challenge_label(zk.CLUE_CHALLENGE)
          and "第 1 列" in zk.challenge_label("col-0"))
    try:
        zk.revealed_cells("row-9", zk.PUZZLE)
    except ValueError:
        rejected = True
    else:
        rejected = False
    check("数独 ZK：未知挑战名被拒绝", rejected)
    rng = random.Random(2026)
    seen = {zk.random_challenge(rng) for _ in range(1000)}
    check("数独 ZK：随机挑战等概率抽签并覆盖全部 28 种",
          seen == set(zk.CHALLENGES), len(seen))

    honest_failures = []
    unit_openings_ok = True
    clue_openings_ok = True
    wipe_ok = True
    for puzzle in zk.PUZZLES:
        for challenge in zk.CHALLENGES:
            rr = zk.random_round(puzzle.solution, puzzle.clues)
            sigma_before = rr.sigma
            values_before = rr.values
            salts_before = rr.salts
            ok, why = zk.answer(rr, challenge)
            if not ok:
                honest_failures.append((puzzle.number, challenge, why))
            opened = {i for i in range(81) if rr.answer.values[i] is not None}
            wanted = set(zk.revealed_cells(challenge, puzzle.clues))
            if challenge == zk.CLUE_CHALLENGE:
                clue_openings_ok = clue_openings_ok and (
                    ok and rr.answer.sigma == sigma_before
                    and opened == wanted
                    and all(rr.answer.values[i] == sigma_before[puzzle.flat_clues[i] - 1]
                            for i in wanted)
                    and all(rr.answer.salts[i] == salts_before[i] for i in wanted))
            else:
                unit_openings_ok = unit_openings_ok and (
                    ok and rr.answer.sigma is None and opened == wanted
                    and len(opened) == 9
                    and all(rr.answer.values[i] == values_before[i] for i in opened)
                    and sorted(rr.answer.values[i] for i in opened) == list(zk.DIGITS))
            wipe_ok = wipe_ok and rr.sigma is None and rr.values is None \
                and rr.salts is None and rr.answered and rr.answer is not None
    check("数独 ZK：4 道题的诚实证明者各能通过全部 28 种挑战",
          not honest_failures, honest_failures[:2])
    check("数独 ZK：行/列/宫挑战只打开该单元 9 格、9 值互不相同且不公布 σ",
          unit_openings_ok)
    check("数独 ZK：线索核对公布 σ、只打开线索格且值等于 σ(线索)", clue_openings_ok)
    check("数独 ZK：回答挑战后本轮 σ、盐和 81 个置换值立即从 Round 上移除", wipe_ok)

    honest = zk.random_round()
    ok_first, why_first = zk.answer(honest, "row-0")
    ok_again, why_again = zk.answer(honest, zk.CLUE_CHALLENGE)
    check("数独 ZK：同一轮只能回答一个挑战，第二次被拒绝",
          ok_first and ok_again is False and "只能回答一个挑战" in why_again
          and honest.challenge == "row-0" and honest.answer.challenge == "row-0",
          why_again)
    cancelled = zk.random_round()
    zk.cancel_round(cancelled)
    ok_cancelled, why_cancelled = zk.answer(cancelled, "row-0")
    check("数独 ZK：cancel_round 作废一轮并清掉 σ、盐、值和旧回答",
          cancelled.answered and cancelled.sigma is None and cancelled.values is None
          and cancelled.salts is None and cancelled.answer is None
          and ok_cancelled is False and "作废" in why_cancelled, why_cancelled)

    base = zk.random_round()
    ok_base, why_base = zk.answer(base, "row-0")
    opening = base.answer
    first_cell = zk.UNITS[0].cells[0]
    bad_values = list(opening.values)
    bad_values[first_cell] = bad_values[first_cell] % 9 + 1
    bad_value = zk.Opening(challenge=opening.challenge, sigma=opening.sigma,
                           values=tuple(bad_values), salts=opening.salts)
    ok_bad, why_bad = zk.verify(base.commitments, base.clues, bad_value)
    check("数独 ZK：改掉一个打开的值，验证指出承诺不匹配",
          ok_base and ok_bad is False and "第 1 行第 1 列" in why_bad
          and "承诺不匹配" in why_bad, why_bad)
    bad_salts = list(opening.salts)
    bad_salts[first_cell] = bytes([bad_salts[first_cell][0] ^ 1]) + bad_salts[first_cell][1:]
    bad_salt = zk.Opening(challenge=opening.challenge, sigma=opening.sigma,
                          values=opening.values, salts=tuple(bad_salts))
    ok_salt, why_salt = zk.verify(base.commitments, base.clues, bad_salt)
    check("数独 ZK：改掉一个打开的盐，验证指出承诺不匹配",
          ok_base and ok_salt is False and "承诺不匹配" in why_salt, why_salt)
    missing_values = list(opening.values)
    missing_values[first_cell] = None
    missing = zk.Opening(challenge=opening.challenge, sigma=opening.sigma,
                         values=tuple(missing_values), salts=opening.salts)
    ok_missing, why_missing = zk.verify(base.commitments, base.clues, missing)
    check("数独 ZK：单元挑战缺一格没有打开会被拒绝",
          ok_missing is False and "没有打开" in why_missing, why_missing)

    constant_board = tuple(tuple(1 for _ in range(9)) for _ in range(9))
    duplicate_round = zk.new_round(constant_board, zk.PUZZLE, sigma, salts)
    ok_dup, why_dup = zk.answer(duplicate_round, "row-0")
    check("数独 ZK：行内 9 个值全相同会被决定性拒绝并指出重复数字",
          ok_dup is False and "第 1 行不合法" in why_dup
          and "不是 1–9 各一次" in why_dup and "重复的数字有" in why_dup, why_dup)

    alt_round = zk.random_round(alt, zk.PUZZLE)
    ok_alt_clue, why_alt_clue = zk.answer(alt_round, zk.CLUE_CHALLENGE)
    check("数独 ZK：满足所有单元但不符合线索的盘面会被线索核对抓到",
          ok_alt_clue is False and "与线索不一致" in why_alt_clue, why_alt_clue)
    clue_round = zk.random_round()
    ok_clue, _why_clue = zk.answer(clue_round, zk.CLUE_CHALLENGE)
    without_sigma = zk.Opening(challenge=zk.CLUE_CHALLENGE, sigma=None,
                               values=clue_round.answer.values,
                               salts=clue_round.answer.salts)
    ok_no_sigma, why_no_sigma = zk.verify(clue_round.commitments, clue_round.clues,
                                          without_sigma)
    check("数独 ZK：线索核对缺少 σ 会被拒绝",
          ok_clue and ok_no_sigma is False and "必须公布 σ" in why_no_sigma, why_no_sigma)

    def results_for(board):
        outcome = {}
        for challenge in zk.CHALLENGES:
            rr = zk.new_round(board, zk.PUZZLE, sigma, salts)
            ok, why = zk.answer(rr, challenge)
            outcome[challenge] = (ok, why)
        return outcome

    alt_results = results_for(alt)
    alt_failing = [ch for ch in zk.CHALLENGES if not alt_results[ch][0]]
    check("数独 ZK：作弊证明者（答案 1↔2 对调）恰好过 27 个单元挑战，只在线索核对失败",
          alt_failing == [zk.CLUE_CHALLENGE] and len(zk.CHALLENGES) - len(alt_failing) == 27
          and "与线索不一致" in alt_results[zk.CLUE_CHALLENGE][1], alt_failing)
    broken_results = results_for(broken)
    broken_failing = [ch for ch in zk.CHALLENGES if not broken_results[ch][0]]
    check("数独 ZK：对调同一行两格后，列挑战决定性地指出第 1 列不合法",
          "col-0" in broken_failing and "col-1" in broken_failing
          and "第 1 列不合法" in broken_results["col-0"][1]
          and len(broken_failing) >= 1, broken_failing)
    latin_results = results_for(latin)
    latin_failing = [ch for ch in zk.CHALLENGES if not latin_results[ch][0]]
    check("数独 ZK：行、列合法但宫不合法的拉丁方，会被某个宫挑战抓住",
          any(ch.startswith("box-") for ch in latin_failing), latin_failing)

    random_rng = random.Random(20261221)
    candidates = [alt, broken, latin, constant_board, tuple(tuple(reversed(row)) for row in zk.SOLUTION)]
    for _ in range(8):
        flat_random = [random_rng.randrange(1, 10) for _ in range(81)]
        candidates.append(tuple(tuple(flat_random[r * 9:(r + 1) * 9]) for r in range(9)))
    all_pass_implies_solution = True
    max_passes = 0
    at_least_one_catches = True
    for board in candidates:
        outcome = results_for(board)
        passed = sum(1 for ok, _why in outcome.values() if ok)
        matches_clues = all(not clue or board[r][c] == clue
                            for r, row in enumerate(zk.PUZZLE)
                            for c, clue in enumerate(row) if clue)
        is_solution = zk.is_valid_solution(board) and matches_clues
        all_pass_implies_solution = all_pass_implies_solution and ((passed == 28) == is_solution)
        at_least_one_catches = at_least_one_catches and (passed < 28)
        max_passes = max(max_passes, passed)
    check("数独 ZK：任意错误着色至少有一种挑战会拒绝（抽样棋盘与拉丁方）", at_least_one_catches)
    check("数独 ZK：同一份承诺 28 种挑战全过 ⇔ 逆 σ 后就是题面的合法解",
          all_pass_implies_solution)
    check("数独 ZK：错误着色最多过 27 种挑战，达到 27/28 的声不足上界",
          max_passes == 27 and max_passes / 28 == zk.soundness_error(1),
          (max_passes, zk.soundness_error(1)))

    sim_all_ok = True
    sim_shapes_same = True
    for challenge in zk.CHALLENGES:
        sim = zk.simulate_for(zk.PUZZLE, challenge, random.Random(7))
        ok, why = zk.answer(sim, challenge)
        sim_all_ok = sim_all_ok and ok and sim.guessed_challenge == challenge
        opened = {i for i in range(81) if sim.answer.values[i] is not None}
        sim_shapes_same = sim_shapes_same and (
            opened == set(zk.revealed_cells(challenge, zk.PUZZLE))
            and ((sim.answer.sigma is not None) == (challenge == zk.CLUE_CHALLENGE)))
    check("数独 ZK：模拟器不知道解，也能为 28 种挑战各造出一份能通过该挑战的承诺",
          sim_all_ok)
    check("数独 ZK：模拟器打开的格子与是否公布 σ，和诚实者同一挑战的形状一致",
          sim_shapes_same)
    rng = random.Random(99)
    guesses = {zk.simulate(zk.PUZZLE, rng).guessed_challenge for _ in range(1000)}
    check("数独 ZK：完整模拟器先猜挑战，1000 次覆盖全部 28 种",
          guesses == set(zk.CHALLENGES), len(guesses))
    wrong_guess_caught = True
    for challenge in ("row-0", "clue"):
        sim = zk.simulate_for(zk.PUZZLE, challenge, random.Random(5))
        wrong = "clue" if challenge != "clue" else "col-0"
        ok_wrong, _why_wrong = zk.answer(sim, wrong)
        wrong_guess_caught = wrong_guess_caught and (ok_wrong is False)
    check("数独 ZK：模拟器押错挑战会被抓（押单元、押线索各一例）", wrong_guess_caught)
    sim = zk.simulate_for(zk.PUZZLE, "row-0", random.Random(5))
    ok_sim, _why_sim = zk.answer(sim, "row-0")
    ok_sim_again, why_sim_again = zk.answer(sim, "row-1")
    check("数独 ZK：模拟器的一轮也只能回答一次",
          ok_sim and ok_sim_again is False and "只能回答一个挑战" in why_sim_again,
          why_sim_again)

    multi = zk.run_rounds(zk.SOLUTION, zk.PUZZLE, 5, random.Random(2026))
    check("数独 ZK：多轮驱动接口诚实者 5 轮全过，每轮都给出挑战、结果与原因",
          len(multi) == 5 and all(ok for _ch, ok, _why in multi)
          and all(ch in zk.CHALLENGES for ch, _ok, _why in multi)
          and all(why for _ch, _ok, why in multi)
          and zk.run_rounds(zk.SOLUTION, zk.PUZZLE, 0) == ())
    multi_bad = zk.run_rounds(alt, zk.PUZZLE, 100, random.Random(2026))
    check("数独 ZK：多轮驱动接口里作弊盘面会被抓，不是每轮都能蒙混",
          len(multi_bad) == 100
          and any(not ok for _ch, ok, _why in multi_bad)
          and sum(1 for _ch, ok, _why in multi_bad if ok) < 100)
    try:
        zk.run_rounds(zk.SOLUTION, zk.PUZZLE, -1)
    except ValueError:
        rejected = True
    else:
        rejected = False
    check("数独 ZK：多轮驱动拒绝负轮数", rejected)
    check("数独 ZK：声不足：0 轮 1，1 轮 27/28，3 轮 (27/28)^3",
          zk.cheating_success_probability(0) == 1.0
          and zk.cheating_success_probability(1) == 27 / 28
          and zk.cheating_success_probability(3) == (27 / 28) ** 3
          and zk.cheating_success_probability(2) == zk.soundness_error(2))
    check("数独 ZK：k 轮声不足 (27/28)^k，随轮数下降",
          abs(zk.soundness_error(10) - (27 / 28) ** 10) < 1e-12
          and abs(zk.soundness_error(100) - (27 / 28) ** 100) < 1e-12
          and zk.soundness_error(5) < zk.soundness_error(4)
          and abs(zk.soundness_error(1) - zk.soundness_error(0)) > 0.03)
    try:
        zk.soundness_error(-1)
    except ValueError:
        rejected = True
    else:
        rejected = False
    check("数独 ZK：负轮数的声不足计算被拒绝", rejected)
    check("数独 ZK：旧的两挑战 API 已删除，不留死代码",
          not any(hasattr(zk, name) for name in (
              "challenge_a", "challenge_b", "verify_a", "verify_b",
              "simulate_a", "simulate_b", "OpeningA", "OpeningB")))

HELP_KEYWORDS = {
    "HELP_INTRO": "CrownYou",
    "HELP_RSA": "RSA",
    "HELP_SIGN": "数字签名",
    "HELP_ECC": "ECC",
    "HELP_ECC_SIGN": "ECC",
    "HELP_DH": "DH",
    "HELP_SHAMIR": "Shamir",
    "HELP_AES": "AES",
    "HELP_CKKS": "CKKS",
    "HELP_HASH": "哈希算法",
    "HELP_VIDEO_LOGO": "logo",
    "HELP_NEAREST": "最近邻插值法",
    "HELP_HIDE_ZIP": ".zip",
    "HELP_ZERO_WIDTH": "零宽度字符",
    "HELP_QR_CONFUSE": "二维码",
    "HELP_INVISIBLE_QR": "二维码",
    "HELP_TWO_FACES": "幻影坦克",
    "HELP_BRIGHTNESS": "光棱坦克",
    "HELP_FOURIER": "盲水印",
    "HELP_HSV": "HSV",
    "HELP_BASE64": "base64",
    "HELP_FANCY": "花式字体",
    "HELP_ANTI": "近形字",
    "HELP_VERTICAL": "纵向排列",
    "HELP_RS": "ReedSolomon",
    "HELP_LATTICE": "格",
    "HELP_ZERO_KNOWLEDGE": "零知识",
}


def test_help_texts():
    """帮助正文与 Tkinter 版共用 HelpTexts.py，每段都要完整、可显示。"""
    check("帮助正文文件存在", os.path.isfile(helptexts.SHARED_PATH), helptexts.SHARED_PATH)
    texts = helptexts.load()
    names = sorted(name for name in dir(texts) if name.startswith("HELP_"))
    check("帮助正文共 27 段", len(names) == 27, len(names))
    check("预期的帮助主题都有常量", not (set(HELP_KEYWORDS) - set(names)),
          sorted(set(HELP_KEYWORDS) - set(names)))
    for name in names:
        value = getattr(texts, name)
        check("%s 非空且超过 100 字" % name,
              isinstance(value, str) and len(value) > 100, len(value))
        keyword = HELP_KEYWORDS.get(name, "")
        check("%s 含关键词「%s」" % (name, keyword),
              bool(keyword) and keyword in value, keyword)


def test_help_index_order():
    """帮助索引的主题表与顺序在页面模块里；没装 PySide6 时跳过，不拖累纯逻辑测试。"""
    try:
        from app.pages.help_index import topics
    except ImportError as exc:
        print("SKIP  帮助索引顺序：%s" % exc)
        return
    entries = topics()
    check("帮助主题共 28 个", len(entries) == 28, len(entries))
    keys = [entry.key for entry in entries]
    check("门限签名主题排在 ECC 数字签名之后",
          "tss" in keys and "ecc_sign" in keys
          and keys.index("tss") == keys.index("ecc_sign") + 1, keys)
    check("门限签名主题正文与 INTRO_TEXT 一致",
          entries[keys.index("tss")].text == threshold.intro_text())
    check("格密码主题排在 AES 对称加解密之后",
          "lattice" in keys and "aes" in keys
          and keys.index("lattice") == keys.index("aes") + 1, keys)
    check("格密码主题正文与 HELP_LATTICE 一致",
          entries[keys.index("lattice")].text == helptexts.load().HELP_LATTICE)
    check("零知识证明主题排在格密码主题之后",
          "sudoku_zk" in keys and keys.index("sudoku_zk") == keys.index("lattice") + 1,
          keys)
    check("零知识证明主题正文与 HELP_ZERO_KNOWLEDGE 一致",
          entries[keys.index("sudoku_zk")].text
          == helptexts.load().HELP_ZERO_KNOWLEDGE)


def main():
    print("── 哈希 ──")
    test_hash()
    print("\n── 零宽度字符 ──")
    test_zero_width()
    print("\n── Base64 与字体 ──")
    test_encoding()
    test_fancy()
    print("\n── 文件摘要与密码 ──")
    test_file_hash()
    test_aes_digest()
    test_password()
    print("\n── 手动密钥 ──")
    test_manual_key()
    print("\n── AES 文字加解密 ──")
    test_aes_word()
    print("\n── AES 文件加解密 ──")
    test_aes_file()
    print("\n── RSA ──")
    test_rsa()
    print("\n── RSA 文件加解密 ──")
    test_rsa_file()
    print("\n── RSA 数字签名 ──")
    test_rsa_sign()
    print("\n── ECC ──")
    test_ecc_key()
    print("\n── ECC 文字加解密 ──")
    test_ecc_word()
    print("\n── ECC 文件加解密 ──")
    test_ecc_file()
    print("\n── ECC 数字签名 ──")
    test_ecc_sign()
    print("\n── 门限签名（t-of-n）──")
    test_threshold()
    print("\n── 门限签名文件 ──")
    test_threshold_sign_file()
    print("\n── 门限斑马线区间与签名文件 ──")
    test_threshold_zebra_ranges_and_signature_file()
    print("\n── 图像隐写 ──")
    test_stego()
    print("\n── 图像处理与标签 ──")
    test_imaging()
    print("\n── RS 纠错 ──")
    test_reedsolomon()
    print("\n── 抗关键字审核 ──")
    test_anticensor()
    print("\n── 文字纵向排列 ──")
    test_vertical()
    print("\n── CKKS 同态加密 ──")
    test_ckks()
    print("\n── 视频 Logo 振动法 ──")
    test_video()
    print("\n── DH 密钥交换 ──")
    test_dh()
    print("\n── Shamir 秘密分享 ──")
    test_shamir()
    print("\n── 格密码 ──")
    test_lattice()
    print("\n── 斑马线小文件回退：五页对齐原版 ──")
    test_zebra_small_file_parity()
    print("\n── ML-KEM 标准算法 ──")
    test_mlkem()
    print("\n── ML-DSA 数字签名 ──")
    test_mldsa()
    print("\n── 帮助正文 ──")
    test_help_texts()
    print("\n── 帮助索引 ──")
    test_help_index_order()
    print("\n── 数独零知识证明 ──")
    test_sudoku_zk()
    print("\n共 %d 项检查，失败 %d 项。" % (COUNT[0], len(FAILS)))
    for item in FAILS:
        print("  - " + item)
    print("ALL PASS" if not FAILS else "HAS FAILURES")
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
