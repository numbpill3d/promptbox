#!/usr/bin/env python3
"""promptbox: a tiny 1-bit prompt jar. Click a prompt to copy it."""
import json
import os
import re
import sys
import uuid
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import (QColor, QFont, QFontDatabase, QGuiApplication, QImage,
                         QKeySequence, QPainter, QPalette, QPen, QShortcut)
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (QApplication, QComboBox, QHBoxLayout, QLabel, QLineEdit,
                             QListWidget, QListWidgetItem, QMenu,
                             QPlainTextEdit, QPushButton, QStackedWidget,
                             QVBoxLayout, QWidget)

APP = "promptbox"
DATA = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / APP
CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / APP
STORE = DATA / "prompts.json"
VAR = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")
TITLE_H = 20

SEED = [{
    "id": "seed",
    "title": "example: explain a topic",
    "body": "Explain {{topic}} to me like a field guide entry: what it is, "
            "how to recognise it, and one common mistake.\n\n"
            "(Words in double curly braces become blanks you fill in "
            "before copying. Double-click to edit, right-click for more.)",
}]


# ---------------------------------------------------------------- storage
def load():
    try:
        return json.loads(STORE.read_text())
    except FileNotFoundError:
        return [dict(p) for p in SEED]
    except (OSError, json.JSONDecodeError):
        # keep the broken file, start fresh rather than overwrite it
        STORE.rename(STORE.with_suffix(".broken.json"))
        return []


def save(prompts):
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(prompts, indent=2, ensure_ascii=False))
    tmp.replace(STORE)


def variables(text):
    seen = []
    for v in VAR.findall(text):
        if v not in seen:
            seen.append(v)
    return seen


# ---------------------------------------------------------------- look
def dither_png():
    """25% grey dither for scrollbar tracks, written once to cache."""
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / "dither.png"
    if not path.exists():
        img = QImage(4, 4, QImage.Format.Format_RGB32)
        img.fill(QColor("white"))
        for x, y in ((0, 0), (2, 2)):
            img.setPixelColor(x, y, QColor("black"))
        img.save(str(path))
    return path.as_posix()


def stylesheet():
    return f"""
    * {{ color: black; }}
    QWidget#page {{ background: white; }}
    QLineEdit, QPlainTextEdit {{
        background: white; border: 1px solid black; padding: 2px 4px;
        selection-background-color: black; selection-color: white; }}
    QLineEdit:focus, QPlainTextEdit:focus {{ border: 2px solid black; padding: 1px 3px; }}
    QPushButton {{
        background: white; border: 1px solid black; border-radius: 7px;
        padding: 2px 12px; min-height: 18px; }}
    QPushButton:pressed {{ background: black; color: white; }}
    QPushButton#default {{ border: 3px double black; border-radius: 9px; }}
    QPushButton#square {{
        border-radius: 0; padding: 0; min-width: 24px; max-width: 24px;
        font-weight: bold; }}
    QListWidget {{ border: 1px solid black; background: white; outline: 0; }}
    QListWidget::item {{ padding: 3px 6px; border: 1px solid white; }}
    QListWidget::item:hover {{ border: 1px dotted black; }}
    QListWidget::item:selected {{ background: black; color: white; border: 1px solid black; }}
    QScrollBar:vertical {{
        width: 14px; margin: 0; border-left: 1px solid black;
        background: url({dither_png()}); }}
    QScrollBar::handle:vertical {{
        background: white; border: 1px solid black; min-height: 22px; margin: -1px -1px -1px -1px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
    QMenu {{ background: white; border: 1px solid black; padding: 2px 0; }}
    QMenu::item {{ padding: 3px 18px; }}
    QMenu::item:selected {{ background: black; color: white; }}
    QMenu::separator {{ height: 1px; background: black; margin: 3px 0; }}
    QToolTip {{ background: white; color: black; border: 1px solid black; padding: 4px; }}
    """


# ---------------------------------------------------------------- chrome
class TitleBar(QWidget):
    """Striped title bar: close box left, windowshade box right, drag anywhere."""

    def __init__(self, win, title):
        super().__init__(win)
        self.win, self.title = win, title
        self.setFixedHeight(TITLE_H)

    def boxes(self):
        y = (TITLE_H - 11) // 2
        return (8, y), (self.width() - 19, y)

    def paintEvent(self, _):
        p = QPainter(self)
        w = self.width()
        p.fillRect(self.rect(), QColor("white"))
        p.setPen(QPen(QColor("black"), 1))
        for y in range(4, TITLE_H - 4, 2):
            p.drawLine(2, y, w - 3, y)
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(self.title) + 14
        p.fillRect((w - tw) // 2, 2, tw, TITLE_H - 4, QColor("white"))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.title)
        for i, (x, y) in enumerate(self.boxes()):
            p.fillRect(x - 2, 2, 15, TITLE_H - 4, QColor("white"))
            p.drawRect(x, y, 10, 10)
            if i == 1:  # windowshade box: horizontal line inside
                p.drawLine(x, y + 4, x + 10, y + 4)
        p.drawLine(0, TITLE_H - 1, w, TITLE_H - 1)

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        x = e.position().x()
        (cx, _), (sx, _) = self.boxes()
        if cx - 2 <= x <= cx + 12:
            self.win.close()
        elif sx - 2 <= x <= sx + 12:
            self.win.toggle_shade()
        else:
            self.win.windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, _):
        self.win.toggle_shade()


class StatusBar(QWidget):
    """Message line plus a classic grow box for resizing."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.text = ""
        self.setFixedHeight(18)

    def set(self, text):
        self.text = text
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor("white"))
        p.setPen(QPen(QColor("black"), 1))
        p.drawLine(0, 0, w, 0)
        f = p.font()
        f.setPixelSize(12)
        p.setFont(f)
        p.drawText(6, 0, w - 26, h, Qt.AlignmentFlag.AlignVCenter, self.text)
        # grow box: two overlapping squares
        p.drawLine(w - 16, 0, w - 16, h)
        p.drawRect(w - 13, 3, 7, 7)
        p.fillRect(w - 10, 6, 7, 7, QColor("white"))
        p.drawRect(w - 10, 6, 7, 7)

    def mousePressEvent(self, e):
        if e.position().x() > self.width() - 16:
            self.win.windowHandle().startSystemResize(
                Qt.Edge.BottomEdge | Qt.Edge.RightEdge)


# ---------------------------------------------------------------- window
class Box(QWidget):
    def __init__(self):
        super().__init__(flags=Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle(APP)
        self.prompts = load()
        self.editing = None      # id of prompt in editor, None = new
        self.filling = None      # prompt dict being filled
        self.trash = None        # last deleted, for ctrl+z
        self.shaded_h = None
        self.click_timer = QTimer(self, singleShot=True)
        self.click_timer.timeout.connect(self._delayed_fill)
        self.status_timer = QTimer(self, singleShot=True)
        self.status_timer.timeout.connect(self.idle_status)

        root = QVBoxLayout(self)
        root.setContentsMargins(1, 1, 3, 3)   # 1px border, 2px drop shadow
        root.setSpacing(0)
        self.titlebar = TitleBar(self, "Prompts")
        self.stack = QStackedWidget()
        self.status = StatusBar(self)
        root.addWidget(self.titlebar)
        root.addWidget(self.stack, 1)
        root.addWidget(self.status)

        self._build_list()
        self._build_editor()
        self._build_fill()
        self._shortcuts()
        self.update_filters()
        self.refresh()
        self.resize(280, 400)
        self.setMinimumSize(220, 240)

    # ---- pages
    def _page(self):
        w = QWidget(objectName="page")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        self.stack.addWidget(w)
        return w, lay

    def _build_list(self):
        self.list_page, lay = self._page()
        row = QHBoxLayout()
        row.setSpacing(6)
        self.search = QLineEdit(placeholderText="search…")
        self.search.textChanged.connect(self.refresh)
        self.search.installEventFilter(self)
        add = QPushButton("+", objectName="square", toolTip="new prompt (ctrl+n)")
        add.clicked.connect(lambda: self.open_editor(None))
        row.addWidget(self.search, 1)
        row.addWidget(add)
        lay.addLayout(row)
        filters = QHBoxLayout()
        self.folder_filter = QComboBox(accessibleName="Filter by folder")
        self.tag_filter = QComboBox(accessibleName="Filter by tag")
        for box in (self.folder_filter, self.tag_filter):
            box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            box.currentIndexChanged.connect(self.refresh)
            filters.addWidget(box, 1)
        lay.addLayout(filters)
        self.listw = QListWidget()
        self.listw.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.listw.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.listw.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.listw.itemClicked.connect(self.on_click)
        self.listw.itemDoubleClicked.connect(self.on_double)
        self.listw.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.listw.customContextMenuRequested.connect(self.context_menu)
        self.listw.installEventFilter(self)
        lay.addWidget(self.listw, 1)

    def _build_editor(self):
        self.edit_page, lay = self._page()
        self.title_in = QLineEdit(placeholderText="title")
        self.body_in = QPlainTextEdit(placeholderText="prompt text…")
        self.body_in.setTabChangesFocus(True)
        hint = QLabel("{{word}} = fill-in blank", objectName="hint")
        row = QHBoxLayout()
        self.del_btn = QPushButton("Delete")
        self.del_btn.clicked.connect(lambda: self.delete(self.editing))
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.show_list)
        ok = QPushButton("Save", objectName="default")
        ok.clicked.connect(self.save_editor)
        row.addWidget(self.del_btn)
        row.addStretch(1)
        row.addWidget(cancel)
        row.addWidget(ok)
        lay.addWidget(self.title_in)
        self.folder_in = QComboBox(accessibleName="Folder")
        self.folder_in.setEditable(True)
        self.folder_in.lineEdit().setPlaceholderText("folder (optional)")
        self.tags_in = QLineEdit(placeholderText="tags, separated by commas", accessibleName="Tags")
        lay.addWidget(self.folder_in)
        lay.addWidget(self.tags_in)
        lay.addWidget(self.body_in, 1)
        lay.addWidget(hint)
        lay.addLayout(row)
        self.title_in.returnPressed.connect(self.body_in.setFocus)

    def _build_fill(self):
        self.fill_page, lay = self._page()
        self.fill_label = QLabel(wordWrap=True)
        self.fill_form = QVBoxLayout()
        self.fill_form.setSpacing(4)
        row = QHBoxLayout()
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.show_list)
        ok = QPushButton("Copy", objectName="default")
        ok.clicked.connect(self.copy_filled)
        row.addStretch(1)
        row.addWidget(cancel)
        row.addWidget(ok)
        lay.addWidget(self.fill_label)
        lay.addLayout(self.fill_form)
        lay.addStretch(1)
        lay.addLayout(row)
        self.fill_values = {}

    def _shortcuts(self):
        keys = {
            "Ctrl+N": lambda: self.open_editor(None),
            "Ctrl+F": self.focus_search,
            "Ctrl+S": self.save_editor_if_open,
            "Ctrl+Z": self.undo_delete,
            "Ctrl+Q": self.close,
            "Ctrl+W": self.close,
            "F2": self.edit_selected,
            "Ctrl+E": self.edit_selected,
            "Esc": self.escape,
        }
        for k, fn in keys.items():
            QShortcut(QKeySequence(k), self, fn)

    # ---- painting the window body
    def paintEvent(self, _):
        p = QPainter(self)
        r = self.rect()
        p.fillRect(r.adjusted(2, 2, 0, 0), QColor("black"))   # shadow
        p.fillRect(r.adjusted(0, 0, -2, -2), QColor("white"))
        p.setPen(QPen(QColor("black"), 1))
        p.drawRect(r.adjusted(0, 0, -3, -3))

    # ---- list
    def by_id(self, pid):
        return next((p for p in self.prompts if p["id"] == pid), None)

    def update_filters(self):
        folders = {p.get("folder", "") for p in self.prompts} - {""}
        tags = {tag for p in self.prompts for tag in p.get("tags", [])}
        for box, label, empty, names in (
            (self.folder_filter, "All folders", "Unfiled", folders),
            (self.tag_filter, "All tags", "Untagged", tags),
        ):
            selected = box.currentData()
            box.blockSignals(True)
            box.clear()
            box.addItem(label, None)
            box.addItem(empty, "")
            for name in sorted(names, key=str.casefold):
                box.addItem(name, name)
            box.setCurrentIndex(max(0, box.findData(selected)))
            box.blockSignals(False)

    def refresh(self):
        self.click_timer.stop()
        folder = self.folder_filter.currentData()
        tag = self.tag_filter.currentData()
        q = self.search.text().strip().lower()
        keep = self.listw.currentItem().data(Qt.ItemDataRole.UserRole) \
            if self.listw.currentItem() else None
        self.listw.clear()
        shown = 0
        for p in sorted(self.prompts, key=lambda p: p["title"].lower()):
            location = p.get("folder", "")
            tags = p.get("tags", [])
            if folder is not None and folder != location:
                continue
            if tag == "" and tags or tag and tag not in tags:
                continue
            if q and not any(q in value.lower() for value in (p["title"], p["body"], location, *tags)):
                continue
            label = p["title"] or "(untitled)"
            if variables(p["body"]):
                label += "  { }"
            it = QListWidgetItem(label)
            it.setData(Qt.ItemDataRole.UserRole, p["id"])
            preview = p["body"][:400] + ("…" if len(p["body"]) > 400 else "")
            it.setToolTip(preview.replace("\n", "<br>") if preview else "")
            self.listw.addItem(it)
            if p["id"] == keep:
                self.listw.setCurrentItem(it)
            shown += 1
        if not self.listw.currentItem() and shown:
            self.listw.setCurrentRow(0)
        self.idle_status()

    def idle_status(self):
        page = self.stack.currentWidget()
        if page is self.edit_page:
            self.status.set("ctrl+s save · esc cancel")
        elif page is self.fill_page:
            self.status.set("enter copy · esc cancel")
        elif not self.prompts:
            self.status.set("empty — press + to add one")
        else:
            n = self.listw.count()
            self.status.set(f"{n} prompt{'s' * (n != 1)} · click copies")

    def flash(self, text):
        self.status.set(text)
        self.status_timer.start(1800)

    def selected(self):
        it = self.listw.currentItem()
        return self.by_id(it.data(Qt.ItemDataRole.UserRole)) if it else None

    def on_click(self, it):
        p = self.by_id(it.data(Qt.ItemDataRole.UserRole))
        if variables(p["body"]):
            # wait so a double-click (edit) can still win
            self.click_timer.start(QApplication.doubleClickInterval())
        else:
            self.copy(p)

    def on_double(self, it):
        self.click_timer.stop()
        self.open_editor(it.data(Qt.ItemDataRole.UserRole))

    def _delayed_fill(self):
        p = self.selected()
        if p:
            self.open_fill(p)

    def activate(self, p):
        if variables(p["body"]):
            self.open_fill(p)
        else:
            self.copy(p)

    def copy(self, p, text=None):
        QGuiApplication.clipboard().setText(p["body"] if text is None else text)
        self.flash(f"copied ✓ {p['title']}")

    def context_menu(self, pos):
        it = self.listw.itemAt(pos)
        if not it:
            return
        p = self.by_id(it.data(Qt.ItemDataRole.UserRole))
        m = QMenu(self)
        m.addAction("Copy", lambda: self.activate(p))
        m.addAction("Copy raw", lambda: self.copy(p))
        m.addAction("Edit", lambda: self.open_editor(p["id"]))
        m.addAction("Duplicate", lambda: self.duplicate(p))
        m.addSeparator()
        m.addAction("Delete", lambda: self.delete(p["id"]))
        m.exec(self.listw.mapToGlobal(pos))

    def duplicate(self, p):
        new = dict(p, id=uuid.uuid4().hex, title=p["title"] + " copy")
        self.prompts.append(new)
        save(self.prompts)
        self.refresh()

    def delete(self, pid):
        p = self.by_id(pid)
        if not p:
            return
        self.prompts.remove(p)
        self.trash = p
        save(self.prompts)
        self.show_list()
        self.flash("deleted · ctrl+z to undo")

    def undo_delete(self):
        if self.trash and self.stack.currentWidget() is self.list_page:
            self.prompts.append(self.trash)
            save(self.prompts)
            self.trash = None
            self.update_filters()
            self.refresh()
            self.flash("restored")

    # ---- editor
    def open_editor(self, pid):
        self.editing = pid
        p = self.by_id(pid) if pid else None
        self.title_in.setText(p["title"] if p else "")
        self.body_in.setPlainText(p["body"] if p else "")
        self.folder_in.clear()
        self.folder_in.addItem("")
        self.folder_in.addItems([self.folder_filter.itemText(i)
                                 for i in range(2, self.folder_filter.count())])
        self.folder_in.setCurrentText(p.get("folder", "") if p else self.folder_filter.currentData() or "")
        tags = p.get("tags", []) if p else [self.tag_filter.currentData() or ""]
        self.tags_in.setText(", ".join(tags))
        self.del_btn.setVisible(p is not None)
        self.titlebar.title = "Edit" if p else "New Prompt"
        self.titlebar.update()
        self.stack.setCurrentWidget(self.edit_page)
        self.title_in.setFocus()
        self.idle_status()

    def save_editor(self):
        title = self.title_in.text().strip()
        body = self.body_in.toPlainText().strip()
        if not body:
            self.flash("prompt is empty")
            self.body_in.setFocus()
            return
        if not title:
            title = body.splitlines()[0][:40]
        p = self.by_id(self.editing)
        if p:
            p.update(title=title, body=body)
        else:
            p = {"id": uuid.uuid4().hex, "title": title, "body": body}
            self.prompts.append(p)
        p["folder"] = self.folder_in.currentText().strip()
        p["tags"] = list(dict.fromkeys(tag.strip() for tag in self.tags_in.text().split(",") if tag.strip()))
        if self.folder_filter.currentData() not in (None, p["folder"]):
            self.folder_filter.setCurrentIndex(0)
        tag = self.tag_filter.currentData()
        if tag == "" and p["tags"] or tag and tag not in p["tags"]:
            self.tag_filter.setCurrentIndex(0)
        save(self.prompts)
        self.search.clear()
        self.show_list()
        for i in range(self.listw.count()):
            if self.listw.item(i).data(Qt.ItemDataRole.UserRole) == p["id"]:
                self.listw.setCurrentRow(i)
        self.flash("saved")

    def save_editor_if_open(self):
        if self.stack.currentWidget() is self.edit_page:
            self.save_editor()

    # ---- fill-in-the-blanks
    def open_fill(self, p):
        self.filling = p
        while self.fill_form.count():
            w = self.fill_form.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.fill_label.setText(p["title"])
        self.fill_inputs = []
        for name in variables(p["body"]):
            lab = QLabel(name, objectName="hint")
            box = QLineEdit(self.fill_values.get(name, ""))
            box.returnPressed.connect(self._fill_next)
            self.fill_form.addWidget(lab)
            self.fill_form.addWidget(box)
            self.fill_inputs.append((name, box))
        self.titlebar.title = "Fill In"
        self.titlebar.update()
        self.stack.setCurrentWidget(self.fill_page)
        self.fill_inputs[0][1].setFocus()
        self.fill_inputs[0][1].selectAll()
        self.idle_status()

    def _fill_next(self):
        boxes = [b for _, b in self.fill_inputs]
        i = next((i for i, b in enumerate(boxes) if b.hasFocus()), -1)
        if i < len(boxes) - 1:
            boxes[i + 1].setFocus()
            boxes[i + 1].selectAll()
        else:
            self.copy_filled()

    def copy_filled(self):
        vals = {n: b.text() for n, b in self.fill_inputs}
        self.fill_values.update(vals)
        text = VAR.sub(lambda m: vals.get(m.group(1).strip(), m.group(0)),
                       self.filling["body"])
        p = self.filling
        self.show_list()
        self.copy(p, text)

    # ---- navigation
    def show_list(self):
        self.titlebar.title = "Prompts"
        self.titlebar.update()
        self.stack.setCurrentWidget(self.list_page)
        self.update_filters()
        self.refresh()
        self.listw.setFocus()

    def focus_search(self):
        if self.stack.currentWidget() is not self.list_page:
            self.show_list()
        self.search.setFocus()
        self.search.selectAll()

    def edit_selected(self):
        p = self.selected()
        if p and self.stack.currentWidget() is self.list_page:
            self.open_editor(p["id"])

    def escape(self):
        if self.stack.currentWidget() is not self.list_page:
            self.show_list()
        elif self.search.text():
            self.search.clear()
            self.listw.setFocus()

    def toggle_shade(self):
        if self.shaded_h is None:
            self.shaded_h = self.height()
            self.stack.hide()
            self.status.hide()
            self.setMinimumSize(220, TITLE_H + 4)
            self.resize(self.width(), TITLE_H + 4)
        else:
            self.stack.show()
            self.status.show()
            self.setMinimumSize(220, 240)
            self.resize(self.width(), self.shaded_h)
            self.shaded_h = None

    # ---- keyboard routing between search and list
    def eventFilter(self, obj, e):
        if e.type() != e.Type.KeyPress:
            return False
        key = e.key()
        if obj is self.search:
            if key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                self.listw.setFocus()
                return False
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                p = self.selected()
                if p:
                    self.activate(p)
                return True
        elif obj is self.listw:
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                p = self.selected()
                if p:
                    self.activate(p)
                return True
            if key == Qt.Key.Key_Delete:
                p = self.selected()
                if p:
                    self.delete(p["id"])
                return True
            if e.text().isprintable() and e.text().strip():
                self.search.setFocus()
                self.search.insert(e.text())
                return True
        return False


# ---------------------------------------------------------------- main
def main():
    QApplication.setDesktopFileName(APP)
    app = QApplication(sys.argv)
    app.setApplicationName(APP)

    # single instance: a second launch just raises the first
    name = f"{APP}-{os.getuid()}"
    sock = QLocalSocket()
    sock.connectToServer(name)
    if sock.waitForConnected(200):
        sock.write(b"raise")
        sock.waitForBytesWritten(200)
        return 0
    QLocalServer.removeServer(name)
    server = QLocalServer()
    server.listen(name)

    app.setStyle("Fusion")
    pal = QPalette()  # force light so a dark system scheme can't leak in
    for role in (QPalette.ColorRole.Window, QPalette.ColorRole.Base,
                 QPalette.ColorRole.Button, QPalette.ColorRole.ToolTipBase):
        pal.setColor(role, QColor("white"))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text,
                 QPalette.ColorRole.ButtonText, QPalette.ColorRole.ToolTipText,
                 QPalette.ColorRole.Highlight):
        pal.setColor(role, QColor("black"))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("white"))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#777"))
    app.setPalette(pal)

    fams = QFontDatabase.families()
    font = next((f for f in ("Terminess Nerd Font Mono", "Terminus", "ChicagoFLF",
                             "Monospace") if f in fams), "Monospace")
    f = QFont(font)
    f.setPixelSize(14)
    app.setFont(f)
    app.setStyleSheet(stylesheet())

    win = Box()

    def on_conn():
        c = server.nextPendingConnection()
        c.readyRead.connect(lambda: (win.show(), win.raise_(), win.activateWindow()))
    server.newConnection.connect(on_conn)

    win.show()
    win.listw.setFocus()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
