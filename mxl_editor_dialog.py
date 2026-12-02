import os, re, zipfile
import xml.etree.ElementTree as ET
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLineEdit,
    QTableWidget, QTableWidgetItem, QHeaderView, QPushButton,
    QPlainTextEdit, QTabWidget, QWidget, QMessageBox, QApplication
)
from PySide6.QtGui import QFont, QTextCursor
from xml_score_utils import decode_xml_bytes

class MxlEditorDialog(QDialog):
    def __init__(self, app, filepath):
        super().__init__(app)
        self.app = app
        self.filepath = filepath
        self.is_mxl = filepath.lower().endswith(".mxl")
        self.inner_xml_name = None
        self.other_zip_entries = {}
        self.lyric_nodes = []

        self.setWindowTitle(f"🎼 Στοιχεία & Στίχοι Παρτιτούρας: {os.path.basename(filepath)}")
        self.resize(760, 620)
        lay = QVBoxLayout(self)

        self.tabs = QTabWidget()
        lay.addWidget(self.tabs)

        tab_easy = QWidget()
        easy_lay = QVBoxLayout(tab_easy)

        form = QFormLayout()
        self.inp_title = QLineEdit()
        self.inp_composer = QLineEdit()
        self.inp_lyricist = QLineEdit()
        form.addRow("🎵 Τίτλος:", self.inp_title)
        form.addRow("🎼 Συνθέτης:", self.inp_composer)
        form.addRow("✍️ Στιχουργός:", self.inp_lyricist)
        easy_lay.addLayout(form)

        self.tbl_lyrics = QTableWidget(0, 2)
        self.tbl_lyrics.setHorizontalHeaderLabels(["Μέτρο", "Συλλαβή / Στίχος Παρτιτούρας"])
        self.tbl_lyrics.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_lyrics.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        easy_lay.addWidget(self.tbl_lyrics)
        self.tabs.addTab(tab_easy, "✍️ Συνθέτης, Στιχουργός & Στίχοι")

        tab_raw = QWidget()
        raw_lay = QVBoxLayout(tab_raw)

        find_bar = QHBoxLayout()
        self.raw_search_inp = QLineEdit()
        self.raw_search_inp.setPlaceholderText("🔍 Αναζήτηση στον κώδικα XML (Enter για επόμενο)...")
        self.raw_search_inp.returnPressed.connect(self._find_in_raw_xml)
        find_bar.addWidget(self.raw_search_inp)

        btn_find_next = QPushButton("🔍 Εύρεση / Επόμενο")
        btn_find_next.clicked.connect(self._find_in_raw_xml)
        find_bar.addWidget(btn_find_next)
        raw_lay.addLayout(find_bar)

        self.raw_editor = QPlainTextEdit()
        font = QFont("DejaVu Sans Mono", 11)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.raw_editor.setFont(font)
        raw_lay.addWidget(self.raw_editor)
        self.tabs.addTab(tab_raw, "📄 Κώδικας XML")

        bot = QHBoxLayout()
        btn_cancel = QPushButton("❌ Ακύρωση")
        btn_cancel.clicked.connect(self.reject)
        bot.addWidget(btn_cancel)

        btn_save = QPushButton("💾 Αποθήκευση & Ανανέωση")
        btn_save.setStyleSheet("background-color: #2E7D32; color: white; font-weight: bold; padding: 8px 16px;")
        btn_save.clicked.connect(self._save)
        bot.addWidget(btn_save)
        lay.addLayout(bot)

        self._load_file()

    def _find_in_raw_xml(self):
        q = self.raw_search_inp.text().strip()
        if not q:
            return
        if not self.raw_editor.find(q):
            cur = self.raw_editor.textCursor()
            cur.movePosition(QTextCursor.MoveOperation.Start)
            self.raw_editor.setTextCursor(cur)
            self.raw_editor.find(q)

    def _load_file(self):
        if self.is_mxl:
            with zipfile.ZipFile(self.filepath, "r") as z:
                names = z.namelist()
                target_xml = None
                if "META-INF/container.xml" in names:
                    cont = decode_xml_bytes(z.read("META-INF/container.xml"))
                    m_rf = re.search(r'full-path=["\']([^"\']+)["\']', cont)
                    if m_rf and m_rf.group(1) in names:
                        target_xml = m_rf.group(1)
                if not target_xml:
                    target_xml = next((n for n in names if n.endswith(".xml") and not n.startswith("META-INF")), names[0])
                self.inner_xml_name = target_xml
                for n in names:
                    if n != self.inner_xml_name:
                        self.other_zip_entries[n] = z.read(n)
                xml_text = decode_xml_bytes(z.read(self.inner_xml_name))
        else:
            with open(self.filepath, "rb") as f:
                xml_text = decode_xml_bytes(f.read())

        self.raw_editor.setPlainText(xml_text)
        self.root = ET.fromstring(xml_text.encode("utf-8"))

        t_el = self.root.find(".//work/work-title")
        if t_el is None or not (t_el.text or "").strip():
            t_el = self.root.find(".//movement-title")
        self.inp_title.setText((t_el.text or "").strip() if t_el is not None else "")

        comp_el = self.root.find(".//identification/creator[@type='composer']")
        lyr_el = self.root.find(".//identification/creator[@type='lyricist']")
        comp_val = (comp_el.text or "").strip() if comp_el is not None else ""
        lyr_val = (lyr_el.text or "").strip() if lyr_el is not None else ""

        if not comp_val or not lyr_val:
            for cr in self.root.findall("credit"):
                cw = cr.find("credit-words")
                if cw is None or not (cw.text or "").strip():
                    continue
                txt = cw.text.strip()
                if txt.startswith("Μουσική/Στίχοι:"):
                    both = txt.split(":", 1)[1].strip()
                    if not comp_val: comp_val = both
                    if not lyr_val: lyr_val = both
                elif txt.startswith("Μουσική:") and not comp_val:
                    comp_val = txt.split(":", 1)[1].strip()
                elif txt.startswith("Στίχοι:") and not lyr_val:
                    lyr_val = txt.split(":", 1)[1].strip()
                elif cw.get("justify") == "right" and not comp_val and txt != self.inp_title.text().strip():
                    comp_val = txt

        self.inp_composer.setText(comp_val)
        self.inp_lyricist.setText(lyr_val)

        self.lyric_nodes = []
        for measure in self.root.findall(".//measure"):
            m_num = measure.get("number", "-")
            for txt_el in measure.findall(".//lyric/text"):
                self.lyric_nodes.append((m_num, txt_el))

        self.tbl_lyrics.setRowCount(len(self.lyric_nodes))
        for idx, (m_num, txt_el) in enumerate(self.lyric_nodes):
            m_item = QTableWidgetItem(f"Μέτρο {m_num}")
            m_item.setFlags(m_item.flags() & ~m_item.flags().ItemIsEditable)
            self.tbl_lyrics.setItem(idx, 0, m_item)
            self.tbl_lyrics.setItem(idx, 1, QTableWidgetItem(txt_el.text or ""))

    def _apply_easy_to_xml(self):
        import html
        xml_txt = self.raw_editor.toPlainText()
        new_title = html.escape(self.inp_title.text().strip())
        new_comp = html.escape(self.inp_composer.text().strip())
        new_lyr = html.escape(self.inp_lyricist.text().strip())

        if new_title:
            if re.search(r"<work-title>.*?</work-title>", xml_txt, flags=re.S):
                xml_txt = re.sub(r"(<work-title>)(.*?)(</work-title>)", lambda m: m.group(1) + new_title + m.group(3), xml_txt, count=1, flags=re.S)
            if re.search(r"<movement-title>.*?</movement-title>", xml_txt, flags=re.S):
                xml_txt = re.sub(r"(<movement-title>)(.*?)(</movement-title>)", lambda m: m.group(1) + new_title + m.group(3), xml_txt, count=1, flags=re.S)

        creators_xml = ""
        if new_comp:
            creators_xml += f'<creator type="composer">{new_comp}</creator>'
        if new_lyr:
            creators_xml += f'<creator type="lyricist">{new_lyr}</creator>'

        if "<identification>" in xml_txt:
            def _upd_ident(m):
                blk = m.group(0)
                blk = re.sub(r'\s*<creator\b[^>]*type=["\'](?:composer|lyricist)["\'][^>]*>.*?</creator>', "", blk, flags=re.S)
                return blk.replace("<identification>", "<identification>\n\t\t" + creators_xml, 1) if creators_xml else blk
            xml_txt = re.sub(r"<identification>.*?</identification>", _upd_ident, xml_txt, count=1, flags=re.S)
        elif creators_xml:
            xml_txt = re.sub(r"(<score-partwise[^>]*>)", r"\1\n\t<identification>\n\t\t" + creators_xml + "\n\t</identification>", xml_txt, count=1)

        # Κατασκευή καθαρών <credit page="1"> (Τίτλος 22 στο κέντρο + Μουσική/Στίχοι δεξιά)
        credits_block = ""
        if new_title:
            credits_block += (
                '\t<credit page="1">\n'
                '\t\t<credit-type>title</credit-type>\n'
                f'\t\t<credit-words default-x="600" default-y="1550" justify="center" valign="top" font-size="22">{new_title}</credit-words>\n'
                '\t</credit>\n'
            )
        if new_comp and new_lyr and new_comp.lower() == new_lyr.lower():
            credits_block += (
                '\t<credit page="1">\n'
                '\t\t<credit-type>composer</credit-type>\n'
                f'\t\t<credit-words default-x="1128" default-y="1485" justify="right" valign="bottom" font-size="11">Μουσική/Στίχοι: {new_comp}</credit-words>\n'
                '\t</credit>\n'
            )
        else:
            if new_comp:
                credits_block += (
                    '\t<credit page="1">\n'
                    '\t\t<credit-type>composer</credit-type>\n'
                    f'\t\t<credit-words default-x="1128" default-y="1495" justify="right" valign="bottom" font-size="11">Μουσική: {new_comp}</credit-words>\n'
                    '\t</credit>\n'
                )
            if new_lyr:
                credits_block += (
                    '\t<credit page="1">\n'
                    '\t\t<credit-type>lyricist</credit-type>\n'
                    f'\t\t<credit-words default-x="1128" default-y="1465" justify="right" valign="bottom" font-size="11">Στίχοι: {new_lyr}</credit-words>\n'
                    '\t</credit>\n'
                )

        # Αφαίρεση τυχόν παλιών <credit page="1"> και εισαγωγή των νέων ακριβώς πριν το <part-list>
        xml_txt = re.sub(r'\s*<credit\b[^>]*page=["\']1["\'][^>]*>.*?</credit>', "", xml_txt, flags=re.S)
        if credits_block:
            xml_txt = re.sub(r"(\s*<part-list\b)", "\n" + credits_block + r"\1", xml_txt, count=1)

        new_syllables = []
        for idx in range(self.tbl_lyrics.rowCount()):
            it = self.tbl_lyrics.item(idx, 1)
            new_syllables.append(html.escape(it.text() if it is not None else ""))

        syl_iter = iter(new_syllables)
        def _rep_lyric(m):
            blk = m.group(0)
            try:
                val = next(syl_iter)
            except StopIteration:
                return blk
            return re.sub(r"(<text\b[^>]*>)(.*?)(</text>)", lambda mt: mt.group(1) + val + mt.group(3), blk, count=1, flags=re.S)

        xml_txt = re.sub(r"<lyric\b[^>]*>.*?</lyric>", _rep_lyric, xml_txt, flags=re.S)
        return xml_txt

    def _save(self):
        fw = QApplication.focusWidget()
        if fw:
            fw.clearFocus()
        QApplication.processEvents()

        try:
            if self.tabs.currentIndex() == 0:
                new_xml = self._apply_easy_to_xml()
            else:
                new_xml = self.raw_editor.toPlainText()

            if self.is_mxl:
                tmp_path = self.filepath + ".tmp"
                with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as zout:
                    for name, raw in self.other_zip_entries.items():
                        zout.writestr(name, raw)
                    zout.writestr(self.inner_xml_name, new_xml.encode("utf-8"))
                os.replace(tmp_path, self.filepath)
            else:
                with open(self.filepath, "w", encoding="utf-8") as f:
                    f.write(new_xml)
        except Exception as e:
            QMessageBox.critical(self, "Σφάλμα Αποθήκευσης", str(e))
            return

        self.app.render_current_song()
        self.accept()
