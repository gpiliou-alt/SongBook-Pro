import re

MUSICAL_SCALE = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B']
SHARP_TO_INDEX = {
    'C': 0, 'C#': 1, 'Db': 1, 'D': 2, 'D#': 3, 'Eb': 3,
    'E': 4, 'F': 5, 'F#': 6, 'Gb': 6, 'G': 7, 'G#': 8,
    'Ab': 8, 'A': 9, 'A#': 10, 'Bb': 10, 'B': 11
}

EN_TO_EU = {
    'C': 'Do', 'C#': 'Do#', 'Db': 'Reb', 'D': 'Re', 'D#': 'Re#', 'Eb': 'Mib',
    'E': 'Mi', 'F': 'Fa', 'F#': 'Fa#', 'Gb': 'Solb', 'G': 'Sol', 'G#': 'Sol#',
    'Ab': 'Lab', 'A': 'La', 'A#': 'La#', 'Bb': 'Sib', 'B': 'Si'
}

EN_TO_GR = {
    'C': 'Ντο', 'C#': 'Ντο#', 'Db': 'Ρεb', 'D': 'Ρε', 'D#': 'Ρε#', 'Eb': 'Μιb',
    'E': 'Μι', 'F': 'Φα', 'F#': 'Φα#', 'Gb': 'Σολb', 'G': 'Σολ', 'G#': 'Σολ#',
    'Ab': 'Λαb', 'A': 'Λα', 'A#': 'Λα#', 'Bb': 'Σιb', 'B': 'Σι'
}

EU_TO_EN = {
    'do': 'C', 'ντο': 'C', 're': 'D', 'ρε': 'D', 'mi': 'E', 'μι': 'E',
    'fa': 'F', 'φα': 'F', 'sol': 'G', 'σολ': 'G', 'la': 'A', 'λα': 'A',
    'si': 'B', 'σι': 'B'
}

CHORD_REGEX = re.compile(
    r'^(Do|Re|Mi|Fa|Sol|La|Si|Ντο|Ρε|Μι|Φα|Σολ|Λα|Σι|[A-G])([#b♯♭]?)(.*)$',
    re.IGNORECASE
)

META_PREFIX_REGEX = re.compile(
    r'^(Συνθέτης|Μουσική|Στίχοι|Στιχουργός|Καλλιτέχνης|Ερμηνεία|Composer|Music|Lyrics|Artist)\s*:\s*(.+)$',
    re.IGNORECASE
)

KEY_PREFIX_REGEX = re.compile(
    r'^(Κλειδί|Τόνος|Τονικότητα|Key|Scale)\s*:\s*(.+)$',
    re.IGNORECASE
)


def parse_note_token(root_str, acc_str):
    base = EU_TO_EN.get(root_str.lower(), root_str.upper())
    acc = '#' if acc_str in ('#', '♯') else ('b' if acc_str in ('b', '♭') else '')
    return base + acc


def transpose_chord(chord_str, semitones, use_eu=False):
    if '/' in chord_str:
        left, right = chord_str.split('/', 1)
        return f"{transpose_chord(left, semitones, use_eu)}/{transpose_chord(right, semitones, use_eu)}"

    match = CHORD_REGEX.match(chord_str.strip())
    if not match:
        return chord_str

    root_raw, acc_raw, suffix = match.groups()
    orig_note = parse_note_token(root_raw, acc_raw)
    if orig_note not in SHARP_TO_INDEX:
        return chord_str

    if semitones == 0:
        final_note = orig_note
    else:
        idx = (SHARP_TO_INDEX[orig_note] + semitones) % 12
        final_note = MUSICAL_SCALE[idx]

    if use_eu:
        final_note = EN_TO_EU.get(final_note, final_note)
    return f"{final_note}{suffix}"


def format_key_display(raw_key, semitones, use_eu):
    parts = [p.strip() for p in raw_key.split('/') if p.strip()]
    formatted = []

    for p in parts:
        m = CHORD_REGEX.match(p)
        if not m:
            formatted.append(p)
            continue
        orig_note = parse_note_token(m.group(1), m.group(2))
        if orig_note not in SHARP_TO_INDEX:
            formatted.append(p)
            continue

        final_note = orig_note if semitones == 0 else MUSICAL_SCALE[(SHARP_TO_INDEX[orig_note] + semitones) % 12]
        suffix = m.group(3)
        is_minor = suffix.startswith(('-', 'm', 'min')) and not suffix.startswith('maj')

        if use_eu:
            note_name = EN_TO_GR.get(final_note, final_note)
            formatted.append(f"{note_name}{'-' if is_minor else '+'}")
        else:
            formatted.append(f"{final_note}{'m' if is_minor else ''}")

    if len(formatted) == 1 and parts:
        first_part = next(iter(parts))
        m = CHORD_REGEX.match(first_part)
        if m:
            orig_note = parse_note_token(m.group(1), m.group(2))
            if orig_note in SHARP_TO_INDEX:
                idx = (SHARP_TO_INDEX[orig_note] + semitones) % 12
                suffix = m.group(3)
                is_minor = suffix.startswith(('-', 'm', 'min')) and not suffix.startswith('maj')
                rel_idx = (idx + 3) % 12 if is_minor else (idx - 3) % 12
                rel_root = MUSICAL_SCALE[rel_idx]
                if use_eu:
                    rel_name = EN_TO_GR.get(rel_root, rel_root)
                    formatted.append(f"{rel_name}{'+' if is_minor else '-'}")
                else:
                    formatted.append(f"{rel_root}{'' if is_minor else 'm'}")

    return " / ".join(formatted)


def is_chord_token(token):
    clean = token.strip('()[]')
    if not clean:
        return False
    main_part = clean.split('/').pop(0)
    m = CHORD_REGEX.match(main_part)
    if not m:
        return False
    return bool(re.match(r'^(m|min|maj|dim|aug|sus|add|M|Δ|ø|o|\+|-|[0-9])*$', m.group(3)))


def detect_auto_key(lines):
    found = []
    for line in lines:
        s = line.strip()
        if s.startswith('{') or META_PREFIX_REGEX.match(s) or KEY_PREFIX_REGEX.match(s):
            continue
        if '[' in line and ']' in line:
            found.extend(re.findall(r'\[([^\]]+)\]', line))
        else:
            tokens = s.split()
            if tokens and all(is_chord_token(t) for t in tokens):
                found.extend(t.strip('()[]') for t in tokens)
    return found[-1] if found else None


def render_song_to_html(content, font_size, transpose_steps, use_eu_notation):
    lines = content.splitlines()
    html = [
        f"<div style='font-family: \"DejaVu Sans Mono\", \"Courier New\", monospace; "
        f"font-size: {font_size}px; line-height: 1.45; padding: 20px; max-width: 820px; margin: 0 auto;'>"
    ]
    chord_color = "#4FC3F7"
    has_key = any(
        KEY_PREFIX_REGEX.match(l.strip()) or re.match(r'^\{\s*(key|κλειδί|τόνος|τονικότητα)\s*:', l.strip(), re.I)
        for l in lines
    )

    if not has_key:
        auto_c = detect_auto_key(lines)
        if auto_c:
            k_disp = format_key_display(auto_c, transpose_steps, use_eu_notation)
            html.append(f"<div style='color:#FFD54F; font-size:0.95em; font-weight:bold; margin-bottom:8px;'>🎹 Κλειδί: {k_disp}</div>")

    for line in lines:
        st = line.strip()
        if st.startswith('{') and st.endswith('}'):
            directive = st[1:-1]
            if ':' in directive:
                key, val = directive.split(':', 1)
                k, v = key.strip().lower(), val.strip()
                if k in ('t', 'title', 'τίτλος'):
                    html.append(f"<h2 style='color:#FFB74D; margin-bottom:4px;'>{v}</h2>")
                elif k in ('composer', 'music', 'συνθέτης', 'μουσική'):
                    html.append(f"<div style='color:#81C784; font-size:0.9em; font-weight:bold; margin-bottom:2px;'>🎼 Συνθέτης: {v}</div>")
                elif k in ('lyricist', 'lyrics', 'στιχουργός', 'στίχοι'):
                    html.append(f"<div style='color:#B0BEC5; font-size:0.85em; margin-bottom:2px;'>✍️ Στίχοι: {v}</div>")
                elif k in ('key', 'κλειδί', 'τόνος', 'τονικότητα'):
                    k_disp = format_key_display(v, transpose_steps, use_eu_notation)
                    html.append(f"<div style='color:#FFD54F; font-size:0.95em; font-weight:bold; margin-bottom:6px;'>🎹 Κλειδί: {k_disp}</div>")
                elif k in ('st', 'subtitle', 'artist', 'καλλιτέχνης'):
                    html.append(f"<h4 style='color:#AAAAAA; margin-top:2px; margin-bottom:8px;'>🎤 {v}</h4>")
            continue

        k_match = KEY_PREFIX_REGEX.match(st)
        if k_match:
            k_disp = format_key_display(k_match.group(2).strip(), transpose_steps, use_eu_notation)
            html.append(f"<div style='color:#FFD54F; font-size:0.95em; font-weight:bold; margin-bottom:6px;'>🎹 Κλειδί: {k_disp}</div>")
            continue

        m_match = META_PREFIX_REGEX.match(st)
        if m_match:
            lbl, val = m_match.groups()
            html.append(f"<div style='color:#81C784; font-size:0.9em; font-weight:bold; margin-bottom:4px;'>🎼 {lbl.capitalize()}: <span style='color:#E0E0E0; font-weight:normal;'>{val.strip()}</span></div>")
            continue

        if '[' in line and ']' in line:
            c_line, l_line = "", ""
            for part in re.split(r'(\[[^\]]+\])', line):
                if part.startswith('[') and part.endswith(']'):
                    tc = transpose_chord(part[1:-1], transpose_steps, use_eu_notation)
                    diff = len(l_line) - len(c_line)
                    if diff > 0:
                        c_line += " " * diff
                    c_line += tc + " "
                else:
                    l_line += part
            html.append(f"<div style='color:{chord_color}; font-weight:bold; margin-top:8px;'>{c_line.replace(' ', '&nbsp;')}</div><div style='color:#F5F5F5;'>{l_line.replace(' ', '&nbsp;')}</div>")
        else:
            tokens = st.split()
            if tokens and all(is_chord_token(t) for t in tokens):
                t_line = re.sub(r'\S+', lambda m: transpose_chord(m.group(0), transpose_steps, use_eu_notation), line)
                html.append(f"<div style='color:{chord_color}; font-weight:bold; margin-top:8px;'>{t_line.replace(' ', '&nbsp;')}</div>")
            else:
                safe = line.replace(" ", "&nbsp;") if st else "<br>"
                html.append(f"<div style='color:#F5F5F5;'>{safe}</div>")

    html.append("</div>")
    return "".join(html)

