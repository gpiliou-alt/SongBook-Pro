import tempfile
import os
import re
import json
import base64
import zipfile
import verovio
verovio.enableLog(verovio.LOG_ERROR)
import mido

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
    text = re.sub(r'encoding=["\'][^"\']+["\']', 'encoding="UTF-8"', text, count=1, flags=re.I)
    return _fix_identification_order(text)



def _fix_identification_order(xml_text):
    def _reord(m):
        block = m.group(0)
        creators = re.findall(r"<creator\b[^>]*>.*?</creator>", block, flags=re.S)
        if not creators:
            return block
        rest = re.sub(r"\s*<creator\b[^>]*>.*?</creator>", "", block, flags=re.S)
        return rest.replace("<identification>", "<identification>\n  " + "\n  ".join(creators), 1)
    return re.sub(r"<identification>.*?</identification>", _reord, xml_text, count=1, flags=re.S)

def load_musicxml_data(filepath):
    if filepath.lower().endswith('.mxl'):
        with zipfile.ZipFile(filepath, 'r') as zf:
            xml_names = [n for n in zf.namelist() if n.lower().endswith('.xml') and not n.startswith('META-INF')]
            if xml_names:
                return decode_xml_bytes(zf.read(next(iter(xml_names))))
    with open(filepath, 'rb') as f:
        return beam_grace_notes(decode_xml_bytes(f.read()))


def filter_and_tempo_midi(src_mid, dst_mid, speed_pct=100, offset_ms=0, muted_channels=None, metronome=False, metro_vol=90):
    """Εφαρμόζει ταχύτητα, εκκίνηση από offset_ms και σίγαση (mute) επιλεγμένων πενταγράμμων (tracks)."""
    muted = set(muted_channels or [])
    if offset_ms > 0 or metronome:
        create_loop_midi_ms(src_mid, dst_mid, offset_ms, 99999999, speed_pct, repeats=1, muted_channels=muted, metronome=metronome, metro_vol=metro_vol)
        return
    factor = max(0.3, min(2.0, speed_pct / 100.0))
    mid = mido.MidiFile(src_mid)
    out_mid = mido.MidiFile(ticks_per_beat=mid.ticks_per_beat)

    # Εντοπισμός ποια tracks περιέχουν νότες (1 track ανά πεντάγραμμο στο Verovio)
    note_track_indices = [
        idx for idx, tr in enumerate(mid.tracks)
        if any(m.type == 'note_on' and m.velocity > 0 for m in tr)
    ]
    muted_track_ids = {note_track_indices[i] for i in muted if i < len(note_track_indices)}

    for t_idx, track in enumerate(mid.tracks):
        out_track = mido.MidiTrack()
        has_tempo = False
        base_tempo = 500000
        for m0 in mid.tracks[0]:
            if m0.type == 'set_tempo':
                base_tempo = m0.tempo
                break
        w_ticks = int(mido.second2tick(0.50, mid.ticks_per_beat, base_tempo / factor))
        if t_idx == 0:
            out_track.append(mido.Message('note_on', channel=0, note=24, velocity=1, time=0))
            out_track.append(mido.Message('note_off', channel=0, note=24, velocity=0, time=10))
            pending_dt = max(0, w_ticks - 10)
        else:
            pending_dt = w_ticks
        for msg in track:
            dt = msg.time + pending_dt
            pending_dt = 0
            if t_idx in muted_track_ids and msg.type in ('note_on', 'note_off'):
                pending_dt = dt
                continue
            if msg.type == 'set_tempo':
                has_tempo = True
                out_track.append(msg.copy(tempo=int(msg.tempo / factor), time=dt))
            else:
                out_track.append(msg.copy(time=dt))
        if not has_tempo and len(out_mid.tracks) == 0:
            out_track.insert(0, mido.MetaMessage('set_tempo', tempo=int(500000 / factor), time=0))
        out_mid.tracks.append(out_track)
    out_mid.save(dst_mid)


def create_loop_midi_ms(src_mid, dst_mid, start_ms, end_ms, speed_pct=100, repeats=30, muted_channels=None, metronome=False, metro_vol=90):
    mid = mido.MidiFile(src_mid)
    tpb = mid.ticks_per_beat
    start_sec = start_ms / 1000.0
    end_sec = end_ms / 1000.0
    muted = set(muted_channels or [])

    tempo_changes = []
    for track in mid.tracks:
        t_tick = 0
        for msg in track:
            t_tick += msg.time
            if msg.type == 'set_tempo':
                tempo_changes.append((t_tick, msg.tempo))
    tempo_changes.sort(key=lambda x: x[0])
    base_tmp = tempo_changes[0][1] if tempo_changes else 500000
    step_ticks = max(12, int(tpb * (0.100 / (base_tmp / 1_000_000.0))))

    def get_tempo_at(tick):
        cur = 500000
        for t_tick, tmp in tempo_changes:
            if t_tick <= tick:
                cur = tmp
            else:
                break
        return cur

    cur_sec = 0.0
    cur_tick = 0
    start_tick = 0
    end_tick = 0
    found_start = False
    found_end = False

    max_ticks = max(sum(m.time for m in tr) for tr in mid.tracks)
    step = 10
    while cur_tick <= max_ticks:
        if not found_start and cur_sec >= start_sec:
            start_tick = cur_tick
            found_start = True
        if not found_end and cur_sec >= end_sec:
            end_tick = cur_tick
            found_end = True
            break
        cur_sec += mido.tick2second(step, tpb, get_tempo_at(cur_tick))
        cur_tick += step
    if not found_end:
        end_tick = max_ticks

    note_track_indices = [
        idx for idx, tr in enumerate(mid.tracks)
        if any(m.type == 'note_on' and m.velocity > 0 for m in tr)
    ]
    muted_track_ids = {note_track_indices[i] for i in muted if i < len(note_track_indices)}

    exact_loop_ticks = max(10, end_tick - start_tick)
    start_tick = max(0, start_tick - 12)
    out_mid = mido.MidiFile(ticks_per_beat=tpb)
    loop_len_ticks = exact_loop_ticks
    factor = max(0.3, min(2.0, speed_pct / 100.0))

    for t_idx, track in enumerate(mid.tracks):
        out_track = mido.MidiTrack()
        out_track.append(mido.MetaMessage('set_tempo', tempo=int(get_tempo_at(start_tick) / factor), time=0))

        seg_events = []
        t_tick = 0
        for msg in track:
            t_tick += msg.time
            if t_tick <= start_tick and msg.type == 'program_change':
                out_track.append(msg.copy(time=0))
            elif start_tick <= t_tick <= end_tick and not msg.is_meta:
                if t_idx in muted_track_ids and msg.type in ('note_on', 'note_off'):
                    continue
                seg_events.append((t_tick - start_tick, msg.copy(time=0)))

        last_abs = 0
        for rep in range(repeats):
            base_tick = rep * loop_len_ticks
            for rel_t, msg in seg_events:
                cur_abs = base_tick + rel_t
                out_track.append(msg.copy(time=max(0, cur_abs - last_abs)))
                last_abs = cur_abs
            off_tick = (rep + 1) * loop_len_ticks - 10
            if off_tick > last_abs:
                for ch in range(16):
                    out_track.append(mido.Message('control_change', channel=ch, control=123, value=0, time=max(0, off_tick - last_abs)))
                    last_abs = off_tick

        out_track.append(mido.MetaMessage('end_of_track', time=0))
        out_mid.tracks.append(out_track)

    if metronome:
        # Εντοπισμός time signature (αριθμητής/παρονομαστής) από το MIDI
        ts_num, ts_den = 4, 4
        for tr in mid.tracks:
            for m in tr:
                if m.type == 'time_signature':
                    ts_num, ts_den = m.numerator, m.denominator
                    break
        # Αν είναι σύνθετο μέτρο (π.χ. 9/8, 6/8, 12/8), χτυπάει ανά όγδοο (ή υποδιαίρεση), αλλιώς ανά τέταρτο
        beat_ticks = int(tpb * (4.0 / ts_den)) if ts_den in (8, 16) else tpb
        beat_ticks = max(30, beat_ticks)

        metro_track = mido.MidiTrack()
        metro_track.append(mido.MetaMessage('set_tempo', tempo=int(get_tempo_at(start_tick) / factor), time=0))
        last_m_abs = 0
        for rep in range(repeats):
            base_tick = rep * loop_len_ticks
            # Ευθυγράμμιση με το beat grid από την αρχή του κομματιού (tick 0)
            first_beat_idx = (start_tick + beat_ticks - 1) // beat_ticks
            b_tick = first_beat_idx * beat_ticks
            while b_tick < end_tick:
                rel_b = max(0, b_tick - start_tick)
                cur_abs = base_tick + rel_b
                beat_in_bar = (b_tick // beat_ticks) % max(1, ts_num)
                # 76 = Hi Wood Block (θέση/1ος χρόνος), 77 = Low Wood Block (υπόλοιποι χρόνοι)
                note_num = 76 if beat_in_bar == 0 else 77
                vel = min(127, max(15, int((118 if beat_in_bar == 0 else 85) * (metro_vol / 90.0))))
                metro_track.append(mido.Message('note_on', channel=9, note=note_num, velocity=vel, time=max(0, cur_abs - last_m_abs)))
                last_m_abs = cur_abs
                off_abs = cur_abs + min(40, beat_ticks // 2)
                metro_track.append(mido.Message('note_off', channel=9, note=note_num, velocity=0, time=max(0, off_abs - last_m_abs)))
                last_m_abs = off_abs
                b_tick += beat_ticks
        metro_track.append(mido.MetaMessage('end_of_track', time=0))
        out_mid.tracks.append(metro_track)

    out_mid.save(dst_mid)

import xml.etree.ElementTree as ET




def apply_midi_trills(xml_data, midi_path, timemap_list):
    """Υπολογίζει το ακριβές tick (μέτρο + θέση μέσα στο μέτρο) κάθε <trill-mark> από το MusicXML και εφαρμόζει τον τρίλο μόνο σε εκείνη τη νότα."""
    semi_map = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
    mid = mido.MidiFile(midi_path)
    tpb = mid.ticks_per_beat
    step_ticks = tpb / 20.0

    # 1. Υπολογισμός ακριβούς αρχής (σε ticks) κάθε μέτρου από τα time signatures του MIDI
    ts_events = []
    for tr in mid.tracks:
        tk = 0
        for m in tr:
            tk += m.time
            if m.type == "time_signature":
                ts_events.append((tk, m.numerator, m.denominator))
    ts_events.sort(key=lambda x: x.__getitem__(0))

    bar_starts = [0]
    num, den = 4, 4
    max_tk = max((sum(m.time for m in tr) for tr in mid.tracks), default=0)
    cur_tk = 0
    ts_idx = 0
    while cur_tk <= max_tk + tpb * 8:
        while ts_idx < len(ts_events) and ts_events.__getitem__(ts_idx).__getitem__(0) <= cur_tk:
            _, num, den = ts_events.__getitem__(ts_idx)
            ts_idx += 1
        bar_len = int(tpb * num * (4.0 / den))
        if bar_len <= 0:
            bar_len = tpb * 4
        cur_tk += bar_len
        bar_starts.append(cur_tk)

    # 2. Εύρεση ακριβούς σωρευτικού tick από τα πραγματικά <duration> κάθε μέτρου (πιάνει άρσεις & αλλαγές μέτρου!)
    exact_targets = []
    try:
        root = ET.fromstring(xml_data.encode("utf-8"))
        for part in root.findall("part"):
            divisions = 256
            measure_base_tk = 0.0
            for measure in part.findall("measure"):
                div_el = measure.find(".//attributes/divisions")
                if div_el is not None and div_el.text:
                    divisions = max(1, int(div_el.text.strip()))
                pos_div = 0
                max_pos_div = 0
                last_note_div = 0
                for el in list(measure):
                    if el.tag == "backup":
                        d = int(el.findtext("duration", "0") or 0)
                        pos_div = max(0, pos_div - d)
                    elif el.tag == "forward":
                        d = int(el.findtext("duration", "0") or 0)
                        pos_div += d
                        if pos_div > max_pos_div:
                            max_pos_div = pos_div
                    elif el.tag == "direction":
                        w_txt = "".join(el.itertext()).strip().lower()
                        if w_txt in ("(tr)", "(tr.)", "tr", "tr."):
                            off_d = int(el.findtext("offset", "0") or 0)
                            exact_tk = int(round(measure_base_tk + ((pos_div + off_d) / divisions) * tpb))
                            exact_targets.append((exact_tk, None))
                    elif el.tag == "note":
                        if el.find("grace") is not None:
                            continue
                        is_chord = el.find("chord") is not None
                        note_start_div = last_note_div if is_chord else pos_div
                        d = int(el.findtext("duration", "0") or 0)
                        if not is_chord:
                            last_note_div = pos_div
                            pos_div += d
                            if pos_div > max_pos_div:
                                max_pos_div = pos_div

                        if el.find(".//notations/ornaments/trill-mark") is not None or any(
                            (o.text or "").strip().lower() in ("(tr)", "(tr.)", "tr", "tr.")
                            for o in el.findall(".//notations/ornaments/other-ornament")
                        ):
                            pitch_el = el.find("pitch")
                            if pitch_el is not None:
                                step = pitch_el.findtext("step", "").strip().upper()
                                oct_s = pitch_el.findtext("octave", "").strip()
                                alt_s = pitch_el.findtext("alter", "0").strip()
                                if step in semi_map and oct_s:
                                    mp = (int(oct_s) + 1) * 12 + semi_map[step] + int(float(alt_s))
                                    exact_tk = int(round(measure_base_tk + (note_start_div / divisions) * tpb))
                                    exact_targets.append((exact_tk, mp))
                measure_base_tk += (max_pos_div / divisions) * tpb
    except Exception:
        pass

    if not exact_targets:
        return

    for tr in mid.tracks:
        abs_events = []
        tk = 0
        for m in tr:
            tk += m.time
            abs_events.append((tk, m))

        new_events = []
        open_notes = {}
        for tk, m in abs_events:
            if m.type == "note_on" and m.velocity > 0:
                matched = any(
                    abs(tk - etk) <= 12 and (mp is None or abs(m.note - mp) <= 1) and m.note >= 60
                    for etk, mp in exact_targets
                )
                if matched:
                    pc = m.note % 12
                    step_up = 1 if pc in (4, 11, 8, 1, 6) else 2
                    open_notes[(m.channel, m.note)] = (tk, m.velocity, m.note + step_up)
                    continue
            elif (m.type == "note_off") or (m.type == "note_on" and m.velocity == 0):
                if (m.channel, m.note) in open_notes:
                    st_tk, vel, up_note = open_notes.pop((m.channel, m.note))
                    dur_tk = max(int(round(step_ticks * 2)), tk - st_tk)
                    cur = float(st_tk)
                    end_tk = float(st_tk + dur_tk)
                    toggle = False
                    while cur < end_tk - 0.5:
                        seg = min(step_ticks, end_tk - cur)
                        t_on = int(round(cur))
                        t_off = max(t_on + 2, int(round(cur + seg)) - 1)
                        p_note = up_note if toggle else m.note
                        new_events.append((t_on, mido.Message("note_on", channel=m.channel, note=p_note, velocity=vel, time=0)))
                        new_events.append((t_off, mido.Message("note_off", channel=m.channel, note=p_note, velocity=0, time=0)))
                        cur += seg
                        toggle = not toggle
                    continue
            new_events.append((tk, m))

        new_events.sort(key=lambda x: x.__getitem__(0))
        out_tr = mido.MidiTrack()
        last_tk = 0
        for tk, m in new_events:
            out_tr.append(m.copy(time=max(0, tk - last_tk)))
            last_tk = tk
        tr[:] = out_tr

    mid.save(midi_path)

def beam_grace_notes(xml_data):
    """Κανονικοποιεί MusicXML (Sibelius/MuseScore): beams σε grace notes, tr~~~~ wavy-lines και στίχους πολλαπλών στροφών."""
    try:
        root = ET.fromstring(xml_data.encode("utf-8"))
    except Exception:
        return xml_data
    changed = False

    # 1. Κανονικοποίηση στίχων: part1verse1 -> 1, part1verse2 -> 2 και αφαίρεση default-y/relative-y
    for el in root.iter():
        if el.tag.split("}")[-1] == "lyric":
            num = el.attrib.get("number", "")
            m_v = re.search(r"verse(\d+)$", num)
            if m_v:
                el.attrib["number"] = m_v.group(1)
                changed = True
            for attr_rm in ("default-y", "relative-y"):
                if attr_rm in el.attrib:
                    del el.attrib[attr_rm]
                    changed = True

    for part in root.findall("part"):
        for measure in part.findall("measure"):
            # 2. Ένωση διαδοχικών grace notes με beam
            run = []
            def flush_run(r):
                nonlocal changed
                if len(r) >= 2:
                    has_any_beam = any(n.find("beam") is not None for n in r)
                    if not has_any_beam:
                        for idx, n in enumerate(r):
                            t_el = n.find("type")
                            if t_el is None:
                                t_el = ET.SubElement(n, "type")
                                t_el.text = "eighth"
                            elif t_el.text in ("quarter", "half", "whole"):
                                t_el.text = "eighth"
                            b_el = ET.SubElement(n, "beam", number="1")
                            b_el.text = "begin" if idx == 0 else ("end" if idx == len(r) - 1 else "continue")
                        changed = True
            for el in list(measure):
                if el.tag == "note" and el.find("grace") is not None:
                    if el.find("chord") is None:
                        run.append(el)
                else:
                    flush_run(run)
                    run = []
            flush_run(run)

        # 3. Μετατροπή Sibelius <wavy-line type="continue"/> σε σωστά start / stop (number="1") σε επίπεδο part
        all_part_notes = [
            n for m in part.findall("measure")
            for n in m.findall("note")
            if n.find("grace") is None and n.find("chord") is None
        ]
        # Ομαδοποίηση ανά πεντάγραμμο (staff)
        by_staff = {}
        for n in all_part_notes:
            st = n.findtext("staff", "1")
            by_staff.setdefault(st, []).append(n)

        for st, st_notes in by_staff.items():
            in_wavy = False
            wavy_num = 0
            for idx, n in enumerate(st_notes):
                orn = n.find(".//notations/ornaments")
                wavies = list(orn.findall("wavy-line")) if orn is not None else []
                has_trill = orn is not None and orn.find("trill-mark") is not None
                has_cont = any(w.attrib.get("type") == "continue" for w in wavies)

                if orn is not None:
                    for w in wavies:
                        if w.attrib.get("type") == "continue":
                            orn.remove(w)
                            changed = True
                if has_trill:
                    wavy_num = (wavy_num % 6) + 1
                    ET.SubElement(orn, "wavy-line", type="start", number=str(wavy_num))
                    # Κλείνουμε το wavy-line πάνω στην ΙΔΙΑ νότα (ή στην επόμενη ΜΟΝΟ αν είναι δεμένη με tie)
                    target_stop_orn = orn
                    has_tie_start = any(t.attrib.get("type") == "start" for t in n.findall("tie"))
                    if has_tie_start and idx + 1 < len(st_notes):
                        nxt_not = st_notes[idx + 1].find("notations")
                        if nxt_not is None:
                            nxt_not = ET.SubElement(st_notes[idx + 1], "notations")
                        nxt_orn = nxt_not.find("ornaments")
                        if nxt_orn is None:
                            nxt_orn = ET.SubElement(nxt_not, "ornaments")
                        target_stop_orn = nxt_orn
                    ET.SubElement(target_stop_orn, "wavy-line", type="stop", number=str(wavy_num))
                    changed = True

    return ET.tostring(root, encoding="unicode") if changed else xml_data


def _smart_verovio_transpose(xml_str, steps):
    clamped = max(-12, min(12, steps))
    if clamped == 0:
        return "P1"
    try:
        m_f = re.search(r"<fifths>\s*(-?\d+)\s*</fifths>", xml_str)
        if m_f:
            orig_f = int(m_f.group(1))
            # Ακριβής μεταβολή πέμπτων για το διάστημα SEMITONE_TO_INTERVAL
            interval_fifths = {
                0: 0, 1: -5, 2: 2, 3: -3, 4: 4, 5: -1, 6: 6, 7: 1, 8: -4, 9: 3, 10: -2, 11: 5, 12: 0,
                -1: 5, -2: -2, -3: 3, -4: -4, -5: 1, -6: -6, -7: -1, -8: 4, -9: -3, -10: 2, -11: -5, -12: 0
            }
            new_f = orig_f + interval_fifths.get(clamped, 0)
            # Αν ξεπερνάει τις 7 υφέσεις ή 7 διέσεις, δίνουμε εναρμόνια τονικότητα εντός [-6, +6]
            if new_f < -7 or new_f > 7:
                while new_f < -6: new_f += 12
                while new_f > 6: new_f -= 12
                m_m = re.search(r"<mode>\s*(\w+)\s*</mode>", xml_str)
                mode = m_m.group(1).lower() if m_m else "major"
                maj_map = {-6:"Gb", -5:"Db", -4:"Ab", -3:"Eb", -2:"Bb", -1:"F", 0:"C", 1:"G", 2:"D", 3:"A", 4:"E", 5:"B", 6:"F#"}
                min_map = {-6:"Ebm", -5:"Bbm", -4:"Fm", -3:"Cm", -2:"Gm", -1:"Dm", 0:"Am", 1:"Em", 2:"Bm", 3:"F#m", 4:"C#m", 5:"G#m", 6:"D#m"}
                return min_map[new_f] if mode == "minor" else maj_map[new_f]
    except Exception:
        pass
    return SEMITONE_TO_INTERVAL.get(clamped, "P1")

def count_and_render_muted_midi(xml_data, transpose_steps, muted_staves=None):
    """Μετράει τα πεντάγραμμα του MusicXML και παράγει MIDI με σίγαση στα επιλεγμένα πεντάγραμμα."""
    muted = set(muted_staves or [])
    root = ET.fromstring(xml_data.encode("utf-8"))

    staff_map = []
    for p_idx, part in enumerate(root.findall("part")):
        staves_el = part.find(".//attributes/staves")
        n_staves = int(staves_el.text) if (staves_el is not None and staves_el.text.isdigit()) else 1
        for s_num in range(1, n_staves + 1):
            staff_map.append((p_idx, s_num))

    total_staves = max(1, len(staff_map))

    if muted:
        muted_pairs = {staff_map[i] for i in muted if i < len(staff_map)}
        for p_idx, part in enumerate(root.findall("part")):
            for measure in part.findall("measure"):
                for note in list(measure.findall("note")):
                    st_el = note.find("staff")
                    local_st = int(st_el.text) if (st_el is not None and st_el.text.isdigit()) else 1
                    if (p_idx, local_st) in muted_pairs:
                        if note.find("chord") is not None:
                            measure.remove(note)
                        else:
                            pitch = note.find("pitch")
                            if pitch is not None:
                                note.remove(pitch)
                            if note.find("rest") is None:
                                ET.SubElement(note, "rest")

    vrv_dir = os.path.dirname(verovio.__file__)
    tk = verovio.toolkit(False)
    tk.setResourcePath(os.path.join(vrv_dir, "data"))
    opts = {"pageWidth": 1500, "pageHeight": 2970, "scale": 40, "adjustPageHeight": True, "breaks": "auto", "font": "Bravura", "lyricTopMinMargin": 2.5}
    clamped = max(-12, min(12, transpose_steps))
    if clamped != 0:
        opts["transpose"] = _smart_verovio_transpose(xml_data, clamped)
    tk.setOptions(opts)
    tk.loadData(ET.tostring(root, encoding="unicode"))

    midi_b64 = tk.renderToMIDI()
    with open(os.path.join(tempfile.gettempdir(), "linux_songbook_score.mid"), "wb") as mf:
        mf.write(base64.b64decode(midi_b64))
    root_tmp = ET.fromstring(xml_data.encode("utf-8"))
    n_st = sum(int(p.find(".//attributes/staves").text) if (p.find(".//attributes/staves") is not None and p.find(".//attributes/staves").text.isdigit()) else 1 for p in root_tmp.findall("part"))
    n_st = max(1, n_st)
    with open(os.path.join(tempfile.gettempdir(), "linux_songbook_staves.txt"), "w") as sf:
        sf.write(str(n_st))

    return total_staves

def render_xml_score_html(filepath, transpose_steps, avail_width, font_size, loop_range=None):
    xml_data = load_musicxml_data(filepath)

    vrv_dir = os.path.dirname(verovio.__file__)
    data_dir = os.path.join(vrv_dir, "data")
    tk = verovio.toolkit(False)
    tk.setResourcePath(data_dir)

    scale = max(25, min(70, int(40 * (font_size / 18.0))))
    page_w = max(750, int((avail_width - 30) * (100.0 / scale)))

    options = {
        "pageWidth": page_w,
        "pageHeight": 2970,
        "scale": scale,
        "adjustPageHeight": True,
        "header": "auto",
        "footer": "none",
        "breaks": "auto",
        "font": "Bravura", "lyricTopMinMargin": 2.5
    }

    clamped_steps = max(-12, min(12, transpose_steps))
    if clamped_steps != 0:
        options["transpose"] = _smart_verovio_transpose(xml_data, clamped_steps)

    tk.setOptions(options)
    tk.loadData(xml_data)

    midi_b64 = tk.renderToMIDI()
    with open(os.path.join(tempfile.gettempdir(), "linux_songbook_score.mid"), "wb") as mf:
        mf.write(base64.b64decode(midi_b64))
    root_tmp = ET.fromstring(xml_data.encode("utf-8"))
    n_st = sum(int(p.find(".//attributes/staves").text) if (p.find(".//attributes/staves") is not None and p.find(".//attributes/staves").text.isdigit()) else 1 for p in root_tmp.findall("part"))
    n_st = max(1, n_st)
    with open(os.path.join(tempfile.gettempdir(), "linux_songbook_staves.txt"), "w") as sf:
        sf.write(str(n_st))

    timemap_raw = tk.renderToTimemap({"includeRests": True})
    tm_list = json.loads(timemap_raw) if isinstance(timemap_raw, str) else timemap_raw
    all_svgs = "".join(tk.renderToSVG(pn) for pn in range(1, tk.getPageCount() + 1))
    visible_ids = set(re.findall(r'id="([^"]+)"', all_svgs))

    # Αντιστοίχιση τυχόν επαναλαμβανόμενων IDs (:|) με τα ορατά IDs της 1ης φοράς
    first_pass_notes = []
    for ev in tm_list:
        on_vis = [nid for nid in ev.get("on", []) if nid in visible_ids]
        if on_vis:
            first_pass_notes.append(on_vis)

    if first_pass_notes:
        rep_idx = 0
        in_repeat = False
        for ev in tm_list:
            ons = ev.get("on", [])
            if ons and not any(nid in visible_ids for nid in ons):
                in_repeat = True
                ev["on"] = first_pass_notes[rep_idx % len(first_pass_notes)]
                rep_idx += 1
            elif ons and in_repeat:
                in_repeat = False
                # Μετά το τέλος της επανάληψης συνεχίζουμε κανονικά στα επόμενα ορατά μέτρα
                for k, f_ons in enumerate(first_pass_notes):
                    if f_ons == ons:
                        rep_idx = k + 1
                        break

    apply_midi_trills(xml_data, os.path.join(tempfile.gettempdir(), "linux_songbook_score.mid"), tm_list)
    timemap_json = json.dumps(tm_list)

    pages_html = []
    for page_num in range(1, tk.getPageCount() + 1):
        svg_str = tk.renderToSVG(page_num)
        pages_html.append(
            f"<div class='score-page' style='position:relative; background:white; margin:10px auto; padding:10px; "
            f"box-sizing:border-box; width:100%; box-shadow:0 2px 8px rgba(0,0,0,0.5);'>{svg_str}</div>"
        )

    js_interactive = f"""
    <script>
    const timemap = {timemap_json};
    let cursorEl = null, flagAEl = null, flagBEl = null, rafId = null;
    let startTime = 0, offsetMs = 0, endMs = 0, isLooping = false;
    window.currentPlayMs = 0;
    window.speedFactor = 1.0;
    window.loopSelectMode = false;
    window.loopState = {{ startMs: null, endMs: null, noteAId: null, noteBId: null }};

    function createFlagBadge(text, bgColor) {{
        let el = document.createElement('div');
        el.innerText = text;
        el.style.cssText = `position:absolute; background:${{bgColor}}; color:white; font-family:sans-serif; font-size:11px; font-weight:bold; padding:2px 5px; border-radius:4px; box-shadow:0 1px 4px rgba(0,0,0,0.4); pointer-events:none; z-index:10000; display:none;`;
        document.body.appendChild(el);
        return el;
    }}

    function placeFlagOnNote(flagEl, noteId, isEnd) {{
        let el = document.getElementById(noteId);
        if (!el) return;
        let rect = el.getBoundingClientRect();
        let staff = el.closest('.staff');
        let sRect = staff ? staff.getBoundingClientRect() : rect;
        flagEl.style.display = 'block';
        flagEl.style.left = (window.scrollX + rect.left - (isEnd ? 18 : 4)) + 'px';
        flagEl.style.top = (window.scrollY + sRect.top - 22) + 'px';
    }}


    window.clearLoopFlags = function() {{
        window.loopSelectMode = false;
        window.loopState = {{ startMs: null, endMs: null, noteAId: null, noteBId: null }};
        if (flagAEl) flagAEl.style.display = 'none';
        if (flagBEl) flagBEl.style.display = 'none';
        document.title = 'LOOP_CLEARED_' + Date.now();
    }};

    function findTimeForNoteId(noteId) {{
        let startT = null, endT = null;
        for (let i = 0; i < timemap.length; i++) {{
            if (timemap[i].on && timemap[i].on.includes(noteId)) startT = timemap[i].tstamp;
            if (timemap[i].off && timemap[i].off.includes(noteId)) {{ endT = timemap[i].tstamp; break; }}
        }}
        // Αν πατήθηκε παύση (g.rest) που δεν είναι στο timemap, βρίσκουμε τον χρόνο από τη γειτονική νότα/παύση
        if (startT === null) {{
            let targetEl = document.getElementById(noteId);
            let staffEl = targetEl ? targetEl.closest(".staff") : null;
            let measureEl = targetEl ? targetEl.closest(".measure") : null;
            if (staffEl && measureEl) {{
                // Ψάχνουμε την αμέσως επόμενη νότα στο ΙΔΙΟ πεντάγραμμο μέσα στο μέτρο
                let sameStaffItems = Array.from(staffEl.querySelectorAll("g.note, g.rest"));
                let idx = sameStaffItems.findIndex(el => el.id === noteId);
                for (let j = idx + 1; j < sameStaffItems.length; j++) {{
                    let nr = findTimeForNoteIdDirect(sameStaffItems[j].id);
                    if (nr.startT !== null) {{ startT = Math.max(0, nr.startT - 140); endT = nr.startT; break; }}
                }}
                if (startT === null) {{
                    for (let j = idx - 1; j >= 0; j--) {{
                        let pr = findTimeForNoteIdDirect(sameStaffItems[j].id);
                        if (pr.endT !== null) {{ startT = pr.endT; endT = pr.endT + 140; break; }}
                    }}
                }}
            }}
            if (startT === null && measureEl) {{
                let mNotes = Array.from(measureEl.querySelectorAll("g.note"));
                let mMin = Infinity, mMax = -Infinity;
                mNotes.forEach(n => {{
                    let r = findTimeForNoteIdDirect(n.id);
                    if (r.startT !== null && r.startT < mMin) mMin = r.startT;
                    if (r.endT !== null && r.endT > mMax) mMax = r.endT;
                }});
                if (mMin < Infinity && mMax > -Infinity) {{
                    startT = mMin;
                    endT = Math.round(mMin + (mMax - mMin) * 0.25);
                }}
            }}
        }}
        if (startT !== null && endT === null) endT = startT + 400;
        return {{ startT, endT }};
    }}
    function findTimeForNoteIdDirect(noteId) {{
        let startT = null, endT = null;
        for (let i = 0; i < timemap.length; i++) {{
            if (timemap[i].on && timemap[i].on.includes(noteId)) startT = timemap[i].tstamp;
            if (timemap[i].off && timemap[i].off.includes(noteId)) {{ endT = timemap[i].tstamp; break; }}
        }}
        return {{ startT, endT }};
    }}

    function initInteractive() {{
        if (!flagAEl) flagAEl = createFlagBadge('🚩 A', '#2E7D32');
        if (!flagBEl) flagBEl = createFlagBadge('🏁 B', '#E65100');
        document.querySelectorAll('g.note, g.rest').forEach(noteEl => {{
            noteEl.style.cursor = 'pointer';
            noteEl.onclick = (e) => {{
                e.stopPropagation();
                let nid = noteEl.id;
                let tInfo = findTimeForNoteId(nid);
                if (tInfo.startT === null) return;
                if (!window.loopSelectMode) {{
                    // Απλό κλικ: τοποθετεί τον κέρσορα στη νότα/παύση και ξεκινάει το Play από εκεί!
                    ensureCursor();
                    let rect = noteEl.getBoundingClientRect();
                    let curStaff = noteEl.closest('.staff');
                    let topY = rect.top, botY = rect.bottom;
                    if (curStaff) {{
                        let cRect = curStaff.getBoundingClientRect();
                        topY = cRect.top; botY = cRect.bottom;
                        (curStaff.closest('.system') || curStaff.parentElement).querySelectorAll('.staff').forEach(st => {{
                            let r = st.getBoundingClientRect();
                            if (r.height > 0) {{
                                if (r.top < topY) topY = r.top;
                                if (r.bottom > botY) botY = r.bottom;
                            }}
                        }});
                    }}
                    cursorEl.style.display = 'block';
                    cursorEl.style.left = (window.scrollX + rect.left) + 'px';
                    cursorEl.style.top = (window.scrollY + topY - 6) + 'px';
                    cursorEl.style.height = Math.max(40, (botY - topY) + 12) + 'px';
                    window.currentPlayMs = tInfo.startT;
                    document.title = 'SEEK_PLAY:' + Math.round(tInfo.startT) + '_' + Date.now();
                    return;
                }}
                if (window.loopState.startMs === null || (window.loopState.startMs !== null && window.loopState.endMs !== null)) {{
                    window.loopState = {{ startMs: tInfo.startT, endMs: null, noteAId: nid, noteBId: null }};
                    flagBEl.style.display = 'none';
                    placeFlagOnNote(flagAEl, nid, false);
                    document.title = 'LOOP_A:' + Math.round(tInfo.startT);
                }} else {{
                    let bEnd = tInfo.startT + 120;
                    if (bEnd <= window.loopState.startMs) {{
                        window.loopState.startMs = tInfo.startT;
                        window.loopState.noteAId = nid;
                        placeFlagOnNote(flagAEl, nid, false);
                        document.title = 'LOOP_A:' + Math.round(tInfo.startT);
                    }} else {{
                        window.loopState.endMs = bEnd;
                        window.loopState.noteBId = nid;
                        placeFlagOnNote(flagBEl, nid, true);
                        window.loopSelectMode = false;
                        document.title = 'LOOP_AB:' + Math.round(window.loopState.startMs) + ':' + Math.round(bEnd);
                    }}
                }}
            }};
        }});
    }}

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initInteractive);
    else initInteractive();

    
    // Προσθήκη κυματιστής επέκτασης (tr~~~~) δίπλα σε κάθε σύμβολο τρίλου
    document.querySelectorAll("g.trill").forEach(trEl => {{
        if (trEl.dataset.wavyDone) return;
        trEl.dataset.wavyDone = "1";
        let bbox = trEl.getBBox();
        let measureEl = trEl.closest(".measure");
        if (!measureEl || bbox.width <= 0) return;
        let mBox = measureEl.getBBox();
        let maxW = Math.max(0, (mBox.x + mBox.width) - (bbox.x + bbox.width) - 80);
        // Εύρεση επόμενης νότας στο ίδιο πεντάγραμμο για να σταματήσει ακριβώς εκεί το tr~~~~
        let notes = Array.from(measureEl.querySelectorAll("g.note")).filter(n => !n.closest(".graceGrp"));
        let nextX = null;
        for (let n of notes) {{
            let nb = n.getBBox();
            if (nb.x > bbox.x + bbox.width * 0.6) {{
                nextX = nb.x - 40;
                break;
            }}
        }}
        let spanW = nextX !== null ? Math.min(maxW, Math.max(0, nextX - (bbox.x + bbox.width))) : Math.min(maxW, 350);
        if (spanW > 100) {{
            let startX = bbox.x + bbox.width + 25;
            let midY = bbox.y + bbox.height * 0.58;
            let step = 75;
            let amp = 32;
            let d = `M ${{startX}} ${{midY}}`;
            let cx = startX;
            let dir = -1;
            while (cx + step <= startX + spanW) {{
                d += ` Q ${{cx + step / 2}} ${{midY + dir * amp}}, ${{cx + step}} ${{midY}}`;
                cx += step;
                dir *= -1;
            }}
            let path = document.createElementNS("http://w3.org", "path");
            path.setAttribute("d", d);
            path.setAttribute("fill", "none");
            path.setAttribute("stroke", "#000000");
            path.setAttribute("stroke-width", "26");
            path.setAttribute("stroke-linecap", "round");
            trEl.appendChild(path);
        }}
    }});

    function ensureCursor() {{
        if (!cursorEl) {{
            cursorEl = document.createElement('div');
            cursorEl.style.cssText = 'position:absolute; width:3px; background:rgba(229,57,53,0.9); pointer-events:none; z-index:9999; display:none;';
            document.body.appendChild(cursorEl);
        }}
    }}

    window.startPlayCursor = function(start_ms, end_ms, loop, speed_pct = 100, resume_ms = -1) {{
        stopPlayCursor();
        ensureCursor();
        offsetMs = start_ms;
        endMs = end_ms > 0 ? end_ms : (timemap.length ? timemap[timemap.length - 1].tstamp : 0);
        isLooping = loop;
        window.speedFactor = (speed_pct || 100) / 100.0;
        let initialPos = (resume_ms >= start_ms && (endMs <= 0 || resume_ms < endMs)) ? resume_ms : start_ms;
        window.currentPlayMs = initialPos;
        startTime = performance.now() + 35 - ((initialPos - offsetMs) / window.speedFactor);
        tick();
    }};


    window.stopPlayCursor = function() {{
        if (rafId) cancelAnimationFrame(rafId);
        rafId = null;
        document.querySelectorAll('.note-playing').forEach(el => {{
            el.classList.remove('note-playing');
            el.style.fill = '';
            el.style.stroke = '';
        }});
        if (cursorEl) cursorEl.style.display = 'none';
    }};

    function tick() {{
        ensureCursor();
        let elapsed = (performance.now() - startTime) * window.speedFactor;
        if (elapsed < 0) {{ rafId = requestAnimationFrame(tick); return; }}
        let curMs = offsetMs + elapsed;
        if (endMs > offsetMs && curMs >= endMs) {{
            if (isLooping) {{
                startTime = performance.now();
                curMs = offsetMs;
            }} else {{
                stopPlayCursor();
                return;
            }}
        }}
        window.currentPlayMs = curMs;

        let active = null;
        for (let i = 0; i < timemap.length; i++) {{
            if (timemap[i].tstamp <= curMs && timemap[i].on && timemap[i].on.length > 0) active = timemap[i];
            else if (timemap[i].tstamp > curMs) break;
        }}
        if (active && active.on && active.on.length > 0) {{
            document.querySelectorAll('.note-playing').forEach(el => {{
                el.classList.remove('note-playing');
                el.style.fill = '';
                el.style.stroke = '';
            }});
            let firstRect = null;
            let firstEl = null;
            active.on.forEach(id => {{
                let el = document.getElementById(id) || document.getElementById(id.replace(/[-_]\d+$/, ""));
                if (el) {{
                    el.classList.add('note-playing');
                    el.style.fill = '#E53935';
                    el.style.stroke = '#E53935';
                    let r = el.getBoundingClientRect();
                    if (!firstRect && r.width > 0) {{ firstRect = r; firstEl = el; }}
                }}
            }});
            if (firstRect && firstEl) {{
                let curStaff = firstEl.closest('.staff');
                let topY = firstRect.top;
                let botY = firstRect.bottom;
                if (curStaff) {{
                    let cRect = curStaff.getBoundingClientRect();
                    topY = cRect.top;
                    botY = cRect.bottom;
                    // Βρίσκουμε όλα τα πεντάγραμμα της ίδιας σειράς (σύστημα) βάσει οριζόντιας επικάλυψης
                    (curStaff.closest('.system') || curStaff.parentElement).querySelectorAll('.staff').forEach(st => {{
                        let r = st.getBoundingClientRect();
                        if (r.height > 0) {{
                            if (r.top < topY) topY = r.top;
                            if (r.bottom > botY) botY = r.bottom;
                        }}
                    }});
                }}
                cursorEl.style.display = 'block';
                cursorEl.style.left = (window.scrollX + firstRect.left) + 'px';
                cursorEl.style.top = (window.scrollY + topY - 6) + 'px';
                cursorEl.style.height = Math.max(40, (botY - topY) + 12) + 'px';
                window.cursorTargetY = window.scrollY + topY;
            }}


        }}
        rafId = requestAnimationFrame(tick);
    }}
    </script>
    """

    if pages_html:
        m_c_xml = re.search(r"<creator[^>]*type=['\"]composer['\"][^>]*>([^<]+)</creator>", xml_data, flags=re.I)
        m_l_xml = re.search(r"<creator[^>]*type=['\"]lyricist['\"][^>]*>([^<]+)</creator>", xml_data, flags=re.I)
        _xml_same_author = bool(m_c_xml and m_l_xml and m_c_xml.group(1).strip().lower() == m_l_xml.group(1).strip().lower())

        def _fix_pghead(m_head):
            head_xml = m_head.group(0)
            blocks = list(re.finditer(r"<text\b[^>]*>.*?</text>", head_xml, flags=re.S))
            if not blocks:
                return head_xml
            title_b, comp_b, lyr_b = None, None, None
            for b in blocks:
                s = b.group(0)
                m_anc = re.search(r'text-anchor="([^"]+)"', s)
                anc = m_anc.group(1) if m_anc else ""
                plain = re.sub(r"<[^>]+>", "", s).strip()
                if not plain:
                    continue
                if anc == "middle":
                    title_b = b
                elif anc == "end" and comp_b is None:
                    comp_b = b
                elif anc == "end" and comp_b is not None:
                    lyr_b = b
                elif anc == "start":
                    lyr_b = b

            clean_nm = lambda x: re.sub(r"^Μουσική/Στίχοι:\s*|^Μουσική:\s*|^Στίχοι:\s*", "", re.sub(r"<[^>]+>", "", x).strip(), flags=re.I).strip()
            comp_txt = clean_nm(comp_b.group(0)) if comp_b else (m_c_xml.group(1).strip() if m_c_xml else "")
            lyr_txt = clean_nm(lyr_b.group(0)) if lyr_b else (m_l_xml.group(1).strip() if m_l_xml else "")

            out = head_xml
            if title_b:
                t_new = re.sub(r'font-size="[^"]+"', 'font-size="560px"', title_b.group(0))
                out = out.replace(title_b.group(0), t_new, 1)

            ref_b = comp_b or lyr_b
            if not ref_b and (comp_txt or lyr_txt):
                # Δημιουργία template <text> δεξιά όταν το Verovio έβγαλε μόνο τον τίτλο
                m_vb = re.search(r'viewBox="0 0 (\d+) \d+"', pages_html[0])
                rx = str(int(m_vb.group(1)) - 1200) if m_vb else "14000"
                by = 630
                def _make_new_right(txt, y_val):
                    return f'<text font-size="0px"><tspan class="rend" x="{rx}" y="{y_val}" text-anchor="end"><tspan class="text"><tspan font-size="405px">{txt}</tspan></tspan></tspan></text>'
                if (comp_txt and lyr_txt and comp_txt.lower() == lyr_txt.lower()) or (_xml_same_author and (comp_txt or lyr_txt)):
                    add_svg = _make_new_right(f"Μουσική/Στίχοι: {comp_txt or lyr_txt}", by)
                elif comp_txt and lyr_txt:
                    add_svg = _make_new_right(f"Μουσική: {comp_txt}", by) + "\n" + _make_new_right(f"Στίχοι: {lyr_txt}", by + 360)
                elif comp_txt:
                    add_svg = _make_new_right(f"Μουσική: {comp_txt}", by)
                else:
                    add_svg = _make_new_right(f"Στίχοι: {lyr_txt}", by)
                out = out.replace("</g>", add_svg + "\n</g>", 1)
                return out

            if ref_b and (comp_txt or lyr_txt):
                ref_s = ref_b.group(0)
                m_x = re.search(r'\bx="([^"]+)"', ref_s)
                m_y = re.search(r'\by="([^"]+)"', ref_s)
                rx = m_x.group(1) if m_x else "20750"
                by = int(float(m_y.group(1))) if m_y else 630

                def _make_right_text(txt, y_val):
                    s2 = re.sub(r'text-anchor="[^"]+"', 'text-anchor="end"', ref_s)
                    s2 = re.sub(r'\bx="[^"]+"', f'x="{rx}"', s2, count=1)
                    s2 = re.sub(r'\by="[^"]+"', f'y="{y_val}"', s2, count=1)
                    return re.sub(r"(<tspan\b[^>]*font-size=[^>]*>)(.*?)(</tspan>)", lambda m: m.group(1) + txt + m.group(3), s2, count=1, flags=re.S)

                if (comp_txt and lyr_txt and comp_txt.lower() == lyr_txt.lower()) or (_xml_same_author and (comp_txt or lyr_txt)):
                    rep = _make_right_text(f"Μουσική/Στίχοι: {comp_txt or lyr_txt}", by)
                elif comp_txt and lyr_txt:
                    rep = _make_right_text(f"Μουσική: {comp_txt}", by) + "\n" + _make_right_text(f"Στίχοι: {lyr_txt}", by + 360)
                elif comp_txt:
                    rep = _make_right_text(f"Μουσική: {comp_txt}", by)
                else:
                    rep = _make_right_text(f"Στίχοι: {lyr_txt}", by)

                if lyr_b and lyr_b is not ref_b:
                    out = out.replace(lyr_b.group(0), "", 1)
                out = out.replace(ref_s, rep, 1)
            return out

        pages_html[0] = re.sub(r"<g\b[^>]*class=\"pgHead\"[^>]*>.*?</g>\s*</g>", _fix_pghead, pages_html[0], count=1, flags=re.S)

    return (
        f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>"
        f"* {{ box-sizing: border-box; }} "
        f"html, body {{ background:#1E1E1E; margin:0; padding:54px 14px 6px 6px; overflow:hidden; width:100%; }} "
        f"svg {{ width:100% !important; height:auto !important; display:block; }} "
        f"g.note:hover, g.rest:hover {{ fill: #1976D2; stroke: #1976D2; }}"
        f"</style></head>"
        f"<body>{''.join(pages_html)}{js_interactive}</body></html>"
    )
