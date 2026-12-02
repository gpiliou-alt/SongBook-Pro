import re
from PySide6.QtWidgets import QPlainTextEdit
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtCore import Qt

class VisualChordEditor(QPlainTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.bracket_mode = False
        font = QFont("DejaVu Sans Mono", 14)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setStyleSheet(
            "background-color: #181818; color: #F0F0F0; "
            "border: 1px solid #383838; padding: 12px; selection-background-color: #007ACC;"
        )

    def keyPressEvent(self, event):
        if not self.bracket_mode:
            if event.modifiers() & Qt.KeyboardModifier.AltModifier:
                if event.key() == Qt.Key.Key_Left:
                    self.shift_chord_under_cursor(-1); return
                elif event.key() == Qt.Key.Key_Right:
                    self.shift_chord_under_cursor(1); return
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.modifiers():
                if self.smart_split_line():
                    return
            if event.key() == Qt.Key.Key_Backspace and not event.modifiers():
                if self.smart_join_line():
                    return
        super().keyPressEvent(event)

    def smart_split_line(self):
        cur = self.textCursor()
        if cur.hasSelection():
            return False
        lines = self.toPlainText().splitlines()
        row = cur.blockNumber()
        col = cur.positionInBlock()
        if row <= 0 or row >= len(lines):
            return False
        lyric_line = lines[row]
        chord_line = lines[row - 1]
        if not self._is_chord_line(chord_line) or self._is_chord_line(lyric_line):
            return False

        left_lyric = lyric_line[:col]
        right_lyric = lyric_line[col:]
        left_chords = chord_line[:col].rstrip()
        right_chords = chord_line[col:].rstrip() if col < len(chord_line) else ""

        new_block = []
        if left_chords:
            new_block.append(left_chords)
        new_block.append(left_lyric)
        if right_chords:
            new_block.append(right_chords)
        new_block.append(right_lyric)

        lines[row - 1:row + 1] = new_block
        target_row = (row - 1) + len(new_block) - 1
        self.setPlainText("\n".join(lines))
        nc = self.textCursor()
        nc.movePosition(QTextCursor.MoveOperation.Start)
        nc.movePosition(QTextCursor.MoveOperation.Down, QTextCursor.MoveMode.MoveAnchor, target_row)
        self.setTextCursor(nc)
        return True

    def smart_join_line(self):
        cur = self.textCursor()
        if cur.hasSelection() or cur.positionInBlock() != 0:
            return False
        lines = self.toPlainText().splitlines()
        row = cur.blockNumber()
        if row <= 0 or row >= len(lines):
            return False

        # Περίπτωση: ο τρέχων στίχος έχει δική του γραμμή συγχορδιών από πάνω (row-1)
        has_own_chords = self._is_chord_line(lines[row - 1])
        prev_lyric_row = row - 2 if has_own_chords else row - 1
        if prev_lyric_row < 0:
            return False
        prev_lyric = lines[prev_lyric_row]
        if prev_lyric.strip().startswith('{') or self._is_chord_line(prev_lyric):
            return False

        cur_lyric = lines[row]
        cur_chords = lines[row - 1] if has_own_chords else ""
        has_prev_chords = prev_lyric_row > 0 and self._is_chord_line(lines[prev_lyric_row - 1])
        prev_chords = lines[prev_lyric_row - 1] if has_prev_chords else ""

        join_col = len(prev_lyric)
        merged_lyric = prev_lyric + cur_lyric
        merged_chords = ""
        if prev_chords or cur_chords:
            padded_prev = prev_chords.ljust(join_col)
            merged_chords = (padded_prev + cur_chords).rstrip()

        start_slice = prev_lyric_row - 1 if has_prev_chords else prev_lyric_row
        replacement = ([merged_chords] if merged_chords else []) + [merged_lyric]
        lines[start_slice:row + 1] = replacement
        target_row = start_slice + len(replacement) - 1

        self.setPlainText("\n".join(lines))
        nc = self.textCursor()
        nc.movePosition(QTextCursor.MoveOperation.Start)
        nc.movePosition(QTextCursor.MoveOperation.Down, QTextCursor.MoveMode.MoveAnchor, target_row)
        nc.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.MoveAnchor, join_col)
        self.setTextCursor(nc)
        return True

    def shift_chord_under_cursor(self, delta):
        if self.bracket_mode:
            return
        cur = self.textCursor()
        line = cur.block().text()
        col = cur.positionInBlock()
        if not self._is_chord_line(line):
            return
        target = next((m for m in re.finditer(r'\S+', line) if m.start() <= col <= m.end()), None)
        if not target:
            return
        s, e, word = target.start(), target.end(), target.group(0)
        if delta < 0 and s > 0 and line[s - 1] == ' ':
            new_line = line[:s - 1] + word + ' ' + line[e:]
            new_col = max(0, col - 1)
        elif delta > 0:
            new_line = (line[:s] + ' ' + word + line[e + 1:]) if (e < len(line) and line[e] == ' ') else (line[:s] + ' ' + word + line[e:])
            new_col = col + 1
        else:
            return
        cur.beginEditBlock()
        cur.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        cur.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        cur.insertText(new_line)
        cur.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        cur.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.MoveAnchor, new_col)
        cur.endEditBlock()
        self.setTextCursor(cur)

    def toggle_bracket_mode(self):
        if not self.bracket_mode:
            self.setPlainText(self.to_chordpro())
            self.bracket_mode = True
        else:
            self.load_chordpro(self.toPlainText())
            self.bracket_mode = False

    def load_chordpro(self, raw_text):
        self.bracket_mode = False
        out_lines = []
        for line in raw_text.splitlines():
            tr = line.strip()
            if (tr.startswith('{') and tr.endswith('}')) or '[' not in line:
                out_lines.append(line); continue
            chord_chars, lyric_chars = [], []
            for part in re.split(r'(\[[^\]]+\])', line):
                if not part: continue
                if part.startswith('[') and part.endswith(']'):
                    ch = part[1:-1]
                    while len(chord_chars) < len(lyric_chars): chord_chars.append(' ')
                    if chord_chars and chord_chars[-1] != ' ': chord_chars.append(' ')
                    chord_chars.extend(list(ch))
                else:
                    lyric_chars.extend(list(part))
            c_line = "".join(chord_chars).rstrip()
            l_line = "".join(lyric_chars)
            if c_line: out_lines.append(c_line)
            out_lines.append(l_line)
        self.setPlainText("\n".join(out_lines))

    @staticmethod
    def _is_chord_line(line):
        tokens = line.strip().split()
        if not tokens: return False
        re_c = re.compile(r'^([A-G]|Do|Re|Mi|Fa|Sol|La|Si)[#b]?(m|maj|min|dim|aug|sus|add|\d|\/|[A-G]|Do|Re|Mi|Fa|Sol|La|Si|[#b])*$')
        return all(bool(re_c.match(t)) for t in tokens)

    def to_chordpro(self):
        if self.bracket_mode:
            return self.toPlainText()
        lines = self.toPlainText().splitlines()
        result, i = [], 0
        while i < len(lines):
            cur, tr = lines[i], lines[i].strip()
            if tr.startswith('{') and tr.endswith('}'): result.append(cur); i += 1; continue
            if self._is_chord_line(cur) and i + 1 < len(lines):
                nxt, nxt_s = lines[i + 1], lines[i + 1].strip()
                if nxt_s and not (nxt_s.startswith('{') and nxt_s.endswith('}')) and not self._is_chord_line(nxt):
                    pos_map = {m.start(): m.group(0) for m in re.finditer(r'\S+', cur)}
                    max_len = max([len(nxt)] + list(pos_map.keys()))
                    merged = []
                    for p in range(max_len + 1):
                        if p in pos_map: merged.append(f"[{pos_map[p]}]")
                        if p < len(nxt): merged.append(nxt[p])
                    result.append("".join(merged)); i += 2; continue
            if self._is_chord_line(cur): result.append(re.sub(r'(\S+)', r'[\1]', cur)); i += 1; continue
            result.append(cur); i += 1
        return "\n".join(result)
