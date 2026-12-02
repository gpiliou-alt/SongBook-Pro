import tempfile
import os
import re
import time
import unicodedata
import fitz
from PySide6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QListWidget,
    QListWidgetItem, QPushButton, QLabel, QTextBrowser,
    QSplitter, QMessageBox, QInputDialog, QStackedWidget
)
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QImage
from PySide6.QtWebEngineWidgets import QWebEngineView
from xml_score_utils import render_xml_score_html


class DuplicatesMixin:
    def _create_preview_stack(self):
        stack = QStackedWidget()
        txt_browser = QTextBrowser()
        txt_browser.setStyleSheet("font-family: 'DejaVu Sans Mono', monospace; font-size: 14px;")
        web_view = QWebEngineView()
        stack.addWidget(txt_browser)  # index 0: PDF / CHO / TXT
        stack.addWidget(web_view)     # index 1: MusicXML Score
        return stack

    def _render_to_preview_stack(self, path, lbl, stack, slot_id="a"):
        txt_browser = stack.widget(0)
        web_view = stack.widget(1)

        if not path or not os.path.exists(path):
            lbl.setText("-")
            txt_browser.clear()
            stack.setCurrentIndex(0)
            return

        lbl.setText(f"📄 {path}  ({os.path.getsize(path) // 1024} KB)")
        low = path.lower()

        if low.endswith(('.xml', '.mxl')):
            try:
                html_score = render_xml_score_html(path, 0, 520, 14)
                tmp_html = os.path.join(tempfile.gettempdir(), f"linux_songbook_dup_{slot_id}.html")
                with open(tmp_html, "w", encoding="utf-8") as hf:
                    hf.write(html_score)
                web_view.setUrl(QUrl.fromLocalFile(tmp_html))
                stack.setCurrentIndex(1)
                return
            except Exception as e:
                txt_browser.setPlainText(
                    f"Σφάλμα απόδοσης παρτιτούρας XML: {e}\n\n" +
                    open(path, 'r', encoding='utf-8', errors='replace').read()[:3000]
                )
                stack.setCurrentIndex(0)
                return

        stack.setCurrentIndex(0)
        if low.endswith('.pdf'):
            try:
                doc = fitz.open(path)
                pix = next(iter(doc)).get_pixmap(matrix=fitz.Matrix(1.1, 1.1))
                img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888)
                txt_browser.clear()
                txt_browser.document().addResource(1, "prev.png", img)
                txt_browser.setHtml(f"<div style='text-align:center;'><p>Σελίδες: {len(doc)}</p><img src='prev.png'></div>")
            except Exception as e:
                txt_browser.setPlainText(f"Σφάλμα PDF: {e}")
        else:
            try:
                with open(path, 'r', encoding='utf-8', errors='replace') as f:
                    txt_browser.setPlainText(f.read())
            except Exception as e:
                txt_browser.setPlainText(f"Σφάλμα: {e}")

    def find_and_manage_duplicates(self):
        if time.time() - getattr(self, '_dup_last_closed', 0) < 1.5:
            return
        if not self.all_songs:
            QMessageBox.information(self, "Πληροφορία", "Η βιβλιοθήκη είναι άδεια.")
            return

        def norm_stem(raw):
            no_acc = ''.join(c for c in unicodedata.normalize('NFD', raw.lower()) if unicodedata.category(c) != 'Mn').strip()
            # Αφαίρεση παρενθέσεων/αγκυλών (π.χ. ονόματα συνθετών (Μ.Θεοδωράκης) ή (1), [copy])
            no_parens = re.sub(r'\s*[\(\[][^)\]]*[\)\]]', '', no_acc)
            cleaned = re.sub(r'[\s._-]*(?:\d+|copy|αντιγραφο|antigrafo)$', '', no_parens, flags=re.I).strip()
            cleaned = re.sub(r'\s+', ' ', cleaned)
            return cleaned if cleaned else no_acc

        groups = {}
        for path in self.all_songs:
            if not os.path.exists(path):
                continue
            fname = os.path.basename(path)
            dpos = fname.rfind('.')
            stem = fname[:dpos] if dpos != -1 else fname
            ext = fname[dpos:].lower() if dpos != -1 else ""
            groups.setdefault((norm_stem(stem), ext), []).append(path)

        duplicates = {k: v for k, v in groups.items() if len(v) > 1}

        dlg = QDialog(self)
        dlg.setWindowTitle(f"Σύγκριση & Καθαρισμός Αρχείων ({len(duplicates)} αυτόματα διπλότυπα)")
        dlg.resize(1420, 820)
        main_lay = QHBoxLayout(dlg)
        splitter = QSplitter(Qt.Horizontal)

        left_w = QWidget()
        left_l = QVBoxLayout(left_w)
        left_l.addWidget(QLabel("Αυτόματα διπλότυπα:"))
        group_list = QListWidget()
        for (stem, ext), paths in sorted(duplicates.items()):
            s_paths = sorted(paths, key=lambda p: (len(os.path.basename(p)), p))
            first_p = next(iter(s_paths))
            item = QListWidgetItem(f"[{ext.upper().replace('.', '')}] {os.path.basename(first_p)} ({len(s_paths)})")
            item.setData(Qt.UserRole, s_paths)
            group_list.addItem(item)
        left_l.addWidget(group_list)
        splitter.addWidget(left_w)

        def make_pane(title):
            w = QWidget()
            l = QVBoxLayout(w)
            btn_pick = QPushButton(f"📂 Επιλογή Αρχείου για Θέση {title}")
            btn_pick.setStyleSheet("background-color: #005A9E; font-weight: bold; padding: 6px;")
            l.addWidget(btn_pick)
            lbl = QLabel("-")
            lbl.setWordWrap(True)
            lbl.setStyleSheet("color: #FFB74D; font-weight: bold;")
            l.addWidget(lbl)
            stack = self._create_preview_stack()
            l.addWidget(stack)
            btn_del = QPushButton(f"🗑️ Διαγραφή Αρχείου {title}")
            btn_del.setStyleSheet("background-color: #B71C1C; font-weight: bold; padding: 7px;")
            l.addWidget(btn_del)
            return w, btn_pick, lbl, stack, btn_del

        pane_a, btn_pick_a, lbl_a, stack_a, btn_del_a = make_pane("Α")
        pane_b, btn_pick_b, lbl_b, stack_b, btn_del_b = make_pane("Β")
        splitter.addWidget(pane_a)
        splitter.addWidget(pane_b)
        splitter.setSizes((280, 570, 570))
        main_lay.addWidget(splitter)

        active = {"a": None, "b": None}

        def pick_manual(slot):
            valid = [p for p in self.all_songs if os.path.exists(p)]
            names = [f"{os.path.basename(p)}   ({p})" for p in valid]
            choice, ok = QInputDialog.getItem(dlg, f"Επιλογή {slot.upper()}", "Διάλεξε αρχείο:", names, 0, False)
            if ok and choice:
                chosen = next(x for i, x in enumerate(valid) if i == names.index(choice))
                active[slot] = chosen
                self._render_to_preview_stack(chosen, lbl_a if slot == "a" else lbl_b, stack_a if slot == "a" else stack_b, slot)

        def on_group(item):
            it = iter(item.data(Qt.UserRole))
            active["a"] = next(it, None)
            active["b"] = next(it, None)
            self._render_to_preview_stack(active["a"], lbl_a, stack_a, "a")
            self._render_to_preview_stack(active["b"], lbl_b, stack_b, "b")

        def delete_slot(slot):
            target = active.get(slot)
            if not target or not os.path.exists(target):
                return
            if QMessageBox.question(dlg, "Επιβεβαίωση", f"Οριστική διαγραφή:\n{target};", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
                os.remove(target)
                for sl in self.setlists:
                    if target in self.setlists[sl]:
                        self.setlists[sl].remove(target)
                self.save_config()
                self.scan_all_folders()
                active[slot] = None
                self._render_to_preview_stack(None, lbl_a if slot == "a" else lbl_b, stack_a if slot == "a" else stack_b, slot)
                cur = group_list.currentItem()
                if cur:
                    rem = [p for p in cur.data(Qt.UserRole) if os.path.exists(p)]
                    cur.setData(Qt.UserRole, rem)
                    if len(rem) < 2:
                        group_list.takeItem(group_list.row(cur))

        group_list.itemClicked.connect(on_group)
        btn_pick_a.clicked.connect(lambda: pick_manual("a"))
        btn_pick_b.clicked.connect(lambda: pick_manual("b"))
        btn_del_a.clicked.connect(lambda: delete_slot("a"))
        btn_del_b.clicked.connect(lambda: delete_slot("b"))

        if group_list.count() > 0:
            group_list.setCurrentRow(0)
            on_group(group_list.item(0))

        dlg.exec()
        self._dup_last_closed = time.time()

    def compare_selected_two_songs(self):
        selected_items = self.song_list_widget.selectedItems()
        if len(selected_items) != 2:
            QMessageBox.information(
                self, "Οδηγία Σύγκρισης",
                "Κράτα πατημένο το πλήκτρο Ctrl και κάνε κλικ σε ΑΚΡΙΒΩΣ 2 αρχεία από τη λίστα αριστερά για να τα συγκρίνεις."
            )
            return

        it = iter(selected_items)
        path_a = next(it).data(Qt.UserRole)
        path_b = next(it).data(Qt.UserRole)

        dlg = QDialog(self)
        dlg.setWindowTitle("Σύγκριση 2 Επιλεγμένων Αρχείων")
        dlg.resize(1350, 800)
        main_lay = QHBoxLayout(dlg)
        splitter = QSplitter(Qt.Horizontal)

        def make_box(path, slot_id):
            w = QWidget()
            l = QVBoxLayout(w)
            lbl = QLabel("-")
            lbl.setWordWrap(True)
            lbl.setStyleSheet("color: #FFB74D; font-weight: bold;")
            l.addWidget(lbl)
            stack = self._create_preview_stack()
            l.addWidget(stack)
            self._render_to_preview_stack(path, lbl, stack, slot_id)
            return w

        splitter.addWidget(make_box(path_a, "a"))
        splitter.addWidget(make_box(path_b, "b"))
        splitter.setSizes((675, 675))
        main_lay.addWidget(splitter)
        dlg.exec()
