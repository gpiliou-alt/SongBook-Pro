import os, json, unicodedata
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QLabel, QSpinBox, QComboBox, QFileDialog, QMessageBox
)
from PySide6.QtCore import Qt

def _strip_accents(s):
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn").lower()

class BulkSetlistDialog(QDialog):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.setWindowTitle("☑️ Μαζική Εισαγωγή στο Setlist")
        self.resize(460, 560)
        lay = QVBoxLayout(self)

        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍 Φιλτράρισμα τραγουδιών...")
        self.search.textChanged.connect(self._filter)
        lay.addWidget(self.search)

        top_btns = QHBoxLayout()
        b_all = QPushButton("☑️ Επιλογή Όλων")
        b_none = QPushButton("⬜ Κανένα")
        b_all.clicked.connect(lambda: self._set_all(Qt.CheckState.Checked))
        b_none.clicked.connect(lambda: self._set_all(Qt.CheckState.Unchecked))
        top_btns.addWidget(b_all)
        top_btns.addWidget(b_none)
        lay.addLayout(top_btns)

        self.list_w = QListWidget()
        seen = set()
        for path in (app.get_unique_songs() if hasattr(app, "get_unique_songs") else getattr(app, "all_songs", [])):
            name = os.path.splitext(os.path.basename(path))[0]
            if path in seen:
                continue
            seen.add(path)
            it = QListWidgetItem(name)
            it.setData(Qt.ItemDataRole.UserRole, path)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Unchecked)
            self.list_w.addItem(it)
        lay.addWidget(self.list_w)

        b_add = QPushButton("➕ Προσθήκη Επιλεγμένων στο Setlist")
        b_add.setStyleSheet("background-color: #2E7D32; color: white; font-weight: bold; padding: 8px;")
        b_add.clicked.connect(self._apply)
        lay.addWidget(b_add)

    def _filter(self, txt):
        q = _strip_accents(txt.strip())
        for i in range(self.list_w.count()):
            it = self.list_w.item(i)
            it.setHidden(bool(q) and q not in _strip_accents(it.text()))

    def _set_all(self, state):
        for i in range(self.list_w.count()):
            it = self.list_w.item(i)
            if not it.isHidden():
                it.setCheckState(state)

    def _apply(self):
        cur_sl = self.app.setlist_selector.currentItem()
        if not cur_sl:
            QMessageBox.warning(self, "Προσοχή", "Επίλεξε πρώτα ένα Setlist.")
            return
        sl_name = cur_sl.text()
        target_list = self.app.setlists.setdefault(sl_name, [])
        added = 0
        for i in range(self.list_w.count()):
            it = self.list_w.item(i)
            if it.checkState() == Qt.CheckState.Checked:
                p = it.data(Qt.ItemDataRole.UserRole)
                if p not in target_list:
                    target_list.append(p)
                    added += 1
        self.app.save_config()
        self.app.load_selected_setlist(cur_sl)
        QMessageBox.information(self, "Ολοκληρώθηκε", f"Προστέθηκαν {added} τραγούδια στο «{sl_name}».")
        self.accept()


class SettingsDialog(QDialog):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.setWindowTitle("⚙️ Ρυθμίσεις SongBook Pro")
        self.resize(400, 310)
        lay = QVBoxLayout(self)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Μέγεθος Γραμματοσειράς:"))
        self.spin_font = QSpinBox()
        self.spin_font.setRange(10, 42)
        self.spin_font.setValue(getattr(app, "font_size", 18))
        row1.addWidget(self.spin_font)
        lay.addLayout(row1)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Σημειογραφία:"))
        self.cmb_not = QComboBox()
        self.cmb_not.addItems(["C - D - E", "Do - Re - Mi"])
        self.cmb_not.setCurrentIndex(1 if getattr(app, "use_eu_notation", False) else 0)
        row2.addWidget(self.cmb_not)
        lay.addLayout(row2)

        b_exp = QPushButton("📤 Εξαγωγή Setlists (.json)")
        b_exp.clicked.connect(self._export_sl)
        lay.addWidget(b_exp)

        b_imp = QPushButton("📥 Εισαγωγή Setlists (.json)")
        b_imp.clicked.connect(self._import_sl)
        lay.addWidget(b_imp)

        b_save = QPushButton("💾 Εφαρμογή & Αποθήκευση")
        b_save.setStyleSheet("background-color: #007ACC; color: white; font-weight: bold; padding: 8px;")
        b_save.clicked.connect(self._save)
        lay.addWidget(b_save)

    def _export_sl(self):
        path, _ = QFileDialog.getSaveFileName(self, "Εξαγωγή Setlists", "songbook_setlists.json", "JSON (*.json)")
        if path:
            data = {k: [os.path.basename(p) for p in v] for k, v in self.app.setlists.items()}
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            QMessageBox.information(self, "Επιτυχία", "Τα Setlists εξήχθησαν!")

    def _import_sl(self):
        path, _ = QFileDialog.getOpenFileName(self, "Εισαγωγή Setlists", "", "JSON (*.json)")
        if not path:
            return
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        by_name = {os.path.basename(p): p for p in getattr(self.app, "all_songs", [])}
        for sl_name, names in data.items():
            matched = [by_name[n] for n in names if n in by_name]
            if matched:
                self.app.setlists[sl_name] = matched
        self.app.save_config()
        if hasattr(self.app, "refresh_setlist_names"):
            self.app.refresh_setlist_names()
        QMessageBox.information(self, "Επιτυχία", "Τα Setlists εισήχθησαν!")

    def _save(self):
        self.app.font_size = self.spin_font.value()
        self.app.use_eu_notation = (self.cmb_not.currentIndex() == 1)
        if hasattr(self.app, "btn_notation"):
            self.app.btn_notation.setText("Do-Re-Mi" if self.app.use_eu_notation else "C-D-E")
        self.app.save_config()
        self.app.render_current_song()
        self.accept()
