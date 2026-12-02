import tempfile
from visual_chord_editor import VisualChordEditor
import sys
import os
import locale
os.environ["LC_NUMERIC"] = "C"
if sys.platform.startswith("linux"):
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = "--no-sandbox --disable-gpu"
locale.setlocale(locale.LC_NUMERIC, "C")

import json
import unicodedata
import fitz
from xml_score_utils import render_xml_score_html

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QListWidgetItem, QLabel,
    QFileDialog, QMessageBox
)
from PySide6.QtCore import Qt, QTimer, QFileSystemWatcher
from PySide6.QtGui import QImage, QPixmap, QKeySequence, QShortcut
import os
import re
import zipfile
import verovio

SEMITONE_TO_INTERVAL = {
    0: "P1", 1: "+m2", 2: "+M2", 3: "+m3", 4: "+M3", 5: "+P4",
    6: "+A4", 7: "+P5", 8: "+m6", 9: "+M6", 10: "+m7", 11: "+M7", 12: "+P8",
    -1: "-m2", -2: "-M2", -3: "-m3", -4: "-M3", -5: "-P4",
    -6: "-A4", -7: "-P5", -8: "-m6", -9: "-M6", -10: "-m7", -11: "-M7", -12: "-P8"
}


def decode_xml_bytes(raw_bytes):
    if raw_bytes.startswith((b'\xff\xfe', b'\xfe\xff')):
        text = raw_bytes.decode('utf-16')
    else:
        for enc in ('utf-8-sig', 'utf-16', 'windows-1253', 'iso-8859-7', 'latin-1'):
            try:
                text = raw_bytes.decode(enc)
                if '\x00' not in text:
                    break
            except UnicodeDecodeError:
                continue
        else:
            text = raw_bytes.decode('utf-8', errors='replace')
    return re.sub(r'encoding=["\'][^"\']+["\']', 'encoding="UTF-8"', text, count=1, flags=re.I)


def load_musicxml_data(filepath):
    if filepath.lower().endswith('.mxl'):
        with zipfile.ZipFile(filepath, 'r') as zf:
            xml_names = [n for n in zf.namelist() if n.lower().endswith('.xml') and not n.startswith('META-INF')]
            if xml_names:
                return decode_xml_bytes(zf.read(next(iter(xml_names))))
    with open(filepath, 'rb') as f:
        return decode_xml_bytes(f.read())


def render_xml_score_html(filepath, transpose_steps, avail_width, font_size):
    xml_data = load_musicxml_data(filepath)
    tk = verovio.toolkit()

    scale = max(25, min(70, int(40 * (font_size / 18.0))))
    page_w = max(800, int((avail_width - 55) * (100.0 / scale)))


    options = {
        "pageWidth": page_w,
        "pageHeight": 2970,
        "scale": scale,
        "adjustPageHeight": True,
        "header": "auto",
        "footer": "none",
        "breaks": "auto"
    }

    clamped_steps = max(-12, min(12, transpose_steps))
    if clamped_steps != 0:
        options["transpose"] = SEMITONE_TO_INTERVAL.get(clamped_steps, "P1")

    tk.setOptions(options)
    tk.loadData(xml_data)
    tk.setOptions(options)
    tk.loadData(xml_data)

    num_staves = count_and_render_muted_midi(xml_data, transpose_steps, muted_staves=None)
    with open(os.path.join(tempfile.gettempdir(), "linux_songbook_staves.txt"), "w") as sf:
        sf.write(str(num_staves))

    timemap_raw = tk.renderToTimemap()

    pages_html = []
    for page_num in range(1, tk.getPageCount() + 1):
        svg_str = tk.renderToSVG(page_num)
        pages_html.append(f"<div style='background:white; margin:12px auto; padding:10px; box-shadow:0 2px 8px rgba(0,0,0,0.5); display:inline-block;'>{svg_str}</div>")

    return f"<html><body style='background:#1E1E1E; text-align:center; margin:0; padding:10px;'>{''.join(pages_html)}</body></html>"

from music_utils import render_song_to_html
from PySide6.QtWebEngineWidgets import QWebEngineView



from ui_setup import build_main_ui, DARK_STYLESHEET
from setlist_manager import SetlistMixin
from export_manager import ExportMixin
from duplicates_tool import DuplicatesMixin


def _kill_audio_procs():
    if os.name == "nt":
        try:
            import winsound
            winsound.PlaySound(None, winsound.SND_PURGE)
        except Exception:
            pass
        subprocess.run(["taskkill", "/F", "/IM", "fluidsynth.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
    else:
        for _p in ('fluidsynth', 'pw-play', 'paplay'):
            subprocess.run(['pkill', '-9', _p], stderr=subprocess.DEVNULL)

def _get_fluidsynth_bin():
    exe_name = "fluidsynth.exe" if os.name == "nt" else "fluidsynth"
    if getattr(sys, "frozen", False):
        bundled = os.path.join(getattr(sys, "_MEIPASS", ""), exe_name)
        if os.path.exists(bundled):
            return bundled
    return exe_name

CONFIG_FILE = os.path.expanduser("~/.linux_songbook_config.json")


def strip_accents(text):
    return ''.join(c for c in unicodedata.normalize('NFD', text.lower()) if unicodedata.category(c) != 'Mn')


class SongBookApp(QMainWindow, SetlistMixin, ExportMixin, DuplicatesMixin):
    def __init__(self):
        super().__init__()
        from PySide6.QtGui import QIcon
        _ico = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "icon.png")
        if os.path.exists(_ico): self.setWindowIcon(QIcon(_ico))
        self.setWindowTitle("Linux SongBook Pro")
        self.resize(1200, 800)

        self.config = self.load_config()
        self.songs_dirs = self.config.get("songs_dirs", [])
        self.setlists = self.config.get("setlists", {})
        self.all_songs = []
        self.current_song_path = None
        self.current_pdf_path = None
        self.transpose_steps = 0
        self.font_size = self.config.get("font_size", 18)
        self.use_eu_notation = self.config.get("use_eu_notation", False)
        self.is_scrolling = False
        self.is_editing = False

        self.scroll_timer = QTimer(self)
        self.scroll_timer.timeout.connect(self.perform_auto_scroll)
        self.folder_watcher = QFileSystemWatcher(self)
        self.folder_watcher.directoryChanged.connect(self.scan_all_folders)

        build_main_ui(self)
        self.setup_shortcuts()
        self.setStyleSheet(DARK_STYLESHEET)
        self.refresh_setlist_names()
        self.loop_range = None  # Π.χ. (2, 4) για επανάληψη μέτρων 2 έως 4

        if self.songs_dirs:
            self.scan_all_folders()

    def load_config(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception:
                pass
        return {"songs_dirs": [], "setlists": {}}

    def save_config(self):
        self.config["songs_dirs"] = self.songs_dirs
        self.config["setlists"] = self.setlists
        self.config["font_size"] = self.font_size
        self.config["use_eu_notation"] = self.use_eu_notation
        try:
            with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(self.config, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print("Σφάλμα αποθήκευσης:", e)

    def setup_shortcuts(self):
        QShortcut(QKeySequence(Qt.Key_F11), self, self.toggle_fullscreen)
        QShortcut(QKeySequence(Qt.Key_PageDown), self, lambda: self.navigate_song(1))
        QShortcut(QKeySequence(Qt.Key_PageUp), self, lambda: self.navigate_song(-1))
        QShortcut(QKeySequence(Qt.Key_Delete), self.song_list_widget, self.delete_current_song_from_disk)
        QShortcut(QKeySequence(Qt.Key_F2), self.song_list_widget, self.rename_song_pair)

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Προσθήκη Φακέλου Τραγουδιών")
        if folder and folder not in self.songs_dirs:
            self.songs_dirs.append(folder)
            self.save_config()
            self.scan_all_folders()

    def scan_all_folders(self):
        self.all_songs.clear()
        seen, dirs_watch = set(), set()
        for folder in self.songs_dirs:
            if not os.path.exists(folder):
                continue
            dirs_watch.add(folder)
            for root, _, files in os.walk(folder):
                dirs_watch.add(root)
                for file in sorted(files):
                    if file.lower().endswith(('.txt', '.cho', '.chordpro', '.pdf', '.xml', '.mxl')):

                        fp = os.path.join(root, file)
                        if fp not in seen:
                            seen.add(fp)
                            self.all_songs.append(fp)
        to_add = list(dirs_watch - set(self.folder_watcher.directories()))
        if to_add:
            self.folder_watcher.addPaths(to_add)
        self.all_songs.sort(key=lambda x: strip_accents(os.path.basename(x)))
        self.filter_songs()

    def get_clean_stem(self, filepath):
        fname = os.path.basename(filepath).lower()
        dpos = fname.rfind('.')
        return fname[:dpos] if dpos != -1 else fname
    def get_unique_songs(self):
        # Προτεραιότητα σε παρτιτούρα (.mxl/.xml/.pdf) ώστε με 1 κλικ να ανοίγει το ζευγάρι (παρτιτούρα + cho)
        score_exts = ('.mxl', '.xml', '.pdf')
        by_stem = {}
        for p in self.all_songs:
            st = self.get_clean_stem(p)
            if st not in by_stem:
                by_stem[st] = p
            elif p.lower().endswith(score_exts) and not by_stem[st].lower().endswith(score_exts):
                by_stem[st] = p
        return list(by_stem.values())

    def get_unique_songs(self):
        score_exts = ('.mxl', '.xml', '.pdf')
        by_stem = {}
        for p in self.all_songs:
            st = self.get_clean_stem(p)
            if st not in by_stem:
                by_stem[st] = p
            elif p.lower().endswith(score_exts) and not by_stem[st].lower().endswith(score_exts):
                by_stem[st] = p
        return list(by_stem.values())

    def filter_songs(self):
        query = strip_accents(self.search_box.text().strip())
        self.song_list_widget.clear()
        unique_list = self.get_unique_songs()

        if not query:
            matches = unique_list
        else:
            matches = [p for p in unique_list if strip_accents(self.get_clean_stem(p)).startswith(query)]
            if not matches:
                matches = [p for p in unique_list if query in strip_accents(self.get_clean_stem(p))]

        for p in matches:
            disp_name = os.path.splitext(os.path.basename(p))[0]
            it = QListWidgetItem(disp_name)
            it.setData(Qt.UserRole, p)
            self.song_list_widget.addItem(it)

    def on_song_selected(self, item):
        path = item.data(Qt.UserRole)
        if not path or not os.path.exists(path):
            return
        if self.is_editing:
            self.exit_edit_mode()

        is_split = self.btn_split.isChecked()
        score_exts = ('.pdf', '.xml', '.mxl')
        is_score = path.lower().endswith(score_exts)
        base = self.get_clean_stem(path)

        if is_score:
            self.current_pdf_path = path
            if is_split:
                m_cho = next((p for p in self.all_songs if not p.lower().endswith(score_exts) and self.get_clean_stem(p) == base), None)
                self.current_song_path = m_cho if m_cho else path
            else:
                self.current_song_path = path
        else:
            self.current_song_path = path
            self.current_pdf_path = next((p for p in self.all_songs if p.lower().endswith(score_exts) and self.get_clean_stem(p) == base), None)

        if hasattr(self, "btn_toggle_view"):
            is_sc = (self.current_song_path or "").lower().endswith(('.mxl', '.xml', '.pdf'))
            self.btn_toggle_view.setText("📄 Στίχοι" if is_sc else "🎼 Παρτιτούρα")
        self.transpose_steps = 0
        self.lbl_transpose.setText("0")
        self.stop_auto_scroll()
        self.render_current_song()

    def toggle_score_lyrics_view(self):
        if not self.current_song_path and not self.current_pdf_path:
            return
        if self.btn_split.isChecked():
            self.btn_split.setChecked(False)
            self.toggle_split_view()
        score_exts = ('.mxl', '.xml', '.pdf')
        cur = self.current_song_path or self.current_pdf_path
        base = self.get_clean_stem(cur)
        is_currently_score = cur.lower().endswith(score_exts)
        if is_currently_score:
            m_cho = next((p for p in self.all_songs if not p.lower().endswith(score_exts) and self.get_clean_stem(p) == base), None)
            if not m_cho:
                QMessageBox.information(self, "Πληροφορία", "Δεν υπάρχει αρχείο στίχων (.cho / .txt) για αυτό το τραγούδι.")
                return
            self.current_song_path = m_cho
            if hasattr(self, "btn_toggle_view"):
                self.btn_toggle_view.setText("🎼 Παρτιτούρα")
        else:
            m_sc = next((p for p in self.all_songs if p.lower().endswith(score_exts) and self.get_clean_stem(p) == base), None)
            if not m_sc:
                QMessageBox.information(self, "Πληροφορία", "Δεν υπάρχει παρτιτούρα (.mxl / .xml / .pdf) για αυτό το τραγούδι.")
                return
            self.current_pdf_path = m_sc
            self.current_song_path = m_sc
            if hasattr(self, "btn_toggle_view"):
                self.btn_toggle_view.setText("📄 Στίχοι")
        self.render_current_song()

    def toggle_split_view(self):
        was_playing = hasattr(self, "btn_play") and self.btn_play.text().startswith("⏹️")
        resume_pos = getattr(self, "paused_play_ms", 0)
        if was_playing and getattr(self, "current_web_view", None):
            self.current_web_view.page().runJavaScript("window.currentPlayMs || 0", lambda ms: self._finish_split_toggle(was_playing, int(ms or 0)))
            return
        self._finish_split_toggle(was_playing, resume_pos)

    def _finish_split_toggle(self, was_playing, resume_pos):
        is_split = self.btn_split.isChecked()
        left_pane = self.text_viewer.parentWidget()
        if is_split:
            self.normal_geometry = self.geometry()
            self.btn_split.setStyleSheet("background-color: #007ACC; font-weight: bold;")
            scr = QApplication.primaryScreen().availableGeometry()
            tw = min(scr.width() - 40, 1750)
            th = max(self.height(), int(scr.height() * 0.9))
            self.setGeometry(scr.x() + (scr.width() - tw) // 2, scr.y() + (scr.height() - th) // 2, tw, th)
            left_pane.show()
            self.pdf_scroll_area.show()
            self.view_splitter.setSizes((tw // 2, tw // 2))
            self.render_current_song()
        else:
            self.btn_split.setStyleSheet("")
            if getattr(self, 'normal_geometry', None):
                self.setGeometry(self.normal_geometry)
            self.render_current_song()
        if was_playing:
            QTimer.singleShot(450, lambda: self.toggle_midi_play(resume_ms=resume_pos, force_restart=True))

    def edit_current_mxl(self):
        candidates = [getattr(self, "current_pdf_path", None), getattr(self, "current_song_path", None)]
        target = next((x for x in candidates if x and x.lower().endswith(('.xml', '.mxl')) and os.path.exists(x)), None)
        if not target:
            QMessageBox.information(self, "Πληροφορία", "Δεν υπάρχει επιλεγμένο αρχείο .xml / .mxl")
            return
        from mxl_editor_dialog import MxlEditorDialog
        MxlEditorDialog(self, target).exec()

    def toggle_edit_mode(self):
        if not self.current_song_path or self.current_song_path.lower().endswith(('.pdf', '.xml', '.mxl')):
            return
        if not self.is_editing:
            self.stop_auto_scroll()
            with open(self.current_song_path, 'r', encoding='utf-8', errors='replace') as f:
                raw_txt = f.read()
            if not hasattr(self, "visual_editor"):
                self.visual_editor = VisualChordEditor(self)
                self.text_editor.parentWidget().layout().addWidget(self.visual_editor)
            self.visual_editor.load_chordpro(raw_txt)
            self.is_editing = True
            self.text_viewer.hide()
            self.text_editor.hide()
            self.visual_editor.show()
            self.btn_edit.setText("❌ Ακύρωση")
            self.btn_save_edit.show()
            if hasattr(self, "btn_edit_tools"): self.btn_edit_tools.show()
        else:
            self.exit_edit_mode()
            self.render_current_song()

    def exit_edit_mode(self):
        self.is_editing = False
        self.text_editor.hide()
        if hasattr(self, "visual_editor"):
            self.visual_editor.hide()
        self.btn_save_edit.hide()
        if hasattr(self, "btn_edit_tools"): self.btn_edit_tools.hide()
        self.btn_edit.setText("✏️ Διόρθωση")
        if hasattr(self, 'audio_panel'):
            self.audio_panel.setVisible(False)
        self.text_viewer.show()

    def save_edited_song(self):
        if self.current_song_path and self.is_editing:
            with open(self.current_song_path, 'w', encoding='utf-8') as f:
                f.write(self.visual_editor.to_chordpro())
            self.exit_edit_mode()
            self.render_current_song()
            QMessageBox.information(self, "Επιτυχία", "Αποθηκεύτηκε!")

    def render_current_song(self):
        if not self.current_song_path:
            return
        is_split_now = hasattr(self, 'btn_split') and self.btn_split.isChecked()
        active_score = self.current_pdf_path if (is_split_now and getattr(self, 'current_pdf_path', None)) else self.current_song_path
        is_xml = bool(active_score and active_score.lower().endswith(('.xml', '.mxl')))
        if hasattr(self, 'audio_panel'):
            self.audio_panel.setVisible(is_xml)
            if is_xml:
                self.audio_panel.adjustSize()
                self.audio_panel.move(14, 8)
                self.audio_panel.raise_()
            if is_xml:
                self.audio_panel.adjustSize()
                self.audio_panel.move(14, 8)
                self.audio_panel.raise_()
        is_split = self.btn_split.isChecked()
        left_pane = self.text_viewer.parentWidget()
        score_exts = ('.pdf', '.xml', '.mxl')

        if self.current_song_path.lower().endswith(score_exts) and not is_split:
            left_pane.hide()
            self.pdf_scroll_area.show()
            self.render_pdf(self.current_song_path)
        else:
            left_pane.show()
            if is_split:
                self.pdf_scroll_area.show()
                if self.current_pdf_path and os.path.exists(self.current_pdf_path):
                    self.render_pdf(self.current_pdf_path)
                else:
                    while self.pdf_layout.count():
                        ch = self.pdf_layout.takeAt(0)
                        if ch.widget():
                            ch.widget().deleteLater()
                    self.pdf_layout.addWidget(QLabel("Δεν υπάρχει αντίστοιχη παρτιτούρα"))
            else:
                self.pdf_scroll_area.hide()

            if not self.is_editing:
                self.text_editor.hide()
                if hasattr(self, "visual_editor"): self.visual_editor.hide()
                self.text_viewer.show()
                txt_path = self.current_song_path
                if txt_path.lower().endswith(score_exts):
                    base = self.get_clean_stem(txt_path)
                    txt_path = next((s for s in self.all_songs if not s.lower().endswith(score_exts) and self.get_clean_stem(s) == base), None)
                if txt_path and os.path.exists(txt_path):
                    with open(txt_path, 'r', encoding='utf-8', errors='replace') as f:
                        content = f.read()
                    self.text_viewer.setHtml(render_song_to_html(content, self.font_size, self.transpose_steps, self.use_eu_notation))
                else:
                    self.text_viewer.setHtml("<div style='color:#888; padding:30px; text-align:center;'>Δεν υπάρχει αντίστοιχο .cho / .txt</div>")

    def render_pdf(self, path):
        from PySide6.QtWebEngineWidgets import QWebEngineView
        from xml_score_utils import render_xml_score_html

        self.text_viewer.hide()
        self.pdf_scroll_area.show()

        is_xml = path.lower().endswith(('.xml', '.mxl'))
        if hasattr(self, 'audio_panel'):
            self.audio_panel.setVisible(is_xml)
            if is_xml:
                self.audio_panel.adjustSize()
                self.audio_panel.move(14, 8)
                self.audio_panel.raise_()

        while self.pdf_layout.count():
            child = self.pdf_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        self.current_web_view = None

        if is_xml:
            try:
                vp_w = self.pdf_scroll_area.viewport().width()
                if vp_w < 300:
                    vp_w = max(800, self.view_splitter.width() - 25)
                avail_w = max(700, vp_w - 25)
                html_score = render_xml_score_html(path, self.transpose_steps, avail_w, 18)

                self._last_xml_path = path
                num_staves = 3
                if os.path.exists(os.path.join(tempfile.gettempdir(), "linux_songbook_staves.txt")):
                    try:
                        num_staves = int(open(os.path.join(tempfile.gettempdir(), "linux_songbook_staves.txt")).read().strip())
                    except Exception:
                        pass
                self.muted_staves = set()
                if hasattr(self, 'staff_mute_btns'):
                    for idx, b in enumerate(self.staff_mute_btns):
                        b.setChecked(False)
                        b.setText(f"🔊 Π{idx+1}")
                        b.setStyleSheet("background-color: #37474F; font-size: 11px;")
                        b.setVisible(idx < num_staves)

                web = QWebEngineView()
                self.current_web_view = web
                self.note_loop_ms = None
                if hasattr(self, 'btn_loop'):
                    self.btn_loop.setText("🔁 Loop")
                    self.btn_loop.setStyleSheet("")

                from PySide6.QtCore import QUrl
                web.titleChanged.connect(self.on_score_flag_changed)
                web.setFixedWidth(avail_w)
                web.setMinimumHeight(800)

                def adjust_height(ok):
                    if ok:
                        web.page().runJavaScript(
                            "Math.max(document.body.scrollHeight, document.documentElement.scrollHeight)",
                            lambda h: web.setFixedHeight(int(h) + 25) if h else None
                        )

                web.loadFinished.connect(adjust_height)
                with open(os.path.join(tempfile.gettempdir(), "linux_songbook_score.html"), "w", encoding="utf-8") as hf:
                    hf.write(html_score)
                web.load(QUrl.fromLocalFile(os.path.join(tempfile.gettempdir(), "linux_songbook_score.html")))
                self.pdf_layout.addWidget(web)
            except Exception as e:
                err_lbl = QLabel(f"Σφάλμα Παρτιτούρας: {e}")
                err_lbl.setStyleSheet("color: #EF5350; font-size: 16px; padding: 20px;")
                self.pdf_layout.addWidget(err_lbl)
            return

        doc = fitz.open(path)
        avail_w = max(600, self.pdf_scroll_area.viewport().width() - 40)
        for page in doc:
            zoom = avail_w / page.rect.width
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
            img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888)
            lbl = QLabel()
            lbl.setPixmap(QPixmap.fromImage(img))
            lbl.setAlignment(Qt.AlignCenter)
            self.pdf_layout.addWidget(lbl)
        doc.close()



    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.current_song_path and self.pdf_scroll_area.isVisible():
            score_exts = ('.pdf', '.xml', '.mxl')
            target = self.current_song_path if self.current_song_path.lower().endswith(score_exts) else self.current_pdf_path
            if target and os.path.exists(target):
                self.render_pdf(target)

    def change_transpose(self, delta):
        self.transpose_steps += delta
        self.lbl_transpose.setText(f"{'+' if self.transpose_steps > 0 else ''}{self.transpose_steps}")
        self.render_current_song()

    def apply_typed_transpose(self):
        try:
            val = int(self.lbl_transpose.text().strip().replace("+", ""))
        except ValueError:
            val = self.transpose_steps
        val = max(-24, min(24, val))
        self.transpose_steps = val
        self.lbl_transpose.setText(f"{'+' if val > 0 else ''}{val}")
        self.lbl_transpose.clearFocus()
        self.render_current_song()

    def toggle_notation(self):
        self.use_eu_notation = not self.use_eu_notation
        self.btn_notation.setText("Do-Re-Mi" if self.use_eu_notation else "C-D-E")
        self.render_current_song()

    def change_font_size(self, delta):
        self.font_size = max(10, min(42, self.font_size + delta))
        self.render_current_song()

    def toggle_auto_scroll(self):
        if self.is_editing:
            return
        if self.is_scrolling:
            self.stop_auto_scroll()
        else:
            self.is_scrolling = True
            if hasattr(self, "btn_scroll"): self.btn_scroll.setText("⏸ Παύση")
            self.scroll_timer.start(40)

    def stop_auto_scroll(self):
        self.is_scrolling = False
        if hasattr(self, "btn_scroll"): self.btn_scroll.setText("▶ Scroll")
        self.scroll_timer.stop()
        self.stop_midi_play()

    def perform_auto_scroll(self):
        bar = self.text_viewer.verticalScrollBar() if self.text_viewer.isVisible() else self.pdf_scroll_area.verticalScrollBar()
        bar.setValue(bar.value() + self.speed_slider.value())
        if bar.value() >= bar.maximum():
            self.stop_auto_scroll()

    def on_score_flag_changed(self, title):
        if title.startswith("SEEK_PLAY:"):
            try:
                ms_val = int(title.split(":")[1].split("_")[0])
                self.paused_play_ms = 0
                self.toggle_midi_play(resume_ms=ms_val, force_restart=True)
            except Exception:
                pass
            return
        if title.startswith("LOOP_A:"):
            _, a_str = title.split(":")
            self.note_loop_ms = (int(a_str), None)
            self.btn_loop.setText("🚩 A...")
            self.btn_loop.setStyleSheet("background-color: #2E7D32; font-weight: bold;")
        elif title.startswith("LOOP_AB:"):
            _, a_str, b_str = title.split(":")
            self.note_loop_ms = (int(a_str), int(b_str))
            self.btn_loop.setText("🔁 A-B")
            self.btn_loop.setStyleSheet("background-color: #EF6C00; font-weight: bold;")
            self.paused_play_ms = 0
            self.toggle_midi_play(force_restart=True)
        elif title == "LOOP_CLEARED":
            self.note_loop_ms = None
            self.btn_loop.setText("🔁 Loop")
            self.btn_loop.setStyleSheet("")

    def configure_midi_loop(self):
        if getattr(self, 'note_loop_ms', None) or self.btn_loop.text().startswith("📍"):
            self.note_loop_ms = None
            self.btn_loop.setText("🔁 Loop")
            self.btn_loop.setStyleSheet("")
            if getattr(self, 'current_web_view', None):
                try:
                    self.current_web_view.page().runJavaScript("if (typeof clearLoopFlags === 'function') clearLoopFlags();")
                except RuntimeError:
                    pass
            if self.btn_play.text().startswith("⏹️"):
                self._restart_play_at_current_pos()
        else:
            self.btn_loop.setText("📍 Επιλογή A-B")
            self.btn_loop.setStyleSheet("background-color: #E65100; font-weight: bold;")
            if getattr(self, 'current_web_view', None):
                try:
                    self.current_web_view.page().runJavaScript("window.loopSelectMode = true;")
                except RuntimeError:
                    pass
    def pause_midi_play(self):
        import subprocess
        if not self.btn_play.text().startswith("⏹️"):
            return
        def _do_pause(cur_ms):
            self.paused_play_ms = int(cur_ms or 0)
            if getattr(self, 'midi_proc', None):
                try:
                    self.midi_proc.kill()
                except Exception:
                    pass
            _kill_audio_procs()
            self.midi_proc = None
            if getattr(self, 'current_web_view', None):
                try:
                    self.current_web_view.page().runJavaScript("if (typeof stopPlayCursor === 'function') stopPlayCursor();")
                except RuntimeError:
                    pass
            self.btn_play.setText("▶️ Resume")
            self.btn_play.setStyleSheet("background-color: #2E7D32; font-weight: bold;")

        if getattr(self, 'current_web_view', None):
            try:
                self.current_web_view.page().runJavaScript("window.currentPlayMs || 0", _do_pause)
                return
            except RuntimeError:
                pass
        _do_pause(0)

    def stop_midi_play(self):
        import subprocess
        self.is_midi_looping = False
        self.paused_play_ms = 0
        if getattr(self, 'midi_proc', None):

            try:
                self.midi_proc.kill()
            except Exception:
                pass
        _kill_audio_procs()
        self.midi_proc = None
        if getattr(self, 'current_web_view', None):
            try:
                self.current_web_view.page().runJavaScript("if (typeof stopPlayCursor === 'function') stopPlayCursor();")
            except RuntimeError:
                self.current_web_view = None
        if hasattr(self, 'btn_play'):
            self.btn_play.setText("▶️ Play")
            self.btn_play.setStyleSheet("background-color: #2E7D32; font-weight: bold;")

    def on_tempo_slider_changed(self, val):
        self.midi_speed_pct = val
        if hasattr(self, 'lbl_tempo'):
            self.lbl_tempo.setText(f"{val}%")
        if self.btn_play.text().startswith("⏹️"):
            if getattr(self, 'current_web_view', None):
                try:
                    self.current_web_view.page().runJavaScript(
                        "(function(){ let p = Math.round(window.currentPlayMs || 0); if (typeof stopPlayCursor === 'function') stopPlayCursor(); return p; })()",
                        lambda pos: self.toggle_midi_play(resume_ms=int(pos or 0), force_restart=True)
                    )
                    return
                except RuntimeError:
                    pass
            self.toggle_midi_play(resume_ms=0, force_restart=True)

    def _restart_play_at_current_pos(self):
        if getattr(self, 'current_web_view', None):
            try:
                self.current_web_view.page().runJavaScript(
                    "window.currentPlayMs || 0",
                    lambda cur_ms: self.toggle_midi_play(resume_ms=int(cur_ms or 0), force_restart=True)
                )
                return
            except RuntimeError:
                pass
        self.toggle_midi_play(resume_ms=0, force_restart=True)

    def toggle_staff_mute(self, staff_idx, checked):
        from xml_score_utils import load_musicxml_data, count_and_render_muted_midi
        if not hasattr(self, 'muted_staves'):
            self.muted_staves = set()
        btn = self.staff_mute_btns[staff_idx]
        if checked:
            self.muted_staves.add(staff_idx)
            btn.setText(f"🔇 Π{staff_idx+1}")
            btn.setStyleSheet("background-color: #B71C1C; font-weight: bold; font-size: 11px;")
        else:
            self.muted_staves.discard(staff_idx)
            btn.setText(f"🔊 Π{staff_idx+1}")
            btn.setStyleSheet("background-color: #37474F; font-size: 11px;")

        if getattr(self, '_last_xml_path', None) and os.path.exists(self._last_xml_path):
            xml_data = load_musicxml_data(self._last_xml_path)
            count_and_render_muted_midi(xml_data, self.transpose_steps, muted_staves=self.muted_staves)

        if self.btn_play.text().startswith("⏹️"):
            if getattr(self, 'current_web_view', None):
                try:
                    self.current_web_view.page().runJavaScript(
                        "(function(){ let p = Math.round(window.currentPlayMs || 0); if (typeof stopPlayCursor === 'function') stopPlayCursor(); return p; })()",
                        lambda pos: self.toggle_midi_play(resume_ms=int(pos or 0), force_restart=True)
                    )
                    return
                except RuntimeError:
                    pass
            self.toggle_midi_play(resume_ms=0, force_restart=True)


    def on_volume_changed(self):
        if self.btn_play.text().startswith("⏹️"):
            self._restart_play_at_current_pos()

    def toggle_metronome(self, checked):
        if checked:
            self.btn_metronome.setStyleSheet("background-color: #00838F; font-weight: bold; padding: 3px 7px;")
        else:
            self.btn_metronome.setStyleSheet("background-color: #37474F; padding: 3px 7px;")
        if self.btn_play.text().startswith("⏹️"):
            self._restart_play_at_current_pos()

    def rewind_midi_to_start(self):
        self.paused_play_ms = 0
        if getattr(self, 'current_web_view', None):
            try:
                self.current_web_view.page().runJavaScript("if (typeof stopPlayCursor === 'function') stopPlayCursor(); window.currentPlayMs = 0;")
            except RuntimeError:
                pass
        if self.btn_play.text().startswith("⏹️"):
            self.toggle_midi_play(resume_ms=0, force_restart=True)
        elif hasattr(self, 'pdf_scroll_area'):
            self.pdf_scroll_area.verticalScrollBar().setValue(0)

    def seek_midi_to_end(self):
        def _go_end(total_ms):
            target_ms = max(0, int(total_ms or 0) - 4000)
            self.paused_play_ms = target_ms
            if self.btn_play.text().startswith("⏹️"):
                self.toggle_midi_play(resume_ms=target_ms, force_restart=True)
            elif getattr(self, 'current_web_view', None):
                try:
                    self.current_web_view.page().runJavaScript(f"window.currentPlayMs = {target_ms};")
                except RuntimeError:
                    pass
            if hasattr(self, 'pdf_scroll_area'):
                sb = self.pdf_scroll_area.verticalScrollBar()
                sb.setValue(sb.maximum())

        if getattr(self, 'current_web_view', None):
            try:
                self.current_web_view.page().runJavaScript(
                    "(typeof timemap !== 'undefined' && timemap.length) ? timemap[timemap.length - 1].tstamp : 0",
                    _go_end
                )
                return
            except RuntimeError:
                pass
        _go_end(0)

    def seek_midi_step(self, delta_ms=3000):
        def _apply_rewind(cur_ms):
            target_ms = max(0, int(cur_ms or 0) + delta_ms)
            self.paused_play_ms = target_ms
            if self.btn_play.text().startswith("⏹️"):
                self.toggle_midi_play(resume_ms=target_ms, force_restart=True)
            elif getattr(self, 'current_web_view', None):
                try:
                    self.current_web_view.page().runJavaScript(f"window.currentPlayMs = {target_ms};")
                except RuntimeError:
                    pass

        if getattr(self, 'current_web_view', None) and self.btn_play.text().startswith("⏹️"):
            try:
                self.current_web_view.page().runJavaScript("Math.round(window.currentPlayMs || 0)", _apply_rewind)
                return
            except RuntimeError:
                pass
        _apply_rewind(getattr(self, 'paused_play_ms', 0))

    def toggle_midi_play(self, checked=False, resume_ms=0, force_restart=False):
        import subprocess
        import threading
        from xml_score_utils import create_loop_midi_ms, filter_and_tempo_midi

        if not force_restart and self.btn_play.text().startswith("⏹️"):
            self.stop_midi_play()
            return

        if not force_restart and resume_ms == 0 and getattr(self, 'paused_play_ms', 0) > 0:
            resume_ms = self.paused_play_ms
            self.paused_play_ms = 0


        _kill_audio_procs()

        src_mid = os.path.join(tempfile.gettempdir(), "linux_songbook_score.mid")
        is_sp = hasattr(self, 'btn_split') and self.btn_split.isChecked()
        act_score = self.current_pdf_path if (is_sp and getattr(self, 'current_pdf_path', None)) else self.current_song_path
        if not act_score or not act_score.lower().endswith(('.xml', '.mxl')) or not os.path.exists(src_mid):
            QMessageBox.information(self, "Πληροφορία", "Το Play λειτουργεί στα αρχεία παρτιτούρας (.xml / .mxl).")
            return

        sf2 = os.path.join(getattr(sys, "_MEIPASS", ""), "FluidR3_GM.sf2") if getattr(sys, "frozen", False) and os.path.exists(os.path.join(getattr(sys, "_MEIPASS", ""), "FluidR3_GM.sf2")) else "/usr/share/sounds/sf2/FluidR3_GM.sf2"
        if not os.path.exists(sf2):
            QMessageBox.warning(self, "Λείπει SoundFont", "Εγκατάστησε το πακέτο: sudo apt install -y fluidsynth fluid-soundfont-gm")
            return

        play_mid = src_mid
        start_ms = 0
        end_ms = 0
        ab = getattr(self, 'note_loop_ms', None)
        has_ab = False
        speed_pct = getattr(self, 'midi_speed_pct', 100)
        use_metro = hasattr(self, 'btn_metronome') and self.btn_metronome.isChecked()
        metro_vol = self.metro_vol_slider.value() if hasattr(self, 'metro_vol_slider') else 90
        music_gain = round(0.75 * ((self.music_vol_slider.value() if hasattr(self, 'music_vol_slider') else 100) / 100.0), 3)
        muted = getattr(self, 'muted_staves', set())

        if ab and len(ab) == 2:
            s_val, e_val = ab
            if s_val is not None and e_val is not None:
                has_ab = True
                start_ms, end_ms = s_val, e_val
                resume_ms = start_ms
                play_mid = os.path.join(tempfile.gettempdir(), "linux_songbook_loop.mid")
                create_loop_midi_ms(src_mid, play_mid, start_ms, end_ms, speed_pct, repeats=20, muted_channels=None, metronome=use_metro, metro_vol=metro_vol)

        if not has_ab and (speed_pct != 100 or resume_ms > 0 or muted or use_metro):
            play_mid = os.path.join(tempfile.gettempdir(), "linux_songbook_speed.mid")
            filter_and_tempo_midi(src_mid, play_mid, speed_pct, offset_ms=resume_ms, muted_channels=None, metronome=use_metro, metro_vol=metro_vol)

        self.btn_play.setText("⏹️ Stop")
        self.btn_play.setStyleSheet("background-color: #C62828; font-weight: bold;")

        self.btn_play.setText("⏹️ Stop")
        self.btn_play.setStyleSheet("background-color: #C62828; font-weight: bold;")

        if getattr(self, 'current_web_view', None):
            from PySide6.QtCore import QTimer
            loop_js = "true" if has_ab else "false"
            js_cmd = f"if (typeof startPlayCursor === 'function') startPlayCursor({start_ms}, {end_ms}, {loop_js}, {speed_pct}, {resume_ms});"
            pass

            if not getattr(self, '_score_scroll_timer', None):
                self._score_scroll_timer = QTimer(self)
                self._score_scroll_timer.setInterval(80)
                def _follow_cursor():
                    if not self.btn_play.text().startswith("⏹️") or not getattr(self, 'current_web_view', None):
                        return
                    try:
                        self.current_web_view.page().runJavaScript(
                            "window.cursorTargetY || -1",
                            lambda y: self.pdf_scroll_area.verticalScrollBar().setValue(max(0, int(y) - 140)) if (y is not None and y >= 0) else None
                        )
                    except RuntimeError:
                        pass
                self._score_scroll_timer.timeout.connect(_follow_cursor)
            self._score_scroll_timer.start()


        def run_audio():
            import shutil
            from PySide6.QtCore import QMetaObject, Qt
            wav_out = os.path.join(tempfile.gettempdir(), "linux_songbook_play.wav")
            kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
            subprocess.run(
                [_get_fluidsynth_bin(), "-ni", "-R", "0", "-C", "0", "-g", str(music_gain), "-r", "48000", "-F", wav_out, sf2, play_mid],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw
            )
            if os.name == "nt":
                import winsound
                while self.btn_play.text().startswith("⏹️"):
                    if getattr(self, 'current_web_view', None):
                        self._pending_cursor_js = js_cmd
                        QMetaObject.invokeMethod(self, "_trigger_pending_cursor", Qt.QueuedConnection)
                    winsound.PlaySound(wav_out, winsound.SND_FILENAME)
                    if not has_ab:
                        break
            else:
                paplay_bin = shutil.which("paplay")
                play_cmd = [paplay_bin, "--latency-msec=30", wav_out] if paplay_bin else [shutil.which("pw-play") or shutil.which("aplay"), wav_out]
                while self.btn_play.text().startswith("⏹️"):
                    self.midi_proc = subprocess.Popen(
                        play_cmd,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
                    )
                    if getattr(self, 'current_web_view', None):
                        self._pending_cursor_js = js_cmd
                        QMetaObject.invokeMethod(self, "_trigger_pending_cursor", Qt.QueuedConnection)
                    rc = self.midi_proc.wait()
                    if rc != 0 or not has_ab:
                        break

        threading.Thread(target=run_audio, daemon=True).start()


    from PySide6.QtCore import Slot
    @Slot()
    def _trigger_pending_cursor(self):
        js = getattr(self, '_pending_cursor_js', None)
        if js and getattr(self, 'current_web_view', None) and self.btn_play.text().startswith("⏹️"):
            try:
                self.current_web_view.page().runJavaScript(js)
            except RuntimeError:
                pass

    def toggle_fullscreen(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()



    def closeEvent(self, event):
        try:
            self.stop_midi_play()
        except Exception:
            pass
        _kill_audio_procs()
        super().closeEvent(event)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    locale.setlocale(locale.LC_NUMERIC, "C")
    window = SongBookApp()
    window.show()
    sys.exit(app.exec())

