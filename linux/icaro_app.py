#!/usr/bin/env python3
"""Ícaro: aplicación de escritorio (Qt 6 / PySide6) de Proyecto Ícaro.

Se abre con  icaro app  o desde el menú de aplicaciones. Usa el mismo motor que la
terminal (icaro.py, en la misma carpeta) sin servidor web ni navegador.
"""
import html
import importlib.util
import os
import shutil
import subprocess
import sys
import threading
import time

from PySide6.QtCore import QByteArray, QObject, QPoint, QRect, QSize, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontDatabase, QIcon, QPainter, QPixmap, QSyntaxHighlighter, QTextCharFormat
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame,
    QHBoxLayout, QHeaderView, QLabel, QLayout, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit,
    QProgressBar, QPushButton, QScrollArea, QSpinBox, QSplitter, QStackedWidget, QTableWidget, QTableWidgetItem, QTabWidget,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

HERE = os.path.dirname(os.path.abspath(__file__))

C = {
    "bg": "#0b0a09", "bg2": "#11100e", "bg3": "#181613", "panel": "#100f0d",
    "line": "#24221f", "line2": "#363330", "line3": "#5a5650",
    "bone": "#d9d1c3", "bone2": "#b8b0a2", "dim": "#8b857a", "mute": "#5f5a52",
    "rust": "#e2683c", "sage": "#9dbb8a", "amber": "#e0a84a", "blood": "#e05a4f", "pink": "#f0a199", "cream": "#f0cf95",
}

ICONS = {
    "flask": '<path d="M9 3h6M10 3v6L4.5 19a1.5 1.5 0 0 0 1.3 2h12.4a1.5 1.5 0 0 0 1.3-2L14 9V3"/><path d="M7.5 14h9"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "cpu": '<rect x="6" y="6" width="12" height="12"/><rect x="9.5" y="9.5" width="5" height="5"/><path d="M9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3"/>',
    "shield": '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
    "monitor": '<rect x="3" y="4" width="18" height="12"/><path d="M8 20h8M12 16v4"/>',
    "alert": '<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18v.01"/>',
    "play": '<path d="M7 4l13 8-13 8z"/>',
    "stop": '<rect x="6" y="6" width="12" height="12"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "folder": '<path d="M3 6h6l2 2h10v11H3z"/>',
    "terminal": '<rect x="3" y="4" width="18" height="16"/><path d="M7 9l3 3-3 3M12 15h5"/>',
    "undo": '<path d="M9 14L4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/>',
    "copy": '<rect x="8" y="8" width="12" height="12"/><path d="M4 16V4h12"/>',
    "refresh": '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>',
}
STEP_ICONS = {"listar": "≡", "leer": "◇", "escribir": "✎", "parche": "±", "ejecutar": "$", "preguntar": "?", "responder": "●", "terminar": "✓"}
BASE_ACC = ["red", "git", "github", "ssh", "gpu", "pantalla", "sonido", "usb", "camara", "host"]
LABEL = {"red": "internet", "git": "identidad git", "github": "GitHub", "ssh": "SSH", "gpu": "GPU", "pantalla": "pantalla", "sonido": "sonido",
         "usb": "USB", "camara": "cámara", "host": "sin sandbox"}


def pick_font(candidates, fallback):
    families = set(QFontDatabase.families())
    for name in candidates:
        if name in families:
            return name
    return fallback


def svg_icon(name, color, size=18):
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="%s" stroke-width="1.7" '
           'stroke-linecap="round" stroke-linejoin="round">%s</svg>' % (color, ICONS[name]))
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    pix.setDevicePixelRatio(2)
    return QIcon(pix)


def logo_pixmap(size):
    path = os.path.join(HERE, "icaro.svg")
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.transparent)
    if os.path.isfile(path):
        painter = QPainter(pix)
        QSvgRenderer(path).render(painter)
        painter.end()
    pix.setDevicePixelRatio(2)
    return pix


def stylesheet(ui, mono, serif):
    return """
    * { font-family: "%(ui)s"; color: %(bone)s; }
    QMainWindow, QWidget#root, QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget { background: %(bg)s; }
    QDialog, QMessageBox { background: %(bg2)s; }
    QFrame#side { background: %(panel)s; border-right: 1px solid %(line2)s; }
    QLabel#brand { font-family: "%(ui)s"; font-size: 17px; font-weight: 800; letter-spacing: 2px; }
    QLabel#brandsub, QLabel.dim, QLabel[dim="1"] { color: %(dim)s; font-family: "%(mono)s"; font-size: 11px; }
    QPushButton[nav="1"] { text-align: left; padding: 0 12px; height: 38px; border: 1px solid transparent; background: transparent;
        font-family: "%(mono)s"; font-size: 11px; letter-spacing: 1.5px; color: %(bone2)s; }
    QPushButton[nav="1"]:hover { background: #15130f; color: %(bone)s; }
    QPushButton[nav="1"]:checked { background: %(bg3)s; border-color: %(line2)s; color: %(bone)s; }
    QLabel[eyebrow="1"] { font-family: "%(mono)s"; font-size: 10px; letter-spacing: 2px; color: %(dim)s; }
    QLabel[h1="1"] { font-family: "%(serif)s"; font-size: 32px; color: %(bone)s; }
    QLabel[h2="1"] { font-family: "%(mono)s"; font-size: 11px; letter-spacing: 1.5px; color: %(bone2)s; }
    QFrame[card="1"] { background: %(bg2)s; border: 1px solid %(line2)s; }
    QFrame[aviso="1"] { background: #1a0f0d; border: 1px solid #6b2b25; }
    QLabel[aviso_t="1"] { color: %(pink)s; font-family: "%(mono)s"; font-size: 11px; letter-spacing: 1.5px; font-weight: 600; }
    QLabel[warn="1"] { background: #1a150b; border: 1px solid #6b5426; color: %(cream)s; padding: 8px 10px; font-family: "%(mono)s"; font-size: 11px; }
    QLabel[err="1"] { background: #1a0f0d; border: 1px solid #6b2b25; color: %(pink)s; padding: 8px 10px; font-family: "%(mono)s"; font-size: 11px; }
    QLabel[okbox="1"] { background: #10150e; border: 1px solid #3f5236; color: %(bone)s; padding: 10px; }
    QLabel[field="1"] { font-family: "%(mono)s"; font-size: 10px; letter-spacing: 1.5px; color: %(dim)s; }
    QLineEdit, QPlainTextEdit, QSpinBox, QComboBox { background: %(bg)s; border: 1px solid %(line2)s; padding: 6px 9px; selection-background-color: %(bone)s; selection-color: %(bg)s; }
    QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QComboBox:focus { border-color: %(line3)s; }
    QLineEdit[mono="1"], QPlainTextEdit[mono="1"] { font-family: "%(mono)s"; font-size: 12px; }
    QComboBox::drop-down { border: 0; width: 22px; }
    QComboBox QAbstractItemView { background: %(bg2)s; border: 1px solid %(line2)s; selection-background-color: %(bg3)s; }
    QSpinBox::up-button, QSpinBox::down-button { width: 16px; background: %(bg3)s; border: 0; }
    QPushButton { background: transparent; border: 1px solid %(line2)s; padding: 0 14px; min-height: 34px; font-family: "%(mono)s"; font-size: 11px; letter-spacing: 1px; }
    QPushButton:hover { border-color: %(line3)s; background: #15130f; }
    QPushButton:disabled { color: %(mute)s; border-color: %(line)s; }
    QPushButton[kind="solid"] { background: %(bone)s; color: %(bg)s; border-color: %(bone)s; }
    QPushButton[kind="solid"]:hover { background: #ece5d8; }
    QPushButton[kind="rust"] { background: %(rust)s; color: #140b06; border-color: %(rust)s; font-weight: 600; }
    QPushButton[kind="rust"]:hover { background: #ee7a50; }
    QPushButton[kind="red"] { border-color: #7a312b; color: %(pink)s; }
    QPushButton[sm="1"] { min-height: 28px; padding: 0 10px; font-size: 10px; }
    QPushButton[chip="1"] { min-height: 26px; padding: 0 10px; font-size: 11px; color: %(bone2)s; letter-spacing: 0; }
    QPushButton[chip="1"]:checked { background: %(bone)s; color: %(bg)s; border-color: %(bone)s; }
    QPushButton[chip="1"][sens="1"] { border-color: #6b5426; color: %(cream)s; }
    QPushButton[chip="1"][sens="1"]:checked { background: %(pink)s; color: %(bg)s; border-color: %(pink)s; }
    QPushButton[chip="1"][ghost="1"] { border-style: dashed; }
    QLabel[state="1"] { font-family: "%(mono)s"; font-size: 10px; letter-spacing: 2px; padding: 5px 8px; border: 1px solid %(line2)s; color: %(bone2)s; }
    QLabel[state="1"][st="trabajando"] { color: %(amber)s; border-color: #6b5426; }
    QLabel[state="1"][st="terminado"] { color: %(sage)s; border-color: #3f5236; }
    QLabel[state="1"][st="error"] { color: %(pink)s; border-color: #6b2b25; }
    QFrame[pending="1"] { background: #1c110b; border: 1px solid %(rust)s; }
    QLabel[pending_t="1"] { color: %(rust)s; font-family: "%(mono)s"; font-size: 11px; letter-spacing: 2px; font-weight: 600; }
    QTreeWidget, QListWidget, QTableWidget { background: #080706; border: 1px solid %(line2)s; font-family: "%(mono)s"; font-size: 12px; outline: 0;
        alternate-background-color: #0c0b0a; gridline-color: %(line)s; }
    QTreeWidget::item, QListWidget::item { padding: 4px 2px; border-bottom: 1px solid %(line)s; }
    QTreeWidget::item:selected, QListWidget::item:selected, QTableWidget::item:selected { background: %(bg3)s; color: %(bone)s; }
    QHeaderView::section { background: %(bg2)s; color: %(dim)s; border: 0; border-bottom: 1px solid %(line2)s; padding: 7px 8px;
        font-family: "%(mono)s"; font-size: 10px; letter-spacing: 1.5px; }
    QTabWidget::pane { border: 1px solid %(line2)s; top: -1px; background: %(bg2)s; }
    QTabBar::tab { background: transparent; color: %(dim)s; padding: 9px 14px; border: 0; border-bottom: 2px solid transparent;
        font-family: "%(mono)s"; font-size: 10px; letter-spacing: 1.5px; }
    QTabBar::tab:selected { color: %(bone)s; border-bottom-color: %(rust)s; }
    QProgressBar { background: %(bg3)s; border: 0; max-height: 5px; min-height: 5px; }
    QProgressBar::chunk { background: %(rust)s; }
    QCheckBox::indicator, QTreeWidget::indicator, QListWidget::indicator { width: 14px; height: 14px; border: 1px solid %(line3)s; background: %(bg)s; }
    QCheckBox::indicator:checked, QListWidget::indicator:checked { background: %(rust)s; border-color: %(rust)s; }
    QListWidget::indicator:disabled { background: %(bg3)s; border-color: %(line)s; }
    QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
    QScrollBar::handle:vertical { background: %(line2)s; min-height: 30px; }
    QScrollBar:horizontal { background: transparent; height: 10px; margin: 0; }
    QScrollBar::handle:horizontal { background: %(line2)s; min-width: 30px; }
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background: none; border: 0; width: 0; height: 0; }
    QSplitter::handle { background: %(line)s; }
    QToolTip { background: %(bg3)s; color: %(bone)s; border: 1px solid %(line3)s; padding: 5px; }
    """ % dict(C, ui=ui, mono=mono, serif=serif)


def prop(widget, **props):
    for key, value in props.items():
        widget.setProperty(key, value)
    return widget


def label(text="", **props):
    lab = QLabel(text)
    lab.setWordWrap(props.pop("wrap", False))
    return prop(lab, **props)


def button(text, kind=None, icon=None, sm=False, cb=None):
    btn = QPushButton(text)
    if kind:
        btn.setProperty("kind", kind)
    if sm:
        btn.setProperty("sm", "1")
    if icon:
        btn.setIcon(svg_icon(icon, C["bg"] if kind in ("solid", "rust") else C["bone"], 14))
    btn.setCursor(Qt.PointingHandCursor)
    if cb:
        btn.clicked.connect(cb)
    return btn


def card():
    frame = QFrame()
    frame.setProperty("card", "1")
    box = QVBoxLayout(frame)
    box.setContentsMargins(16, 16, 16, 16)
    box.setSpacing(12)
    return frame, box


def compact(combo, chars=10):
    combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(chars)
    return combo


def field(caption, widget):
    wrap = QWidget()
    box = QVBoxLayout(wrap)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(5)
    box.addWidget(label(caption.upper(), field="1"))
    if isinstance(widget, QLayout):
        box.addLayout(widget)
    else:
        box.addWidget(widget)
    return wrap


def repolish(widget):
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()


class FlowLayout(QLayout):
    def __init__(self, parent=None, spacing=6):
        super().__init__(parent)
        self.items = []
        self.width_seen = 0
        self.height_seen = 0
        self.setSpacing(spacing)
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self.items.append(item)

    def count(self):
        return len(self.items)

    def itemAt(self, index):
        return self.items[index] if 0 <= index < len(self.items) else None

    def takeAt(self, index):
        return self.items.pop(index) if 0 <= index < len(self.items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self.arrange(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self.width_seen = rect.width()
        height = self.arrange(rect, False)
        if height != self.height_seen:
            self.height_seen = height
            QTimer.singleShot(0, self.invalidate)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self.items:
            if not item.isEmpty():
                size = size.expandedTo(item.minimumSize())
        if self.width_seen:
            size.setHeight(max(size.height(), self.heightForWidth(self.width_seen)))
        return size

    def arrange(self, rect, test):
        x, y, line, space = rect.x(), rect.y(), 0, self.spacing()
        for item in self.items:
            if item.isEmpty():
                continue
            hint = item.sizeHint()
            nxt = x + hint.width() + space
            if nxt - space > rect.right() + 1 and line > 0:
                x, y, line = rect.x(), y + line + space, 0
                nxt = x + hint.width() + space
            if not test:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x, line = nxt, max(line, hint.height())
        return y + line - rect.y()


class DiffHighlighter(QSyntaxHighlighter):
    def highlightBlock(self, text):
        fmt = QTextCharFormat()
        if text.startswith(("+++", "---", "@@", "#")):
            fmt.setForeground(QColor(C["mute"]))
        elif text.startswith("+"):
            fmt.setForeground(QColor("#f6b07f"))
        elif text.startswith("-"):
            fmt.setForeground(QColor(C["pink"]))
        else:
            return
        self.setFormat(0, len(text), fmt)


class Bg(QObject):
    done = Signal(object, object, object)

    def __init__(self):
        super().__init__()
        self.done.connect(self.deliver, Qt.QueuedConnection)

    @Slot(object, object, object)
    def deliver(self, cb, res, err):
        cb(res, err)

    def run(self, fn, cb):
        def work():
            try:
                res, err = fn(), None
            except Exception as exc:
                res, err = None, exc
            self.done.emit(cb, res, err)
        threading.Thread(target=work, daemon=True).start()


class AvisoDialog(QDialog):
    def __init__(self, parent, lines, accepted):
        super().__init__(parent)
        self.setWindowTitle("Aviso de responsabilidad")
        self.setMinimumWidth(560)
        box = QVBoxLayout(self)
        box.setContentsMargins(22, 22, 22, 22)
        box.setSpacing(12)
        box.addWidget(label("▲ AVISO DE RESPONSABILIDAD", aviso_t="1"))
        box.addWidget(label("Antes de usar Ícaro", h1="1"))
        body = label("".join("• %s<br>" % html.escape(l) for l in lines), wrap=True)
        body.setTextFormat(Qt.RichText)
        box.addWidget(body)
        self.input = QLineEdit()
        self.input.setProperty("mono", "1")
        self.err = label("", err="1")
        self.err.hide()
        if not accepted:
            box.addWidget(field("Escribe «acepto» para continuar", self.input))
            box.addWidget(self.err)
        row = QHBoxLayout()
        ok = button("Aceptar" if not accepted else "Cerrar", "rust", cb=self.check)
        row.addWidget(ok)
        if not accepted:
            row.addWidget(button("Salir", cb=self.reject))
        row.addStretch()
        box.addLayout(row)
        self.accepted_before = accepted
        self.input.returnPressed.connect(self.check)

    def check(self):
        if self.accepted_before or self.input.text().strip().lower() == "acepto":
            self.accept()
        else:
            self.err.setText("Escribe «acepto».")
            self.err.show()


class TextDialog(QDialog):
    def __init__(self, parent, title, intro, text, ok_text, danger=True, diff=True):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(820, 560)
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 20, 20, 20)
        box.setSpacing(12)
        box.addWidget(label(title, h1="1"))
        if intro:
            box.addWidget(label(intro, wrap=True, err="1" if danger else "", warn="" if danger else "1"))
        view = QPlainTextEdit(text)
        view.setReadOnly(True)
        view.setProperty("mono", "1")
        view.setLineWrapMode(QPlainTextEdit.NoWrap)
        if diff:
            self.hl = DiffHighlighter(view.document())
        box.addWidget(view, 1)
        buttons = QHBoxLayout()
        buttons.addWidget(button(ok_text, "rust", cb=self.accept))
        buttons.addWidget(button("Cancelar", cb=self.reject))
        buttons.addStretch()
        box.addLayout(buttons)


class LocalDialog(QDialog):
    """Runtime local sin respuesta: muestra el motivo y el comando; la persona decide."""

    def __init__(self, parent, name, url, reason, command):
        super().__init__(parent)
        self.setWindowTitle("%s no responde" % name)
        self.setMinimumWidth(640)
        self.choice = ""
        box = QVBoxLayout(self)
        box.setContentsMargins(22, 22, 22, 22)
        box.setSpacing(12)
        box.addWidget(label("IA LOCAL SIN RESPUESTA", aviso_t="1"))
        box.addWidget(label("%s no responde" % name, h1="1"))
        box.addWidget(label("%s  ·  %s" % (reason, url), wrap=True, dim="1"))
        if command:
            box.addWidget(label("Ejecuta este comando en tu terminal (sudo te pedirá tu contraseña allí; no pasa por ninguna IA):", wrap=True))
            view = QPlainTextEdit(command)
            view.setReadOnly(True)
            view.setProperty("mono", "1")
            view.setFixedHeight(64)
            box.addWidget(view)
        box.addWidget(label("También puedes usar tu cuenta de ChatGPT, Claude, Google o GitHub Copilot sin API, o una IA en la nube con capa gratuita (Groq u OpenRouter): todo está en IAs.", wrap=True, warn="1"))
        row = FlowLayout(None, 8)
        holder = QWidget()
        holder.setLayout(row)
        if command:
            row.addWidget(button("Ejecutar en una terminal", "rust", "terminal", cb=lambda: self.done_with("terminal")))
            row.addWidget(button("Copiar comando", icon="copy", cb=lambda: (QApplication.clipboard().setText(command), self.done_with("copiar"))))
        row.addWidget(button("Usar mi cuenta u otra IA", cb=lambda: self.done_with("nube")))
        row.addWidget(button("Cancelar", cb=self.reject))
        box.addWidget(holder)

    def done_with(self, choice):
        self.choice = choice
        self.accept()


class AccountDialog(QDialog):
    """IA con tu cuenta: instalar la CLI oficial e iniciar sesión en una terminal."""

    def __init__(self, parent, row):
        super().__init__(parent)
        self.setWindowTitle(row["nombre"])
        self.setMinimumWidth(660)
        self.choice = ""
        box = QVBoxLayout(self)
        box.setContentsMargins(22, 22, 22, 22)
        box.setSpacing(12)
        box.addWidget(label("IA CON TU CUENTA · SIN API", aviso_t="1"))
        box.addWidget(label(row["nombre"], h1="1"))
        box.addWidget(label("%s · %s" % (row["herramienta"], row["plan"]), wrap=True, dim="1"))
        steps = []
        if not row["instalado"]:
            steps.append(row["instalar"])
        steps.append(row["entrar"])
        self.command = " && ".join(steps)
        box.addWidget(label(("1) Instalar la herramienta oficial y 2) iniciar sesión. " if not row["instalado"] else "Iniciar sesión. ")
                            + row["entrar_nota"] + " Tu contraseña y tu sesión quedan en la herramienta oficial; Ícaro no las ve.", wrap=True))
        view = QPlainTextEdit(self.command)
        view.setReadOnly(True)
        view.setProperty("mono", "1")
        view.setFixedHeight(64)
        box.addWidget(view)
        box.addWidget(label("Las peticiones cuentan contra los límites de tu plan. La herramienta se ejecuta en una carpeta temporal vacía y "
                            "sin sus herramientas propias; las acciones las ejecuta Ícaro en su sandbox, como con las API.", wrap=True, warn="1"))
        holder = QWidget()
        row_l = FlowLayout(holder, 8)
        row_l.addWidget(button("Abrir en una terminal", "rust", "terminal", cb=lambda: self.done_with("terminal")))
        row_l.addWidget(button("Copiar comando", icon="copy", cb=lambda: (QApplication.clipboard().setText(self.command), self.done_with("copiar"))))
        row_l.addWidget(button("Cancelar", cb=self.reject))
        box.addWidget(holder)

    def done_with(self, choice):
        self.choice = choice
        self.accept()


class Main(QMainWindow):
    def __init__(self, motor, cfg):
        super().__init__()
        self.M, self.cfg = motor, cfg
        self.runner = motor.AppRunner(cfg)
        self.bg = Bg()
        self.beat = [0.0]
        self.lab_id = None
        self.live_sig = ""
        self.pending_sig = ""
        self.open_file = None
        self.lab_acc = list(cfg["lab"].get("accesos") or [])
        self.prof = {"nombre": "", "accesos": []}
        self.perfiles, self.secretos, self.apps, self.cuentas, self.hardware = {}, [], [], [], []
        self.estado = self.api("/api/estado")
        self.setWindowTitle("Ícaro")
        self.setWindowIcon(QIcon(os.path.join(HERE, "icaro.svg")))
        self.resize(1360, 880)
        self.setMinimumSize(980, 640)

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self.build_side())
        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)
        self.pages = {}
        for key, builder in (("lab", self.page_lab), ("hist", self.page_hist), ("ias", self.page_ias), ("acc", self.page_acc), ("eq", self.page_eq)):
            page = builder()
            self.pages[key] = page
            self.stack.addWidget(page)
        self.fill_lab_form()
        self.fill_equipo()
        self.reload_profiles()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(700)
        self.dots = 0

    # ---------- motor ----------
    def api(self, path, body=None, q=None):
        if body is not None:
            return self.M.app_post(self.cfg, path, body, self.runner)
        return self.M.app_get(self.cfg, path, q or {}, self.runner, self.beat)

    def call(self, path, body=None, q=None, done=None, quiet=False):
        try:
            res = self.api(path, body, q)
        except (ValueError, RuntimeError, OSError, KeyError, subprocess.SubprocessError) as exc:
            if not quiet:
                self.error(str(exc))
            return None
        if done:
            done(res)
        return res

    def background(self, path, body=None, q=None, done=None, fail=None):
        def cb(res, err):
            if err is not None:
                if fail:
                    fail(err)
                self.error(str(err))
            elif done:
                done(res)
        self.bg.run(lambda: self.api(path, body, q), cb)

    def error(self, text):
        self.statusBar().showMessage("✗ " + text, 8000)
        self.statusBar().setStyleSheet("color: %s; font-family: '%s'; font-size: 12px;" % (C["pink"], MONO))

    def info(self, text):
        self.statusBar().showMessage(text, 6000)
        self.statusBar().setStyleSheet("color: %s; font-family: '%s'; font-size: 12px;" % (C["bone2"], MONO))

    def confirm(self, title, text, ok="Continuar"):
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setIcon(QMessageBox.Warning)
        box.setText("<b>%s</b>" % html.escape(title))
        box.setInformativeText(text)
        yes = box.addButton(ok, QMessageBox.AcceptRole)
        box.addButton("Cancelar", QMessageBox.RejectRole)
        yes.setProperty("kind", "rust")
        box.exec()
        return box.clickedButton() is yes

    def require_aviso(self):
        if self.cfg.get("aviso") == self.M.AVISO_VERSION:
            return True
        dlg = AvisoDialog(self, self.M.AVISO, False)
        if dlg.exec() != QDialog.Accepted:
            return False
        self.call("/api/aviso", {"texto": "acepto"})
        return True

    def acc_label(self, a):
        if a in LABEL:
            return LABEL[a]
        home = os.path.expanduser("~")
        if a.startswith("app:"):
            found = next((x for x in self.apps if x["id"] == a[4:]), None)
            return "app · " + (found["nombre"] if found else a[4:])
        if a.startswith("ro:"):
            return "lee " + a[3:].replace(home, "~")
        if a.startswith("rw:"):
            return "escribe " + a[3:].replace(home, "~")
        if a.startswith("env:"):
            return "token " + a[4:]
        if a.startswith("perfil:"):
            return "perfil " + a[7:]
        return a

    def sens(self, a):
        return a in ("red", "github", "ssh", "host") or a.startswith(("rw:", "env:", "perfil:"))

    # ---------- barra lateral ----------
    def build_side(self):
        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(226)
        box = QVBoxLayout(side)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        brand = QWidget()
        row = QHBoxLayout(brand)
        row.setContentsMargins(18, 18, 18, 16)
        row.setSpacing(12)
        logo = QLabel()
        logo.setPixmap(logo_pixmap(34))
        row.addWidget(logo)
        names = QVBoxLayout()
        names.setSpacing(2)
        title = QLabel("ÍCARO")
        title.setObjectName("brand")
        sub = QLabel("app · v" + self.M.VERSION)
        sub.setObjectName("brandsub")
        names.addWidget(title)
        names.addWidget(sub)
        row.addLayout(names, 1)
        box.addWidget(brand)
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet("background:%s" % C["line"])
        box.addWidget(line)
        nav = QVBoxLayout()
        nav.setContentsMargins(8, 10, 8, 10)
        nav.setSpacing(2)
        self.nav = {}
        for key, icon, text in (("lab", "flask", "LABORATORIO"), ("hist", "clock", "HISTORIAL"), ("ias", "cpu", "IAS"), ("acc", "shield", "ACCESOS"), ("eq", "monitor", "EQUIPO")):
            btn = QPushButton("  " + text)
            btn.setProperty("nav", "1")
            btn.setCheckable(True)
            btn.setIcon(svg_icon(icon, C["rust"] if key == "lab" else C["bone2"], 15))
            btn.setIconSize(QSize(15, 15))
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, k=key: self.show_page(k))
            nav.addWidget(btn)
            self.nav[key] = (btn, icon)
        box.addLayout(nav)
        box.addStretch()
        foot = QVBoxLayout()
        foot.setContentsMargins(18, 12, 18, 16)
        foot.setSpacing(6)
        self.foot_motor = label("", dim="1")
        self.foot_puente = label("", dim="1")
        self.foot_lab = label("", dim="1")
        aviso = QPushButton("▲ Aviso")
        aviso.setFlat(True)
        aviso.setStyleSheet("QPushButton{border:0;color:%s;text-align:left;padding:0;min-height:20px;font-family:'%s';font-size:11px}" % (C["pink"], MONO))
        aviso.setCursor(Qt.PointingHandCursor)
        aviso.clicked.connect(lambda: AvisoDialog(self, self.M.AVISO, True).exec())
        for w in (self.foot_lab, self.foot_motor, self.foot_puente, aviso):
            foot.addWidget(w)
        box.addLayout(foot)
        self.nav["lab"][0].setChecked(True)
        return side

    def show_page(self, key):
        for name, (btn, icon) in self.nav.items():
            btn.setChecked(name == key)
            btn.setIcon(svg_icon(icon, C["rust"] if name == key else C["bone2"], 15))
        self.stack.setCurrentWidget(self.pages[key])
        if key == "hist":
            self.load_hist()
        elif key == "ias":
            self.load_ias()
        elif key == "acc":
            self.load_acc()

    def page_frame(self, eyebrow, title, extra=None, scrolled=True):
        inner = QWidget()
        if scrolled:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            scroll.setWidget(inner)
        else:
            scroll = inner
        box = QVBoxLayout(inner)
        box.setContentsMargins(30, 26, 30, 30)
        box.setSpacing(16)
        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(4)
        titles.addWidget(label(eyebrow.upper(), eyebrow="1"))
        h1 = label(title, h1="1")
        h1.setTextFormat(Qt.RichText)
        titles.addWidget(h1)
        head.addLayout(titles, 1)
        if extra:
            head.addWidget(extra, 0, Qt.AlignBottom)
        box.addLayout(head)
        return scroll, box

    def aviso_box(self, title, text):
        frame = QFrame()
        frame.setProperty("aviso", "1")
        row = QHBoxLayout(frame)
        row.setContentsMargins(14, 12, 14, 12)
        row.setSpacing(12)
        ico = QLabel()
        ico.setPixmap(svg_icon("alert", C["blood"], 16).pixmap(16, 16))
        row.addWidget(ico, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(4)
        col.addWidget(label(title.upper(), aviso_t="1"))
        body = label(text, wrap=True)
        body.setStyleSheet("color:%s;font-size:12px" % C["bone2"])
        col.addWidget(body)
        row.addLayout(col, 1)
        return frame

    # ---------- laboratorio ----------
    def page_lab(self):
        scroll, box = self.page_frame("Laboratorio de IA", "Asigna una tarea y <i style='color:%s'>mira cómo toma forma</i>" % C["rust"], scrolled=False)
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        box.addWidget(split, 1)

        left = QScrollArea()
        left.setWidgetResizable(True)
        left.setFrameShape(QFrame.NoFrame)
        left.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        left.setMinimumWidth(360)
        left.setMaximumWidth(540)
        left_inner = QWidget()
        left.setWidget(left_inner)
        lbox = QVBoxLayout(left_inner)
        lbox.setContentsMargins(0, 0, 10, 0)
        lbox.setSpacing(14)
        lbox.addWidget(self.aviso_box("Tu responsabilidad", "Revisar cada cambio y decidir qué aplicaciones, cuentas, carpetas o hardware das a las IAs es responsabilidad exclusivamente tuya."))
        form, fbox = card()
        self.lab_tarea = QPlainTextEdit()
        self.lab_tarea.setPlaceholderText("Ej.: crea una CLI en Python que ordene mis fotos por fecha, con pruebas")
        self.lab_tarea.setFixedHeight(96)
        fbox.addWidget(field("Tarea", self.lab_tarea))
        row = QHBoxLayout()
        self.lab_prov = compact(QComboBox())
        self.lab_modelo = QLineEdit()
        self.lab_modelo.setMinimumWidth(80)
        self.lab_modelo.setProperty("mono", "1")
        row.addWidget(field("Proveedor", self.lab_prov), 1)
        row.addWidget(field("Modelo", self.lab_modelo), 1)
        fbox.addLayout(row)
        self.lab_url = QLineEdit()
        self.lab_url.setProperty("mono", "1")
        self.lab_url.setPlaceholderText("http://localhost:8000/v1")
        self.lab_url_wrap = field("URL del servidor (/v1)", self.lab_url)
        fbox.addWidget(self.lab_url_wrap)
        self.lab_perfil = compact(QComboBox())
        fbox.addWidget(field("Perfil de accesos", self.lab_perfil))
        chips = QWidget()
        self.lab_chips = FlowLayout(chips)
        fbox.addWidget(field("Accesos", chips))
        row = QHBoxLayout()
        self.lab_aprobar = compact(QComboBox())
        self.lab_pasos = QSpinBox()
        self.lab_pasos.setRange(1, 200)
        row.addWidget(field("Aprobar", self.lab_aprobar), 2)
        row.addWidget(field("Pasos máx.", self.lab_pasos), 1)
        fbox.addLayout(row)
        drow = QHBoxLayout()
        self.lab_desde = QLineEdit()
        self.lab_desde.setProperty("mono", "1")
        self.lab_desde.setPlaceholderText("trabaja sobre una copia")
        drow.addWidget(self.lab_desde, 1)
        drow.addWidget(button("Elegir…", icon="folder", sm=True, cb=self.pick_desde))
        fbox.addWidget(field("Partir de una carpeta tuya (opcional)", drow))
        self.lab_warn = label("", err="1", wrap=True)
        self.lab_warn.hide()
        fbox.addWidget(self.lab_warn)
        self.lab_start = button("Iniciar laboratorio", "rust", "play", cb=self.start_lab)
        self.lab_start.setMinimumHeight(40)
        fbox.addWidget(self.lab_start)
        lbox.addWidget(form)
        lbox.addStretch()
        split.addWidget(left)

        right = self.right_split = QSplitter(Qt.Vertical)
        right.setChildrenCollapsible(False)
        right.setHandleWidth(12)
        right.setStyleSheet("QSplitter::handle{background:transparent}")
        live, vbox = card()
        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(4)
        self.live_id = label("SIN LABORATORIO", eyebrow="1")
        self.live_tarea = label("Inicia una tarea o abre una del historial.", wrap=True)
        self.live_tarea.setStyleSheet("font-size:15px;font-weight:500")
        self.live_meta = label("", dim="1", wrap=True)
        self.live_meta.setTextFormat(Qt.RichText)
        for w in (self.live_id, self.live_tarea, self.live_meta):
            titles.addWidget(w)
        head.addLayout(titles, 1)
        self.live_state = label("—", state="1", st="")
        head.addWidget(self.live_state, 0, Qt.AlignTop)
        vbox.addLayout(head)
        self.live_thinking = label("", dim="1")
        self.live_thinking.setStyleSheet("color:%s;font-family:'%s';font-size:12px" % (C["amber"], MONO))
        vbox.addWidget(self.live_thinking)

        self.pending = QFrame()
        self.pending.setProperty("pending", "1")
        pbox = QVBoxLayout(self.pending)
        pbox.setContentsMargins(14, 12, 14, 12)
        pbox.setSpacing(8)
        self.pending_title = label("", pending_t="1")
        self.pending_detail = label("", wrap=True)
        self.pending_detail.setStyleSheet("font-family:'%s';font-size:12px" % MONO)
        self.pending_view = QPlainTextEdit()
        self.pending_view.setReadOnly(True)
        self.pending_view.setProperty("mono", "1")
        self.pending_view.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.pending_view.setMinimumHeight(90)
        self.pending_view.setMaximumHeight(320)
        self.pending_hl = DiffHighlighter(self.pending_view.document())
        self.pending_answer = QPlainTextEdit()
        self.pending_answer.setFixedHeight(70)
        self.pending_answer.setPlaceholderText("Tu respuesta")
        pwrap = QWidget()
        prow = FlowLayout(pwrap, 8)
        self.btn_allow = button("Permitir", "rust", cb=lambda: self.decide("s"))
        self.btn_deny = button("Rechazar", cb=lambda: self.decide("n"))
        self.btn_all = button("Permitir todo lo que queda", cb=lambda: self.decide("t"))
        self.btn_stop_p = button("Detener", "red", cb=lambda: self.decide("d"))
        self.btn_answer = button("Responder", "rust", cb=lambda: self.decide("s", True))
        self.btn_ai = button("Que decida la IA", cb=lambda: self.decide("s", False))
        for b in (self.btn_allow, self.btn_deny, self.btn_all, self.btn_stop_p, self.btn_answer, self.btn_ai):
            prow.addWidget(b)
        for w in (self.pending_title, self.pending_detail, self.pending_view, self.pending_answer, pwrap):
            pbox.addWidget(w)
        self.pending.hide()
        vbox.addWidget(self.pending)

        self.steps = QTreeWidget()
        self.steps.setHeaderLabels(["#", "", "ACCIÓN", "DETALLE", "INFO"])
        self.steps.setRootIsDecorated(False)
        self.steps.setMinimumHeight(100)
        self.steps.setUniformRowHeights(False)
        hdr = self.steps.header()
        hdr.setStretchLastSection(False)
        for col, mode in enumerate((QHeaderView.ResizeToContents, QHeaderView.ResizeToContents, QHeaderView.ResizeToContents, QHeaderView.Stretch, QHeaderView.ResizeToContents)):
            hdr.setSectionResizeMode(col, mode)
        self.steps.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.steps.setTextElideMode(Qt.ElideRight)
        self.steps.currentItemChanged.connect(self.show_step_output)
        vbox.addWidget(self.steps, 1)
        self.step_out = QPlainTextEdit()
        self.step_out.setReadOnly(True)
        self.step_out.setProperty("mono", "1")
        self.step_out.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.step_out.setMaximumHeight(170)
        self.step_out.hide()
        vbox.addWidget(self.step_out)
        self.live_summary = label("", okbox="1", wrap=True)
        self.live_summary.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.live_summary.hide()
        vbox.addWidget(self.live_summary)
        awrap = QWidget()
        arow = FlowLayout(awrap, 8)
        self.btn_stop = button("Detener", "red", "stop", sm=True, cb=lambda: self.call("/api/lab/detener", {}))
        self.cont_msg = QLineEdit()
        self.cont_msg.setPlaceholderText("Indicación para continuar (opcional)")
        self.btn_cont = button("Continuar", sm=True, cb=self.continue_lab)
        self.btn_undo = button("Deshacer hasta…", icon="undo", sm=True, cb=self.undo_lab)
        self.btn_apply = button("Copiar a tu carpeta", "solid", "copy", sm=True, cb=self.apply_lab)
        self.btn_open = button("Abrir carpeta", icon="folder", sm=True, cb=self.open_lab_folder)
        for w in (self.btn_stop, self.cont_msg, self.btn_cont, self.btn_undo, self.btn_apply, self.btn_open):
            arow.addWidget(w)
        self.cont_msg.setMinimumWidth(230)
        vbox.addWidget(awrap)
        right.addWidget(live)

        files = QSplitter(Qt.Horizontal)
        self.file_list = QListWidget()
        self.file_list.currentItemChanged.connect(lambda cur, _p: cur and self.show_file(cur.data(Qt.UserRole)))
        files.addWidget(self.file_list)
        viewer = QWidget()
        vlay = QVBoxLayout(viewer)
        vlay.setContentsMargins(0, 0, 0, 0)
        vlay.setSpacing(0)
        vbar = QHBoxLayout()
        vbar.setContentsMargins(10, 6, 6, 6)
        self.view_name = label("—", dim="1")
        vbar.addWidget(self.view_name, 1)
        self.btn_view_open = button("Abrir", sm=True, cb=self.open_current_file)
        self.btn_view_open.setEnabled(False)
        vbar.addWidget(self.btn_view_open)
        vlay.addLayout(vbar)
        self.viewer = QPlainTextEdit()
        self.viewer.setReadOnly(True)
        self.viewer.setProperty("mono", "1")
        self.viewer.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.viewer.setPlaceholderText("Selecciona un archivo.")
        vlay.addWidget(self.viewer, 1)
        files.addWidget(viewer)
        files.setSizes([220, 600])
        files.setMinimumHeight(160)
        right.addWidget(files)
        right.setStretchFactor(0, 3)
        right.setStretchFactor(1, 2)
        right.setMinimumWidth(420)
        split.addWidget(right)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([420, 900])
        self.live_actions(None)
        return scroll

    def fill_lab_form(self):
        e, lab = self.estado, self.cfg["lab"]
        prov, _, rest = (lab.get("modelo") or "ollama:").partition(":")
        self.lab_prov.clear()
        for key, value in e["proveedores"].items():
            self.lab_prov.addItem(value["nombre"], key)
        known = prov in e["proveedores"]
        self.lab_prov.setCurrentIndex(self.lab_prov.findData(prov if known else "url"))
        self.lab_modelo.setText(rest if known else lab.get("modelo", ""))
        self.lab_url.setText(lab.get("url") or "")
        self.lab_url_wrap.setVisible(self.lab_prov.currentData() == "url")
        self.lab_prov.currentIndexChanged.connect(self.provider_changed)
        self.lab_aprobar.clear()
        for key, value in e["aprobar"].items():
            self.lab_aprobar.addItem("%s — %s" % (key, value), key)
        self.lab_aprobar.setCurrentIndex(max(0, self.lab_aprobar.findData(lab.get("aprobar"))))
        self.lab_aprobar.currentIndexChanged.connect(self.render_lab_chips)
        self.lab_pasos.setValue(int(lab.get("pasos") or 30))
        self.lab_perfil.currentIndexChanged.connect(self.perfil_changed)
        self.render_lab_chips()

    def provider_changed(self):
        key = self.lab_prov.currentData()
        self.lab_modelo.setText(self.estado["proveedores"][key]["modelo"])
        self.lab_modelo.setPlaceholderText("predeterminado de tu cuenta" if self.estado["proveedores"][key].get("cuenta") else "")
        self.lab_url_wrap.setVisible(key == "url")

    def render_perfil_combo(self):
        self.lab_perfil.blockSignals(True)
        self.lab_perfil.clear()
        self.lab_perfil.addItem("— sin perfil —", "")
        for name in self.perfiles:
            self.lab_perfil.addItem(name, name)
        current = next((a[7:] for a in self.lab_acc if a.startswith("perfil:")), "")
        self.lab_perfil.setCurrentIndex(max(0, self.lab_perfil.findData(current)))
        self.lab_perfil.blockSignals(False)

    def perfil_changed(self):
        self.lab_acc = [a for a in self.lab_acc if not a.startswith("perfil:")]
        if self.lab_perfil.currentData():
            self.lab_acc.append("perfil:" + self.lab_perfil.currentData())
        self.render_lab_chips()

    def chip(self, text, access, checked, ghost=False, cb=None):
        btn = QPushButton(text)
        btn.setProperty("chip", "1")
        if self.sens(access):
            btn.setProperty("sens", "1")
        if ghost:
            btn.setProperty("ghost", "1")
        btn.setCheckable(True)
        btn.setChecked(checked)
        btn.setCursor(Qt.PointingHandCursor)
        if cb:
            btn.clicked.connect(lambda _=False, a=access: cb(a))
        return btn

    def render_lab_chips(self):
        clear_layout(self.lab_chips)
        for a in BASE_ACC:
            self.lab_chips.addWidget(self.chip(self.acc_label(a), a, a in self.lab_acc, cb=self.toggle_lab_acc))
        for a in self.lab_acc:
            if a not in BASE_ACC:
                self.lab_chips.addWidget(self.chip(self.acc_label(a) + "  ×", a, True, cb=self.toggle_lab_acc))
        sens = [a for a in self.lab_acc if self.sens(a)]
        self.lab_warn.setVisible(bool(sens))
        if sens:
            self.lab_warn.setText("Accesos sensibles: %s. La IA podrá usarlos%s." % (", ".join(map(self.acc_label, sens)),
                                  " sin preguntarte" if self.lab_aprobar.currentData() == "nada" else ""))
        self.lab_chips.parentWidget().updateGeometry()

    def toggle_lab_acc(self, a):
        self.lab_acc = [x for x in self.lab_acc if x != a] if a in self.lab_acc else self.lab_acc + [a]
        self.render_lab_chips()
        self.render_perfil_combo()

    def pick_desde(self):
        folder = QFileDialog.getExistingDirectory(self, "Carpeta de partida", self.lab_desde.text() or os.path.expanduser("~"))
        if folder:
            self.lab_desde.setText(folder)

    def check_local(self, provider, model_name, url=""):
        """True si el proveedor no es local o si responde; si no, ofrece la solución."""
        if provider in self.M.CUENTAS:
            return self.check_account(provider)
        if provider not in ("ollama", "lmstudio", "llamacpp"):
            return True
        model = self.M.lab_model(provider + ":" + model_name, url)
        if self.M.local_up(model, 1.0):
            return True
        reason, command = self.M.local_fix(model)
        dlg = LocalDialog(self, self.M.LAB_PROVIDERS[provider][0], model["url"], reason, command)
        dlg.exec()
        if dlg.choice == "terminal":
            try:
                term = self.M.open_terminal(os.path.expanduser("~"), command=command)
                self.info("Terminal abierta (%s). Cuando termine, Ícaro lo detectará." % term)
                self.watch_local(model)
            except ValueError as exc:
                QApplication.clipboard().setText(command)
                self.error(str(exc) + " Comando copiado al portapapeles.")
        elif dlg.choice == "copiar":
            self.info("Comando copiado. Pégalo en tu terminal.")
            self.watch_local(model)
        elif dlg.choice == "nube":
            self.show_page("ias")
            self.info("Arriba: inicia sesión con tu cuenta (sin API). Abajo: pega una clave de Groq u OpenRouter. Después pulsa «Usar en el laboratorio».")
        return False

    def check_account(self, provider, force=False):
        row = next(r for r in self.M.accounts_ai_info() if r["proveedor"] == provider)
        if not force and row["instalado"] and row["sesion"] != "no iniciada":
            return True
        self.account_flow(row)
        return False

    def account_flow(self, row):
        dlg = AccountDialog(self, row)
        dlg.exec()
        if dlg.choice == "terminal":
            try:
                term = self.M.open_terminal(os.path.expanduser("~"), command=dlg.command)
                self.info("Terminal abierta (%s). Cuando termines de iniciar sesión, pulsa Probar en IAs." % term)
            except ValueError as exc:
                QApplication.clipboard().setText(dlg.command)
                self.error(str(exc) + " Comando copiado al portapapeles.")
        elif dlg.choice == "copiar":
            self.info("Comando copiado. Pégalo en tu terminal.")

    def watch_local(self, model):
        started = time.time()
        timer = QTimer(self)

        def tick():
            if self.M.local_up(model, 0.5):
                timer.stop()
                self.info("✓ %s ya responde. Si el modelo aún se descarga, espera a que termine en la terminal." % self.M.LAB_PROVIDERS[model["proveedor"]][0])
                if self.stack.currentWidget() is self.pages["ias"]:
                    self.load_ias()
            elif time.time() - started > 1800:
                timer.stop()
        timer.timeout.connect(tick)
        timer.start(3000)

    def start_lab(self):
        if not self.require_aviso():
            return
        tarea = self.lab_tarea.toPlainText().strip()
        if not tarea:
            return self.error("Escribe una tarea.")
        if not self.check_local(self.lab_prov.currentData(), self.lab_modelo.text().strip(), self.lab_url.text().strip()):
            return
        sens = [a for a in self.lab_acc if self.sens(a)]
        text = " ".join(self.M.AVISO[:4]) + "<br><br><b>Accesos:</b> " + html.escape(", ".join(map(self.acc_label, self.lab_acc)) or "ninguno (sandbox sin red)")
        if sens:
            text += "<br><span style='color:%s'>Incluye accesos sensibles: %s</span>" % (C["pink"], html.escape(", ".join(map(self.acc_label, sens))))
        if not self.confirm("¿Iniciar el laboratorio?", text, "Iniciar"):
            return
        prov = self.lab_prov.currentData()
        body = {"tarea": tarea, "modelo": ("url:" if prov == "url" else prov + ":") + self.lab_modelo.text().strip(), "url": self.lab_url.text().strip(),
                "accesos": self.lab_acc, "aprobar": self.lab_aprobar.currentData(), "pasos": self.lab_pasos.value(), "desde": self.lab_desde.text().strip()}
        self.lab_start.setEnabled(False)
        self.lab_start.setText("Preparando…")

        def done(res):
            self.lab_start.setEnabled(True)
            self.lab_start.setText("Iniciar laboratorio")
            self.lab_id, self.live_sig, self.open_file = res["id"], "", None
            self.info("Laboratorio iniciado.")
            self.poll()

        def fail(_err):
            self.lab_start.setEnabled(True)
            self.lab_start.setText("Iniciar laboratorio")
        self.background("/api/lab/iniciar", body, done=done, fail=fail)

    def decide(self, answer, with_text=None):
        if not self.lab_id:
            return
        text = self.pending_answer.toPlainText() if with_text else ""
        if self.call("/api/lab/decidir", {"id": self.lab_id, "respuesta": answer, "texto": text}) is not None:
            self.pending.hide()
            self.pending_sig = ""
            self.pending_answer.clear()

    def poll(self):
        self.beat[0] = time.time()
        busy = self.runner.busy()
        self.foot_lab.setText(("● laboratorio activo" if busy else ""))
        self.foot_lab.setStyleSheet("color:%s;font-family:'%s';font-size:11px" % (C["rust"], MONO))
        if not self.lab_id and self.runner.ctx:
            self.lab_id = self.runner.ctx["id"]
        if not self.lab_id:
            return
        st = self.call("/api/lab/estado", q={"id": self.lab_id}, quiet=True)
        if st and st.get("activo"):
            self.render_live(st)

    def render_live(self, st):
        running = st.get("en_marcha")
        self.live_id.setText((st["id"] + (" · sesión de terminal" if st.get("tipo") == "sesion" else "")).upper())
        self.live_tarea.setText(st["tarea"])
        acc = st.get("accesos") or []
        sens = [a for a in acc if self.sens(a)]
        parts = [html.escape("%s · %s" % (st["modelo"]["proveedor"], st["modelo"]["modelo"])), html.escape(st.get("motor") or ""), "%s tok" % st.get("tokens", 0)]
        if st.get("latencia"):
            parts.append("%s s" % st["latencia"])
        parts.append("aprobar: " + html.escape(st.get("aprobar", "")))
        parts.append("<span style='color:%s'>accesos: %s</span>" % (C["pink"] if sens else C["dim"], html.escape(", ".join(map(self.acc_label, acc)) or "ninguno")))
        self.live_meta.setText(" &nbsp;·&nbsp; ".join(parts))
        if self.live_state.text() != st["estado"].upper():
            self.live_state.setText(st["estado"].upper())
            self.live_state.setProperty("st", st["estado"])
            repolish(self.live_state)
        if st.get("pensando") and running:
            self.dots = (self.dots + 1) % 4
            self.live_thinking.setText("■ Pensando con %s%s" % (st["modelo"]["modelo"], "." * self.dots))
        else:
            self.live_thinking.setText("")
        self.render_pending(st if running else None)
        sig = "%s|%d|%s|%s" % (st["id"], len(st["pasos"]), st["estado"], running)
        if sig == self.live_sig:
            return
        self.live_sig = sig
        self.steps.clear()
        for p in st["pasos"]:
            info = (p.get("info") or "") + ((" · " + p["commit"]) if p.get("commit") else "")
            item = QTreeWidgetItem(["%02d" % p["n"], STEP_ICONS.get(p["accion"], "·"), p["accion"].upper() + (" · ROOT" if p.get("root") else ""), p["detalle"], info])
            color = QColor(C["pink"] if not p["ok"] else C["amber"])
            item.setForeground(1, QColor(C["pink"] if not p["ok"] else C["rust"]))
            item.setForeground(2, color)
            item.setForeground(0, QColor(C["mute"]))
            item.setForeground(4, QColor(C["dim"]))
            item.setToolTip(3, p["detalle"])
            item.setData(0, Qt.UserRole, p.get("salida") or "")
            if p.get("salida"):
                item.setText(4, info + "  ▸ salida")
            self.steps.addTopLevelItem(item)
        self.step_out.hide()
        self.steps.scrollToBottom()
        summary = st.get("resumen") if st["estado"] != "trabajando" else ""
        if st.get("error"):
            self.live_summary.setProperty("okbox", "")
            self.live_summary.setProperty("err", "1")
            self.live_summary.setText(st["error"])
        else:
            self.live_summary.setProperty("err", "")
            self.live_summary.setProperty("okbox", "1")
            self.live_summary.setText(summary or "")
        repolish(self.live_summary)
        self.live_summary.setVisible(bool(st.get("error") or summary))
        self.live_actions(st)
        self.render_files(st)

    def show_step_output(self, item, _prev=None):
        text = item.data(0, Qt.UserRole) if item else ""
        self.step_out.setPlainText(text or "")
        self.step_out.setVisible(bool(text))

    def render_pending(self, st):
        p = st.get("pendiente") if st else None
        if not p:
            if self.pending.isVisible():
                self.pending.hide()
            self.pending_sig = ""
            return
        sig = repr(p)
        if sig == self.pending_sig:
            return
        self.pending_sig = sig
        question = p["tipo"] == "pregunta"
        self.pending_title.setText("LA IA PREGUNTA" if question else "LA IA PIDE PERMISO · " + p["accion"].upper())
        self.pending_detail.setText(p.get("pregunta") if question else p.get("detalle", ""))
        self.pending_view.setVisible(not question)
        self.pending_view.setPlainText(p.get("vista", ""))
        self.pending_answer.setVisible(question)
        for b in (self.btn_allow, self.btn_deny, self.btn_all, self.btn_stop_p):
            b.setVisible(not question)
        for b in (self.btn_answer, self.btn_ai):
            b.setVisible(question)
        self.pending.show()
        total = sum(self.right_split.sizes())
        if self.right_split.sizes()[0] < total * 0.72:
            self.right_split.setSizes([int(total * 0.78), total - int(total * 0.78)])
        if not self.isActiveWindow():
            QApplication.alert(self)
            if shutil.which("notify-send"):
                subprocess.Popen(["notify-send", "-a", "Ícaro", "-i", os.path.join(HERE, "icaro.svg"), "Ícaro",
                                  "La IA pregunta algo" if question else "La IA pide permiso: " + p["accion"]],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def live_actions(self, st):
        running = bool(st and st.get("en_marcha"))
        lab = bool(st and st.get("tipo") != "sesion")
        self.btn_stop.setVisible(running)
        for w in (self.cont_msg, self.btn_cont):
            w.setVisible(bool(st) and not running and lab)
        self.btn_undo.setVisible(bool(st) and not running and lab and any(p.get("commit") for p in st["pasos"]))
        self.btn_apply.setVisible(bool(st) and not running and lab and bool(st.get("desde")))
        self.btn_open.setVisible(bool(st))
        self.current = st

    def render_files(self, st):
        paths = [f["path"] for f in st.get("archivos") or []]
        self.file_list.blockSignals(True)
        self.file_list.clear()
        for path in paths:
            item = QListWidgetItem(path)
            item.setData(Qt.UserRole, path)
            self.file_list.addItem(item)
            if path == self.open_file:
                self.file_list.setCurrentItem(item)
        self.file_list.blockSignals(False)
        if self.open_file in paths:
            self.show_file(self.open_file)
        elif self.open_file:
            self.open_file = None
            self.viewer.clear()
            self.view_name.setText("—")

    def show_file(self, path):
        res = self.call("/api/lab/archivo", q={"id": self.lab_id, "ruta": path})
        if res is None:
            return
        self.open_file = path
        self.view_name.setText(path)
        bar = self.viewer.verticalScrollBar().value()
        self.viewer.setPlainText(res["contenido"])
        self.viewer.verticalScrollBar().setValue(bar)
        self.btn_view_open.setEnabled(True)
        self.btn_view_open.setText("Abrir en el navegador" if path.lower().endswith((".html", ".htm")) else "Abrir")

    def open_current_file(self):
        st = self.current
        if st and self.open_file:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.join(st["carpeta"], self.open_file)))

    def open_lab_folder(self):
        if self.current:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.current["carpeta"]))

    def continue_lab(self):
        if self.call("/api/lab/continuar", {"id": self.lab_id, "mensaje": self.cont_msg.text()}) is not None:
            self.cont_msg.clear()
            self.live_sig = ""
            self.info("Continuando.")

    def undo_lab(self):
        st = self.current
        dlg = QDialog(self)
        dlg.setWindowTitle("Volver a un paso")
        box = QVBoxLayout(dlg)
        box.setContentsMargins(20, 20, 20, 20)
        box.setSpacing(12)
        box.addWidget(label("Volver a un paso", h1="1"))
        box.addWidget(label("Los archivos del laboratorio vuelven a como estaban tras ese paso; los posteriores se descartan.", wrap=True, dim="1"))
        combo = QComboBox()
        combo.addItem("Inicio", 0)
        for p in st["pasos"]:
            if p.get("commit"):
                combo.addItem(("Paso %d · %s %s" % (p["n"], p["accion"], p["detalle"]))[:80], p["n"])
        combo.setCurrentIndex(combo.count() - 1)
        box.addWidget(combo)
        buttons = QHBoxLayout()
        buttons.addWidget(button("Deshacer", "rust", cb=dlg.accept))
        buttons.addWidget(button("Cancelar", cb=dlg.reject))
        buttons.addStretch()
        box.addLayout(buttons)
        if dlg.exec() == QDialog.Accepted and self.call("/api/lab/deshacer", {"id": st["id"], "paso": combo.currentData()}) is not None:
            self.live_sig = ""
            self.info("Hecho: carpeta del laboratorio en el paso %d." % combo.currentData())

    def apply_lab(self):
        st = self.current

        def got(d):
            if not d["archivos"]:
                return self.info("Sin diferencias con " + d["destino"])
            dlg = TextDialog(self, "Copiar %d archivo(s) a %s" % (len(d["archivos"]), d["destino"]),
                             "Revisa los cambios: es tu responsabilidad. Se hace un respaldo de lo que se sobrescribe.", d["diff"], "Copiar")
            if dlg.exec() == QDialog.Accepted:
                self.background("/api/lab/aplicar", {"id": st["id"]}, done=lambda r: self.info("Copiados. Respaldo: %s" % (r.get("respaldo") or "—")))
        self.background("/api/lab/diferencias", q={"id": st["id"]}, done=got)

    # ---------- historial ----------
    def page_hist(self):
        scroll, box = self.page_frame("Historial", "Laboratorios y <i style='color:%s'>sesiones</i>" % C["rust"], button("Actualizar", icon="refresh", sm=True, cb=self.load_hist))
        self.hist = QTableWidget(0, 5)
        self.hist.setHorizontalHeaderLabels(["INICIO", "TIPO", "TAREA", "ESTADO", "PASOS"])
        self.hist.verticalHeader().hide()
        self.hist.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.hist.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.hist.setAlternatingRowColors(True)
        self.hist.setShowGrid(False)
        hdr = self.hist.horizontalHeader()
        for col in range(5):
            hdr.setSectionResizeMode(col, QHeaderView.Stretch if col == 2 else QHeaderView.ResizeToContents)
        self.hist.cellDoubleClicked.connect(self.open_hist)
        box.addWidget(self.hist, 1)
        box.addWidget(label("Doble clic para abrir en el laboratorio.", dim="1"))
        return scroll

    def load_hist(self):
        res = self.call("/api/lab/lista")
        if res is None:
            return
        self.hist.setRowCount(0)
        for lab in res["labs"]:
            row = self.hist.rowCount()
            self.hist.insertRow(row)
            values = [time.strftime("%d/%m/%Y %H:%M", time.localtime(lab["inicio"])), lab["tipo"], lab["tarea"], lab["estado"], str(lab["pasos"])]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.UserRole, lab["id"])
                if col == 3:
                    item.setForeground(QColor(C["sage"] if value == "terminado" else C["pink"] if value == "error" else C["bone2"]))
                self.hist.setItem(row, col, item)

    def open_hist(self, row, _col):
        self.lab_id = self.hist.item(row, 0).data(Qt.UserRole)
        self.live_sig, self.open_file = "", None
        self.show_page("lab")
        self.poll()

    # ---------- IAs ----------
    def page_ias(self):
        scroll, box = self.page_frame("IAs", "Proveedores, claves y <i style='color:%s'>uso de hoy</i>" % C["rust"], button("Actualizar", icon="refresh", sm=True, cb=self.load_ias))
        self.ias_note = label("", warn="1", wrap=True)
        self.ias = QTableWidget(0, 7)
        self.ias.setHorizontalHeaderLabels(["PROVEEDOR", "MODELO", "CLAVE", "HOY", "ESTADO", "CLAVE NUEVA", ""])
        self.ias.verticalHeader().hide()
        self.ias.verticalHeader().setDefaultSectionSize(52)
        self.ias.setShowGrid(False)
        self.ias.setSelectionMode(QAbstractItemView.NoSelection)
        self.ias.setEditTriggers(QAbstractItemView.NoEditTriggers)
        hdr = self.ias.horizontalHeader()
        for col, mode in enumerate((QHeaderView.ResizeToContents, QHeaderView.Fixed, QHeaderView.ResizeToContents, QHeaderView.ResizeToContents,
                                    QHeaderView.ResizeToContents, QHeaderView.Stretch, QHeaderView.Fixed)):
            hdr.setSectionResizeMode(col, mode)
        self.ias.setColumnWidth(1, 230)
        self.ias.setColumnWidth(6, 96)
        box.addWidget(label("CON TU CUENTA · SIN API", h2="1"))
        box.addWidget(label("Usa la herramienta oficial de cada servicio con tu propia cuenta (sin claves de API). "
                            "Las peticiones cuentan contra los límites de tu plan.", wrap=True, dim="1"))
        self.acc_ai = QTableWidget(0, 6)
        self.acc_ai.setHorizontalHeaderLabels(["SERVICIO", "HERRAMIENTA OFICIAL", "PLAN", "SESIÓN", "HOY", ""])
        self.acc_ai.verticalHeader().hide()
        self.acc_ai.verticalHeader().setDefaultSectionSize(52)
        self.acc_ai.setShowGrid(False)
        self.acc_ai.setSelectionMode(QAbstractItemView.NoSelection)
        self.acc_ai.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.acc_ai.setMinimumHeight(250)
        hdr = self.acc_ai.horizontalHeader()
        for col, mode in enumerate((QHeaderView.ResizeToContents, QHeaderView.ResizeToContents, QHeaderView.Stretch, QHeaderView.ResizeToContents,
                                    QHeaderView.ResizeToContents, QHeaderView.ResizeToContents)):
            hdr.setSectionResizeMode(col, mode)
        box.addWidget(self.acc_ai)
        box.addWidget(label("CON CLAVE DE API O IA LOCAL", h2="1"))
        box.addWidget(self.ias_note)
        self.ias.setMinimumHeight(420)
        box.addWidget(self.ias, 1)
        return scroll

    def load_ias(self):
        self.ias_note.setText("Las claves se guardan en el llavero del sistema (Secret Service). Nunca se muestran a las IAs." if self.estado.get("llavero")
                              else "Sin llavero del sistema (secret-tool): las claves se guardan en ~/.config/icaro/claves.json con permisos 600.")
        self.background("/api/ias", done=self.render_ias)
        self.background("/api/ias-cuenta", done=self.render_acc_ai)

    def render_ias(self, res):
        self.ias.setRowCount(0)
        for r in res["ias"]:
            row = self.ias.rowCount()
            self.ias.insertRow(row)
            name = QTableWidgetItem("%s\n%s" % (r["nombre"], r["url"].split("//")[-1].split("/")[0]))
            name.setToolTip(r["url"])
            self.ias.setItem(row, 0, name)
            model = QLineEdit(r["modelo"])
            model.setProperty("mono", "1")
            self.ias.setCellWidget(row, 1, model)
            key = QTableWidgetItem("local" if r["local"] else (r["clave"] or "falta"))
            key.setForeground(QColor(C["dim"] if r["local"] else C["sage"] if r["clave"] else C["pink"]))
            self.ias.setItem(row, 2, key)
            used = QWidget()
            ul = QVBoxLayout(used)
            ul.setContentsMargins(6, 4, 6, 4)
            ul.setSpacing(3)
            ul.addWidget(label("%d%s · %s tok" % (r["hoy"]["n"], " / %d" % r["limite_dia"] if r["limite_dia"] else "", r["hoy"]["tok"]), dim="1"))
            if r["limite_dia"]:
                bar = QProgressBar()
                bar.setRange(0, r["limite_dia"])
                bar.setValue(min(r["hoy"]["n"], r["limite_dia"]))
                bar.setTextVisible(False)
                ul.addWidget(bar)
            self.ias.setCellWidget(row, 3, used)
            state = QTableWidgetItem(("%s%s" % (r["estado"], " · %d modelos" % len(r["modelos"]) if r["modelos"] else "")) if r["local"] else "")
            state.setForeground(QColor(C["sage"] if r["estado"] == "activo" else C["mute"]))
            self.ias.setItem(row, 4, state)
            if r["local"] and r["estado"] != "activo":
                cell = QWidget()
                cl = QHBoxLayout(cell)
                cl.setContentsMargins(4, 6, 4, 6)
                cl.addWidget(button("Preparar…", "rust", "terminal", sm=True, cb=lambda _=False, p=r["proveedor"], m=model: self.check_local(p, m.text().strip())))
                cl.addStretch()
                self.ias.setCellWidget(row, 5, cell)
            if not r["local"]:
                cell = QWidget()
                cl = QHBoxLayout(cell)
                cl.setContentsMargins(4, 6, 4, 6)
                cl.setSpacing(6)
                entry = QLineEdit()
                entry.setEchoMode(QLineEdit.Password)
                entry.setPlaceholderText("pegar clave")
                cl.addWidget(entry, 1)
                cl.addWidget(button("Guardar", sm=True, cb=lambda _=False, p=r["proveedor"], e=entry: self.save_key(p, e)))
                if r["clave"] and r["clave"] != "entorno":
                    cl.addWidget(button("Borrar", "red", sm=True, cb=lambda _=False, p=r["proveedor"]: self.delete_key(p)))
                self.ias.setCellWidget(row, 5, cell)
            test = button("Probar", sm=True)
            test.clicked.connect(lambda _=False, p=r["proveedor"], m=model, b=test: self.test_model(p, m, b))
            wrap = QWidget()
            wl = QHBoxLayout(wrap)
            wl.setContentsMargins(4, 6, 4, 6)
            wl.addWidget(test)
            self.ias.setCellWidget(row, 6, wrap)

    def render_acc_ai(self, res):
        self.acc_ai.setRowCount(0)
        for r in res["cuentas"]:
            row = self.acc_ai.rowCount()
            self.acc_ai.insertRow(row)
            self.acc_ai.setItem(row, 0, QTableWidgetItem(r["nombre"]))
            self.acc_ai.setItem(row, 1, QTableWidgetItem(r["herramienta"]))
            plan = QTableWidgetItem(r["plan"])
            plan.setToolTip(r["plan"])
            plan.setForeground(QColor(C["dim"]))
            self.acc_ai.setItem(row, 2, plan)
            state = r["sesion"] if r["instalado"] else "no instalada"
            item = QTableWidgetItem(state)
            item.setForeground(QColor(C["sage"] if state == "iniciada" else C["pink"] if state in ("no instalada", "no iniciada") else C["amber"]))
            item.setToolTip(r.get("detalle", ""))
            self.acc_ai.setItem(row, 3, item)
            self.acc_ai.setItem(row, 4, QTableWidgetItem(str(r["hoy"]["n"])))
            cell = QWidget()
            cl = QHBoxLayout(cell)
            cl.setContentsMargins(4, 6, 4, 6)
            cl.setSpacing(6)
            if not r["instalado"] or r["sesion"] != "iniciada":
                cl.addWidget(button("Instalar e iniciar sesión…" if not r["instalado"] else "Iniciar sesión…", "rust", "terminal", sm=True,
                                    cb=lambda _=False, x=r: self.account_flow(x)))
            if r["instalado"]:
                test = button("Probar", sm=True)
                test.clicked.connect(lambda _=False, p=r["proveedor"], b=test: self.test_account(p, b))
                cl.addWidget(test)
                cl.addWidget(button("Usar en el laboratorio", sm=True, cb=lambda _=False, p=r["proveedor"]: self.use_provider(p)))
            self.acc_ai.setCellWidget(row, 5, cell)

    def test_account(self, provider, btn):
        btn.setEnabled(False)
        btn.setText("…")

        def finish(res, err):
            btn.setEnabled(True)
            btn.setText("Probar")
            if err:
                self.error(str(err))
            else:
                self.info("%s respondió en %s s: sesión correcta." % (res["modelo"], res["latencia"]))
        self.bg.run(lambda: self.api("/api/ia/probar", {"modelo": provider + ":"}), finish)

    def use_provider(self, provider):
        self.lab_prov.setCurrentIndex(self.lab_prov.findData(provider))
        self.show_page("lab")
        self.info("Laboratorio con %s." % self.M.provider_label(provider))

    def save_key(self, provider, entry):
        res = self.call("/api/clave", {"proveedor": provider, "clave": entry.text()})
        if res:
            entry.clear()
            self.info("Clave guardada en: " + res["donde"])
            self.load_ias()

    def delete_key(self, provider):
        if self.confirm("Borrar la clave de " + provider, "La IA de este proveedor dejará de funcionar hasta que añadas otra.", "Borrar") and self.call("/api/clave", {"proveedor": provider, "borrar": True}):
            self.info("Clave borrada.")
            self.load_ias()

    def test_model(self, provider, model, btn):
        btn.setEnabled(False)
        btn.setText("…")

        def done(r):
            self.info("%s respondió «%s» en %s s" % (r["modelo"], r["respuesta"][:40], r["latencia"]))

        def fail(_e):
            pass

        def finish(res, err):
            btn.setEnabled(True)
            btn.setText("Probar")
            if err:
                self.error(str(err))
            else:
                done(res)
        self.bg.run(lambda: self.api("/api/ia/probar", {"modelo": provider + ":" + model.text().strip()}), finish)

    # ---------- accesos ----------
    def page_acc(self):
        scroll, box = self.page_frame("Accesos", "Aplicaciones, carpetas, cuentas y <i style='color:%s'>hardware</i>" % C["rust"])
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        box.addWidget(split, 1)
        left = QWidget()
        lbox = QVBoxLayout(left)
        lbox.setContentsMargins(0, 0, 10, 0)
        lbox.setSpacing(14)
        pcard, pbox = card()
        pbox.addWidget(label("PERFILES", h2="1"))
        self.prof_list = QListWidget()
        self.prof_list.setMinimumHeight(220)
        self.prof_list.setWordWrap(True)
        self.prof_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.prof_list.currentItemChanged.connect(lambda cur, _p: cur and self.edit_profile(cur.data(Qt.UserRole)))
        pbox.addWidget(self.prof_list, 1)
        pbox.addWidget(button("Perfil nuevo", icon="plus", sm=True, cb=lambda: self.edit_profile("")))
        lbox.addWidget(pcard, 1)
        lbox.addWidget(self.aviso_box("Accesos sensibles", "Cuentas, tokens, carpetas con escritura, internet y «sin sandbox» permiten a la IA actuar en tu nombre. Concédelos solo a tareas que vas a revisar."))
        split.addWidget(left)

        right, rbox = card()
        row = QHBoxLayout()
        self.prof_name = QLineEdit()
        self.prof_name.setProperty("mono", "1")
        self.prof_name.setPlaceholderText("web-github")
        self.prof_nota = QLineEdit()
        row.addWidget(field("Nombre del perfil", self.prof_name), 1)
        row.addWidget(field("Nota", self.prof_nota), 1)
        rbox.addLayout(row)
        chips = QWidget()
        self.prof_chips = FlowLayout(chips)
        rbox.addWidget(field("Accesos del perfil", chips))
        self.tabs = QTabWidget()
        self.tabs.setMinimumHeight(330)
        # aplicaciones
        apps = QWidget()
        al = QVBoxLayout(apps)
        al.setContentsMargins(10, 10, 10, 10)
        self.app_search = QLineEdit()
        self.app_search.setPlaceholderText("Buscar aplicación…")
        self.app_search.textChanged.connect(self.render_apps)
        al.addWidget(self.app_search)
        self.app_list = self.check_list()
        al.addWidget(self.app_list, 1)
        self.tabs.addTab(apps, "APLICACIONES")
        # carpetas
        dirs = QWidget()
        dl = QVBoxLayout(dirs)
        dl.setContentsMargins(10, 10, 10, 10)
        self.dir_list = QListWidget()
        dl.addWidget(self.dir_list, 1)
        drow = QHBoxLayout()
        drow.addWidget(button("Añadir solo lectura…", icon="folder", sm=True, cb=lambda: self.add_folder("ro")))
        drow.addWidget(button("Añadir lectura y escritura…", "red", "folder", sm=True, cb=lambda: self.add_folder("rw")))
        drow.addWidget(button("Quitar", sm=True, cb=self.remove_folder))
        drow.addStretch()
        dl.addLayout(drow)
        self.tabs.addTab(dirs, "CARPETAS")
        # cuentas
        acc = QWidget()
        cl = QVBoxLayout(acc)
        cl.setContentsMargins(10, 10, 10, 10)
        self.acc_list = self.check_list()
        cl.addWidget(self.acc_list)
        self.tabs.addTab(acc, "CUENTAS")
        # tokens
        tok = QWidget()
        tl = QVBoxLayout(tok)
        tl.setContentsMargins(10, 10, 10, 10)
        self.tok_list = self.check_list()
        tl.addWidget(self.tok_list, 1)
        trow = QHBoxLayout()
        self.tok_name = QLineEdit()
        self.tok_name.setProperty("mono", "1")
        self.tok_name.setPlaceholderText("NOTION_TOKEN")
        self.tok_val = QLineEdit()
        self.tok_val.setEchoMode(QLineEdit.Password)
        self.tok_val.setPlaceholderText("valor (se guarda en el llavero)")
        trow.addWidget(self.tok_name, 1)
        trow.addWidget(self.tok_val, 2)
        trow.addWidget(button("Guardar", sm=True, cb=self.save_token))
        trow.addWidget(button("Borrar seleccionado", "red", sm=True, cb=self.delete_token))
        tl.addLayout(trow)
        self.tabs.addTab(tok, "TOKENS")
        # hardware
        hw = QWidget()
        hl = QVBoxLayout(hw)
        hl.setContentsMargins(10, 10, 10, 10)
        self.hw_list = self.check_list()
        hl.addWidget(self.hw_list)
        self.tabs.addTab(hw, "HARDWARE")
        rbox.addWidget(self.tabs, 1)
        self.prof_warn = label("", err="1", wrap=True)
        self.prof_warn.hide()
        rbox.addWidget(self.prof_warn)
        brow = QHBoxLayout()
        brow.addWidget(button("Guardar perfil", "solid", cb=self.save_profile))
        brow.addWidget(button("Borrar", "red", cb=self.delete_profile))
        brow.addStretch()
        rbox.addLayout(brow)
        split.addWidget(right)
        split.setSizes([360, 900])
        return scroll

    def check_list(self):
        lst = QListWidget()
        lst.setIconSize(QSize(22, 22))
        lst.setWordWrap(True)
        lst.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lst.itemChanged.connect(lambda item: self.toggle_prof(item.data(Qt.UserRole), item.checkState() == Qt.Checked))
        return lst

    def fill_checks(self, lst, rows):
        lst.blockSignals(True)
        lst.clear()
        for r in rows:
            item = QListWidgetItem(r["t"] + ("\n" + r["s"] if r.get("s") else ""))
            item.setData(Qt.UserRole, r["a"])
            flags = Qt.ItemIsUserCheckable | Qt.ItemIsSelectable
            if not r.get("dis"):
                flags |= Qt.ItemIsEnabled
            item.setFlags(flags)
            item.setCheckState(Qt.Checked if r["a"] in self.prof["accesos"] else Qt.Unchecked)
            if r.get("icon"):
                item.setIcon(r["icon"])
            if r.get("color"):
                item.setForeground(QColor(r["color"]))
            lst.addItem(item)
        lst.blockSignals(False)

    def reload_profiles(self):
        res = self.call("/api/perfiles", quiet=True)
        if res:
            self.perfiles, self.secretos = res["perfiles"], res["secretos"]
        self.render_perfil_combo()

    def load_acc(self):
        self.reload_profiles()
        self.render_profiles()
        self.render_prof_all()

        def got(res):
            self.cuentas, self.hardware = res["cuentas"], res["hardware"]
            self.render_prof_all()
        self.background("/api/cuentas", done=got)
        if not self.apps:
            def got_apps(res):
                self.apps = res["apps"]
                self.render_apps()
                self.render_prof_chips()
                self.render_lab_chips()
            self.background("/api/apps", done=got_apps)

    def render_profiles(self):
        self.prof_list.blockSignals(True)
        self.prof_list.clear()
        for name, p in self.perfiles.items():
            sens = any(self.sens(a) for a in p["accesos"])
            item = QListWidgetItem("%s%s\n%s" % (name, "   ▲ sensible" if sens else "", " · ".join(map(self.acc_label, p["accesos"])) or "sin accesos"))
            item.setData(Qt.UserRole, name)
            self.prof_list.addItem(item)
            if name == self.prof["nombre"]:
                self.prof_list.setCurrentItem(item)
        if not self.perfiles:
            item = QListWidgetItem("Crea perfiles para reutilizar accesos en el laboratorio\ny en la terminal (/permitir perfil:NOMBRE).")
            item.setFlags(Qt.NoItemFlags)
            self.prof_list.addItem(item)
        self.prof_list.blockSignals(False)

    def edit_profile(self, name):
        p = self.perfiles.get(name) or {"accesos": [], "nota": ""}
        self.prof = {"nombre": name or "", "accesos": list(p["accesos"])}
        self.prof_name.setText(name or "")
        self.prof_nota.setText(p.get("nota", ""))
        if not name:
            self.prof_list.clearSelection()
        self.render_prof_all()

    def render_prof_all(self):
        self.render_prof_chips()
        self.render_apps()
        self.fill_checks(self.acc_list, [{"a": c["id"], "t": c["nombre"] + ("" if c["ok"] else "  (no disponible)"), "s": c["detalle"],
                                          "dis": not c["ok"] and c["id"] not in self.prof["accesos"], "color": None if c["ok"] else C["mute"]} for c in self.cuentas])
        self.fill_checks(self.tok_list, [{"a": "env:" + s["nombre"], "t": s["nombre"], "s": "guardado en: " + s["donde"]} for s in self.secretos])
        self.fill_checks(self.hw_list, [{"a": h["id"], "t": h["nombre"] + ("" if h["ok"] else "  (no detectado)"), "s": h["detalle"], "color": None if h["ok"] else C["mute"]} for h in self.hardware])
        self.dir_list.clear()
        for a in self.prof["accesos"]:
            if a.startswith(("ro:", "rw:")):
                item = QListWidgetItem(svg_icon("folder", C["pink"] if a.startswith("rw:") else C["bone2"], 16),
                                       "%s\n%s" % (a[3:], "lectura y escritura" if a.startswith("rw:") else "solo lectura"))
                item.setData(Qt.UserRole, a)
                self.dir_list.addItem(item)

    def render_apps(self):
        q = self.app_search.text().lower()
        rows = []
        for a in self.apps:
            if q and q not in (a["nombre"] + a["id"]).lower():
                continue
            icon = None
            name = a.get("icono") or ""
            if name:
                icon = QIcon(name) if os.path.isabs(name) else QIcon.fromTheme(name)
            rows.append({"a": "app:" + a["id"], "t": a["nombre"] + ("  · flatpak" if a.get("flatpak") else ""), "s": a["exec"], "icon": icon})
            if len(rows) >= 300:
                break
        self.fill_checks(self.app_list, rows)

    def render_prof_chips(self):
        clear_layout(self.prof_chips)
        for a in self.prof["accesos"]:
            self.prof_chips.addWidget(self.chip(self.acc_label(a) + "  ×", a, True, cb=lambda x: self.toggle_prof(x, False, True)))
        for a in ("red", "host"):
            if a not in self.prof["accesos"]:
                self.prof_chips.addWidget(self.chip("+ " + self.acc_label(a), a, False, ghost=True, cb=lambda x: self.toggle_prof(x, True, True)))
        sens = [a for a in self.prof["accesos"] if self.sens(a)]
        self.prof_warn.setVisible(bool(sens))
        self.prof_warn.setText("Sensibles: %s%s" % (", ".join(map(self.acc_label, sens)), ". «Sin sandbox» da a la IA acceso completo a tu usuario." if "host" in self.prof["accesos"] else ""))

    def toggle_prof(self, a, on, refresh=False):
        has = a in self.prof["accesos"]
        if on and not has:
            self.prof["accesos"].append(a)
        elif not on and has:
            self.prof["accesos"].remove(a)
        if refresh:
            self.render_prof_all()
        else:
            self.render_prof_chips()

    def add_folder(self, mode):
        folder = QFileDialog.getExistingDirectory(self, "Carpeta con " + ("lectura y escritura" if mode == "rw" else "solo lectura"), os.path.expanduser("~"))
        if folder:
            self.toggle_prof(mode + ":" + folder, True, True)

    def remove_folder(self):
        item = self.dir_list.currentItem()
        if item:
            self.toggle_prof(item.data(Qt.UserRole), False, True)

    def save_token(self):
        if not self.require_aviso():
            return
        name = self.tok_name.text().strip()
        res = self.call("/api/secreto", {"nombre": name, "valor": self.tok_val.text()})
        if res:
            self.tok_val.clear()
            self.tok_name.clear()
            self.toggle_prof("env:" + name, True)
            self.info("Token guardado en: " + res["donde"])
            self.reload_profiles()
            self.render_prof_all()

    def delete_token(self):
        item = self.tok_list.currentItem()
        if not item:
            return self.error("Selecciona un token.")
        name = item.data(Qt.UserRole)[4:]
        if self.confirm("Borrar el token " + name, "Se borra del llavero y deja de estar disponible para los perfiles.", "Borrar") and self.call("/api/secreto", {"nombre": name, "borrar": True}):
            self.toggle_prof("env:" + name, False)
            self.reload_profiles()
            self.render_prof_all()
            self.info("Token borrado.")

    def save_profile(self):
        if not self.require_aviso():
            return
        name = self.prof_name.text().strip()
        sens = [a for a in self.prof["accesos"] if self.sens(a)]
        if sens and not self.confirm("Perfil con accesos sensibles", html.escape(", ".join(map(self.acc_label, sens))) +
                                     "<br><br>Cualquier tarea que use este perfil podrá usar estos accesos. Es tu responsabilidad.", "Guardar"):
            return
        res = self.call("/api/perfil", {"nombre": name, "accesos": self.prof["accesos"], "nota": self.prof_nota.text()})
        if res:
            self.perfiles = res["perfiles"]
            self.prof["nombre"] = name
            self.render_profiles()
            self.render_perfil_combo()
            self.info("Perfil guardado.")

    def delete_profile(self):
        name = self.prof_name.text().strip()
        if name not in self.perfiles:
            return
        if self.confirm("Borrar el perfil «%s»" % name, "Los tokens guardados no se borran.", "Borrar"):
            res = self.call("/api/perfil", {"nombre": name, "borrar": True})
            if res:
                self.perfiles = res["perfiles"]
                self.edit_profile("")
                self.render_profiles()
                self.render_perfil_combo()

    # ---------- equipo ----------
    def page_eq(self):
        scroll, box = self.page_frame("Equipo", "")
        self.eq_title = box.itemAt(0).layout().itemAt(0).layout().itemAt(1).widget()
        row = QHBoxLayout()
        row.setSpacing(18)
        info, ibox = card()
        self.eq_form = QFormLayout()
        self.eq_form.setHorizontalSpacing(18)
        self.eq_form.setVerticalSpacing(8)
        ibox.addLayout(self.eq_form)
        ibox.addStretch()
        row.addWidget(info, 1)
        col = QVBoxLayout()
        col.setSpacing(14)
        term, tbox = card()
        tbox.addWidget(label("TERMINAL DE IA", h2="1"))
        tbox.addWidget(label("Abre icaro en una carpeta. Root solo se concede desde la terminal con /root.", wrap=True, dim="1"))
        trow = QHBoxLayout()
        self.term_dir = QLineEdit(os.path.expanduser("~"))
        self.term_dir.setProperty("mono", "1")
        trow.addWidget(self.term_dir, 1)
        trow.addWidget(button("Elegir…", icon="folder", sm=True, cb=lambda: self.term_dir.setText(QFileDialog.getExistingDirectory(self, "Carpeta", self.term_dir.text()) or self.term_dir.text())))
        trow.addWidget(button("Abrir terminal", "solid", "terminal", sm=True, cb=self.open_term))
        tbox.addLayout(trow)
        col.addWidget(term)
        av, abox = card()
        abox.addWidget(label("AVISO DE RESPONSABILIDAD", h2="1"))
        self.eq_aviso = label("", wrap=True)
        self.eq_aviso.setStyleSheet("color:%s" % C["bone2"])
        abox.addWidget(self.eq_aviso)
        col.addWidget(av)
        col.addStretch()
        row.addLayout(col, 1)
        box.addLayout(row)
        box.addStretch()
        return scroll

    def fill_equipo(self):
        e = self.estado
        self.eq_title.setText("%s<i style='color:%s'>@</i>%s" % (html.escape(e["usuario"]), C["rust"], html.escape(e["equipo"])))
        rows = [tuple(r) for r in e["sistema"]] + [("SANDBOX", e["motor"] + ("" if e["motor_ok"] else " (no instalado)")),
                                                  ("PUENTE", "servicio activo" if e["puente"] else "no activo como servicio"),
                                                  ("LLAVERO", "Secret Service" if e["llavero"] else "archivo privado"),
                                                  ("ROOT", "solo en la terminal: /root"), ("QT", "PySide6 %s" % PYSIDE), ("VERSIÓN", e["version"])]
        for key, value in rows:
            k = label(key)
            k.setStyleSheet("color:%s;font-family:'%s';font-size:12px;font-weight:600;letter-spacing:1px" % (C["rust"], MONO))
            v = label(str(value), wrap=True)
            v.setStyleSheet("font-family:'%s';font-size:12px" % MONO)
            self.eq_form.addRow(k, v)
        self.eq_aviso.setText("\n".join(self.M.AVISO))
        self.foot_motor.setText(("● " if e["motor_ok"] else "○ ") + "sandbox " + e["motor"])
        self.foot_puente.setText(("● " if e["puente"] else "○ ") + ("puente activo" if e["puente"] else "puente inactivo"))

    def open_term(self):
        res = self.call("/api/terminal", {"ruta": self.term_dir.text()})
        if res:
            self.info("Terminal abierta (%s)." % res["terminal"])

    # ---------- cierre ----------
    def closeEvent(self, event):
        if self.runner.busy():
            if not self.confirm("Hay un laboratorio en marcha", "Si cierras Ícaro se detiene. Puedes continuarlo después desde el historial.", "Detener y salir"):
                event.ignore()
                return
            self.runner.stop.set()
            if self.runner.ui:
                self.runner.ui.decide({"respuesta": "d"})
            if self.runner.thread:
                self.runner.thread.join(5)
        event.accept()


MONO = "monospace"
PYSIDE = ""


def load_motor():
    spec = importlib.util.spec_from_file_location("icaro_motor", os.path.join(HERE, "icaro.py"))
    motor = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(motor)
    return motor


def build_app(argv=None):
    global MONO, PYSIDE
    import PySide6
    PYSIDE = PySide6.__version__
    QApplication.setApplicationName("Ícaro")
    QApplication.setOrganizationName("Proyecto Ícaro")
    QApplication.setDesktopFileName("icaro")
    app = QApplication.instance() or QApplication(argv or sys.argv[:1])
    ui = pick_font(["Space Grotesk", "Inter", "Noto Sans", "Cantarell", "DejaVu Sans"], app.font().family())
    MONO = pick_font(["JetBrains Mono", "Fira Code", "Hack", "Noto Sans Mono", "DejaVu Sans Mono", "Liberation Mono"], "monospace")
    serif = pick_font(["Instrument Serif", "Noto Serif Display", "Noto Serif", "DejaVu Serif", "Liberation Serif"], "serif")
    font = QFont(ui)
    font.setPointSizeF(10.5)
    app.setFont(font)
    app.setStyle("Fusion")
    app.setStyleSheet(stylesheet(ui, MONO, serif))
    app.setWindowIcon(QIcon(os.path.join(HERE, "icaro.svg")))
    return app


def run(motor=None, cfg=None):
    app = build_app()
    name = "icaro-app-%d" % os.getuid()
    probe = QLocalSocket()
    probe.connectToServer(name)
    if probe.waitForConnected(300):
        probe.write(b"mostrar")
        probe.waitForBytesWritten(300)
        print("  La app Ícaro ya está abierta.")
        return 0
    motor = motor or load_motor()
    cfg = cfg or motor.load_config()
    QLocalServer.removeServer(name)
    server = QLocalServer()
    server.listen(name)
    win = Main(motor, cfg)

    def raise_window():
        conn = server.nextPendingConnection()
        if conn:
            conn.close()
        win.showNormal()
        win.raise_()
        win.activateWindow()
    server.newConnection.connect(raise_window)
    win.show()
    if not win.require_aviso():
        return 1
    return app.exec()


if __name__ == "__main__":
    sys.exit(run())
