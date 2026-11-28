import json
import os
import sys
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QRect, QSettings, Qt, QTimer
from PySide6.QtGui import (QAction, QColor, QCursor, QGuiApplication, QPainter,
                           QPen, QTextBlockFormat, QTextCharFormat, QFont)
from PySide6.QtWidgets import (QApplication, QFileDialog, QHBoxLayout, QLabel,
                               QMainWindow, QMenu, QMessageBox, QPushButton,
                               QScrollArea, QSlider, QTextEdit, QToolButton,
                               QVBoxLayout, QWidget)

from parser_testo import Run, parse_text

APP_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
GIALLO = QColor("#ffe600")
REF_H = 1080   # altezza di riferimento: dimensioni e velocita' sono riferite a 1080 px
TASTI = ("Spazio start/pausa  |  ↑↓ velocità  |  +/− carattere  |  ←→ indietro/avanti  |  "
         "N/P file  |  M modalità  |  T contorno  |  G gobbo  |  F regia intera  |  Ctrl+S salva")

STILE = """
QWidget{background:#161616;color:#ddd;}
QLabel{background:transparent;}
QPushButton,QToolButton{background:#2b2b2b;border:1px solid #555;border-radius:5px;padding:6px 10px;}
QPushButton:hover,QToolButton:hover{background:#3a3a3a;}
QPushButton:checked,QToolButton:checked{background:#2aa37a;color:white;}
QToolButton::menu-indicator{image:none;}
QMenu{background:#222;color:#eee;border:1px solid #555;}
QMenu::item{padding:6px 24px;}
QMenu::item:selected{background:#2aa37a;}
QSlider::groove:vertical{background:#333;width:12px;border-radius:6px;}
QSlider::handle:vertical{background:#2aa37a;height:26px;margin:0 -9px;border-radius:7px;}
QScrollArea{border:none;}
"""


def luminanza(c: QColor) -> float:
    return (0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()) / 255


class Colori:
    PALETTE = ["#ff5555", "#55ff55", "#55aaff", "#ffaa00",
               "#ff55ff", "#00e5e5", "#ffffff", "#b388ff"]

    def __init__(self):
        self.map = {}
        f = APP_DIR / "colors.json"
        if f.exists():
            try:
                self.map = {k.upper(): v for k, v in json.loads(f.read_text("utf-8")).items()}
            except Exception:
                pass
        self.auto = 0

    def get(self, nome):
        if nome not in self.map:
            self.map[nome] = self.PALETTE[self.auto % len(self.PALETTE)]
            self.auto += 1
        return QColor(self.map[nome])


# ======================================================================
# GOBBO: lo schermo che vede l'attore (solo testo in scorrimento)
# ======================================================================
class GobboView(QTextEdit):
    def __init__(self):
        super().__init__()
        self.setReadOnly(True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setStyleSheet("background:#000; border:none;")
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.viewport().setCursor(Qt.BlankCursor)
        self.outline = False
        self.outline_w = 0.8

    def sc(self):
        """Fattore di scala rispetto a uno schermo alto 1080 px."""
        return max(self.viewport().height(), 1) / REF_H

    def fmt(self, color, run):
        f = QTextCharFormat()
        c = QColor(color)
        if run.mark:
            if luminanza(c) > 0.45:      # troppo chiaro per il giallo
                c = QColor("black")
            f.setBackground(GIALLO)
        f.setForeground(c)
        if run.bold:
            f.setFontWeight(QFont.Weight.Bold)
        if self.outline:
            w = max(self.outline_w * self.sc(), 0.2)
            if run.mark:
                f.setTextOutline(QPen(QColor("#202020"), 0.5 * self.sc()))
            else:
                f.setTextOutline(QPen(QColor("white"), w))
        return f

    def build(self, speeches, colori, size, outline, outline_w):
        self.outline, self.outline_w = outline, outline_w
        sc = self.sc()
        self.clear()
        font = QFont("Sans Serif")
        font.setPixelSize(max(8, int(size * sc)))
        self.document().setDefaultFont(font)
        cur = self.textCursor()
        base = QTextCharFormat()
        base.setForeground(QColor("white"))
        blk = QTextBlockFormat()
        fresh = [True]

        def new_block():
            if fresh[0]:
                fresh[0] = False
            else:
                cur.insertBlock(blk, base)

        for sp in speeches:
            color = colori.get(sp.character) if sp.character else QColor("white")
            if sp.character:
                new_block()
                cur.insertText(sp.character, self.fmt(color, Run("", bold=True)))
            for line in sp.lines:
                new_block()
                for run in line:
                    cur.insertText(run.text, self.fmt(color, run))
            new_block()                      # spazio tra battute
            if sp.long_pause:                # riga vuota doppia = piu' spazio
                new_block()
                new_block()
        self.apply_margins()

    def apply_margins(self):
        h = self.viewport().height()
        side = 60 * self.sc()
        frame = self.document().rootFrame()
        ff = frame.frameFormat()
        ff.setTopMargin(h * 0.8)
        ff.setBottomMargin(h * 0.6)
        ff.setLeftMargin(side)
        ff.setRightMargin(side)
        frame.setFrameFormat(ff)


class GobboWindow(QWidget):
    def __init__(self, on_key, on_resize):
        super().__init__()
        self.setWindowTitle("TeleprompterOne - Gobbo")
        self.setStyleSheet("background:#000;")
        self.view = GobboView()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.view)
        self.on_key, self.on_resize = on_key, on_resize
        self.setCursor(Qt.BlankCursor)
        self._force = False

    def keyPressEvent(self, e):
        self.on_key(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.on_resize()

    def force_close(self):
        self._force = True
        self.close()

    def closeEvent(self, e):
        if self._force:
            e.accept()
        else:
            e.ignore()
            self.hide()


# ======================================================================
# REGIA: replica del gobbo + comandi
# ======================================================================
class Replica(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.pix = None
        self.label = ""

    def set_pixmap(self, pix, label):
        self.pix, self.label = pix, label
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#050505"))
        if not self.pix or self.pix.isNull():
            return
        pw, ph = self.pix.width(), self.pix.height()
        s = min(self.width() / pw, self.height() / ph)
        w, h = int(pw * s), int(ph * s)
        r = QRect((self.width() - w) // 2, (self.height() - h) // 2, w, h)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawPixmap(r, self.pix)
        p.setPen(QColor("#444"))
        p.drawRect(r.adjusted(0, 0, -1, -1))
        if self.label:
            p.setPen(QColor("#888"))
            p.drawText(r.left() + 8, r.top() + 18, self.label)


class Central(QWidget):
    def __init__(self, on_resize):
        super().__init__()
        self.on_resize = on_resize

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.on_resize()


class Regia(QMainWindow):
    def __init__(self, files):
        super().__init__()
        self.colori = Colori()
        self.size_pt = 72          # in "pixel a 1080p"
        self.speed = 60.0          # in "pixel al secondo a 1080p"
        self.outline = False
        self.outline_w = 0.8
        self.mirror = False
        self.running = False
        self.ended = False
        self.pos = 0.0
        self.playlist, self.index, self.speeches = [], -1, []
        self.project_path = None
        self.settings = QSettings("TeleprompterOne", "TeleprompterOne")
        self.flash_text, self.flash_until = "", 0
        self.dirty, self.last_value, self.last_grab = True, -1, 0

        self.clock = QElapsedTimer()
        self.clock.start()
        self.last = 0

        self.gobbo = GobboWindow(self.keyPressEvent, self.gobbo_resized)
        self.resize_timer = QTimer(self)
        self.resize_timer.setSingleShot(True)
        self.resize_timer.timeout.connect(self.rerender_keep_position)

        self.build_ui()
        self.resize(1280, 800)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)

        tpr = [f for f in files if f.lower().endswith(".tpr")]
        if tpr:
            self.open_project(tpr[0])
        elif files:
            self.set_playlist(files)
        else:
            ultimo = self.settings.value("last_project", "")
            if ultimo and Path(ultimo).exists():
                self.open_project(ultimo)
            else:
                QTimer.singleShot(0, self.open_files)
        self.refresh_ui()

    # ---------- interfaccia ----------
    def build_ui(self):
        self.setStyleSheet(STILE)
        central = Central(self.relayout)
        self.setCentralWidget(central)
        self.replica = Replica(central)

        # --- barra superiore con i menu
        self.topbar = QWidget(central)
        self.topbar.setFixedHeight(46)
        th = QHBoxLayout(self.topbar)
        th.setContentsMargins(8, 5, 8, 5)

        def add_menu(titolo):
            b = QToolButton()
            b.setText(titolo + " ▾")
            b.setFocusPolicy(Qt.NoFocus)
            b.setPopupMode(QToolButton.InstantPopup)
            m = QMenu(b)
            b.setMenu(m)
            th.addWidget(b)
            return m

        m = add_menu("Progetto")
        self.act(m, "Apri progetto…\tCtrl+O", self.open_project)
        self.act(m, "Salva\tCtrl+S", self.save_project)
        self.act(m, "Salva con nome…\tCtrl+Shift+S", lambda: self.save_project(True))
        m = add_menu("Testi")
        self.act(m, "Apri file di testo… (nuova lista)\tO", self.open_files)
        self.act(m, "Aggiungi file alla lista…", self.add_files)
        self.act(m, "Ricarica file corrente", lambda: self.request_load(self.index))
        m = add_menu("Gobbo")
        self.act(m, "Mostra / nascondi finestra gobbo\tG", self.toggle_gobbo)
        self.act(m, "Gobbo a schermo intero / finestra", self.toggle_gobbo_fullscreen)
        self.menu_screens = m.addMenu("Schermo gobbo")
        self.menu_screens.aboutToShow.connect(self.fill_screens_menu)
        m = add_menu("Testo")
        self.act_outline = self.act(m, "Contorno bianco\tT", self.toggle_outline, True)
        self.act(m, "Contorno più spesso\t]", lambda: self.change_outline(0.2))
        self.act(m, "Contorno più sottile\t[", lambda: self.change_outline(-0.2))
        th.addSpacing(16)
        self.btn_mode = QPushButton()
        self.btn_mode.setCheckable(True)
        self.btn_mode.setFocusPolicy(Qt.NoFocus)
        self.btn_mode.clicked.connect(lambda _=False: self.set_mirror(not self.mirror))
        th.addWidget(self.btn_mode)
        b = QPushButton("Regia a schermo intero")
        b.setFocusPolicy(Qt.NoFocus)
        b.clicked.connect(lambda _=False: self.toggle_fullscreen())
        th.addWidget(b)
        th.addStretch()

        # --- pannello sinistro: comandi
        self.leftpanel = QWidget(central)
        self.leftpanel.setFixedWidth(120)
        lv = QVBoxLayout(self.leftpanel)
        lv.setContentsMargins(8, 8, 8, 8)
        lv.setSpacing(6)

        def pbtn(text, slot, h):
            b = QPushButton(text)
            b.setFocusPolicy(Qt.NoFocus)
            b.setMinimumHeight(h)
            b.clicked.connect(lambda _=False: slot())
            lv.addWidget(b)
            return b

        def etichetta(text=""):
            l = QLabel(text)
            l.setAlignment(Qt.AlignCenter)
            lv.addWidget(l)
            return l

        self.btn_play = pbtn("▶ Start", self.toggle_run, 72)
        lv.addSpacing(12)
        etichetta("VELOCITÀ")
        pbtn("+", lambda: self.change_speed(10), 44)
        self.lbl_speed = etichetta()
        pbtn("−", lambda: self.change_speed(-10), 44)
        lv.addSpacing(12)
        etichetta("CARATTERE")
        pbtn("+", lambda: self.change_size(4), 44)
        self.lbl_size = etichetta()
        pbtn("−", lambda: self.change_size(-4), 44)
        lv.addStretch()

        # --- pannello destro: progressione
        self.rightpanel = QWidget(central)
        self.rightpanel.setFixedWidth(84)
        rv = QVBoxLayout(self.rightpanel)
        rv.setContentsMargins(8, 8, 8, 8)
        self.lbl_pct = QLabel("0%")
        self.lbl_pct.setAlignment(Qt.AlignCenter)
        self.lbl_pct.setStyleSheet("font-size:18px;font-weight:bold;")
        self.slider = QSlider(Qt.Vertical)
        self.slider.setRange(0, 1000)
        self.slider.setInvertedAppearance(True)   # 0% in alto
        self.slider.setFocusPolicy(Qt.NoFocus)
        self.slider.valueChanged.connect(self.seek)
        rv.addWidget(self.lbl_pct)
        rv.addWidget(self.slider, 1, Qt.AlignHCenter)

        # --- barra inferiore: pulsanti dei testi + stato
        self.bottombar = QWidget(central)
        self.bottombar.setFixedHeight(100)
        bv = QVBoxLayout(self.bottombar)
        bv.setContentsMargins(8, 4, 8, 4)
        bv.setSpacing(2)
        self.files_scroll = QScrollArea()
        self.files_scroll.setWidgetResizable(True)
        self.files_scroll.setFixedHeight(56)
        self.files_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        bv.addWidget(self.files_scroll)
        row = QHBoxLayout()
        self.lbl_info = QLabel()
        lbl_keys = QLabel(TASTI)
        lbl_keys.setStyleSheet("color:#888;font-size:11px;")
        row.addWidget(self.lbl_info)
        row.addStretch()
        row.addWidget(lbl_keys)
        bv.addLayout(row)
        self.rebuild_files_bar()

    def act(self, menu, text, fn, checkable=False):
        a = QAction(text, self)
        a.setCheckable(checkable)
        a.triggered.connect(lambda _=False: fn())
        menu.addAction(a)
        return a

    def relayout(self):
        c = self.centralWidget()
        W, H = c.width(), c.height()
        th, bh = self.topbar.height(), self.bottombar.height()
        lw, rw = self.leftpanel.width(), self.rightpanel.width()
        top = 0 if self.mirror else th
        bot = 0 if self.mirror else bh
        right = 0 if self.mirror else rw
        self.leftpanel.setGeometry(0, top, lw, max(H - top - bot, 0))
        self.replica.setGeometry(lw, top, max(W - lw - right, 0), max(H - top - bot, 0))
        self.rightpanel.setGeometry(W - rw, top, rw, max(H - top - bot, 0))
        self.topbar.setGeometry(0, 0, W, th)
        self.bottombar.setGeometry(0, H - bh, W, bh)
        self.topbar.raise_()
        self.bottombar.raise_()

    def set_mirror(self, on):
        self.mirror = bool(on)
        for w in (self.topbar, self.bottombar, self.rightpanel):
            w.setVisible(not self.mirror)
        self.relayout()
        self.dirty = True

    def check_hover(self):
        """In modalita' 'schermo uguale' menu e bottoni compaiono avvicinando il mouse ai bordi."""
        if not self.mirror or QApplication.activePopupWidget() is not None:
            return
        p = self.mapFromGlobal(QCursor.pos())
        inside = self.rect().contains(p)
        H = self.centralWidget().height()
        if inside and p.y() < 40:
            self.topbar.show()
        elif self.topbar.isVisible() and (not inside or p.y() > self.topbar.height() + 20):
            self.topbar.hide()
        if inside and p.y() > H - 60:
            self.bottombar.show()
        elif self.bottombar.isVisible() and (not inside or p.y() < H - self.bottombar.height() - 20):
            self.bottombar.hide()
        self.topbar.raise_()
        self.bottombar.raise_()

    def rebuild_files_bar(self):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(2, 2, 2, 2)
        for i, f in enumerate(self.playlist):
            b = QPushButton(f"{i + 1}. {Path(f).stem}")
            b.setFocusPolicy(Qt.NoFocus)
            b.setMinimumHeight(38)
            if i == self.index:
                b.setStyleSheet("background:#2aa37a;color:white;")
            b.clicked.connect(lambda _=False, i=i: self.request_load(i))
            h.addWidget(b)
        h.addStretch()
        self.files_scroll.setWidget(w)

    def refresh_ui(self):
        sb = self.gobbo.view.verticalScrollBar()
        frac = sb.value() / sb.maximum() if sb.maximum() > 0 else 0
        if not self.slider.isSliderDown():
            self.slider.blockSignals(True)
            self.slider.setValue(int(frac * 1000))
            self.slider.blockSignals(False)
        stato = "SCORRE" if self.running else "PAUSA"
        info = (f"File {self.index + 1}/{len(self.playlist)}  |  {int(frac * 100)}%  |  "
                f"vel {int(self.speed)}  |  car {self.size_pt}  |  {stato}")
        if self.clock.elapsed() < self.flash_until:
            info = self.flash_text
        self.st(self.lbl_info, info)
        self.st(self.lbl_pct, f"{int(frac * 100)}%")
        self.st(self.lbl_speed, str(int(self.speed)))
        self.st(self.lbl_size, str(self.size_pt))
        self.st(self.btn_play, "⏸ Pausa" if self.running else "▶ Start")
        self.st(self.btn_mode, "Modalità: SCHERMO UGUALE" if self.mirror else "Modalità: CONTROLLATA")
        self.btn_mode.setChecked(self.mirror)
        self.act_outline.setChecked(self.outline)
        nome = Path(self.playlist[self.index]).name if self.index >= 0 else "-"
        titolo = f"TeleprompterOne - Regia - {nome}"
        if self.project_path:
            titolo += f"  [{Path(self.project_path).name}]"
        if self.windowTitle() != titolo:
            self.setWindowTitle(titolo)

    @staticmethod
    def st(widget, text):
        if widget.text() != text:
            widget.setText(text)

    def flash(self, testo, ms=3000):
        self.flash_text = testo
        self.flash_until = self.clock.elapsed() + ms

    # ---------- gobbo / schermi ----------
    def gobbo_screen(self):
        scr = QGuiApplication.screens()
        nome = self.settings.value("gobbo_screen", "")
        for s in scr:
            if s.name() == nome:
                return s
        mio = self.screen().name() if self.screen() else ""
        altri = [s for s in scr if s.name() != mio]
        return altri[0] if altri else None

    def place_gobbo(self, screen=None):
        scr = screen or self.gobbo_screen()
        mio = self.screen().name() if self.screen() else ""
        if scr is not None and scr.name() != mio:
            g = scr.geometry()
            self.gobbo.showNormal()
            self.gobbo.move(g.topLeft())
            self.gobbo.resize(g.size())
            self.gobbo.showFullScreen()
            hnd = self.gobbo.windowHandle()
            if hnd:
                hnd.setScreen(scr)
        else:                                  # un solo schermo: finestra normale
            self.gobbo.showNormal()
            self.gobbo.resize(960, 540)
            self.gobbo.move(60, 60)
        self.dirty = True

    def fill_screens_menu(self):
        m = self.menu_screens
        m.clear()
        cur = self.gobbo_screen()
        for s in QGuiApplication.screens():
            g = s.geometry()
            a = QAction(f"{s.name()}  ({g.width()}×{g.height()})", self)
            a.setCheckable(True)
            a.setChecked(cur is not None and s.name() == cur.name())
            a.triggered.connect(lambda _=False, s=s: self.choose_screen(s))
            m.addAction(a)

    def choose_screen(self, s):
        self.settings.setValue("gobbo_screen", s.name())
        self.place_gobbo(s)

    def toggle_gobbo(self):
        if self.gobbo.isVisible():
            self.gobbo.hide()
        else:
            self.place_gobbo()

    def toggle_gobbo_fullscreen(self):
        if self.gobbo.isFullScreen():
            self.gobbo.showNormal()
        else:
            self.gobbo.showFullScreen()

    def gobbo_resized(self):
        self.resize_timer.start(150)

    # ---------- azioni ----------
    def toggle_run(self):
        self.running = not self.running
        if self.running:
            self.ended = False

    def change_speed(self, d):
        self.speed = max(5, min(600, self.speed + d))

    def change_size(self, d):
        self.size_pt = max(20, min(300, self.size_pt + d))
        self.rerender_keep_position()

    def toggle_outline(self):
        self.outline = not self.outline
        self.rerender_keep_position()

    def change_outline(self, d):
        self.outline_w = max(0.2, min(4, self.outline_w + d))
        self.rerender_keep_position()

    def toggle_fullscreen(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def seek(self, v):
        sb = self.gobbo.view.verticalScrollBar()
        self.pos = v / 1000 * sb.maximum()
        sb.setValue(int(self.pos))
        if v < 1000:
            self.ended = False

    def jump(self, delta):
        sb = self.gobbo.view.verticalScrollBar()
        self.pos = max(0, min(sb.maximum(), self.pos + delta))
        sb.setValue(int(self.pos))
        if self.pos < sb.maximum() - 1:
            self.ended = False

    # ---------- file e rendering ----------
    def open_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Scegli i file di testo", "", "Testo (*.txt)")
        if paths:
            self.set_playlist(sorted(paths))

    def add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Aggiungi file di testo", "", "Testo (*.txt)")
        if paths:
            self.playlist += sorted(paths)
            if self.index < 0:
                self.load(0)
            else:
                self.rebuild_files_bar()

    def set_playlist(self, paths):
        self.playlist = list(paths)
        self.load(0)

    def request_load(self, i):
        if not (0 <= i < len(self.playlist)):
            return
        nome = Path(self.playlist[i]).name
        testo = (f"Ricaricare dall'inizio «{nome}» sul gobbo?" if i == self.index
                 else f"Caricare «{nome}» sul gobbo?")
        r = QMessageBox.question(self, "Conferma caricamento", testo,
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                 QMessageBox.StandardButton.No)
        if r == QMessageBox.StandardButton.Yes:
            self.load(i)

    def load(self, i):
        if not (0 <= i < len(self.playlist)):
            return
        self.index = i
        try:
            text = Path(self.playlist[i]).read_text("utf-8-sig")
        except OSError as e:
            QMessageBox.warning(self, "File", f"Impossibile leggere il file:\n{e}")
            return
        self.speeches = parse_text(text)
        self.running = False
        self.ended = False
        self.render()
        self.pos = 0.0
        self.gobbo.view.verticalScrollBar().setValue(0)
        self.rebuild_files_bar()
        self.refresh_ui()

    def render(self):
        self.gobbo.view.build(self.speeches, self.colori, self.size_pt,
                              self.outline, self.outline_w)
        self.dirty = True

    def rerender_keep_position(self):
        sb = self.gobbo.view.verticalScrollBar()
        ratio = self.pos / sb.maximum() if sb.maximum() > 0 else 0
        self.render()

        def restore():
            self.pos = ratio * sb.maximum()
            sb.setValue(int(self.pos))
            self.dirty = True
        QTimer.singleShot(30, restore)

    # ---------- ciclo principale ----------
    def tick(self):
        now = self.clock.elapsed()
        dt = (now - self.last) / 1000
        self.last = now
        self.check_hover()
        view = self.gobbo.view
        sb = view.verticalScrollBar()
        if self.running and sb.maximum() > 0:
            self.pos += self.speed * view.sc() * dt
            if self.pos >= sb.maximum():
                self.pos = sb.maximum()
                sb.setValue(int(self.pos))
                self.running = False
                if not self.ended:
                    self.ended = True
                    QTimer.singleShot(0, self.on_end)
            else:
                sb.setValue(int(self.pos))
        self.update_replica()
        self.refresh_ui()

    def update_replica(self):
        view = self.gobbo.view
        val = view.verticalScrollBar().value()
        now = self.clock.elapsed()
        if (val != self.last_value or self.dirty) and now - self.last_grab >= 33:
            label = "" if self.mirror else f"GOBBO {view.width()}×{view.height()}"
            self.replica.set_pixmap(view.grab(), label)
            self.last_value, self.dirty, self.last_grab = val, False, now

    def on_end(self):
        if self.index + 1 < len(self.playlist):
            attuale = Path(self.playlist[self.index]).name
            prossimo = Path(self.playlist[self.index + 1]).name
            box = QMessageBox(self)
            box.setWindowTitle("Fine del file")
            box.setText(f"Fine di «{attuale}».\nCaricare il successivo ({prossimo})?")
            si = box.addButton("Carica successivo", QMessageBox.AcceptRole)
            box.addButton("Attendi", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is si:
                self.load(self.index + 1)
        else:
            QMessageBox.information(self, "Fine", "Ultimo file terminato.")

    # ---------- progetto (.tpr) ----------
    def save_project(self, come_nuovo=False):
        path = self.project_path
        if come_nuovo or not path:
            p, _ = QFileDialog.getSaveFileName(
                self, "Salva progetto", "", "Progetto TeleprompterOne (*.tpr)")
            if not p:
                return
            path = p if p.lower().endswith(".tpr") else p + ".tpr"
        base = Path(path).resolve().parent
        files = []
        for f in self.playlist:
            try:
                files.append(os.path.relpath(f, base))
            except ValueError:  # altro disco su Windows
                files.append(str(Path(f).resolve()))
        data = {
            "versione": 2,
            "file": files,
            "indice": self.index,
            "velocita": self.speed,
            "carattere": self.size_pt,
            "contorno": self.outline,
            "spessore_contorno": self.outline_w,
            "modalita_specchio": self.mirror,
            "colori": self.colori.map,
        }
        try:
            Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), "utf-8")
        except OSError as e:
            QMessageBox.warning(self, "Progetto", f"Impossibile salvare:\n{e}")
            return
        self.project_path = str(path)
        self.settings.setValue("last_project", self.project_path)
        self.flash(f"Progetto salvato: {Path(path).name}")

    def open_project(self, path=None):
        if not path:
            path, _ = QFileDialog.getOpenFileName(
                self, "Apri progetto", "", "Progetto TeleprompterOne (*.tpr)")
            if not path:
                return
        try:
            data = json.loads(Path(path).read_text("utf-8"))
        except Exception as e:
            QMessageBox.warning(self, "Progetto", f"Impossibile leggere il progetto:\n{e}")
            return
        base = Path(path).resolve().parent
        files = [str((base / f).resolve()) for f in data.get("file", [])]
        mancanti = [Path(f).name for f in files if not Path(f).exists()]
        if mancanti:
            QMessageBox.warning(self, "Progetto", "File non trovati:\n" + "\n".join(mancanti))
            files = [f for f in files if Path(f).exists()]
        self.speed = float(data.get("velocita", 60))
        self.size_pt = int(data.get("carattere", 72))
        self.outline = bool(data.get("contorno", False))
        self.outline_w = float(data.get("spessore_contorno", 0.8))
        if data.get("colori"):
            self.colori.map = {k.upper(): v for k, v in data["colori"].items()}
            self.colori.auto = len(self.colori.map)
        self.set_mirror(data.get("modalita_specchio", False))
        self.project_path = str(path)
        self.settings.setValue("last_project", self.project_path)
        if files:
            self.playlist = files
            self.load(min(max(int(data.get("indice", 0)), 0), len(files) - 1))
        self.flash(f"Progetto aperto: {Path(path).name}")

    def closeEvent(self, e):
        if self.project_path:      # salvataggio automatico alla chiusura
            self.save_project()
        self.gobbo.force_close()
        super().closeEvent(e)

    # ---------- tastiera (anche dalla finestra gobbo) ----------
    def keyPressEvent(self, e):
        k = e.key()
        if e.modifiers() & Qt.ControlModifier:
            if k == Qt.Key_S:
                self.save_project(bool(e.modifiers() & Qt.ShiftModifier))
            elif k == Qt.Key_O:
                self.open_project()
            return
        riga = self.size_pt * self.gobbo.view.sc() * 1.3 * 3
        if k == Qt.Key_Space:
            self.toggle_run()
        elif k == Qt.Key_Up:
            self.change_speed(10)
        elif k == Qt.Key_Down:
            self.change_speed(-10)
        elif k in (Qt.Key_Left, Qt.Key_PageUp):
            self.jump(-riga)
        elif k in (Qt.Key_Right, Qt.Key_PageDown):
            self.jump(riga)
        elif k == Qt.Key_Home:
            self.jump(-1e9)
        elif k == Qt.Key_N:
            self.request_load(self.index + 1)
        elif k == Qt.Key_P:
            self.request_load(self.index - 1)
        elif k == Qt.Key_O:
            self.open_files()
        elif k in (Qt.Key_Plus, Qt.Key_Equal):
            self.change_size(4)
        elif k == Qt.Key_Minus:
            self.change_size(-4)
        elif k == Qt.Key_T:
            self.toggle_outline()
        elif k == Qt.Key_BracketRight:
            self.change_outline(0.2)
        elif k == Qt.Key_BracketLeft:
            self.change_outline(-0.2)
        elif k == Qt.Key_M:
            self.set_mirror(not self.mirror)
        elif k == Qt.Key_G:
            self.toggle_gobbo()
        elif k in (Qt.Key_F, Qt.Key_F11):
            self.toggle_fullscreen()
        elif k == Qt.Key_Escape and self.isFullScreen():
            self.showNormal()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("TeleprompterOne")
    w = Regia(sys.argv[1:])
    w.show()
    w.place_gobbo()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
