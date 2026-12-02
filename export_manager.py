import os
import re
import json
import shutil
import zipfile
from PySide6.QtWidgets import QFileDialog, QMessageBox, QInputDialog
from PySide6.QtCore import Qt
from music_utils import transpose_chord, is_chord_token


class ExportMixin:
    def apply_transpose_to_text(self, content):
        if self.transpose_steps == 0 and not self.use_eu_notation:
            return content
        out = []
        for line in content.splitlines():
            if '[' in line and ']' in line:
                out.append(re.sub(r'\[([^\]]+)\]', lambda m: f"[{transpose_chord(m.group(1), self.transpose_steps, self.use_eu_notation)}]", line))
            else:
                tokens = line.strip().split()
                if tokens and all(is_chord_token(t) for t in tokens):
                    out.append(re.sub(r'\S+', lambda m: transpose_chord(m.group(0), self.transpose_steps, self.use_eu_notation), line))
                else:
                    out.append(line)
        return "\n".join(out)

    def export_current_song(self):
        if not self.current_song_path or not os.path.exists(self.current_song_path):
            QMessageBox.information(self, "Πληροφορία", "Επίλεξε πρώτα ένα τραγούδι.")
            return
        save_path, _ = QFileDialog.getSaveFileName(self, "Εξαγωγή Τραγουδιού", os.path.basename(self.current_song_path))
        if not save_path:
            return
        try:
            if self.current_song_path.lower().endswith('.pdf'):
                shutil.copy2(self.current_song_path, save_path)
            else:
                with open(self.current_song_path, 'r', encoding='utf-8', errors='replace') as f:
                    text = self.apply_transpose_to_text(f.read())
                with open(save_path, 'w', encoding='utf-8') as f:
                    f.write(text)
            QMessageBox.information(self, "Επιτυχία", f"Εξήχθη στο:\n{save_path}")
        except Exception as e:
            QMessageBox.critical(self, "Σφάλμα", f"Αποτυχία:\n{e}")

    def export_current_setlist(self):
        sl_item = self.setlist_selector.currentItem()
        if not sl_item:
            return
        songs = self.setlists.get(sl_item.text(), [])
        if not songs:
            return
        dest = QFileDialog.getExistingDirectory(self, "Φάκελος Εξαγωγής Setlist")
        if not dest:
            return
        folder = os.path.join(dest, f"Setlist_{sl_item.text()}")
        os.makedirs(folder, exist_ok=True)
        for idx, p in enumerate(songs, 1):
            if os.path.exists(p):
                shutil.copy2(p, os.path.join(folder, f"{idx:02d}_{os.path.basename(p)}"))
        QMessageBox.information(self, "Επιτυχία", f"Εξήχθησαν {len(songs)} τραγούδια στο:\n{folder}")

    def export_full_database(self):
        zip_path, _ = QFileDialog.getSaveFileName(self, "Εξαγωγή Βάσης (ZIP)", "SongBook_Backup.zip", "ZIP Files (*.zip)")
        if not zip_path:
            return
        try:
            with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
                for p in self.all_songs:
                    if os.path.exists(p):
                        zf.write(p, arcname=os.path.join("songs", os.path.basename(p)))
                sl_data = {k: [os.path.basename(x) for x in v] for k, v in self.setlists.items()}
                zf.writestr("setlists_backup.json", json.dumps(sl_data, ensure_ascii=False, indent=2))
            QMessageBox.information(self, "Επιτυχία", f"Backup αποθηκεύτηκε στο:\n{zip_path}")
        except Exception as e:
            QMessageBox.critical(self, "Σφάλμα", f"Σφάλμα:\n{e}")

    def delete_current_song_from_disk(self):
        sel = self.song_list_widget.currentItem()
        target = sel.data(Qt.UserRole) if sel else self.current_song_path
        if not target or not os.path.exists(target):
            return
        fname = os.path.basename(target)
        if QMessageBox.question(self, "Διαγραφή", f"Οριστική διαγραφή του «{fname}»;", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        os.remove(target)
        for sl in self.setlists:
            if target in self.setlists[sl]:
                self.setlists[sl].remove(target)
        self.save_config()
        if self.current_song_path == target:
            self.current_song_path = None
            self.text_viewer.clear()
        if getattr(self, 'current_pdf_path', None) == target:
            self.current_pdf_path = None
        self.scan_all_folders()
        cur_sl = self.setlist_selector.currentItem()
        if cur_sl:
            self.load_selected_setlist(cur_sl)

    def rename_song_pair(self):
        sel = self.song_list_widget.currentItem()
        target = sel.data(Qt.UserRole) if sel else self.current_song_path
        if not target or not os.path.exists(target):
            return
        old_stem = self.get_clean_stem(target)
        bname = os.path.basename(target)
        dpos = bname.rfind('.')
        cur_title = bname[:dpos] if dpos != -1 else bname

        pairs = [p for p in self.all_songs if os.path.exists(p) and self.get_clean_stem(p) == old_stem]
        if target not in pairs:
            pairs.append(target)

        new_title, ok = QInputDialog.getText(self, "Μετονομασία", f"Νέο όνομα ({len(pairs)} αρχεία):", text=cur_title)
        if not ok or not new_title.strip() or new_title.strip() == cur_title:
            return
        new_title = new_title.strip()

        for old_p in pairs:
            ob = os.path.basename(old_p)
            dp = ob.rfind('.')
            ext = ob[dp:] if dp != -1 else ""
            new_p = os.path.join(os.path.dirname(old_p), f"{new_title}{ext}")
            if not os.path.exists(new_p):
                os.rename(old_p, new_p)
                if self.current_song_path == old_p:
                    self.current_song_path = new_p
                if getattr(self, 'current_pdf_path', None) == old_p:
                    self.current_pdf_path = new_p
                for sl in self.setlists:
                    self.setlists[sl] = [new_p if x == old_p else x for x in self.setlists[sl]]
        self.save_config()
        self.scan_all_folders()

