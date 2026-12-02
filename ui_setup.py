from settings_and_bulk import BulkSetlistDialog, SettingsDialog
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QListWidget, QLineEdit,
    QPushButton, QLabel, QTextBrowser, QPlainTextEdit, QSlider,
    QTabWidget, QSplitter, QScrollArea
)
from PySide6.QtCore import Qt

DARK_STYLESHEET = """
    QMainWindow, QWidget {
        background-color: #121212;
        color: #E0E0E0;
        font-family: 'Segoe UI', Arial, sans-serif;
        font-size: 14px;
    }
    QPushButton {
        background-color: #252526;
        border: 1px solid #3E3E42;
        padding: 6px 10px;
        border-radius: 4px;
        color: #FFFFFF;
    }
    QPushButton:hover {
        background-color: #333337;
        border-color: #007ACC;
    }
    QLineEdit, QListWidget, QTextBrowser, QPlainTextEdit, QScrollArea {
        background-color: #1E1E1E;
        border: 1px solid #333333;
        border-radius: 4px;
        color: #F0F0F0;
    }
    QListWidget::item { padding: 6px; }
    QListWidget::item:selected {
        background-color: #005A9E;
        color: #FFFFFF;
    }
    QTabWidget::pane { border: 1px solid #333333; }
    QTabBar::tab {
        background: #252526;
        padding: 8px 16px;
        border: 1px solid #333333;
    }
    QTabBar::tab:selected {
        background: #1E1E1E;
        border-bottom: 2px solid #007ACC;
    }
"""


def build_main_ui(app):
    main_widget = QWidget()
    app.setCentralWidget(main_widget)
    main_layout = QVBoxLayout(main_widget)
    main_layout.setContentsMargins(8, 8, 8, 8)

    toolbar = QHBoxLayout()

    btn_folder = QPushButton("📁 Φάκελος")
    btn_folder.clicked.connect(app.choose_folder)
    toolbar.addWidget(btn_folder)
    toolbar.addSpacing(8)

    toolbar.addWidget(QLabel("Τόνος:"))
    btn_trans_down = QPushButton("-1")
    btn_trans_down.setFixedWidth(36)
    btn_trans_down.clicked.connect(lambda: app.change_transpose(-1))
    toolbar.addWidget(btn_trans_down)

    app.lbl_transpose = QLineEdit("0")
    app.lbl_transpose.setFixedWidth(40)
    app.lbl_transpose.setAlignment(Qt.AlignCenter)
    app.lbl_transpose.setToolTip("Πληκτρολόγησε ημιτόνια (π.χ. -2, 3) και πάτα Enter")
    app.lbl_transpose.returnPressed.connect(app.apply_typed_transpose)
    toolbar.addWidget(app.lbl_transpose)

    btn_trans_up = QPushButton("+1")
    btn_trans_up.setFixedWidth(36)
    btn_trans_up.clicked.connect(lambda: app.change_transpose(1))
    toolbar.addWidget(btn_trans_up)

    app.btn_notation = QPushButton("C-D-E")
    app.btn_notation.setFixedWidth(70)
    app.btn_notation.clicked.connect(app.toggle_notation)
    app.btn_notation.hide()

    toolbar.addSpacing(8)

    app.btn_edit = QPushButton("✏️ Διόρθωση")
    app.btn_edit.clicked.connect(app.toggle_edit_mode)
    toolbar.addWidget(app.btn_edit)
    btn_edit_mxl = QPushButton("🎼 MXL")
    btn_edit_mxl.setToolTip("Στοιχεία & Στίχοι Παρτιτούρας (.xml/.mxl)")
    btn_edit_mxl.clicked.connect(app.edit_current_mxl)
    toolbar.addWidget(btn_edit_mxl)

    app.btn_save_edit = QPushButton("💾 Αποθήκευση")
    app.btn_save_edit.setStyleSheet("background-color: #2E7D32; font-weight: bold;")
    app.btn_save_edit.clicked.connect(app.save_edited_song)
    app.btn_save_edit.hide()
    toolbar.addWidget(app.btn_save_edit)
    app.btn_edit_tools = QWidget()
    et_lay = QHBoxLayout(app.btn_edit_tools)
    et_lay.setContentsMargins(0, 0, 0, 0); et_lay.setSpacing(3)
    for lbl, fn in [("◀", lambda: app.visual_editor.shift_chord_under_cursor(-1)),
                    ("▶", lambda: app.visual_editor.shift_chord_under_cursor(1)),
                    ("[ ]", lambda: app.visual_editor.toggle_bracket_mode())]:
        b = QPushButton(lbl); b.setFixedWidth(34); b.clicked.connect(fn); et_lay.addWidget(b)
    app.btn_edit_tools.hide()
    toolbar.addWidget(app.btn_edit_tools)


    btn_export_song = QPushButton("📤 Εξαγωγή")
    btn_export_song.clicked.connect(app.export_current_song)
    toolbar.addWidget(btn_export_song)
    btn_settings = QPushButton("⚙️")
    btn_settings.setToolTip("Ρυθμίσεις")
    btn_settings.clicked.connect(lambda: SettingsDialog(app).exec())
    toolbar.addWidget(btn_settings)
    toolbar.addSpacing(8)


    app.audio_panel = QWidget()
    audio_lay = QHBoxLayout(app.audio_panel)
    audio_lay.setContentsMargins(0, 0, 0, 0)
    audio_lay.setSpacing(4)

    app.btn_rewind_start = QPushButton("⏮️")
    app.btn_rewind_start.setToolTip("Επιστροφή στην αρχή (0:00)")
    app.btn_rewind_start.setStyleSheet("background-color: #37474F; padding: 3px 6px;")
    app.btn_rewind_start.clicked.connect(app.rewind_midi_to_start)
    audio_lay.addWidget(app.btn_rewind_start)

    app.btn_rewind_step = QPushButton("⏪")
    app.btn_rewind_step.setToolTip("Πίσω 3 δευτερόλεπτα")
    app.btn_rewind_step.setStyleSheet("background-color: #37474F; padding: 3px 6px;")
    app.btn_rewind_step.clicked.connect(lambda: app.seek_midi_step(-3000))
    audio_lay.addWidget(app.btn_rewind_step)

    app.btn_forward_step = QPushButton("⏩")
    app.btn_forward_step.setToolTip("Μπροστά 3 δευτερόλεπτα")
    app.btn_forward_step.setStyleSheet("background-color: #37474F; padding: 3px 6px;")
    app.btn_forward_step.clicked.connect(lambda: app.seek_midi_step(3000))
    audio_lay.addWidget(app.btn_forward_step)

    app.btn_forward_end = QPushButton("⏭️")
    app.btn_forward_end.setToolTip("Μετάβαση προς το τέλος (φινάλε)")
    app.btn_forward_end.setStyleSheet("background-color: #37474F; padding: 3px 6px;")
    app.btn_forward_end.clicked.connect(app.seek_midi_to_end)
    audio_lay.addWidget(app.btn_forward_end)

    app.btn_play = QPushButton("▶️ Play")
    app.btn_play.setStyleSheet("background-color: #2E7D32; font-weight: bold;")
    app.btn_play.clicked.connect(app.toggle_midi_play)
    audio_lay.addWidget(app.btn_play)

    app.btn_pause = QPushButton("⏸️ Pause")
    app.btn_pause.setStyleSheet("background-color: #1565C0; font-weight: bold;")
    app.btn_pause.setToolTip("Παύση και συνέχιση από το ίδιο σημείο")
    app.btn_pause.clicked.connect(app.pause_midi_play)
    audio_lay.addWidget(app.btn_pause)

    app.btn_loop = QPushButton("🔁 Loop")
    app.btn_loop.setToolTip("Κατάργηση σημαιών A-B Loop")
    app.btn_loop.clicked.connect(app.configure_midi_loop)
    audio_lay.addWidget(app.btn_loop)

    app.lbl_tempo = QLabel("100%")
    app.lbl_tempo.setAlignment(Qt.AlignCenter)
    app.lbl_tempo.setFixedWidth(56)
    app.lbl_tempo.setStyleSheet("font-weight: bold; color: #4FC3F7;")
    audio_lay.addWidget(app.lbl_tempo)

    app.tempo_slider = QSlider(Qt.Horizontal)
    app.tempo_slider.setRange(40, 160)
    app.tempo_slider.setValue(100)
    app.tempo_slider.setSingleStep(5)
    app.tempo_slider.setFixedWidth(85)
    app.tempo_slider.setToolTip("Ταχύτητα αναπαραγωγής (40% - 160%)")
    app.tempo_slider.valueChanged.connect(app.on_tempo_slider_changed)
    audio_lay.addWidget(app.tempo_slider)

    lbl_mvol = QLabel("🔊")
    lbl_mvol.setToolTip("Ένταση μουσικής")
    audio_lay.addWidget(lbl_mvol)

    app.music_vol_slider = QSlider(Qt.Horizontal)
    app.music_vol_slider.setRange(0, 150)
    app.music_vol_slider.setValue(100)
    app.music_vol_slider.setFixedWidth(55)
    app.music_vol_slider.setToolTip("Ένταση ήχου μουσικής (0% - 150%)")
    app.music_vol_slider.sliderReleased.connect(app.on_volume_changed)
    audio_lay.addWidget(app.music_vol_slider)

    app.btn_metronome = QPushButton("🥁")
    app.btn_metronome.setCheckable(True)
    app.btn_metronome.setToolTip("Μετρονόμος συγχρονισμένος με το μέτρο και την ταχύτητα")
    app.btn_metronome.setStyleSheet("background-color: #37474F; padding: 3px 7px;")
    app.btn_metronome.clicked.connect(app.toggle_metronome)
    audio_lay.addWidget(app.btn_metronome)

    app.metro_vol_slider = QSlider(Qt.Horizontal)
    app.metro_vol_slider.setRange(20, 130)
    app.metro_vol_slider.setValue(90)
    app.metro_vol_slider.setFixedWidth(50)
    app.metro_vol_slider.setToolTip("Ένταση μετρονόμου (20% - 130%)")
    app.metro_vol_slider.sliderReleased.connect(app.on_volume_changed)
    audio_lay.addWidget(app.metro_vol_slider)

    # Κουμπιά σίγασης (Mute) για έως 4 πεντάγραμμα (Π1=Φωνή/Πάνω, Π2=Δεξί, Π3=Αριστερό)
    app.staff_mute_btns = []
    for idx in range(4):
        b = QPushButton(f"🔊 Π{idx+1}")
        b.setCheckable(True)
        b.setFixedWidth(48)
        b.setToolTip(f"Σίγαση (Mute) Πενταγράμμου {idx+1}")
        b.setStyleSheet("background-color: #37474F; font-size: 11px;")
        b.clicked.connect(lambda checked, i=idx: app.toggle_staff_mute(i, checked))
        audio_lay.addWidget(b)
        app.staff_mute_btns.append(b)


    app.audio_panel.setVisible(False)

    app.btn_split = QPushButton("◫ Split")
    app.btn_split.setCheckable(True)
    app.btn_split.clicked.connect(app.toggle_split_view)
    toolbar.addWidget(app.btn_split)
    app.btn_toggle_view = QPushButton("📄 Στίχοι")
    app.btn_toggle_view.setToolTip("Εναλλαγή μεταξύ Παρτιτούρας και Στίχων/Συγχορδιών")
    app.btn_toggle_view.clicked.connect(app.toggle_score_lyrics_view)
    toolbar.addWidget(app.btn_toggle_view)

    btn_fullscreen = QPushButton("⛶ F11")
    btn_fullscreen.clicked.connect(app.toggle_fullscreen)
    toolbar.addWidget(btn_fullscreen)
    main_layout.addLayout(toolbar)

    splitter = QSplitter(Qt.Horizontal)
    left_tabs = QTabWidget()
    left_tabs.setMaximumWidth(340)
    left_tabs.setMinimumWidth(250)

    # Tab 1: Βιβλιοθήκη
    lib_widget = QWidget()
    lib_layout = QVBoxLayout(lib_widget)
    app.search_box = QLineEdit()
    app.search_box.setPlaceholderText("🔍 Αναζήτηση (χωρίς τόνους)...")
    app.search_box.textChanged.connect(app.filter_songs)
    lib_layout.addWidget(app.search_box)

    app.song_list_widget = QListWidget()
    app.song_list_widget.setSelectionMode(QListWidget.ExtendedSelection)
    app.song_list_widget.itemClicked.connect(app.on_song_selected)
    lib_layout.addWidget(app.song_list_widget)

    btn_add_sl = QPushButton("➕ Προσθήκη στο Setlist")
    btn_add_sl.clicked.connect(app.add_song_to_current_setlist)
    lib_layout.addWidget(btn_add_sl)

    lib_actions = QHBoxLayout()
    btn_rename = QPushButton("📝 Μετονομασία (F2)")
    btn_rename.clicked.connect(app.rename_song_pair)
    lib_actions.addWidget(btn_rename)

    btn_del_song = QPushButton("🗑️ Διαγραφή")
    btn_del_song.setStyleSheet("background-color: #8E24AA;")
    btn_del_song.clicked.connect(app.delete_current_song_from_disk)
    lib_actions.addWidget(btn_del_song)
    lib_layout.addLayout(lib_actions)

    dup_row = QHBoxLayout()
    btn_duplicates = QPushButton("🔍 Διπλότυπα")
    btn_duplicates.clicked.connect(app.find_and_manage_duplicates)
    dup_row.addWidget(btn_duplicates)

    btn_compare_sel = QPushButton("⚖️ Σύγκριση (2)")
    btn_compare_sel.setStyleSheet("background-color: #005A9E;")
    btn_compare_sel.clicked.connect(app.compare_selected_two_songs)
    dup_row.addWidget(btn_compare_sel)
    lib_layout.addLayout(dup_row)

    btn_export_db = QPushButton("📦 Εξαγωγή Όλης της Βάσης (ZIP)")
    btn_export_db.clicked.connect(app.export_full_database)
    lib_layout.addWidget(btn_export_db)
    left_tabs.addTab(lib_widget, "Βιβλιοθήκη")

    # Tab 2: Setlists
    sl_widget = QWidget()
    sl_layout = QVBoxLayout(sl_widget)
    sl_controls = QHBoxLayout()
    btn_new_sl = QPushButton("Νέο Setlist")
    btn_new_sl.clicked.connect(app.create_setlist)
    sl_controls.addWidget(btn_new_sl)

    btn_del_sl = QPushButton("Διαγραφή")
    btn_del_sl.clicked.connect(app.delete_setlist)
    sl_controls.addWidget(btn_del_sl)
    sl_layout.addLayout(sl_controls)

    app.setlist_selector = QListWidget()
    app.setlist_selector.setMaximumHeight(110)
    app.setlist_selector.itemClicked.connect(app.load_selected_setlist)
    sl_layout.addWidget(app.setlist_selector)
    btn_bulk_sl = QPushButton("☑️ Μαζική Εισαγωγή")
    btn_bulk_sl.clicked.connect(lambda: BulkSetlistDialog(app).exec())
    sl_layout.addWidget(btn_bulk_sl)

    sl_layout.addWidget(QLabel("Τραγούδια:"))
    app.setlist_songs_widget = QListWidget()
    app.setlist_songs_widget.itemClicked.connect(app.on_song_selected)
    sl_layout.addWidget(app.setlist_songs_widget)

    sl_bottom = QHBoxLayout()
    btn_rem_sl = QPushButton("❌ Αφαίρεση")
    btn_rem_sl.clicked.connect(app.remove_song_from_setlist)
    sl_bottom.addWidget(btn_rem_sl)

    btn_exp_sl = QPushButton("📤 Εξαγωγή Λίστας")
    btn_exp_sl.clicked.connect(app.export_current_setlist)
    sl_bottom.addWidget(btn_exp_sl)
    sl_layout.addLayout(sl_bottom)
    left_tabs.addTab(sl_widget, "Setlists")
    splitter.addWidget(left_tabs)

    # Δεξιά περιοχή (Split View)
    app.text_viewer = QTextBrowser()
    app.text_viewer.setOpenExternalLinks(False)

    app.text_editor = QPlainTextEdit()
    app.text_editor.setStyleSheet("font-family: 'DejaVu Sans Mono', monospace; font-size: 16px; padding: 15px;")
    app.text_editor.hide()

    left_pane = QWidget()
    left_pane_layout = QVBoxLayout(left_pane)
    left_pane_layout.setContentsMargins(0, 0, 0, 0)
    left_pane_layout.addWidget(app.text_viewer)
    left_pane_layout.addWidget(app.text_editor)

    app.pdf_scroll_area = QScrollArea()
    app.pdf_scroll_area.setWidgetResizable(True)
    app.pdf_container = QWidget()
    app.pdf_layout = QVBoxLayout(app.pdf_container)
    app.pdf_layout.setAlignment(Qt.AlignCenter)
    app.pdf_scroll_area.setWidget(app.pdf_container)
    
    app.audio_panel.setParent(app.pdf_scroll_area)
    app.audio_panel.setStyleSheet("background-color: rgba(38, 50, 56, 235); border: 1px solid #455A64; border-radius: 6px; padding: 3px 8px;")
    app.audio_panel.move(12, 8)
    app.audio_panel.raise_()
    app.pdf_scroll_area.hide()

    app.view_splitter = QSplitter(Qt.Horizontal)
    app.view_splitter.addWidget(left_pane)
    app.view_splitter.addWidget(app.pdf_scroll_area)
    splitter.addWidget(app.view_splitter)
    splitter.setStretchFactor(1, 3)
    main_layout.addWidget(splitter)

