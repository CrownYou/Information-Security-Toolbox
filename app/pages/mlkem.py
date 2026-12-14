# -*- coding: utf-8 -*-
"""ML-KEM 标准算法对照页：用 pqcrypto 跑 ML-KEM-768/1024，并与教学 LWE 比体积和速度。"""
import os
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QTableWidget,
    QTableWidgetItem, QWidget,
)

from app.core import lattice
from app.pages.base import PageBase
from app.tasks import run_async
from app.theme import C, R, SPACE
from app.widgets import TextArea, hint, make_button

PQC_ERROR = ""
try:
    from pqcrypto.kem import ml_kem_768
except Exception as exc:            # noqa: BLE001 - 缺依赖时页面要能打开
    ml_kem_768 = None
    PQC_ERROR = "没有找到 pqcrypto 的 ML-KEM-768：%s。" % exc
try:
    from pqcrypto.kem import ml_kem_1024
except Exception as exc:            # noqa: BLE001
    ml_kem_1024 = None
    PQC_ERROR += "没有找到 pqcrypto 的 ML-KEM-1024：%s。" % exc

PQC_AVAILABLE = ml_kem_768 is not None and ml_kem_1024 is not None
if not PQC_AVAILABLE:
    PQC_ERROR += "按钮已禁用；先执行 pip install pqcrypto，再重新打开本页。"

ALGORITHMS = ("ML-KEM-768", "ML-KEM-1024")
KEM_MODULES = {"ML-KEM-768": ml_kem_768, "ML-KEM-1024": ml_kem_1024}
LWE_TITLE = "教学 LWE（128/256/12289）"
LWE_PARAMS = lattice.LweParams(128, 256, 12289, 3.2)
SESSION_BYTES = 32

TABLE_HEADERS = ("方案", "公钥", "私钥", "密文", "共享密钥",
                 "密钥生成", "封装", "解封装")
TABLE_ROWS = ("ML-KEM-768", "ML-KEM-1024", LWE_TITLE)
STEP_LABELS = (("keygen", "密钥生成"), ("encaps", "封装"), ("decaps", "解封装"))


def page_qss():
    return """
QTableWidget {
    background: %(surface)s;
    alternate-background-color: %(muted)s;
    border: 1px solid %(border)s;
    border-radius: %(radius)dpx;
    gridline-color: %(border)s;
}
QTableWidget::item { padding: 5px 8px; }
QHeaderView::section {
    background: %(muted)s;
    color: %(text_muted)s;
    border: none;
    border-bottom: 1px solid %(border)s;
    padding: 5px 8px;
}
""" % {
        "surface": C.surface,
        "muted": C.surface_muted,
        "border": C.border,
        "text_muted": C.text_muted,
        "radius": R["control"],
    }


def _average(call, repeats=1):
    """重复执行 call，返回 (最后一次的结果, 平均毫秒数)。"""
    repeats = max(1, int(repeats))
    started = time.perf_counter()
    value = None
    for _index in range(repeats):
        value = call()
    return value, (time.perf_counter() - started) * 1000.0 / repeats


def bench_kem(kem, keygen_repeats=3, repeats=5):
    """跑一遍 ML-KEM 并计时，返回各步耗时与长度。"""
    (public_key, secret_key), keygen_ms = _average(kem.keygen, keygen_repeats)
    (ciphertext, shared), encaps_ms = _average(lambda: kem.encaps(public_key), repeats)
    shared_again, decaps_ms = _average(lambda: kem.decaps(secret_key, ciphertext), repeats)
    if shared_again != shared:
        raise ValueError("ML-KEM 封装与解封装的共享密钥不一致")
    return {
        "public": len(public_key), "secret": len(secret_key),
        "ciphertext": len(ciphertext), "shared": len(shared),
        "keygen_ms": keygen_ms, "encaps_ms": encaps_ms, "decaps_ms": decaps_ms,
    }


def bench_lwe(params=None, repeats=2):
    """用教学 LWE 加密 32 字节会话密钥并计时；体积按 .lwekey 的 int32 布局算。"""
    params = LWE_PARAMS if params is None else params
    keys, keygen_ms = _average(lambda: lattice.keygen(params), 1)
    session = os.urandom(SESSION_BYTES)
    (ciphertexts, _info), encaps_ms = _average(
        lambda: lattice.encrypt_bytes(params, keys, session), repeats)
    blob = lattice.pack_ciphertext(params, ciphertexts, SESSION_BYTES)

    def decapsulate():
        kem_params, boxes, length = lattice.unpack_ciphertext(blob)
        return lattice.decrypt_bytes(kem_params, keys["s"], boxes, length=length)

    (plain, _stats), decaps_ms = _average(decapsulate, repeats)
    if plain != session:
        raise ValueError("教学 LWE 的封装与解封装结果不一致")
    public_bytes = (params.m * params.n + params.m) * 4
    return {
        "public": public_bytes, "secret": params.n * 4,
        "ciphertext": len(blob), "shared": SESSION_BYTES,
        "keygen_ms": keygen_ms, "encaps_ms": encaps_ms, "decaps_ms": decaps_ms,
    }


def ms_text(value):
    return "—" if value is None else "%.2f ms" % value


def bytes_text(value):
    return "—" if value is None else "%d B" % value


class MlKemPage(PageBase):
    def __init__(self):
        super().__init__(
            "ML-KEM 标准算法对照",
            "用 pqcrypto 的 ML-KEM-768 / ML-KEM-1024 走一遍标准 KEM 流程：生成密钥、封装、"
            "解封装，显示长度和每一步的耗时，再和教学 LWE 页同参数（n=128、m=256、q=12289）"
            "的体积与速度放在一张表里对比。")
        self.setStyleSheet(page_qss())

        self.public_key = None
        self.secret_key = None
        self.ciphertext = None
        self.shared_secret = None
        self.shared_secret2 = None
        self.timings = {}
        self._busy = False
        self.table_rows = {
            title: {"public": None, "secret": None, "ciphertext": None, "shared": None,
                    "keygen": None, "encaps": None, "decaps": None}
            for title in TABLE_ROWS
        }

        algorithm_card = self.add_card("① 标准算法（pqcrypto）")
        row = QHBoxLayout()
        row.setSpacing(SPACE["sm"])
        algorithm_label = QLabel("算法")
        algorithm_label.setObjectName("SectionLabel")
        self.algorithm = QComboBox()
        self.algorithm.addItems(ALGORITHMS)
        row.addWidget(algorithm_label)
        row.addWidget(self.algorithm)
        row.addStretch(1)
        algorithm_holder = QWidget()
        algorithm_holder.setLayout(row)
        algorithm_card.add(algorithm_holder)

        action_row = QHBoxLayout()
        action_row.setSpacing(SPACE["sm"])
        self.keygen_button = make_button("生成密钥", "primary", self._keygen)
        self.encaps_button = make_button("封装", "primary", self._encaps)
        self.decaps_button = make_button("解封装", "primary", self._decaps)
        action_row.addWidget(self.keygen_button)
        action_row.addWidget(self.encaps_button)
        action_row.addWidget(self.decaps_button)
        action_row.addStretch(1)
        action_holder = QWidget()
        action_holder.setLayout(action_row)
        algorithm_card.add(action_holder)

        self.status = QLabel("等待开始")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: %s;" % C.text_muted)
        algorithm_card.add(self.status)

        self.sizes_label = QLabel("长度：尚未生成密钥")
        self.sizes_label.setWordWrap(True)
        algorithm_card.add(self.sizes_label)
        self.timing_label = QLabel("耗时：尚未运行")
        self.timing_label.setWordWrap(True)
        algorithm_card.add(self.timing_label)

        self.preview = TextArea(128, read_only=True)
        self.preview.setPlaceholderText("生成密钥、封装之后在这里显示各段字节的前 32 字节")
        algorithm_card.add(self.preview)

        self.dependency_note = QLabel(PQC_ERROR)
        self.dependency_note.setWordWrap(True)
        self.dependency_note.setStyleSheet("color: %s;" % C.danger)
        if PQC_AVAILABLE:
            algorithm_card.add(hint("pqcrypto 的接口：kem.keygen() 返回 (pk, sk)，"
                                    "kem.encaps(pk) 返回 (ct, ss)，kem.decaps(sk, ct) 返回 ss；"
                                    "共享密钥固定 32 字节。"))
        else:
            algorithm_card.add(self.dependency_note)
            for button in (self.keygen_button, self.encaps_button, self.decaps_button):
                button.setEnabled(False)

        compare_card = self.add_card("② 与教学 LWE 的体积和速度对比")
        compare_row = QHBoxLayout()
        compare_row.setSpacing(SPACE["sm"])
        self.bench_button = make_button("测算对比", "primary", self._benchmark)
        if not PQC_AVAILABLE:
            self.bench_button.setEnabled(False)
        compare_row.addWidget(self.bench_button)
        self.bench_status = QLabel("点「测算对比」跑一遍 ML-KEM-768、ML-KEM-1024 和教学 LWE。")
        self.bench_status.setWordWrap(True)
        self.bench_status.setStyleSheet("color: %s;" % C.text_muted)
        compare_row.addWidget(self.bench_status, 1)
        compare_holder = QWidget()
        compare_holder.setLayout(compare_row)
        compare_card.add(compare_holder)

        self.table = QTableWidget(len(TABLE_ROWS), len(TABLE_HEADERS))
        self.table.setHorizontalHeaderLabels(list(TABLE_HEADERS))
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setStretchLastSection(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setFixedHeight(168)
        compare_card.add(self.table)
        self._refresh_table()

        self.compare_note = QLabel(
            "教学 LWE 的公钥、私钥按 .lwekey 里的 int32 布局算；密文是 32 字节会话密钥的"
            "逐比特 LWE 密文（含 22 字节头）。速度是本机测得的平均值，换台机器数字会变，"
            "但量级关系不变。")
        self.compare_note.setWordWrap(True)
        self.compare_note.setStyleSheet("color: %s;" % C.text_muted)
        compare_card.add(self.compare_note)
        compare_card.add(hint("ML-KEM 的 768 / 1024 指 NIST 安全级别；两个方案都基于格上难题，"
                              "但 ML-KEM 用 Module-LWE、NTT 和 FO 变换，教学 LWE 只为了把噪声"
                              "和余量摊开给人看，两者密文不互通。"))

        self.algorithm.currentTextChanged.connect(self._algorithm_changed)

    def _kem(self):
        return KEM_MODULES.get(self.algorithm.currentText())

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _set_busy(self, busy):
        self._busy = busy
        enabled = not busy and PQC_AVAILABLE
        for button in (self.keygen_button, self.encaps_button, self.decaps_button):
            button.setEnabled(enabled)
        self.bench_button.setEnabled(not busy and PQC_AVAILABLE)

    def _algorithm_changed(self, _text):
        self.public_key = self.secret_key = self.ciphertext = None
        self.shared_secret = self.shared_secret2 = None
        self.timings.clear()
        self.sizes_label.setText("长度：尚未生成密钥")
        self.timing_label.setText("耗时：尚未运行")
        self._update_preview()
        self._say(self.status, "已切换算法，请重新生成密钥。")

    def _update_preview(self):
        lines = []
        for title, value in (("公钥", self.public_key), ("私钥", self.secret_key),
                             ("密文", self.ciphertext), ("共享密钥", self.shared_secret)):
            if value is None:
                lines.append("%s：尚无" % title)
            else:
                lines.append("%s（%d 字节，前 32 字节）：%s"
                             % (title, len(value), value[:32].hex()))
        if self.shared_secret is not None and self.shared_secret2 is not None:
            lines.append("解封装得到的共享密钥与封装结果%s。"
                         % ("一致" if self.shared_secret == self.shared_secret2 else "不一致"))
        self.preview.setPlainText("\n".join(lines))

    def _render_sizes(self):
        parts = []
        for label, value in (("公钥", self.public_key), ("私钥", self.secret_key),
                             ("密文", self.ciphertext), ("共享密钥", self.shared_secret)):
            if value is not None:
                parts.append("%s %d B" % (label, len(value)))
        self.sizes_label.setText("长度：" + "｜".join(parts) if parts else "长度：尚未生成密钥")

    def _render_timings(self):
        parts = ["%s %.2f ms" % (label, self.timings[key])
                 for key, label in STEP_LABELS if key in self.timings]
        self.timing_label.setText("耗时：" + "｜".join(parts) if parts else "耗时：尚未运行")

    def _row_for(self, algorithm, **values):
        self.table_rows[algorithm].update(values)
        self._refresh_table()

    def _refresh_table(self):
        for row, title in enumerate(TABLE_ROWS):
            values = self.table_rows[title]
            cells = (title,
                     bytes_text(values["public"]), bytes_text(values["secret"]),
                     bytes_text(values["ciphertext"]), bytes_text(values["shared"]),
                     ms_text(values["keygen"]), ms_text(values["encaps"]),
                     ms_text(values["decaps"]))
            for column, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if column:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight
                                          | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row, column, item)

    def _keygen(self):
        if not PQC_AVAILABLE or self._busy:
            return
        kem = self._kem()
        algorithm = self.algorithm.currentText()
        self._set_busy(True)
        self._say(self.status, "正在生成 %s 密钥…" % algorithm)

        def work():
            (public_key, secret_key), elapsed = _average(kem.keygen, 3)
            return algorithm, public_key, secret_key, elapsed

        run_async(self, work, self._on_keygen)

    def _on_keygen(self, result, error):
        self._set_busy(False)
        if error is not None:
            self._say(self.status, "密钥生成失败：%s" % error, C.danger)
            return
        algorithm, public_key, secret_key, elapsed = result
        self.public_key, self.secret_key = public_key, secret_key
        self.ciphertext = self.shared_secret = self.shared_secret2 = None
        self.timings = {"keygen": elapsed}
        self._render_sizes()
        self._render_timings()
        self._update_preview()
        self._row_for(algorithm, public=len(public_key), secret=len(secret_key),
                      keygen=elapsed, ciphertext=None, shared=None,
                      encaps=None, decaps=None)
        self._say(self.status,
                  "密钥生成完成：%s，公钥 %d 字节、私钥 %d 字节，耗时 %.2f ms。"
                  % (algorithm, len(public_key), len(secret_key), elapsed), C.success)

    def _encaps(self):
        if not PQC_AVAILABLE or self._busy:
            return
        if self.public_key is None:
            self._say(self.status, "请先生成密钥，封装需要公钥", C.danger)
            return
        kem = self._kem()
        algorithm = self.algorithm.currentText()
        public_key = self.public_key
        self._set_busy(True)
        self._say(self.status, "正在封装…")

        def work():
            (ciphertext, shared), elapsed = _average(lambda: kem.encaps(public_key), 5)
            return algorithm, ciphertext, shared, elapsed

        run_async(self, work, self._on_encaps)

    def _on_encaps(self, result, error):
        self._set_busy(False)
        if error is not None:
            self._say(self.status, "封装失败：%s" % error, C.danger)
            return
        algorithm, ciphertext, shared, elapsed = result
        self.ciphertext, self.shared_secret = ciphertext, shared
        self.shared_secret2 = None
        self.timings["encaps"] = elapsed
        self._render_sizes()
        self._render_timings()
        self._update_preview()
        self._row_for(algorithm, ciphertext=len(ciphertext), shared=len(shared),
                      encaps=elapsed, decaps=None)
        self._say(self.status,
                  "封装完成：密文 %d 字节，共享密钥 %d 字节，耗时 %.2f ms。"
                  % (len(ciphertext), len(shared), elapsed), C.success)

    def _decaps(self):
        if not PQC_AVAILABLE or self._busy:
            return
        if self.secret_key is None or self.ciphertext is None:
            self._say(self.status, "解封装需要私钥和密文：先生成密钥，再点「封装」", C.danger)
            return
        kem = self._kem()
        algorithm = self.algorithm.currentText()
        secret_key, ciphertext = self.secret_key, self.ciphertext
        self._set_busy(True)
        self._say(self.status, "正在解封装…")

        def work():
            shared, elapsed = _average(lambda: kem.decaps(secret_key, ciphertext), 5)
            return algorithm, shared, elapsed

        run_async(self, work, self._on_decaps)

    def _on_decaps(self, result, error):
        self._set_busy(False)
        if error is not None:
            self._say(self.status, "解封装失败：%s" % error, C.danger)
            return
        algorithm, shared, elapsed = result
        self.shared_secret2 = shared
        self.timings["decaps"] = elapsed
        self._render_timings()
        self._update_preview()
        self._row_for(algorithm, decaps=elapsed)
        same = self.shared_secret is not None and self.shared_secret == shared
        self._say(self.status,
                  "解封装完成：共享密钥 %d 字节，与封装结果%s；耗时 %.2f ms。"
                  % (len(shared), "一致" if same else "不一致", elapsed),
                  C.success if same else C.danger)

    def _benchmark(self):
        if not PQC_AVAILABLE or self._busy:
            return
        self._set_busy(True)
        self._say(self.bench_status, "正在测算 ML-KEM-768、ML-KEM-1024 与教学 LWE…")

        def work():
            rows = []
            for title, kem in (("ML-KEM-768", ml_kem_768), ("ML-KEM-1024", ml_kem_1024)):
                rows.append((title, bench_kem(kem)))
            rows.append((LWE_TITLE, bench_lwe()))
            return rows

        run_async(self, work, self._on_benchmarked)

    def _on_benchmarked(self, result, error):
        self._set_busy(False)
        if error is not None:
            self._say(self.bench_status, "测算失败：%s" % error, C.danger)
            return
        for title, values in result:
            self.table_rows[title].update({
                "public": values["public"], "secret": values["secret"],
                "ciphertext": values["ciphertext"], "shared": values["shared"],
                "keygen": values["keygen_ms"], "encaps": values["encaps_ms"],
                "decaps": values["decaps_ms"],
            })
        self._refresh_table()
        kem768 = dict(result)["ML-KEM-768"]
        kem1024 = dict(result)["ML-KEM-1024"]
        lwe = dict(result)[LWE_TITLE]
        size_ratio = lwe["ciphertext"] / float(kem768["ciphertext"])
        public_ratio = lwe["public"] / float(kem768["public"])
        speed_ratio = lwe["encaps_ms"] / max(kem768["encaps_ms"], 0.001)
        self._say(self.bench_status,
                  "测算完成：同一个 32 字节会话密钥，教学 LWE 的封装密文 %d 字节，是 "
                  "ML-KEM-768（%d 字节）的 %.1f 倍；公钥 %d 字节，是它的 %.1f 倍；"
                  "封装慢约 %.0f 倍。"
                  % (lwe["ciphertext"], kem768["ciphertext"], size_ratio,
                     lwe["public"], public_ratio, speed_ratio), C.success)
        self.compare_note.setText(
            "ML-KEM-768 的封装密文 %d 字节、ML-KEM-1024 的 %d 字节；教学 LWE 的封装密文 "
            "%d 字节（32 字节会话密钥逐比特加密，含 22 字节头）。速度是本机测得的平均值，"
            "换台机器数字会变，但量级关系不变。"
            % (kem768["ciphertext"], kem1024["ciphertext"], lwe["ciphertext"]))
