import os
from PySide6.QtWidgets import QListWidgetItem, QInputDialog, QMessageBox
from PySide6.QtCore import Qt


class SetlistMixin:
    def refresh_setlist_names(self):
        self.setlist_selector.clear()
        for name in self.setlists.keys():
            self.setlist_selector.addItem(name)

    def create_setlist(self):
        name, ok = QInputDialog.getText(self, "Νέο Setlist", "Όνομα Setlist:")
        if ok and name.strip() and name.strip() not in self.setlists:
            self.setlists[name.strip()] = []
            self.save_config()
            self.refresh_setlist_names()

    def delete_setlist(self):
        current = self.setlist_selector.currentItem()
        if current:
            del self.setlists[current.text()]
            self.save_config()
            self.refresh_setlist_names()
            self.setlist_songs_widget.clear()

    def load_selected_setlist(self, item):
        self.setlist_songs_widget.clear()
        for path in self.setlists.get(item.text(), []):
            song_item = QListWidgetItem(os.path.basename(path))
            song_item.setData(Qt.UserRole, path)
            self.setlist_songs_widget.addItem(song_item)

    def add_song_to_current_setlist(self):
        sl_item = self.setlist_selector.currentItem()
        if not sl_item:
            QMessageBox.information(self, "Πληροφορία", "Επίλεξε ή φτιάξε πρώτα ένα Setlist.")
            return
        selected = self.song_list_widget.selectedItems()
        paths = [it.data(Qt.UserRole) for it in selected if it.data(Qt.UserRole)]
        if not paths and self.current_song_path:
            paths = [self.current_song_path]
        added = False
        for p in paths:
            if p not in self.setlists[sl_item.text()]:
                self.setlists[sl_item.text()].append(p)
                added = True
        if added:
            self.save_config()
            self.load_selected_setlist(sl_item)

    def remove_song_from_setlist(self):
        sl_item = self.setlist_selector.currentItem()
        song_item = self.setlist_songs_widget.currentItem()
        if sl_item and song_item:
            path = song_item.data(Qt.UserRole)
            if path in self.setlists[sl_item.text()]:
                self.setlists[sl_item.text()].remove(path)
                self.save_config()
                self.load_selected_setlist(sl_item)

    def navigate_song(self, direction):
        if self.is_editing:
            return
        target = self.setlist_songs_widget if self.setlist_songs_widget.count() > 0 else self.song_list_widget
        if target.count() > 0:
            next_row = (target.currentRow() + direction) % target.count()
            target.setCurrentRow(next_row)
            self.on_song_selected(target.item(next_row))

