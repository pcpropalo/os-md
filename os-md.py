#!/usr/bin/env python3
# os-md.py - markdown editor with live preview v26.12-alpha.
# https://github.com/pcpropalo/os-md
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 pcpropalo
# Developed with AI tools
# deps: python-gobject gtk3 gtksourceview4
# Usage: ./os-md.py [FILE.md ...] | render FILE.md


import fcntl
import html
import json
import math
import os
import re
import socket
import sys
import time
import unicodedata

try:
    import gi
    gi.require_version('Gtk', '3.0')
    gi.require_version('GtkSource', '4')
    gi.require_version('GdkPixbuf', '2.0')
    from gi.repository import Gtk, Gdk, GLib, Pango, GtkSource, GdkPixbuf
    GTK_OK = True
    GTK_ERR = ''
except Exception as exc:
    GTK_OK = False
    GTK_ERR = str(exc)

    class _NoGtkMeta(type):
        def __getattr__(cls, name):
            return _NoGtk

    class _NoGtk(metaclass=_NoGtkMeta):
        """Stub: allows importing the module without GTK (CLI mode)."""

        def __init__(self, *_a, **_k):
            raise OSError('GTK 3 is unavailable')

        def __getattr__(self, name):
            return _NoGtk

    Gtk = Gdk = GLib = Pango = GtkSource = GdkPixbuf = _NoGtk

try:
    gi.require_version('GLibUnix', '2.0')  # otherwise PyGIWarning on stderr
except Exception:
    pass

APP = 'os-md'
CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), f'{APP}_config.json')

# ---------------- tunable parameters ----------------

ACCENT_COLOR = '#E5A50A'      # accent color: tag highlighting and search matches
BUTTON_SIZE_PX = 30           # base toolbar button size, px
SPLIT_FRAC = 0.50             # editor share of window width at startup
SPLIT_FRAC_MIN = 0.20         # allowed minimum editor share in Gtk.Paned
SPLIT_FRAC_MAX = 0.80         # allowed maximum editor share

RENDER_DEBOUNCE_MS = 150      # minimum delay before preview redraw, ms
RENDER_DEBOUNCE_MAX_MS = 1000 # ceiling for adaptive delay, ms
FONT_SIZE_DEFAULT = 14        # default editor font size, pt
FONT_SIZE_MIN = 8             # minimum editor font size, pt
FONT_SIZE_MAX = 32            # maximum editor font size, pt

PREVIEW_MARGIN_PX = 16        # preview side margins, px
PREVIEW_TOP_PX = 16           # preview top and bottom margins, px
EDITOR_MARGIN_PX = 12         # editor side margins, px

SCROLL_EPS_PX = 0.5           # tolerance when matching expected scroll value, px
PREVIEW_SETTLE_MS = 60        # delay after preview redraw/resize, ms

TOUCH_DRAG_THRESHOLD = 8      # finger travel before dragging starts, px
TOUCH_TAP_MAX_MOVE = 10       # maximum travel for a tap, px
TOUCH_TAP_MAX_MS = 400        # maximum tap duration, ms
TOUCH_VELOCITY_GAP_MS = 100   # pause before release that cancels inertia, ms
TOUCH_KINETIC_MS = 16         # inertia frame period, ms
TOUCH_KINETIC_DECAY = 0.92    # velocity multiplier per inertia frame
TOUCH_KINETIC_MIN = 0.05      # velocity threshold to stop inertia, px/ms
SCROLL_WHEEL_PX = 72          # wheel/touchpad scroll step, px

# (scale, top margin, bottom margin) for h1..h6
HEADING_SPECS = ((1.9, 18, 6), (1.55, 14, 5), (1.3, 12, 4),
                 (1.15, 10, 3), (1.05, 8, 2), (1.0, 8, 2))
LIST_TAGS = 6                 # number of nesting levels with dedicated indent
LIST_STEP_PX = 26             # nested list indent step, px
BULLETS = '•◦▪'               # cycling list bullets per level
HR_CHARS = 48                 # preview horizontal rule length, chars
TAB_MIN_W = 180               # single tab width in title bar, px
TAB_LABEL_CHARS = 22          # max filename length on a tab, chars

CSS = '''
paned > separator {
    min-width: 6px;
    background-color: alpha(@theme_fg_color, 0.10);
    background-image: none;
}
#preview, #preview text {
    background-color: @theme_base_color;
    color: @theme_text_color;
}
#editor, #editor text {
    background-color: @theme_base_color;
    color: @theme_text_color;
}
#statusbar {
    padding: 3px 12px;
    border-top: 1px solid alpha(@theme_fg_color, 0.12);
    color: alpha(@theme_fg_color, 0.78);
    font-size: 0.9em;
}
#statusbar label.error {
    color: #d64545;
}
#statusbar entry {
    padding: 1px 6px;
    min-height: 0px;
}
#statusbar button {
    padding: 0px 5px;
    min-width: %(status)dpx;
    min-height: %(status)dpx;
    border-radius: 4px;
}
scrolledwindow.hidden-sb scrollbar {
    opacity: 0;
    min-width: 0;
    min-height: 0;
    padding: 0;
    margin: 0;
    border: none;
    background: none;
}
#toolbar {
    padding: 2px 4px;
    border-bottom: 1px solid alpha(@theme_fg_color, 0.12);
}
#toolbar button {
    min-width: %(btn)dpx;
    min-height: %(btn)dpx;
    padding: 0px;
    margin: 0px;
    border-radius: 6px;
    font-weight: bold;
}
#toolbar button label {
    font-family: Monospace;
    font-size: 1.05em;
}
#toolbar button.strike label {
    text-decoration-line: line-through;
}
#toolbar separator {
    min-width: 1px;
    margin: 5px 3px;
    background-color: alpha(@theme_fg_color, 0.25);
}
#tabs .tab {
    border-radius: 6px;
    background-color: transparent;
}
#tabs .tab:hover {
    background-color: alpha(@theme_fg_color, 0.10);
}
#tabs .tab.current {
    background-color: alpha(@theme_fg_color, 0.18);
}
#tabs .tab button {
    padding: 2px 4px;
    margin: 0px;
    border: none;
    border-radius: 6px;
    background-color: transparent;
    box-shadow: none;
}
#tabs .tab .ttitle {
    padding-left: 8px;
}
#tabs .tab .tclose {
    min-width: %(close)dpx;
    min-height: %(close)dpx;
    padding: 0px 2px;
    border-radius: 4px;
    font-size: 0.9em;
}
#tabs .tab .tclose:hover {
    background-color: alpha(@theme_fg_color, 0.22);
}
.tabnav {
    min-width: %(nav)dpx;
    min-height: %(nav)dpx;
    padding: 0px;
    border-radius: 6px;
}
#plusbtn {
    min-width: %(plus)dpx;
    min-height: %(plus)dpx;
    padding: 0px;
    border-radius: 8px;
    border: 1px solid alpha(@theme_fg_color, 0.25);
    background-color: alpha(@theme_fg_color, 0.08);
    font-weight: bold;
}
#plusbtn:hover {
    background-color: alpha(@theme_fg_color, 0.16);
}
#plusbtn:active {
    background-color: alpha(@theme_fg_color, 0.24);
}
menu#menuwin, #menuwin {
    background-color: #2C2C2C;
    border-radius: 8px;
    border: 1px solid #dbdbdb;
    padding: 4px 0px;
}
#menuwin label {
    color: #dbdbdb;
}
#menuwin .hint {
    opacity: 0.62;
}
#menuwin .state {
    opacity: 0.62;
}
#menuwin separator {
    background-color: rgba(219, 219, 219, 0.25);
    margin: 4px 8px;
    min-height: 1px;
    border: none;
}
#menuwin menuitem {
    background-color: transparent;
    color: #dbdbdb;
    border-radius: 5px;
    padding: 4px 12px;
    margin: 0px 8px;
}
#menuwin menuitem:hover {
    background-color: rgba(219, 219, 219, 0.15);
    color: #2C2C2C;
}
#menuwin menuitem:disabled {
    color: rgba(219, 219, 219, 0.45);
    background-color: transparent;
}
#menuwin button {
    background-color: transparent;
    border: none;
    border-radius: 5px;
    color: #dbdbdb;
    padding: 4px 12px;
    box-shadow: none;
}
#menuwin button:hover {
    background-color: rgba(219, 219, 219, 0.15);
    color: #2C2C2C;
}
#menuwin button:hover label {
    color: #2C2C2C;
}
#menuwin button:disabled {
    color: rgba(219, 219, 219, 0.45);
    background-color: transparent;
}
''' % {
    'btn': BUTTON_SIZE_PX,
    'plus': BUTTON_SIZE_PX + 2,
    'nav': max(16, BUTTON_SIZE_PX - 2),
    'close': max(16, BUTTON_SIZE_PX - 8),
    'status': max(16, BUTTON_SIZE_PX - 8),
}

# ---------------- configuration ----------------

class Config:
    def __init__(self):
        self.win_w = 0
        self.win_h = 0
        self.split_frac = SPLIT_FRAC
        self.font_size = FONT_SIZE_DEFAULT
        self.last_dir = ''
        self.line_numbers = False

    def load(self):
        try:
            with open(CONFIG_PATH, encoding='utf-8') as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        for key in ('win_w', 'win_h'):
            value = data.get(key)
            if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                setattr(self, key, value)
        value = data.get('split_frac')
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            self.split_frac = min(SPLIT_FRAC_MAX, max(SPLIT_FRAC_MIN, float(value)))
        value = data.get('font_size')
        if isinstance(value, int) and not isinstance(value, bool):
            self.font_size = min(FONT_SIZE_MAX, max(FONT_SIZE_MIN, value))
        if isinstance(data.get('last_dir'), str):
            self.last_dir = data['last_dir']
        if isinstance(data.get('line_numbers'), bool):
            self.line_numbers = data['line_numbers']

    def save(self):
        data = {
            'win_w': self.win_w,
            'win_h': self.win_h,
            'split_frac': round(self.split_frac, 4),
            'font_size': self.font_size,
            'last_dir': self.last_dir,
            'line_numbers': self.line_numbers,
        }
        tmp = f'{CONFIG_PATH}.tmp'
        try:
            with open(tmp, 'w', encoding='utf-8') as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
            os.replace(tmp, CONFIG_PATH)
        except OSError:
            pass


# ---------------- markdown parser ----------------

PUNCT = '!"#$%&\'()*+,-./:;<=>?@[\\]^_`{|}~'

FENCE_RE = re.compile(r'^ {0,3}(`{3,}|~{3,})[ \t]*(.*)$')
ATX_RE = re.compile(r'^ {0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*$')
HR_RE = re.compile(r'^ {0,3}(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$')
QUOTE_RE = re.compile(r'^ {0,3}> ?(.*)$')
SETEXT_RE = re.compile(r'^ {0,3}(=+|-+)[ \t]*$')
BULLET_RE = re.compile(r'^( *)([-*+])( +)(.*)$')
ORDERED_RE = re.compile(r'^( *)(\d{1,9})([.)])( +)(.*)$')
TASK_RE = re.compile(r'^\[([ xX])\][ \t]+(.*)$')
REF_RE = re.compile(r'^ {0,3}\[([^\]]+)\]:[ \t]*(?:<([^>]+)>|(\S+))'
                    r'(?:[ \t]+(?:"([^"]*)"|\'([^\']*)\'|\(([^)]*)\)))?[ \t]*$')
TABLE_SEP_RE = re.compile(r'^ {0,3}\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$')
AUTOLINK_RE = re.compile(r'<([A-Za-z][A-Za-z0-9+.-]{1,31}:[^\s<>]*|[^\s<>@]+@[^\s<>@]+\.[^\s<>@]+)>')
URL_RE = re.compile(r'(?:https?://|www\.)[^\s<>]+', re.IGNORECASE)
ENTITY_RE = re.compile(r'&(?:[A-Za-z][A-Za-z0-9]{1,31}|#\d{1,7}|#[xX][0-9A-Fa-f]{1,6});')
SCHEME_RE = re.compile(r'^[A-Za-z][A-Za-z0-9+.-]{1,31}:')
HTML_TAG_RE = re.compile(r'<(/?)([A-Za-z][A-Za-z0-9]*)((?:\s+[^<>]*?)?)\s*(/?)>')
HTML_ATTR_RE = re.compile(r'([A-Za-z-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))')
HTML_HR_RE = re.compile(r'^ {0,3}<hr(?:\s[^<>]*)?/?>\s*$', re.I)
HTML_H_RE = re.compile(r'^ {0,3}<h([1-6])(?:\s[^<>]*)?>(.*?)</h\1>\s*$', re.I)
PRE_OPEN_RE = re.compile(r'^ {0,3}<pre(?:\s[^<>]*)?>', re.I)
HTML_WRAP = {'b': 'strong', 'strong': 'strong', 'i': 'em', 'em': 'em',
             'u': 'u', 'ins': 'u', 's': 'strike', 'del': 'strike', 'strike': 'strike',
             'code': 'code', 'tt': 'code', 'kbd': 'code', 'mark': 'mark',
             'sub': 'sub', 'sup': 'sup'}
HTML_BLOCK = {'p', 'div', 'section', 'article', 'header', 'footer', 'nav', 'main',
              'aside', 'details', 'summary', 'ul', 'ol', 'li', 'dl', 'dt', 'dd',
              'table', 'thead', 'tbody', 'tfoot', 'tr', 'th', 'td', 'caption',
              'blockquote', 'figure', 'figcaption', 'pre', 'form', 'fieldset',
              'address', 'center'}

FOOTNOTE_DEF_RE = re.compile(r'^ {0,3}\[\^([^\]]+)\]:[ \t]*(.*)$')
ABBR_DEF_RE = re.compile(r'^ {0,3}\*\[([^\]]+)\]:[ \t]*(.*)$')
CONTAINER_RE = re.compile(r'^ {0,3}(:{3,})[ \t]*(.*)$')
DEFMARK_RE = re.compile(r'^ {0,3}[:~][ \t]+(.*)$')

EMOJI = ((':laughing:', '😂'), (':wink:', '😉'), (':cry:', '😢'), (':yum:', '😋'),
         (':heart:', '❤'), (':-D', '😃'), (':-P', '😛'), (':-)', '😉'), (':-(', '😞'),
         (';-)', '😉'), (';-(', '😢'), ('8-)', '😎'), (':D', '😃'), (':P', '😛'),
         (':p', '😛'), (':)', '🙂'), (':(', '🙁'), (';)', '😉'), (';(', '😢'), ('<3', '❤'))
EMOJI = tuple(sorted(EMOJI, key=lambda pair: -len(pair[0])))
TYPO_PAIRS = (('(c)', '©'), ('(C)', '©'), ('(r)', '®'), ('(R)', '®'),
              ('(tm)', '™'), ('(TM)', '™'), ('+-', '±'))


def typograf(text):
    """Typography and emoji for plain text; leaves code spans and links untouched."""
    for src, dst in EMOJI:
        if src in text:
            text = text.replace(src, dst)
    for src, dst in TYPO_PAIRS:
        if src in text:
            text = text.replace(src, dst)
    if '...' in text:
        text = text.replace('...', '…')
    if '---' in text:
        text = text.replace('---', '—')
    if '--' in text:
        text = text.replace('--', '–')
    if '"' in text:
        text = re.sub(r'"([^"]+)"', '“\\1”', text)
    if "'" in text:
        text = re.sub(r"(?<!\w)'([^']+)'(?!\w)", '‘\\1’', text)
    return text


def indent_of(line):
    return len(line) - len(line.lstrip(' '))


def norm_label(text):
    return re.sub(r'\s+', ' ', text.strip()).lower()


def html_attr(attrs, name):
    for m in HTML_ATTR_RE.finditer(attrs or ''):
        if m.group(1).lower() == name:
            return m.group(2) or m.group(3) or m.group(4) or ''
    return ''


def list_marker(line):
    """(indent, kind, delimiter, content column, text, number) or None."""
    m = BULLET_RE.match(line)
    if m:
        indent, mark, space, rest = m.groups()
        return (len(indent), 'bullet', mark, len(indent) + 1 + min(len(space), 4), rest, 1)
    m = ORDERED_RE.match(line)
    if m:
        indent, num, delim, space, rest = m.groups()
        col = len(indent) + len(num) + 1 + min(len(space), 4)
        if len(space) > 4:
            rest = ' ' * (len(space) - 4) + rest
        return (len(indent), 'ordered', delim, col, rest, int(num))
    return None


def split_row(line):
    """Table cells: split on | outside code spans; \\| stays escaped."""
    s = line.strip()
    if s.startswith('|'):
        s = s[1:]
    if s.endswith('|') and not s.endswith('\\|'):
        s = s[:-1]
    cells, buf, i, n = [], [], 0, len(s)
    while i < n:
        c = s[i]
        if c == '\\' and i + 1 < n:
            buf.append(s[i:i + 2])
            i += 2
        elif c == '`':
            j = i
            while j < n and s[j] == '`':
                j += 1
            run = s[i:j]
            k = s.find(run, j)
            if k >= 0:
                buf.append(s[i:k + len(run)])
                i = k + len(run)
            else:
                buf.append(run)
                i = j
        elif c == '|':
            cells.append(''.join(buf).strip())
            buf = []
            i += 1
        else:
            buf.append(c)
            i += 1
    cells.append(''.join(buf).strip())
    return cells


def is_table_sep(sep, header):
    if '|' not in header or not TABLE_SEP_RE.match(sep):
        return False
    head = split_row(header)
    dashes = split_row(sep)
    if len(head) != len(dashes):
        return False
    return all(re.match(r'^:?-+:?$', cell) for cell in dashes)


def collect_refs(lines):
    """Link [id]: url and footnote labels [^id]: — collected before block parsing, outside code.

    Footnote labels are registered upfront: definitions may come after references.
    """
    refs = {}
    fence = ''
    for line in lines:
        m = FENCE_RE.match(line)
        if fence:
            if re.match(r'^ {0,3}' + re.escape(fence[0]) + '{%d,}[ \t]*$' % len(fence), line):
                fence = ''
            continue
        if m:
            fence = m.group(1)
            continue
        m = REF_RE.match(line)
        if m and not m.group(1).startswith('^'):
            url = m.group(2) or m.group(3)
            refs.setdefault(norm_label(m.group(1)), url)
            continue
        m = FOOTNOTE_DEF_RE.match(line)
        if m:
            refs.setdefault('_foot', {}).setdefault(norm_label(m.group(1)), '')
    return refs


def parse_blocks(items, refs):
    """List of (line number, text) → blocks; recurses for quotes and lists."""
    blocks = []
    i = 0
    n = len(items)
    while i < n:
        src, line = items[i]
        if not line.strip():
            i += 1
            continue
        if line.lstrip().startswith('<!--'):
            while i < n:
                done = '-->' in items[i][1]
                i += 1
                if done:
                    break
            continue
        m = FOOTNOTE_DEF_RE.match(line)
        if m:
            foots = refs.setdefault('_foot', {})
            label = norm_label(m.group(1))
            body = [m.group(2)] if m.group(2) else []
            last = src
            i += 1
            while i < n:
                s, l = items[i]
                if not l.strip():
                    j = i + 1
                    while j < n and not items[j][1].strip():
                        j += 1
                    if j < n and indent_of(items[j][1]) >= 4:
                        body.append('')
                        i += 1
                        continue
                    break
                if indent_of(l) >= 4:
                    body.append(l[4:])
                    last = s
                    i += 1
                    continue
                if FENCE_RE.match(l) or ATX_RE.match(l) or HR_RE.match(l) or QUOTE_RE.match(l) \
                        or list_marker(l) or REF_RE.match(l) or FOOTNOTE_DEF_RE.match(l):
                    break
                body.append(l)      # lazy continuation of the definition
                last = s
                i += 1
            foots[label] = '\n'.join(body).strip('\n')
            continue
        m = ABBR_DEF_RE.match(line)
        if m:
            refs.setdefault('_abbr', {})[norm_label(m.group(1))] = m.group(2).strip()
            i += 1
            continue
        if REF_RE.match(line):
            i += 1
            continue
        m = PRE_OPEN_RE.match(line)
        if m:
            rest = line[m.end():]
            body, last = [], src
            low = rest.lower()
            if '</pre>' in low:
                head = rest[:low.find('</pre>')]
                if head:
                    body.append(head)
            else:
                if rest:
                    body.append(rest)
                while i + 1 < n:
                    i += 1
                    s2, l2 = items[i]
                    low = l2.lower()
                    if '</pre>' in low:
                        head = l2[:low.find('</pre>')]
                        if head:
                            body.append(head)
                        last = s2
                        break
                    body.append(l2)
                    last = s2
            pre = parse_inline('\n'.join(body), refs, keep_nl=True, md=False)
            blocks.append(('pre', pre, src, last + 1))
            i += 1
            continue
        m = FENCE_RE.match(line)
        if m:
            fence, info = m.group(1), m.group(2).strip()
            close_re = re.compile(r'^ {0,3}' + re.escape(fence[0]) + '{%d,}[ \t]*$' % len(fence))
            i += 1
            body = []
            last = src
            while i < n:
                s, l = items[i]
                last = s
                if close_re.match(l):
                    break
                body.append(l)
                i += 1
            if i < n:
                i += 1
            lang = info.split()[0] if info else ''
            blocks.append(('code', lang, '\n'.join(body), src, last + 1))
            continue
        m = CONTAINER_RE.match(line)
        if m:
            close_re = re.compile(r'^ {0,3}:{%d,}[ \t]*$' % len(m.group(1)))
            name = m.group(2).strip()
            i += 1
            inner, last = [], src
            while i < n:
                s, l = items[i]
                if close_re.match(l):
                    last = s
                    i += 1
                    break
                inner.append((s, l))
                last = s
                i += 1
            blocks.append(('container', name, parse_blocks(inner, refs), src, last + 1))
            continue
        m = ATX_RE.match(line)
        if m:
            text = re.sub(r'[ \t]+#+$', '', (m.group(2) or '').strip())
            blocks.append(('h', len(m.group(1)), parse_inline(text, refs), src, src + 1))
            i += 1
            continue
        if HR_RE.match(line) or HTML_HR_RE.match(line):
            blocks.append(('hr', src, src + 1))
            i += 1
            continue
        m = HTML_H_RE.match(line)
        if m:
            blocks.append(('h', int(m.group(1)), parse_inline(m.group(2), refs), src, src + 1))
            i += 1
            continue
        m = QUOTE_RE.match(line)
        if m:
            q_items = []
            while i < n:
                s, l = items[i]
                m = QUOTE_RE.match(l)
                if m:
                    q_items.append((s, m.group(1)))
                    i += 1
                    continue
                if not l.strip():
                    j = i + 1
                    while j < n and not items[j][1].strip():
                        j += 1
                    if j < n and QUOTE_RE.match(items[j][1]):
                        q_items.append((s, ''))
                        i += 1
                        continue
                break
            blocks.append(('quote', parse_blocks(q_items, refs), src, q_items[-1][0] + 1))
            continue
        lm = list_marker(line)
        if lm and lm[0] <= 3:
            i = parse_list(items, i, refs, blocks)
            continue
        if '|' in line and i + 1 < n and is_table_sep(items[i + 1][1], line):
            i = parse_table(items, i, refs, blocks)
            continue
        if not DEFMARK_RE.match(line) and deflist_at(items, i):
            i = parse_deflist(items, i, refs, blocks)
            continue
        if line.startswith('    ') and line.strip():
            body, last = [], src
            while i < n:
                s2, l2 = items[i]
                if l2.startswith('    ') and l2.strip():
                    body.append(l2[4:])
                    last = s2
                    i += 1
                elif not l2.strip() and i + 1 < n and items[i + 1][1].startswith('    '):
                    body.append('')
                    i += 1
                else:
                    break
            blocks.append(('code', '', '\n'.join(body), src, last + 1))
            continue
        p_lines, p_srcs, level = [], [], 0
        while i < n:
            s, l = items[i]
            if not l.strip():
                break
            if p_lines:
                m = SETEXT_RE.match(l)
                if m:
                    level = 1 if m.group(1)[0] == '=' else 2
                    p_srcs.append(s)
                    i += 1
                    break
                if FENCE_RE.match(l) or ATX_RE.match(l) or HR_RE.match(l) or QUOTE_RE.match(l):
                    break
                lm = list_marker(l)
                if lm and lm[0] <= 3 and (lm[1] == 'bullet' or lm[5] == 1):
                    break
                if '|' in l and i + 1 < n and is_table_sep(items[i + 1][1], l):
                    break
            p_lines.append(l)
            p_srcs.append(s)
            i += 1
        text = '\n'.join(p_lines)
        if level:
            text = ' '.join(x.strip() for x in p_lines)
            blocks.append(('h', level, parse_inline(text, refs), p_srcs[0], p_srcs[-1] + 1))
        else:
            blocks.append(('p', parse_inline(text, refs), p_srcs[0], p_srcs[-1] + 1))
    return blocks


def parse_list(items, i, refs, blocks):
    """Nested list; appends a block to blocks and returns the new index."""
    n = len(items)
    src0 = items[i][0]
    first = list_marker(items[i][1])
    ind0, kind, delim0 = first[0], first[1], first[2]
    start = first[5] if kind == 'ordered' else 1
    entries = []
    last_src = src0
    while i < n:
        s, l = items[i]
        lm = list_marker(l)
        if not lm or lm[0] != ind0 or lm[1] != kind or lm[2] != delim0:
            break
        col, content, task = lm[3], lm[4], None
        if kind == 'bullet':
            tm = TASK_RE.match(content)
            if tm:
                task = 'x' if tm.group(1) in 'xX' else ' '
                content = tm.group(2)
        item_items = [(s, content)]
        last_src = s
        i += 1
        while i < n:
            s2, l2 = items[i]
            if not l2.strip():
                j = i
                while j < n and not items[j][1].strip():
                    j += 1
                if j < n and indent_of(items[j][1]) >= col:
                    item_items.extend((items[k][0], '') for k in range(i, j))
                    i = j
                    continue
                break
            if indent_of(l2) >= col:
                item_items.append((s2, l2[col:]))
                last_src = s2
                i += 1
                continue
            lm2 = list_marker(l2)
            if lm2 and lm2[0] == ind0 and lm2[1] == kind and lm2[2] == delim0:
                break
            if lm2 or FENCE_RE.match(l2) or ATX_RE.match(l2) or QUOTE_RE.match(l2) \
                    or HR_RE.match(l2) or SETEXT_RE.match(l2):
                break
            item_items.append((s2, l2))  # lazy continuation of the item paragraph
            last_src = s2
            i += 1
        entries.append((parse_blocks(item_items, refs), task))
    blocks.append(('list', kind == 'ordered', start, entries, src0, last_src + 1))
    return i


def deflist_at(items, i):
    j = i + 1
    n = len(items)
    while j < n and not items[j][1].strip():
        j += 1
    return j < n and bool(DEFMARK_RE.match(items[j][1]))


def join_def(body):
    parts, cur = [], []
    for piece in body:
        if piece == '':
            parts.append(' '.join(cur))
            cur = []
        else:
            cur.append(piece)
    parts.append(' '.join(cur))
    return '\n'.join(part for part in parts if part)


def parse_deflist(items, i, refs, blocks):
    n = len(items)
    src0, last = items[i][0], items[i][0]
    entries = []
    while i < n:
        s, l = items[i]
        if not l.strip():
            i += 1
            continue
        if DEFMARK_RE.match(l) or not deflist_at(items, i):
            break
        term = l.strip()
        i += 1
        while i < n and not items[i][1].strip():
            i += 1
        defs = []
        while i < n:
            s2, l2 = items[i]
            dm = DEFMARK_RE.match(l2)
            if not dm:
                break
            body, dlast = [dm.group(1)], s2
            i += 1
            while i < n:
                s3, l3 = items[i]
                if not l3.strip():
                    j = i + 1
                    while j < n and not items[j][1].strip():
                        j += 1
                    if j < n and (indent_of(items[j][1]) >= 2
                                  or DEFMARK_RE.match(items[j][1])):
                        body.append('')
                        i += 1
                        continue
                    break
                if DEFMARK_RE.match(l3) or FENCE_RE.match(l3) or ATX_RE.match(l3) \
                        or HR_RE.match(l3) or QUOTE_RE.match(l3) or SETEXT_RE.match(l3):
                    break
                lm = list_marker(l3)
                if lm and lm[0] <= 3:
                    break
                body.append(l3.strip())
                dlast = s3
                i += 1
            defs.append(join_def(body))
            last = dlast
        if not defs:
            break
        entries.append((parse_inline(term, refs), [parse_inline(d, refs) for d in defs]))
    if entries:
        blocks.append(('dl', entries, src0, last + 1))
    return i


def parse_table(items, i, refs, blocks):
    n = len(items)
    src0, last = items[i][0], items[i + 1][0]
    header = [parse_inline(cell, refs) for cell in split_row(items[i][1])]
    aligns = []
    for cell in split_row(items[i + 1][1]):
        left, right = cell.startswith(':'), cell.endswith(':')
        aligns.append('center' if left and right else 'right' if right else 'left')
    i += 2
    rows = []
    while i < n:
        s, l = items[i]
        if not l.strip() or '|' not in l:
            break
        if FENCE_RE.match(l) or ATX_RE.match(l) or QUOTE_RE.match(l) or HR_RE.match(l):
            break
        cells = split_row(l)
        cells = (cells + [''] * len(header))[:len(header)]
        rows.append([parse_inline(cell, refs) for cell in cells])
        last = s
        i += 1
    blocks.append(('table', aligns, header, rows, src0, last + 1))
    return i


def parse_document(text):
    """Text → (blocks, refs); blocks carry source line ranges."""
    lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    refs = collect_refs(lines)
    items = list(enumerate(lines))
    blocks = []
    if lines and lines[0].strip() == '---':
        end = next((j for j in range(1, len(lines)) if lines[j].strip() in ('---', '...')), None)
        body = next((l for l in lines[1:end] if l.strip()), '') if end is not None else ''
        if end is not None and re.match(r'^[A-Za-z_][\w.-]*:(?:[ \t]|$)', body):
            blocks.append(('front', '\n'.join(lines[1:end]), 0, end + 1))
            items = items[end + 1:]
    blocks.extend(parse_blocks(items, refs))
    order = refs.get('_forder') or []
    if order:
        foots = refs['_foot']
        clean = {k: v for k, v in refs.items() if not k.startswith('_')}
        entries = [(pos, parse_inline(foots[label], clean))
                   for pos, label in enumerate(order, 1)]
        blocks.append(('footnotes', entries, max(0, len(lines) - 1), len(lines)))
    return blocks, refs


def is_space(ch):
    return not ch or ch.isspace()


def is_punct(ch):
    return bool(ch) and (ch in PUNCT or unicodedata.category(ch)[0] in 'PS')


def delim_flags(text, start, end, ch):
    prev = text[start - 1] if start > 0 else ''
    nxt = text[end] if end < len(text) else ''
    ws_prev, ws_next = is_space(prev), is_space(nxt)
    punct_prev, punct_next = is_punct(prev), is_punct(nxt)
    left = not ws_next and (not punct_next or ws_prev or punct_prev)
    right = not ws_prev and (not punct_prev or ws_next or punct_next)
    if ch == '_':
        return left and (not right or punct_prev), right and (not left or punct_next)
    return left, right


def process_emphasis(nodes):
    """Resolves * / _ / ~~ via a delimiter stack directly in the node list."""
    i = 0
    while i < len(nodes):
        node = nodes[i]
        if node[0] != 'delim' or node[2] <= 0 or not node[4]:
            i += 1
            continue
        ch, orig = node[1], node[5]
        while node[2] > 0:
            oi = None
            for j in range(i - 1, -1, -1):
                op = nodes[j]
                if op[0] != 'delim' or op[1] != ch or op[2] <= 0 or not op[3]:
                    continue
                if ch == '~' and (op[2] < 2 or node[2] < 2):
                    continue
                # rule of three: odd length combinations do not pair
                if ch != '~' and (op[4] or node[3]) and (op[5] + orig) % 3 == 0 \
                        and not (op[5] % 3 == 0 and orig % 3 == 0):
                    continue
                oi = j
                break
            if oi is None:
                break
            op = nodes[oi]
            use = 2 if (ch == '~' or (op[2] >= 2 and node[2] >= 2)) else 1
            tag = 'strike' if ch == '~' else ('strong' if use == 2 else 'em')
            nodes[oi + 1:i] = [['node', tag, nodes[oi + 1:i]]]
            i = oi + 2
            op[2] -= use
            node[2] -= use
            if op[2] == 0:
                nodes.pop(oi)
                i -= 1
            if node[2] == 0:
                break
        if node[2] == 0:
            nodes.pop(i)
        else:
            i += 1
    return nodes


def flatten_nodes(nodes, styles=()):
    out = []
    for node in nodes:
        kind = node[0]
        if kind == 'text':
            out.append((node[1], styles, node[2]))
        elif kind == 'spans':
            for text, st, href in node[1]:
                out.append((text, styles + st, href))
        elif kind == 'delim':
            out.append((node[1] * node[2], styles, ''))
        elif kind == 'node':
            out.extend(flatten_nodes(node[2], styles + (node[1],)))
    return out


def parse_dest(text, k):
    """(...) after [text] → (url, end) or None."""
    n = len(text)
    i = k + 1
    while i < n and text[i] in ' \t\n':
        i += 1
    if i < n and text[i] == '<':
        e = text.find('>', i + 1)
        if e < 0:
            return None
        dest, i = text[i + 1:e], e + 1
    else:
        start, depth = i, 0
        while i < n:
            c = text[i]
            if c == '\\' and i + 1 < n:
                i += 2
                continue
            if c == '(':
                depth += 1
            elif c == ')':
                if depth == 0:
                    break
                depth -= 1
            elif c in ' \t\n' and depth == 0:
                break
            i += 1
        dest = text[start:i]
    while i < n and text[i] in ' \t\n':
        i += 1
    if i < n and text[i] in '"\'(':
        close = ')' if text[i] == '(' else text[i]
        e = i + 1
        while e < n and text[e] != close:
            if text[e] == '\\':
                e += 1
            e += 1
        if e >= n:
            return None
        i = e + 1
        while i < n and text[i] in ' \t\n':
            i += 1
    if i < n and text[i] == ')':
        return dest, i + 1
    return None


def parse_link_at(text, i, refs, image, url, keep_nl=False):
    """[...](...) / [...][id] / [id] → (spans, end) or None; text[i] == '['."""
    n = len(text)
    depth, j = 0, i
    while j < n:
        c = text[j]
        if c == '\\' and j + 1 < n:
            j += 2
            continue
        if c == '`':
            e = j
            while e < n and text[e] == '`':
                e += 1
            k = text.find('`' * (e - j), e)
            j = k + (e - j) if k >= 0 else e
            continue
        if c == '[':
            depth += 1
        elif c == ']':
            depth -= 1
            if depth == 0:
                break
        j += 1
    if depth != 0:
        return None
    label, k = text[i + 1:j], j + 1
    dest, end = '', k
    if k < n and text[k] == '(':
        got = parse_dest(text, k)
        if got:
            dest, end = got
    if not dest and k < n and text[k] == '[':
        e = text.find(']', k + 1)
        if e > 0 and '[' not in text[k + 1:e]:
            dest = refs.get(norm_label(text[k + 1:e] or label), '')
            if dest:
                end = e + 1
    if not dest:
        dest = refs.get(norm_label(label), '')
        if dest:
            end = k
    if not dest:
        return None
    inner = parse_inline(label, refs, dest, keep_nl)
    if image:
        alt = ''.join(plain for plain, _s, _u in inner)
        return [(alt, ('img',), dest)], end
    return inner, end


def find_delim(text, delim, start):
    """Position of closing delim not part of a run of the same character."""
    ch = delim[0]
    pos = start
    n = len(text)
    while True:
        pos = text.find(delim, pos)
        if pos < 0:
            return -1
        before = text[pos - 1] if pos > 0 else ''
        after = text[pos + len(delim)] if pos + len(delim) < n else ''
        if before != ch and after != ch:
            return pos
        pos += 1


def fn_number(refs, label):
    """Footnote number by label; numbered by order of appearance in the text."""
    nums = refs.setdefault('_fnum', {})
    if label not in nums:
        order = refs.setdefault('_forder', [])
        order.append(label)
        nums[label] = len(order)
    return nums[label]


def parse_inline(text, refs, url='', keep_nl=False, md=True):
    """String → list of fragments (text, styles, url)."""
    tokens, buf = [], []
    i, n = 0, len(text)

    def flush():
        if buf:
            text = ''.join(buf)
            if '&' in text:
                text = html.unescape(text)
            tokens.append(['text', typograf(text) if md else text, url])
            buf.clear()

    while i < n:
        c = text[i]
        if md and c == '\\' and i + 1 < n:
            nxt = text[i + 1]
            if nxt in PUNCT:
                buf.append(nxt)
                i += 2
                continue
            if nxt == '\n':
                buf.append('\n')
                i += 2
                continue
        if md and c == '`':
            j = i
            while j < n and text[j] == '`':
                j += 1
            run, k, close = j - i, j, -1
            while k < n:
                if text[k] == '`':
                    e = k
                    while e < n and text[e] == '`':
                        e += 1
                    if e - k == run:
                        close = k
                        break
                    k = e
                else:
                    k += 1
            if close >= 0:
                code = text[j:close].replace('\n', ' ')
                if len(code) > 2 and code[0] == ' ' and code[-1] == ' ' and code.strip(' '):
                    code = code[1:-1]
                flush()
                tokens.append(['spans', [(code, ('code',), url)]])
                i = close + run
            else:
                buf.append(text[i:j])
                i = j
            continue
        if md and c == '!' and i + 1 < n and text[i + 1] == '[':
            got = parse_link_at(text, i + 1, refs, True, url, keep_nl)
            if got:
                flush()
                tokens.append(['spans', got[0]])
                i = got[1]
                continue
        if md and c == '[':
            if text.startswith('[^', i):
                e = text.find(']', i + 2)
                label = text[i + 2:e] if e > i + 2 else ''
                foots = refs.get('_foot')
                if foots and label and norm_label(label) in foots:
                    num = fn_number(refs, norm_label(label))
                    flush()
                    tokens.append(['spans', [(str(num), ('sup', 'fn'), '')]])
                    i = e + 1
                    continue
            got = parse_link_at(text, i, refs, False, url, keep_nl)
            if got:
                flush()
                tokens.append(['spans', got[0]])
                i = got[1]
                continue
        if c == '<':
            if text.startswith('<!--', i):
                end = text.find('-->', i + 4)
                i = n if end < 0 else end + 3
                continue
            m = AUTOLINK_RE.match(text, i)
            if m:
                inner = m.group(1)
                href = inner if SCHEME_RE.match(inner) else 'mailto:' + inner
                flush()
                tokens.append(['spans', [(inner, (), href)]])
                i = m.end()
                continue
            m = HTML_TAG_RE.match(text, i)
            if m:
                closing, tag = bool(m.group(1)), m.group(2).lower()
                attrs, selfclose = m.group(3) or '', bool(m.group(4))
                if tag == 'br' and not closing:
                    buf.append('\n')
                    i = m.end()
                    continue
                if tag in HTML_WRAP and not closing and not selfclose:
                    close = f'</{tag}>'
                    end = text.lower().find(close, m.end())
                    if end >= 0:
                        inner = parse_inline(text[m.end():end], refs, url, keep_nl, md)
                        style = HTML_WRAP[tag]
                        flush()
                        tokens.append(['spans',
                                       [(t2, (style,) + st, u2) for t2, st, u2 in inner]])
                        i = end + len(close)
                        continue
                if tag == 'a' and not closing:
                    end = text.lower().find('</a>', m.end())
                    href = html_attr(attrs, 'href')
                    if end >= 0 and href:
                        flush()
                        tokens.append(['spans', parse_inline(text[m.end():end], refs, href, keep_nl, md)])
                        i = end + 4
                        continue
                if tag == 'img' and not closing:
                    src = html_attr(attrs, 'src')
                    if src:
                        flush()
                        tokens.append(['spans', [(html_attr(attrs, 'alt'), ('img',), src)]])
                        i = m.end()
                        continue
                if tag in HTML_BLOCK:
                    while buf and buf[-1] in ' \t':
                        buf.pop()
                    if not closing:
                        if buf and buf[-1] != '\n':
                            buf.append('\n')
                    elif text[m.end():].strip() and buf and buf[-1] != '\n':
                        buf.append('\n')
                i = m.end()
                continue
        if md and c in '=+' and text.startswith(c + c, i) and (i == 0 or text[i - 1] != c):
            twice = c + c
            end = find_delim(text, twice, i + 2) if i + 2 >= n or text[i + 2] != c else -1
            if end > i + 2:
                inner = parse_inline(text[i + 2:end], refs, url, keep_nl, md)
                style = 'mark' if c == '=' else 'u'
                flush()
                tokens.append(['spans', [(t2, (style,) + st, u2) for t2, st, u2 in inner]])
                i = end + 2
                continue
        if md and c == '^':
            if i + 1 < n and text[i + 1] == '[':
                e = text.find(']', i + 2)
                if e > i + 2:
                    key = 'inline%d' % len(refs.get('_foot', {}))
                    refs.setdefault('_foot', {})[key] = text[i + 2:e]
                    num = fn_number(refs, key)
                    flush()
                    tokens.append(['spans', [(str(num), ('sup', 'fn'), '')]])
                    i = e + 1
                    continue
            end = text.find('^', i + 1)
            if end > i + 1 and not any(ch.isspace() for ch in text[i + 1:end]):
                inner = parse_inline(text[i + 1:end], refs, url, keep_nl, md)
                flush()
                tokens.append(['spans', [(t2, ('sup',) + st, u2) for t2, st, u2 in inner]])
                i = end + 1
                continue
        if md and c in 'hHwW' and (i == 0 or text[i - 1] in ' \t\n(*_~'):
            m = URL_RE.match(text, i)
            if m:
                link = m.group(0).rstrip('.,;:!?\'"')
                while link.endswith(')') and link.count(')') > link.count('('):
                    link = link[:-1]
                if link and (link.startswith('http') or '.' in link[4:]):
                    flush()
                    href = link if '://' in link else 'http://' + link
                    tokens.append(['spans', [(link, (), href)]])
                    i += len(link)
                    continue
        if md and c in '*_~':
            j = i
            while j < n and text[j] == c:
                j += 1
            run = j - i
            if c == '~' and run == 1:
                end = text.find('~', j)
                if end > j and (end + 1 >= n or text[end + 1] != '~') \
                        and text[j:end].strip() and not any(ch.isspace() for ch in text[j:end]):
                    inner = parse_inline(text[j:end], refs, url, keep_nl, md)
                    flush()
                    tokens.append(['spans', [(t2, ('sub',) + st, u2) for t2, st, u2 in inner]])
                    i = end + 1
                    continue
                buf.append('~')
                i = j
                continue
            if c == '~' and run != 2:
                buf.append(text[i:j])
                i = j
                continue
            can_open, can_close = delim_flags(text, i, j, c)
            flush()
            tokens.append(['delim', c, run, can_open, can_close, run])
            i = j
            continue
        if c == '\n':
            hard = len(buf) >= 2 and buf[-1] == ' ' and buf[-2] == ' '
            while buf and buf[-1] in ' \t':
                buf.pop()
            if hard or keep_nl:
                buf.append('\n')
            elif buf and buf[-1] != '\n':
                buf.append(' ')
            i += 1
            continue
        buf.append(c)
        i += 1
    flush()
    return flatten_nodes(process_emphasis(tokens))


# ---------------- plain text for terminal ----------------

def spans_plain(spans):
    out = []
    for text, styles, href in spans:
        if 'fn' in styles:
            out.append(f'[{text}]')
        elif 'img' in styles:
            out.append(f'[{text}]({href})')
        elif href and href != text:
            if text[:1] == '[' and text[-1:] == ']':
                out.append(f'{text}({href})')
            else:
                out.append(f'{text} <{href}>')
        else:
            out.append(text)
    return ''.join(out)


def render_plain(blocks):
    """Blocks → readable text lines for CLI render."""
    out = []
    for b in blocks:
        kind = b[0]
        if kind == 'h':
            out.append(spans_plain(b[2]))
            out.append('')
        elif kind == 'p':
            out.append(spans_plain(b[1]))
            out.append('')
        elif kind in ('code', 'front', 'pre'):
            text = b[2] if kind == 'code' else (b[1] if kind == 'front' else spans_plain(b[1]))
            out.extend('    ' + line for line in text.split('\n'))
            out.append('')
        elif kind == 'hr':
            out.append('─' * 40)
            out.append('')
        elif kind == 'quote':
            out.extend('│ ' + line for line in render_plain(b[1]) if line)
            out.append('')
        elif kind == 'list':
            ordered, start, entries = b[1], b[2], b[3]
            for idx, (item, task) in enumerate(entries):
                mark = f'{start + idx}.' if ordered else '•'
                if task == ' ':
                    mark = '☐'
                elif task == 'x':
                    mark = '☑'
                sub = [line for line in render_plain(item) if line]
                pad = ' ' * (len(mark) + 1)
                for k, line in enumerate(sub):
                    out.append(f'{mark} {line}' if k == 0 else pad + line)
            out.append('')
        elif kind == 'table':
            for row in [b[2]] + b[3]:
                out.append('  '.join(spans_plain(cell) for cell in row))
            out.append('')
        elif kind == 'dl':
            for term, defs in b[1]:
                out.append(spans_plain(term))
                for d in defs:
                    out.extend('  ' + line for line in spans_plain(d).split('\n'))
                out.append('')
        elif kind == 'container':
            if b[1]:
                out.append('│ ' + b[1])
            out.extend('│ ' + line for line in render_plain(b[2]) if line)
            out.append('')
        elif kind == 'footnotes':
            for num, spans in b[1]:
                out.append(f'[{num}] ' + spans_plain(spans))
            out.append('')
    while out and not out[-1]:
        out.pop()
    return out


# ---------------- single instance ----------------

IPC_LOCK = None      # owner's file lock, lives until process exit
IPC_WAIT_S = 10.0    # wait for the owner window when launching a group concurrently


def ipc_paths():
    """IPC socket and lock between instances: session directory or /tmp."""
    base = os.environ.get('XDG_RUNTIME_DIR') or os.environ.get('TMPDIR') or '/tmp'
    tag = f'{APP}-{os.getuid()}'
    return os.path.join(base, tag + '.sock'), os.path.join(base, tag + '.lock')


def ipc_bind():
    """Become owner of the single window; None if a window already exists.

    The flock lock is held by the process itself: if the owner dies, the kernel
    releases the lock automatically, and the orphaned socket file gets replaced on next start.
    """
    global IPC_LOCK
    sock_path, lock_path = ipc_paths()
    try:
        os.makedirs(os.path.dirname(lock_path), exist_ok=True)
        lock = open(lock_path, 'a+')
    except OSError:
        return None
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        return None
    IPC_LOCK = lock
    try:
        os.unlink(sock_path)
    except OSError:
        pass
    sock = None
    try:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.bind(sock_path)
        sock.listen(socket.SOMAXCONN)
        return sock
    except OSError:
        if sock is not None:
            sock.close()
        lock.close()
        IPC_LOCK = None
        return None


def ipc_release():
    global IPC_LOCK
    if IPC_LOCK is not None:
        IPC_LOCK.close()
        IPC_LOCK = None
        try:
            os.unlink(ipc_paths()[0])
        except OSError:
            pass


def ipc_send(files):
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.settimeout(0.5)
        sock.connect(ipc_paths()[0])
        sock.sendall(json.dumps([os.path.abspath(f) for f in files]).encode('utf-8')
                     + b'\n')
        return True
    except OSError:
        return False
    finally:
        sock.close()


def acquire_instance(files):
    """Become the single window or pass files to the running one.

    When a group of files is launched simultaneously from a file manager, one
    process becomes the window while the others pass their files to it while its
    window comes up. Returns 'sent', the owner's socket, or None.
    """
    sock = ipc_bind()
    if sock is not None:
        return sock
    deadline = time.monotonic() + IPC_WAIT_S
    while True:
        if ipc_send(files):
            return 'sent'
        sock = ipc_bind()
        if sock is not None:
            return sock
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.02)


# ---------------- files ----------------


def read_source(path):
    """(text with \\n, eol) or (None, error reason); line ending style is preserved."""
    try:
        with open(path, encoding='utf-8-sig', newline='') as fh:
            raw = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        return None, str(exc)
    eol = '\r\n' if '\r\n' in raw else '\n'
    return raw.replace('\r\n', '\n').replace('\r', '\n'), eol


def write_source(path, text, eol):
    """Atomic UTF-8 write (temp + os.replace); '' or error text."""
    data = text if eol == '\n' else text.replace('\n', eol)
    tmp = f'{path}.{APP}.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8', newline='') as fh:
            fh.write(data)
        os.replace(tmp, path)
    except OSError as exc:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return str(exc)
    return ''


# ---------------- gtk helpers ----------------

def attach_rgba_visual(widget):
    try:
        screen = widget.get_screen()
        visual = screen.get_rgba_visual()
        if visual is not None and screen.is_composited():
            widget.set_visual(visual)
            return True
    except Exception:
        pass
    return False


def accel_label(spec):
    if not spec:
        return ''
    mods = []
    key = spec
    for token, name in (('<Control>', 'Ctrl'), ('<Primary>', 'Ctrl'),
                        ('<Shift>', 'Shift'), ('<Alt>', 'Alt'),
                        ('<Super>', 'Super')):
        if token in key:
            mods.append(name)
            key = key.replace(token, '')
    key = key.strip('<>')
    if key == 'plus':
        key = '+'
    elif key == 'minus':
        key = '-'
    elif key == 'equal':
        key = '='
    if len(key) == 1:
        key = key.upper()
    return '+'.join(mods + [key])


X11_LATIN_KEYS = {24: 'q', 25: 'w', 26: 'e', 27: 'r', 28: 't', 29: 'y', 30: 'u', 31: 'i',
                  32: 'o', 33: 'p', 38: 'a', 39: 's', 40: 'd', 41: 'f', 42: 'g', 43: 'h',
                  44: 'j', 45: 'k', 46: 'l', 52: 'z', 53: 'x', 54: 'c', 55: 'v', 56: 'b',
                  57: 'n', 58: 'm'}  # X11 keycodes, independent of keyboard layout


def latin_keyval(event):
    """Latin letter of the physical key — shortcuts work in any layout."""
    code = getattr(event, 'hardware_keycode', 0)
    letter = X11_LATIN_KEYS.get(code)
    if letter:
        return getattr(Gdk, 'KEY_' + letter, event.keyval)
    return event.keyval


def apply_css():
    provider = Gtk.CssProvider()
    try:
        provider.load_from_data(CSS.encode('utf-8'))
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    except Exception:
        pass


def rgba_with_alpha(rgba, alpha):
    out = Gdk.RGBA()
    out.red, out.green, out.blue, out.alpha = rgba.red, rgba.green, rgba.blue, alpha
    return out


def theme_palette(widget):
    """GTK system theme colors: fg, bg, accent, dark."""
    sc = widget.get_style_context()

    def pick(name, fallback):
        ok, rgba = sc.lookup_color(name)
        if not ok or rgba.alpha <= 0:
            rgba = Gdk.RGBA()
            rgba.parse(fallback)
        return rgba

    fg = pick('theme_fg_color', '#202020')
    bg = pick('theme_bg_color', '#f6f5f4')
    accent = pick('theme_selected_bg_color', '#3584e4')
    lum = 0.2126 * bg.red + 0.7152 * bg.green + 0.0722 * bg.blue
    return {'fg': fg, 'bg': bg, 'accent': accent, 'dark': lum < 0.5}


def display_width(text):
    """String width in monospace cells (wide characters count as 2)."""
    width = 0
    for ch in text:
        if unicodedata.combining(ch):
            continue
        width += 2 if unicodedata.east_asian_width(ch) in 'WF' else 1
    return width


def debounce_delay(render_ms):
    """Delay before redraw, ms: at least the base value and at least 3·t."""
    return int(max(RENDER_DEBOUNCE_MS, min(RENDER_DEBOUNCE_MAX_MS, render_ms * 3)))


def link_bounds(segment, i):
    n = len(segment)
    depth, j = 0, i
    while j < n:
        c = segment[j]
        if c == '\\' and j + 1 < n:
            j += 2
            continue
        if c == '`':
            e = j
            while e < n and segment[e] == '`':
                e += 1
            k = segment.find('`' * (e - j), e)
            j = k + (e - j) if k >= 0 else e
            continue
        if c == '[':
            depth += 1
        elif c == ']':
            depth -= 1
            if depth == 0:
                return j
        j += 1
    return -1


def scan_inline_marks(segment, base, spans, refs, html_only=False):
    stack = []
    i, n = 0, len(segment)

    def mark(a, b):
        if b > a:
            spans.append((base + a, base + b))

    while i < n:
        c = segment[i]
        if not html_only and c == '\\' and i + 1 < n and segment[i + 1] in r'\`*_{}[]()#+-.!~=^|>':
            mark(i, i + 2)
            i += 2
            continue
        if not html_only and c == '`':
            j = i
            while j < n and segment[j] == '`':
                j += 1
            run = j - i
            k, close = j, -1
            while k < n:
                if segment[k] == '`':
                    m = k
                    while m < n and segment[m] == '`':
                        m += 1
                    if m - k == run:
                        close = k
                        break
                    k = m
                else:
                    k += 1
            if close >= 0:
                mark(i, j)
                mark(close, close + run)
                i = close + run
            else:
                i = j
            continue
        if segment.startswith('<!--', i):
            end = segment.find('-->', i + 4)
            end = n if end < 0 else end + 3
            mark(i, end)
            i = end
            continue
        if c == '<':
            if segment.startswith('<!', i) or segment.startswith('<?', i):
                end = segment.find('>', i + 2)
                if end > 0:
                    mark(i, end + 1)
                    i = end + 1
                    continue
            m = AUTOLINK_RE.match(segment, i)
            if m:
                mark(m.start(), m.end())
                i = m.end()
                continue
            m = HTML_TAG_RE.match(segment, i)
            if m:
                mark(m.start(), m.end())
                i = m.end()
                continue
        if c == '&':
            m = ENTITY_RE.match(segment, i)
            if m:
                mark(m.start(), m.end())
                i = m.end()
                continue
        if not html_only and c == '^' and i + 1 < n and segment[i + 1] == '[':
            e = segment.find(']', i + 2)
            if e > i + 2:
                mark(i, i + 2)
                mark(e, e + 1)
                scan_inline_marks(segment[i + 2:e], base + i + 2, spans, refs)
                i = e + 1
                continue
        if not html_only and (c == '[' or (c == '!' and i + 1 < n and segment[i + 1] == '[')):
            img = c == '!'
            start = i + 1 if img else i
            if segment.startswith('[^', start):
                e = segment.find(']', start + 2)
                if e > start + 2:
                    mark(start, start + 2)
                    mark(e, e + 1)
                    i = e + 1
                    continue
            j = link_bounds(segment, start)
            if j >= 0:
                label = segment[start + 1:j]
                k = j + 1
                end = -1
                if k < n and segment[k] == '(':
                    got = parse_dest(segment, k)
                    if got:
                        _dest, end = got
                elif k < n and segment[k] == '[':
                    e = segment.find(']', k + 1)
                    if e > 0 and '[' not in segment[k + 1:e]:
                        ref = norm_label(segment[k + 1:e] or label)
                        if ref in refs and not ref.startswith('_'):
                            mark(k, k + 1)
                            mark(e, e + 1)
                            end = e + 1
                if end < 0:
                    ref = norm_label(label)
                    if ref in refs and not ref.startswith('_'):
                        end = k
                if end >= 0:
                    if img:
                        mark(i, i + 1)
                    mark(start, start + 1)
                    mark(j, j + 1)
                    if k < n and segment[k] == '(' and end > k:
                        mark(k, k + 1)
                        mark(end - 1, end)
                        d0 = k + 1
                        while d0 < end - 1 and segment[d0] in ' \t\n':
                            d0 += 1
                        d1 = end - 1
                        while d1 > d0 and segment[d1 - 1] in ' \t\n':
                            d1 -= 1
                        mark(d0, d1)
                    scan_inline_marks(label, base + start + 1, spans, refs)
                    i = end
                    continue
        if not html_only and c in 'hHwW' and (i == 0 or segment[i - 1] in ' \t\n(*_~'):
            m = URL_RE.match(segment, i)
            if m:
                link = m.group(0).rstrip('.,;:!?\'"')
                while link.endswith(')') and link.count(')') > link.count('('):
                    link = link[:-1]
                if link and (link.startswith('http') or '.' in link[4:]):
                    mark(i, i + len(link))
                    i += len(link)
                    continue
        if not html_only and c in '*_~=+^':
            j = i
            while j < n and segment[j] == c:
                j += 1
            run = j - i
            marker = segment[i:j]
            allowed = ((c in '*_' and 1 <= run <= 3)
                       or (c == '~' and run in (1, 2))
                       or (c in '=+' and run == 2)
                       or (c == '^' and run == 1))
            if c == '_' and i > 0 and j < n \
                    and segment[i - 1].isalnum() and segment[j].isalnum():
                allowed = False
            if not allowed:
                i = j
                continue
            match = -1
            for idx in range(len(stack) - 1, -1, -1):
                s, e, mk = stack[idx]
                if mk == marker and i > e:
                    match = idx
                    break
            if match >= 0:
                s, e, _mk = stack[match]
                spans.append((base + s, base + e))
                spans.append((base + i, base + j))
                del stack[match:]
            else:
                stack.append((i, j, marker))
            i = j
            continue
        i += 1


def mark_pipes(line, base, spans):
    i, n = 0, len(line)
    while i < n:
        if line[i] == '\\' and i + 1 < n:
            i += 2
            continue
        if line[i] == '`':
            j = i
            while j < n and line[j] == '`':
                j += 1
            close = line.find(line[i:j], j)
            if close >= 0:
                i = close + (j - i)
                continue
            i = j
            continue
        if line[i] == '|':
            spans.append((base + i, base + i + 1))
        i += 1


def markup_spans(text):
    spans = []
    lines = text.split('\n')
    refs = collect_refs([line.rstrip('\r') for line in lines])
    fence = None
    in_comment = False
    in_front = False
    in_table = False
    in_indent = False
    in_pre = False
    prev = None
    base = 0
    front_end = None
    if lines and lines[0].strip() == '---':
        end = next((k for k in range(1, len(lines))
                    if lines[k].strip() in ('---', '...')), None)
        body = next((lines[k].strip() for k in range(1, end or 0)
                     if lines[k].strip()), '') if end is not None else ''
        if end is not None and re.match(r'^[A-Za-z_][\w.-]*:(?:[ \t]|$)', body):
            front_end = end
    for idx, raw in enumerate(lines):
        line = raw.rstrip('\r')
        line_base = base
        base += len(raw) + 1
        if in_comment:
            end = line.find('-->')
            stop = len(line) if end < 0 else end + 3
            if stop > 0:
                spans.append((line_base, line_base + stop))
            if end >= 0:
                in_comment = False
            prev = None
            continue
        if line.lstrip().startswith('<!--'):
            start = len(line) - len(line.lstrip())
            end = line.find('-->')
            if end < 0:
                in_comment = True
                stop = len(line)
            else:
                stop = end + 3
            spans.append((line_base + start, line_base + stop))
            prev = None
            continue
        if fence is not None:
            close = re.match(r'^ {0,3}' + re.escape(fence[0]) + '{%d,}[ \t]*$' % fence[1], line)
            if close:
                spans.append((line_base + close.start(), line_base + close.end()))
                fence = None
            prev = None
            continue
        if in_pre:
            scan_inline_marks(line, line_base, spans, refs, True)
            if '</pre>' in line.lower():
                in_pre = False
            prev = None
            continue
        m = FENCE_RE.match(line)
        if m:
            spans.append((line_base + m.start(1), line_base + m.end(1)))
            if m.group(2).strip():
                spans.append((line_base + m.start(2), line_base + m.end(2)))
            fence = (m.group(1)[0], len(m.group(1)))
            prev = None
            continue
        if in_front:
            if line.strip() in ('---', '...'):
                start = len(line) - len(line.lstrip())
                spans.append((line_base + start, line_base + len(line.rstrip())))
                in_front = False
            else:
                km = re.match(r'^([A-Za-z_][\w.-]*:)', line)
                if km:
                    spans.append((line_base + km.start(1), line_base + km.end(1)))
            prev = None
            continue
        if idx == 0 and front_end is not None:
            start = line.find('---')
            spans.append((line_base + start, line_base + start + 3))
            in_front = True
            prev = None
            continue
        if in_indent:
            if not line.strip():
                continue
            if line.startswith('    '):
                continue
            in_indent = False
        if line.startswith('    ') and line.strip() and (idx == 0 or not lines[idx - 1].strip()):
            in_indent = True
            continue
        m = PRE_OPEN_RE.match(line)
        if m:
            scan_inline_marks(line, line_base, spans, refs, True)
            if '</pre>' not in line[m.end():].lower():
                in_pre = True
            prev = None
            continue
        if in_table:
            if line.strip() and '|' in line:
                mark_pipes(line, line_base, spans)
                scan_inline_marks(line, line_base, spans, refs)
                prev = (line, line_base)
                continue
            in_table = False
        if prev is not None and '|' in prev[0] and is_table_sep(line, prev[0]):
            mark_pipes(prev[0], prev[1], spans)
            start = len(line) - len(line.lstrip())
            spans.append((line_base + start, line_base + len(line.rstrip())))
            in_table = True
            prev = None
            continue
        rest, off = line, line_base
        while True:
            m = re.match(r' {0,3}> ?', rest)
            if not m:
                break
            q = rest.find('>', 0, m.end())
            spans.append((off + q, off + q + 1))
            rest, off = rest[m.end():], off + m.end()
        cs = rest.strip()
        hr = bool(re.fullmatch(r'([-_*])\1{2,}', cs)) \
            or bool(re.fullmatch(r'([-_*])(?:[ \t]+\1){2,}', cs))
        if hr or (SETEXT_RE.match(rest) and prev is not None and prev[0].strip()):
            start = len(rest) - len(rest.lstrip())
            stop = len(rest.rstrip())
            if stop > start:
                spans.append((off + start, off + stop))
            prev = (line, line_base)
            continue
        m = CONTAINER_RE.match(rest)
        if m:
            spans.append((off + m.start(1), off + m.end(1)))
            if m.group(2).strip():
                spans.append((off + m.start(2), off + m.end(2)))
            prev = (line, line_base)
            continue
        m = ABBR_DEF_RE.match(rest)
        if m:
            close = rest.find(']:')
            if close >= 0:
                spans.append((off, off + close + 2))
                scan_inline_marks(rest[close + 2:], off + close + 2, spans, refs)
            prev = (line, line_base)
            continue
        m = FOOTNOTE_DEF_RE.match(rest)
        if m:
            close = rest.find(']:')
            if close >= 0:
                spans.append((off, off + close + 2))
                scan_inline_marks(rest[close + 2:], off + close + 2, spans, refs)
            prev = (line, line_base)
            continue
        m = REF_RE.match(rest)
        if m:
            close = rest.find(']:')
            spans.append((off, off + close + 2))
            if m.group(2):
                spans.append((off + m.start(2) - 1, off + m.end(2) + 1))
            elif m.group(3):
                spans.append((off + m.start(3), off + m.end(3)))
            for grp in (4, 5, 6):
                if m.group(grp):
                    spans.append((off + m.start(grp) - 1, off + m.end(grp) + 1))
            prev = (line, line_base)
            continue
        m = re.match(r' {0,3}(#{1,6})(?=[ \t]|$)', rest)
        if m:
            spans.append((off + m.start(1), off + m.end(1)))
            rest, off = rest[m.end():], off + m.end()
            if rest.startswith((' ', '\t')):
                cut = len(rest) - len(rest.lstrip(' \t'))
                rest, off = rest[cut:], off + cut
            tail = re.search(r'[ \t]+(#+)[ \t]*$', rest)
            if tail:
                spans.append((off + tail.start(1), off + tail.end(1)))
                rest = rest[:tail.start()]
            scan_inline_marks(rest, off, spans, refs)
            prev = (line, line_base)
            continue
        m = BULLET_RE.match(rest)
        if m:
            spans.append((off + m.start(2), off + m.end(2)))
            cut = m.start(4)
            rest, off = rest[cut:], off + cut
        else:
            m = ORDERED_RE.match(rest)
            if m:
                spans.append((off + m.start(2), off + m.end(3)))
                cut = m.start(5)
                rest, off = rest[cut:], off + cut
        m = TASK_RE.match(rest)
        if m:
            spans.append((off, off + 3))
            cut = m.start(2)
            rest, off = rest[cut:], off + cut
        else:
            m = re.match(r' {0,3}[:~][ \t]+', rest)
            if m:
                q = rest.find(':', 0, m.end())
                if q < 0:
                    q = rest.find('~', 0, m.end())
                spans.append((off + q, off + q + 1))
                rest, off = rest[m.end():], off + m.end()
        scan_inline_marks(rest, off, spans, refs)
        prev = (line, line_base)
    return spans

def highlight_markup(buf):
    tag = buf.get_tag_table().lookup('md_mark')
    if tag is None:
        return
    start, end = buf.get_start_iter(), buf.get_end_iter()
    buf.remove_tag(tag, start, end)
    text = buf.get_text(start, end, False)
    for s, e in markup_spans(text):
        buf.apply_tag(tag, buf.get_iter_at_offset(s), buf.get_iter_at_offset(e))


def build_tags(buffer, palette):
    fg, accent = palette['fg'], palette['accent']
    tags = {}

    def tag(name, **props):
        tags[name] = buffer.create_tag(name, **props)
        return tags[name]

    for level, (scale, above, below) in enumerate(HEADING_SPECS, 1):
        tag(f'h{level}', scale=scale, weight=Pango.Weight.BOLD,
            pixels_above_lines=above, pixels_below_lines=below)
    tag('em', style=Pango.Style.ITALIC)
    tag('strong', weight=Pango.Weight.BOLD)
    tag('strike', strikethrough=True)
    tag('u', underline=Pango.Underline.SINGLE)
    tag('mark', background='#f7e07a', foreground='#1a1a1a')
    tag('sub', rise=-3 * 1024, scale=0.8)
    tag('sup', rise=4 * 1024, scale=0.8)
    tag('code', family='Monospace', background_rgba=rgba_with_alpha(fg, 0.10))
    tag('codeblock', family='Monospace', left_margin=14, right_margin=14,
        paragraph_background_rgba=rgba_with_alpha(fg, 0.07))
    tag('front', family='Monospace', left_margin=14, right_margin=14,
        foreground_rgba=rgba_with_alpha(fg, 0.65),
        paragraph_background_rgba=rgba_with_alpha(fg, 0.04))
    tag('quote', left_margin=12, foreground_rgba=rgba_with_alpha(fg, 0.75))
    tag('quote_bar', foreground_rgba=rgba_with_alpha(fg, 0.35))
    tag('tbl', family='Monospace', scale=0.9)
    tag('tblborder', family='Monospace', scale=0.9,
        foreground_rgba=rgba_with_alpha(fg, 0.45))
    tag('hr', foreground_rgba=rgba_with_alpha(fg, 0.3))
    tag('link', foreground_rgba=accent, underline=Pango.Underline.SINGLE)
    for depth in range(LIST_TAGS):
        tag(f'li{depth}', left_margin=LIST_STEP_PX + LIST_STEP_PX * depth, indent=-18)
    return tags


# ---------------- preview renderer ----------------

def insert_image(buffer, alt, src, ctx):
    """Insert local image into buffer (scaled to preview width); True if inserted."""
    if not src or SCHEME_RE.match(src):
        return False
    path = src.split('#', 1)[0].split('?', 1)[0]
    if not os.path.isabs(path):
        base = ctx.get('base_dir') or ''
        if not base:
            return False
        path = os.path.join(base, path)
    if not os.path.isfile(path):
        return False
    try:
        pix = GdkPixbuf.Pixbuf.new_from_file(path)
        max_w = max(64, ctx.get('img_width', 400))
        w, h = pix.get_width(), pix.get_height()
        if w > max_w:
            pix = pix.scale_simple(max_w, max(1, h * max_w // w), GdkPixbuf.InterpType.BILINEAR)
    except Exception:
        return False
    buffer.insert_pixbuf(buffer.get_end_iter(), pix)
    ctx['images'] = ctx.get('images', 0) + 1
    return True


def insert_spans(buffer, spans, base_tags, ctx):
    """Insert inline fragments with tags; accumulates link ranges."""
    tags, links = ctx['tags'], ctx['links']
    for text, styles, href in spans:
        if 'img' in styles:
            styles = tuple(style for style in styles if style != 'img')
            if insert_image(buffer, text, href, ctx):
                continue
            text = f'[{text}]'
        names = list(base_tags)
        names.extend(style for style in styles if style in tags)
        if href:
            names.append('link')
        end = buffer.get_end_iter()
        off = end.get_offset()
        buffer.insert_with_tags_by_name(end, text, *names)
        if href and text:
            links.append((off, off + len(text), href))


def char_width(ch):
    if unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in 'WF' else 1


def chars_to_spans(line):
    out, buf, styles, href = [], [], None, None
    for ch, st, url in line:
        if buf and (st != styles or url != href):
            out.append((''.join(buf), styles, href))
            buf = []
        styles, href = st, url
        buf.append(ch)
    if buf:
        out.append((''.join(buf), styles, href))
    return out


def wrap_spans(spans, width):
    chars = [(ch, styles, href) for text, styles, href in spans for ch in text]
    lines, cur = [], []
    cur_w, last_space = 0, -1

    def trim(items):
        while items and items[-1][0] == ' ':
            items.pop()
        return items

    for item in chars:
        ch = item[0]
        if ch == '\n':
            lines.append(trim(cur))
            cur, cur_w, last_space = [], 0, -1
            continue
        w = char_width(ch)
        if ch == ' ':
            if not cur:
                continue
            if cur_w + w > width:
                lines.append(trim(cur))
                cur, cur_w, last_space = [], 0, -1
                continue
            cur.append(item)
            cur_w += w
            last_space = len(cur) - 1
            continue
        while cur and cur_w + w > width:
            if last_space > 0:
                rest = cur[last_space + 1:]
                del cur[last_space:]
                lines.append(trim(cur))
                cur = rest
                cur_w = sum(char_width(x[0]) for x in cur)
                last_space = -1
            else:
                lines.append(trim(cur))
                cur, cur_w, last_space = [], 0, -1
        cur.append(item)
        cur_w += w
    if cur or not lines:
        lines.append(trim(cur))
    return [chars_to_spans(line) for line in lines]


def table_widths(texts, max_total):
    ncols = len(texts[0])
    natural, mins = [], []
    for c in range(ncols):
        lines = [line for row in texts for line in row[c].split('\n')]
        natural.append(max(1, max((display_width(line) for line in lines), default=1)))
        words = [w for line in lines for w in line.split()]
        mins.append(max(1, max((display_width(w) for w in words), default=1)))
    avail = max(ncols * 2, max_total - (3 * ncols + 1))
    if sum(natural) <= avail:
        return natural
    if sum(mins) <= avail:
        extra = avail - sum(mins)
        deficits = [natural[i] - mins[i] for i in range(ncols)]
        total = sum(deficits)
        widths = [mins[i] + (extra * deficits[i] // total if total else 0)
                  for i in range(ncols)]
        while sum(widths) < avail:
            i = max(range(ncols), key=lambda k: natural[k] - widths[k])
            widths[i] += 1
        return widths
    widths = [min(w, 4) for w in natural]
    while sum(widths) < avail:
        i = min(range(ncols), key=lambda k: widths[k])
        if widths[i] >= natural[i]:
            break
        widths[i] += 1
    return widths


def prefix_lines(buffer, start_off, end_off, prefix, tag, links):
    start_line = buffer.get_iter_at_offset(start_off).get_line()
    end_iter = buffer.get_iter_at_offset(end_off)
    end_line = end_iter.get_line()
    if end_iter.get_line_offset() == 0 and end_line > start_line:
        end_line -= 1
    inserts = []
    for line in range(end_line, start_line - 1, -1):
        it = buffer.get_iter_at_line(line)
        off = it.get_offset()
        buffer.insert_with_tags_by_name(it, prefix, tag)
        inserts.append((off, len(prefix)))
    for idx, (s, e, href) in enumerate(links):
        s += sum(n for off, n in inserts if off <= s)
        e += sum(n for off, n in inserts if off < e)
        links[idx] = (s, e, href)


def draw_block(buffer, block, ctx, indent, anchors, record):
    src0, src1 = block[-2], block[-1]
    prev0 = buffer.get_end_iter().get_line()
    kind = block[0]
    end = buffer.get_end_iter

    if kind == 'h':
        insert_spans(buffer, block[2], [f'h{block[1]}'], ctx)
        buffer.insert(buffer.get_end_iter(), '\n')
    elif kind == 'p':
        base = [f'li{min(indent, LIST_TAGS - 1)}'] if indent else []
        insert_spans(buffer, block[1], base, ctx)
        buffer.insert(buffer.get_end_iter(), '\n')
    elif kind == 'code':
        for line in block[2].split('\n'):
            if line:
                buffer.insert_with_tags_by_name(end(), line, 'codeblock')
            buffer.insert(end(), '\n')
    elif kind == 'hr':
        buffer.insert_with_tags_by_name(end(), '─' * HR_CHARS, 'hr')
        buffer.insert(end(), '\n')
    elif kind == 'dl':
        for term, defs in block[1]:
            insert_spans(buffer, term, ['strong'], ctx)
            buffer.insert(end(), '\n')
            for d in defs:
                insert_spans(buffer, d, ['quote'], ctx)
                buffer.insert(end(), '\n')
            buffer.insert(end(), '\n')
    elif kind == 'container':
        start_off = end().get_offset()
        if block[1]:
            buffer.insert_with_tags_by_name(end(), block[1] + '\n', 'quote', 'em')
        draw_blocks(buffer, block[2], ctx, indent, anchors, False)
        stop_off = end().get_offset()
        buffer.apply_tag_by_name('quote', buffer.get_iter_at_offset(start_off),
                                 buffer.get_iter_at_offset(stop_off))
        prefix_lines(buffer, start_off, stop_off, '▎ ', 'quote_bar', ctx['links'])
    elif kind == 'footnotes':
        buffer.insert_with_tags_by_name(end(), '─' * HR_CHARS, 'hr')
        buffer.insert(end(), '\n')
        for num, spans in block[1]:
            buffer.insert_with_tags_by_name(end(), f'{num}. ', 'li0')
            insert_spans(buffer, spans, ['li0'], ctx)
            buffer.insert(end(), '\n')
    elif kind == 'front':
        for line in block[1].split('\n'):
            if line:
                buffer.insert_with_tags_by_name(end(), line, 'front')
            buffer.insert(end(), '\n')
    elif kind == 'pre':
        insert_spans(buffer, block[1], ['codeblock'], ctx)
        buffer.insert(end(), '\n')
    elif kind == 'quote':
        start_off = end().get_offset()
        draw_blocks(buffer, block[1], ctx, indent, anchors, False)
        stop_off = end().get_offset()
        buffer.apply_tag_by_name('quote', buffer.get_iter_at_offset(start_off),
                                 buffer.get_iter_at_offset(stop_off))
        prefix_lines(buffer, start_off, stop_off, '▎ ', 'quote_bar', ctx['links'])
    elif kind == 'list':
        ordered, start, entries = block[1], block[2], block[3]
        for idx, (item_blocks, task) in enumerate(entries):
            if ordered:
                mark = f'{start + idx}.'
            elif task in (' ', 'x'):
                mark = '☑' if task == 'x' else '☐'
            else:
                mark = BULLETS[indent % len(BULLETS)]
            base = [f'li{min(indent, LIST_TAGS - 1)}']
            first = True
            for sub in item_blocks:
                if first and sub[0] == 'p':
                    buffer.insert_with_tags_by_name(end(), mark + ' ', *base)
                    insert_spans(buffer, sub[1], base, ctx)
                    buffer.insert(end(), '\n')
                elif first and sub[0] == 'list':
                    buffer.insert_with_tags_by_name(end(), mark + ' ', *base)
                    buffer.insert(end(), '\n')
                    draw_block(buffer, sub, ctx, indent + 1, anchors, False)
                else:
                    if sub[0] != 'list':
                        buffer.insert(end(), '\n')
                    draw_block(buffer, sub, ctx, indent + 1, anchors, False)
                first = False
    elif kind == 'table':
        aligns, header, rows = block[1], block[2], block[3]
        ncols = len(header)
        all_rows = [header] + rows
        texts = [[''.join(t for t, _s, _u in cell) for cell in row] for row in all_rows]
        widths = table_widths(texts, ctx.get('table_width', 80))
        ctx['tables'] = ctx.get('tables', 0) + 1

        def put(text, *tag_names):
            if tag_names:
                buffer.insert_with_tags_by_name(end(), text, *tag_names)
            else:
                buffer.insert(end(), text)

        def border(left, mid, right):
            return left + mid.join('─' * (width + 2) for width in widths) + right

        put(border('┌', '┬', '┐'), 'tblborder')
        put('\n')
        for r, row in enumerate(all_rows):
            wrapped = [wrap_spans(cell, widths[c]) for c, cell in enumerate(row)]
            height = max(len(lines) for lines in wrapped)
            for li in range(height):
                put('│ ', 'tblborder')
                for c in range(ncols):
                    line_spans = wrapped[c][li] if li < len(wrapped[c]) else []
                    line_text = ''.join(t for t, _s, _u in line_spans)
                    pad = max(0, widths[c] - display_width(line_text))
                    if aligns[c] == 'right':
                        left_pad = pad
                    elif aligns[c] == 'center':
                        left_pad = pad // 2
                    else:
                        left_pad = 0
                    if left_pad:
                        put(' ' * left_pad, 'tbl')
                    base = ['tbl', 'strong'] if r == 0 else ['tbl']
                    insert_spans(buffer, line_spans, base, ctx)
                    if pad - left_pad:
                        put(' ' * (pad - left_pad), 'tbl')
                    put(' │ ' if c < ncols - 1 else ' │', 'tblborder')
                put('\n')
            if r + 1 < len(all_rows):
                put(border('├', '┼', '┤'), 'tblborder')
                put('\n')
        put(border('└', '┴', '┘'), 'tblborder')
        put('\n')
    if record:
        anchors.append((src0, src1, prev0, buffer.get_end_iter().get_line()))


def draw_blocks(buffer, blocks, ctx, indent, anchors, record):
    first = True
    for block in blocks:
        if not first:
            buffer.insert(buffer.get_end_iter(), '\n')
        first = False
        draw_block(buffer, block, ctx, indent, anchors, record)


def render_preview(buffer, blocks, ctx):
    """Redraw the preview completely; returns (anchors, links)."""
    buffer.set_text('')
    ctx['links'] = []
    ctx['anchors'] = []
    ctx['images'] = 0
    ctx['tables'] = 0
    draw_blocks(buffer, blocks, ctx, 0, ctx['anchors'], True)
    return ctx['anchors'], ctx['links']


# ---------------- scroll sync ----------------

def map_line(anchors, line, frac=0.0, back=False):
    """Fractional line of one pane → fractional line of the other via block anchors.

    anchors: (src_first, src_last, prev_first, prev_last); back=True reverses mapping.
    """
    if not anchors:
        return None
    pairs = [(a[2], a[3], a[0], a[1]) for a in anchors] if back else anchors
    pos = line + frac
    x0, y0 = pairs[0][0], pairs[0][2]
    if pos < x0:
        return y0 * pos / x0 if x0 > 0 else y0 + (pos - x0)
    prev = None
    for a0, a1, b0, b1 in pairs:
        if a0 <= pos < a1:
            return b0 + (pos - a0) / max(1, a1 - a0) * (b1 - b0)
        if pos < a0:
            if prev is None:
                return float(b0)
            rel = (pos - prev[1]) / (a0 - prev[1]) if a0 > prev[1] else 0.0
            return prev[3] + max(0.0, min(1.0, rel)) * max(0, b0 - prev[3])
        prev = (a0, a1, b0, b1)
    return float(prev[3])


def split_line(pos):
    """Fractional line → (integer line, fraction); negative values round down."""
    line = int(math.floor(pos))
    return line, pos - line


def scroll_pos(view, buf, adj, margin):
    """Top edge of view → fractional buffer line (< 0 means in the top margin)."""
    e = adj.get_value() - margin
    if e < 0:
        _top, h = view.get_line_yrange(buf.get_iter_at_line(0))
        return e / h if h > 0 else 0.0
    it, _top = view.get_line_at_y(e)
    line = min(it.get_line(), buf.get_line_count() - 1)
    top, h = view.get_line_yrange(buf.get_iter_at_line(line))
    return line + ((e - top) / h if h > 0 else 0.0)


def scroll_value(view, buf, pos, margin):
    """Fractional buffer line → adjustment value for the top edge of the view."""
    lines = buf.get_line_count()
    if pos < 0:
        _top, h = view.get_line_yrange(buf.get_iter_at_line(0))
        return margin + pos * h
    if pos >= lines:
        line, frac = lines - 1, 1.0
    else:
        line, frac = split_line(pos)
    top, h = view.get_line_yrange(buf.get_iter_at_line(line))
    return margin + top + frac * h


# ---------------- touch scrolling ----------------

def kinetic_step(value, velocity, dt, lo, hi):
    """One touchscreen inertia frame: (value, velocity, whether to continue)."""
    value = min(hi, max(lo, value + velocity * dt))
    velocity *= TOUCH_KINETIC_DECAY
    return value, velocity, abs(velocity) >= TOUCH_KINETIC_MIN and lo < value < hi


def touch_span(points):
    if len(points) < 2:
        return 0.0
    (x1, y1), (x2, y2) = list(points.values())[:2]
    return math.hypot(x2 - x1, y2 - y1)


class TouchScroller:
    """Touchscreen for a pane: content dragging, inertia, tap, pinch."""
    def __init__(self, scrolled, on_tap=None, gesture=None):
        self.scrolled = scrolled
        self.adj = scrolled.get_vadjustment()
        self.on_tap = on_tap
        self.gesture = gesture     # two-finger pinch: (phase, distance)
        self.points = {}
        self.mode = ''            # '' — idle, 'press'/'drag'/'multi'
        self.start_x = 0
        self.start_y = 0
        self.start_time = 0
        self.last_y = 0
        self.last_time = 0
        self.velocity = 0.0       # px/ms in adjustment units
        self.kinetic_id = 0
        scrolled.set_kinetic_scrolling(False)  # GTK gestures do not intercept touch
        scrolled.add_events(Gdk.EventMask.TOUCH_MASK)
        scrolled.connect('touch-event', self.on_touch)

    def stop_kinetic(self):
        if self.kinetic_id:
            GLib.source_remove(self.kinetic_id)
            self.kinetic_id = 0

    def on_touch(self, _widget, event):
        etype = event.type
        if etype == Gdk.EventType.TOUCH_BEGIN:
            self.stop_kinetic()
            self.points[event.touch.sequence] = (event.x, event.y)
            if len(self.points) == 1:
                self.mode = 'press'
                self.start_x, self.start_y = event.x, event.y
                self.start_time = event.time
                self.last_y, self.last_time = event.y, event.time
                self.velocity = 0.0
            else:
                if self.mode != 'multi' and self.gesture and len(self.points) == 2:
                    self.gesture(0, touch_span(self.points))
                self.mode = 'multi'
            return True
        if etype == Gdk.EventType.TOUCH_UPDATE:
            seq = event.touch.sequence
            if seq not in self.points:
                return False
            self.points[seq] = (event.x, event.y)
            if self.mode == 'multi' or len(self.points) != 1:
                if self.mode == 'multi' and self.gesture and len(self.points) >= 2:
                    self.gesture(1, touch_span(self.points))
                return True
            if self.mode == 'press':
                if (abs(event.x - self.start_x) <= TOUCH_DRAG_THRESHOLD
                        and abs(event.y - self.start_y) <= TOUCH_DRAG_THRESHOLD):
                    return True
                self.mode = 'drag'
                self.last_y, self.last_time = event.y, event.time
                self.velocity = 0.0
                return True
            dt = event.time - self.last_time
            dy = event.y - self.last_y
            if dt > 0:
                inst = -dy / dt
                self.velocity = inst if self.velocity == 0.0 else self.velocity * 0.6 + inst * 0.4
            self.last_y, self.last_time = event.y, event.time
            self.adj.set_value(self.adj.get_value() - dy)
            return True
        if etype in (Gdk.EventType.TOUCH_END, Gdk.EventType.TOUCH_CANCEL):
            seq = event.touch.sequence
            was_drag = self.mode == 'drag'
            single = len(self.points) == 1
            self.points.pop(seq, None)
            if etype == Gdk.EventType.TOUCH_END and single and self.mode == 'press':
                dx = event.x - self.start_x
                dy = event.y - self.start_y
                if (abs(dx) <= TOUCH_TAP_MAX_MOVE and abs(dy) <= TOUCH_TAP_MAX_MOVE
                        and event.time - self.start_time <= TOUCH_TAP_MAX_MS):
                    if self.on_tap:
                        self.on_tap(event.x, event.y)
            if was_drag and etype == Gdk.EventType.TOUCH_END:
                if event.time - self.last_time > TOUCH_VELOCITY_GAP_MS:
                    self.velocity = 0.0
                self.start_kinetic()
            if not self.points:
                self.mode = ''
            return True
        return False

    def start_kinetic(self):
        self.stop_kinetic()
        if abs(self.velocity) < TOUCH_KINETIC_MIN:
            return
        self.last_time = time.monotonic() * 1000
        self.kinetic_id = GLib.timeout_add(TOUCH_KINETIC_MS, self.kinetic_tick)

    def kinetic_tick(self):
        now = time.monotonic() * 1000
        dt = min(50.0, max(1.0, now - self.last_time))
        self.last_time = now
        lo = self.adj.get_lower()
        hi = max(lo, self.adj.get_upper() - self.adj.get_page_size())
        value, self.velocity, alive = kinetic_step(self.adj.get_value(), self.velocity, dt, lo, hi)
        self.adj.set_value(value)
        if not alive:
            self.kinetic_id = 0
            return False
        return True


# ---------------- GTK interface ----------------

def add_md_filters(dlg):
    md = Gtk.FileFilter()
    md.set_name('Markdown')
    for pat in ('*.md', '*.markdown', '*.mdown', '*.mkd', '*.MD'):
        md.add_pattern(pat)
    dlg.add_filter(md)
    txt = Gtk.FileFilter()
    txt.set_name('Text')
    for pat in ('*.txt', '*.text'):
        txt.add_pattern(pat)
    dlg.add_filter(txt)
    allf = Gtk.FileFilter()
    allf.set_name('All files')
    allf.add_pattern('*')
    dlg.add_filter(allf)


class Tab:
    """Open document: path, line ending style, buffer, and scroll position."""

    def __init__(self, path='', eol='\n'):
        self.path = path
        self.eol = eol
        self.buf = None      # GtkSource.Buffer, lives with the tab
        self.scroll = 0.0


def tab_label(name, modified):
    return name + (' •' if modified else '')


INSERT_SPECS = (
    # (menu item, key, modifier, action, argument)
    ('Bold', 'b', 'alt', 'wrap', '**'),
    ('Italic', 'i', 'alt', 'wrap', '*'),
    ('Strikethrough', 's', 'alt', 'wrap', '~~'),
    ('Highlight', 'm', 'alt', 'wrap', '=='),
    ('Insert', 'v', 'alt', 'wrap', '++'),
    ('Superscript', 'u', 'alt', 'wrap', '^'),
    ('Subscript', 'n', 'alt', 'wrap', '~'),
    ('Heading', 'h', 'alt', 'heading', ''),
    ('Quote', 'q', 'alt', 'prefix', '> '),
    ('Bullet list', 'l', 'alt', 'prefix', '- '),
    ('Numbered list', 'o', 'alt', 'prefix', '1. '),
    ('Task', 't', 'alt', 'prefix', '- [ ] '),
    ('Code', 'c', 'alt', 'code', ''),
    ('Code block', 'e', 'alt', 'codeblock', ''),
    ('Link', 'k', 'alt', 'link', ''),
    ('Image', 'p', 'alt', 'image', ''),
    ('Footnote', 'f', 'alt', 'footnote', ''),
    ('Table', 'g', 'alt', 'table', ''),
    ('Horizontal rule', 'd', 'alt', 'hr', ''),
    ('Container', 'r', 'alt', 'container', ''),
)

INSERT_GLYPHS = ('B', 'I', 'S', '=', '++', '^', '~', 'H', '❝', '•', '1.', '☐',
                 '`', '{}', '↗', '▣', '†', '▦', '—', '▤')


def apply_insert(app, kind, arg):
    if kind == 'wrap':
        app.format_wrap(arg)
    elif kind == 'prefix':
        app.format_prefix(arg)
    elif kind == 'heading':
        app.format_heading()
    elif kind == 'code':
        app.format_code()
    elif kind == 'codeblock':
        app.format_codeblock()
    elif kind == 'footnote':
        app.insert_footnote()
    elif kind == 'container':
        app.insert_container()
    elif kind == 'link':
        app.format_link()
    elif kind == 'image':
        app.format_image()
    elif kind == 'table':
        app.insert_table()
    elif kind == 'hr':
        app.insert_hr()


def insert_rows(app):
    rows = []
    for label, letter, mod, kind, arg in INSERT_SPECS:
        spec = ('<Control>' if mod == 'ctrl' else '<Alt>') + letter
        rows.append((label, accel_label(spec),
                     lambda a=app, k=kind, r=arg: apply_insert(a, k, r), True))
    return rows


def context_rows(app, area, link):
    rows = []
    if area == 'entry':
        rows.append(('Cut', accel_label('<Control>x'), app.cut_entry, True))
        rows.append(('Copy', accel_label('<Control>c'), app.copy_entry, True))
        rows.append(('Paste', accel_label('<Control>v'), app.paste_entry, True))
        rows.append(('Select all', accel_label('<Control>a'), app.select_entry, True))
        rows.append(('-', '', None, True))
        rows.append(('Close search', 'Esc', app.close_search, True))
        return rows
    if link:
        rows.append(('Open link', '', lambda: app.open_link(link), True))
        rows.append(('-', '', None, True))
    rows.append(('New', accel_label('<Control>n'), app.new_file, True))
    rows.append(('Open…', accel_label('<Control>o'), app.open_file_dialog, True))
    rows.append(('Save', accel_label('<Control>s'), app.save_file, True))
    rows.append(('Save as…', '', app.save_file_as, True))
    rows.append(('-', '', None, True))
    if area == 'editor':
        sel = app.has_selection()
        rows.append(('Cut', accel_label('<Control>x'), app.cut_selection, sel))
        rows.append(('Copy', accel_label('<Control>c'), app.copy_selection, sel))
        rows.append(('Paste', accel_label('<Control>v'), app.paste_clipboard, True))
        rows.append(('Select all', accel_label('<Control>a'), app.select_all, True))
        rows.append(('Undo', accel_label('<Control>z'), app.undo, app.ebuf.can_undo()))
        rows.append(('Redo', accel_label('<Control><Shift>z'), app.redo,
                     app.ebuf.can_redo()))
        rows.append(('-', '', None, True))
        rows.append(('Insert tag…', 'Alt', app.show_insert_menu, True))
    elif area == 'preview':
        rows.append(('Copy', accel_label('<Control>c'), app.copy_preview,
                     app.preview_has_selection()))
    rows.append(('-', '', None, True))
    rows.append(('Find', accel_label('<Control>f'), app.show_search, True))
    rows.append(('Find next', accel_label('F3'), app.find_next, True))
    rows.append(('Find previous', accel_label('<Shift>F3'), app.find_previous, True))
    rows.append(('-', '', None, True))
    lines = 'on' if app.conf.line_numbers else 'off'
    rows.append((f'Line numbers: {lines}', '', app.toggle_lines, True))
    rows.append(('Zoom in', accel_label('<Control>plus'),
                 lambda: app.zoom_font(+1), True))
    rows.append(('Zoom out', accel_label('<Control>minus'),
                 lambda: app.zoom_font(-1), True))
    rows.append(('Reset zoom', accel_label('<Control>0'), lambda: app.zoom_font(0), True))
    rows.append(('-', '', None, True))
    rows.append(('Close tab', accel_label('<Control>w'), app.close_current_tab, True))
    rows.append(('Quit', accel_label('<Control>q'), app.quit, True))
    return rows


class MenuWin:

    def __init__(self, app):
        self.app = app
        self.menu = Gtk.Menu()
        self.menu.set_name('menuwin')
        attach_rgba_visual(self.menu)
        self.menu.connect('destroy', self.on_destroyed)

    def destroy(self):
        self.menu.destroy()

    def add_state(self):
        item = Gtk.MenuItem(sensitive=False)
        label = Gtk.Label(label=self.app.status_line(), halign=Gtk.Align.START, xalign=0.0)
        label.get_style_context().add_class('state')
        item.add(label)
        self.menu.append(item)
        self.menu.append(Gtk.SeparatorMenuItem())

    def add_rows(self, rows, press=False):
        for text, hint, callback, sensitive in rows:
            if text == '-':
                self.menu.append(Gtk.SeparatorMenuItem())
                continue
            item = Gtk.MenuItem(sensitive=sensitive)
            grid = Gtk.Grid()
            grid.set_column_spacing(8)
            text_label = Gtk.Label(label=text, halign=Gtk.Align.START, xalign=0.0)
            text_label.set_hexpand(True)
            grid.attach(text_label, 0, 0, 1, 1)
            hint_label = Gtk.Label(label=hint, halign=Gtk.Align.END, valign=Gtk.Align.CENTER)
            hint_label.get_style_context().add_class('hint')
            grid.attach(hint_label, 1, 0, 1, 1)
            item.add(grid)
            item.connect('activate', lambda _item, cb=callback: self.activate(cb))
            if press:
                item.connect('button-press-event',
                             lambda _item, event, cb=callback: self.on_pressed(event, cb))
            self.menu.append(item)

    def on_pressed(self, event, callback):
        """Activate on press, not release — the item responds faster."""
        if event.type == Gdk.EventType.BUTTON_PRESS and event.button == 1:
            self.menu.popdown()
            self.activate(callback)
            return True
        return False

    def popup(self, widget, event=None):
        if not widget.get_realized():    # window not on screen yet — don't open the menu
            return
        self.menu.attach_to_widget(getattr(self.app, 'win', None) or widget, None)
        self.menu.show_all()
        if event is not None and hasattr(event, 'x_root'):
            try:
                self.menu.popup_at_pointer(event)
                return
            except Exception:
                pass
        self.menu.popup_at_widget(widget, Gdk.Gravity.CENTER, Gdk.Gravity.NORTH_WEST, None)


class ContextMenu(MenuWin):

    def __init__(self, app, area, event=None):
        self.area = area
        self.link = None
        if area == 'preview' and event is not None:
            self.link = app.link_at_widget(int(event.x), int(event.y), open_link=False)
        MenuWin.__init__(self, app)
        self.add_state()
        self.add_rows(context_rows(app, area, self.link))

    def activate(self, callback):
        result = callback()
        if self.area == 'editor':
            GLib.idle_add(self.app.editor.grab_focus)
        elif self.area == 'preview':
            GLib.idle_add(self.app.preview.grab_focus)
        else:
            GLib.idle_add(self.app.search_entry.grab_focus)
        return result

    def on_destroyed(self, *_args):
        if self.app.menu is self:
            self.app.menu = None


class InsertMenu(MenuWin):

    def __init__(self, app):
        MenuWin.__init__(self, app)
        self.add_rows(insert_rows(app), press=True)

    def activate(self, callback):
        if callback:
            callback()
        GLib.idle_add(self.app.editor.grab_focus)
        return True

    def on_destroyed(self, *_args):
        if self.app.insert_menu is self:
            self.app.insert_menu = None


class TabStrip(Gtk.Box):
    """Tab strip: width is determined by the window, not the number of tabs."""

    def do_get_preferred_width(self):
        return 0, 0


class TabItem(Gtk.Box):

    def do_get_preferred_width(self):
        return TAB_MIN_W, TAB_MIN_W


class MainWindow:
    def __init__(self, files=None, ipc=None):
        self.conf = Config()
        self.conf.load()
        self.path = ''
        self.tabs = []              # [Tab]; active is self.tab_no
        self.tab_no = -1
        self.ebuf = None            # active tab buffer
        self._loading = False
        self.render_timeout = 0
        self.render_ms = 0.0
        self.counts = (0, 0)
        self._rendering = False
        self._syncing = False
        self._expect = {'ed': None, 'pv': None}
        self._pv_hold = False
        self._pv_hold_id = 0
        self._img_alloc_w = 0
        self._pv_size = (0, 0)
        self.menu = None
        self.insert_menu = None
        self._alt_armed = False      # a short Alt press opens the insert menu
        self._tabs_shown = 0
        self._tab_start = 0
        self._reveal_tab = False
        self._tabs_idle = 0
        self._pinch = (0.0, 1.0)    # (pinch base distance, base font size)
        self.search_matches = []
        self.search_index = -1
        self.ctx = {'tags': {}, 'links': [], 'anchors': [],
                    'base_dir': '', 'img_width': 400, 'table_width': 80, 'images': 0}
        self.build()
        self.win.show_all()
        self.apply_font()
        self.apply_preview_font()
        self.win.connect('delete-event', self.on_delete)
        self.win.connect('destroy', self.on_destroy)
        self.win.connect('key-press-event', self.on_key)
        self.win.connect('key-release-event', self.on_key_release)
        self.win.connect('focus-in-event', self.on_focus_in)
        self.scroll_ed.get_vadjustment().connect('value-changed', self.on_ed_scroll)
        self.scroll_pv.get_vadjustment().connect('value-changed', self.on_pv_scroll)
        self.scroll_pv.connect('size-allocate', self.on_pv_alloc)
        self.preview.connect('size-allocate', self.on_preview_alloc)
        self.editor.connect('button-press-event', self.on_editor_button)
        self.preview.connect('button-press-event', self.on_preview_button)
        self.editor.connect('key-press-event', self.on_panel_key)
        self.preview.connect('key-press-event', self.on_panel_key)
        self.search_entry.connect('button-press-event', self.on_entry_button)
        self.editor.connect('scroll-event', self.on_scroll)
        self.preview.connect('scroll-event', self.on_scroll)
        self.watch_theme()
        GLib.idle_add(self.apply_split)
        self.ipc = ipc if ipc is not None else ipc_bind()
        self.ipc_watch = 0
        if self.ipc is not None:
            self.ipc_watch = GLib.io_add_watch(self.ipc, GLib.IO_IN, self.on_ipc)
        if isinstance(files, str):
            files = [files]
        opened = False
        for path in (files or []):
            opened = self.load_file(path) or opened
        if not opened and not self.tabs:
            self.new_file()

    def build(self):
        self.win = Gtk.Window(title=APP)
        self.win.set_default_size(self.conf.win_w or 1000, self.conf.win_h or 700)

        self.header = Gtk.HeaderBar(show_close_button=True)
        plus = Gtk.Button(label='+')
        plus.set_name('plusbtn')
        plus.set_tooltip_text('Open files (Ctrl+O)')
        plus.set_focus_on_click(False)
        plus.set_can_focus(False)
        plus.connect('clicked', lambda _b: self.open_file_dialog())
        self.header.pack_start(plus)
        self.tabs_prev = Gtk.Button(label='‹')
        self.tabs_next = Gtk.Button(label='›')
        for btn, step, hint in ((self.tabs_prev, -1, 'Previous tabs'),
                                (self.tabs_next, 1, 'Next tabs')):
            btn.set_tooltip_text(hint)
            btn.set_focus_on_click(False)
            btn.set_can_focus(False)
            btn.set_relief(Gtk.ReliefStyle.NONE)
            btn.get_style_context().add_class('tabnav')
            btn.connect('clicked', lambda _b, d=step: self.scroll_tabs(d))
        self.tabs_box = TabStrip(spacing=4)
        self.tabs_box.set_name('tabs')
        self.tabs_box.set_hexpand(True)
        self.tabs_box.connect('size-allocate', self.on_tabs_alloc)
        strip = Gtk.Box(spacing=4)
        strip.set_hexpand(True)
        strip.pack_start(self.tabs_prev, False, False, 0)
        strip.pack_start(self.tabs_box, True, True, 0)
        strip.pack_start(self.tabs_next, False, False, 0)
        self.header.set_custom_title(strip)
        self.win.set_titlebar(self.header)

        self.editor = GtkSource.View()
        self.editor.set_name('editor')
        self.editor.set_monospace(True)
        self.font_css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider(self.editor.get_style_context(), self.font_css,
                                      Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.editor.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.editor.set_left_margin(EDITOR_MARGIN_PX)
        self.editor.set_right_margin(EDITOR_MARGIN_PX)
        self.editor.set_top_margin(8)
        self.editor.set_bottom_margin(8)
        self.editor.set_tab_width(4)
        self.editor.set_insert_spaces_instead_of_tabs(True)
        self.editor.set_auto_indent(False)
        self.editor.set_show_line_numbers(self.conf.line_numbers)
        self.scroll_ed = Gtk.ScrolledWindow()
        self.scroll_ed.set_overlay_scrolling(True)
        self.scroll_ed.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.scroll_ed.get_style_context().add_class('hidden-sb')
        self.scroll_ed.add(self.editor)

        self.preview = Gtk.TextView()
        self.preview.set_name('preview')
        self.preview.set_editable(False)
        self.preview.set_cursor_visible(False)
        self.preview.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.preview.set_left_margin(PREVIEW_MARGIN_PX)
        self.preview.set_right_margin(PREVIEW_MARGIN_PX)
        self.preview.set_top_margin(PREVIEW_TOP_PX)
        self.preview.set_bottom_margin(PREVIEW_TOP_PX)
        self.pbuf = self.preview.get_buffer()
        self.pv_css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider(self.preview.get_style_context(), self.pv_css,
                                      Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.scroll_pv = Gtk.ScrolledWindow()
        self.scroll_pv.set_overlay_scrolling(True)
        self.scroll_pv.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.scroll_pv.get_style_context().add_class('hidden-sb')
        self.scroll_pv.add(self.preview)
        self.touch_ed = TouchScroller(self.scroll_ed, self.on_editor_tap, self.pinch_zoom)
        self.touch_pv = TouchScroller(self.scroll_pv, self.on_preview_tap, self.pinch_zoom)

        self.paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.paned.pack1(self.scroll_ed, True, False)
        self.paned.pack2(self.scroll_pv, True, False)

        self.statusbar = Gtk.Box(spacing=12)
        self.statusbar.set_name('statusbar')
        self.build_search()          # search box — at the far left
        self.msg_label = Gtk.Label(label='')
        self.msg_label.set_halign(Gtk.Align.START)
        self.msg_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.msg_label.set_single_line_mode(True)
        self.pos_label = Gtk.Label(label='')
        self.pos_label.set_halign(Gtk.Align.END)
        self.pos_label.set_single_line_mode(True)
        self.statusbar.pack_start(self.msg_label, True, True, 0)
        self.statusbar.pack_end(self.pos_label, False, False, 0)

        self.toolbar = self.build_toolbar()

        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.root.pack_start(self.toolbar, False, False, 0)
        self.root.pack_start(self.paned, True, True, 0)
        self.root.pack_start(self.statusbar, False, False, 0)
        self.win.add(self.root)
        self.win.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY)
        self.win.drag_dest_add_uri_targets()
        self.win.connect('drag-data-received', self.on_drop)

    def build_toolbar(self):
        bar = Gtk.Box(spacing=0)
        bar.set_name('toolbar')
        files = (
            ('🖫', 'Save (Ctrl+S)', self.save_file),
            ('🖫…', 'Save as…', self.save_file_as),
        )
        ops = (
            ('↶', 'Undo (Ctrl+Z)', self.undo),
            ('↷', 'Redo (Ctrl+Shift+Z)', self.redo),
            ('✂', 'Cut (Ctrl+X)', self.cut_selection),
            ('❐', 'Copy (Ctrl+C)', self.copy_selection),
            ('⎘', 'Paste (Ctrl+V)', self.paste_clipboard),
            ('⌕', 'Find (Ctrl+F)', self.show_search),
        )
        for glyph, hint, callback in files:
            btn = Gtk.Button(label=glyph)
            btn.set_tooltip_text(hint)
            btn.set_focus_on_click(False)
            btn.set_can_focus(False)
            btn.set_relief(Gtk.ReliefStyle.NONE)
            btn.connect('clicked', lambda _b, cb=callback: cb())
            bar.pack_start(btn, False, False, 0)
        bar.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)
        for glyph, hint, callback in ops:
            btn = Gtk.Button(label=glyph)
            btn.set_tooltip_text(hint)
            btn.set_focus_on_click(False)
            btn.set_can_focus(False)
            btn.set_relief(Gtk.ReliefStyle.NONE)
            btn.connect('clicked', lambda _b, cb=callback: cb())
            bar.pack_start(btn, False, False, 0)
        bar.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)
        for spec, glyph in zip(INSERT_SPECS, INSERT_GLYPHS):
            label, letter, mod, kind, arg = spec
            hint = f'{label} ({accel_label(("<Control>" if mod == "ctrl" else "<Alt>") + letter)})'
            btn = Gtk.Button(label=glyph)
            btn.set_tooltip_text(hint)
            if glyph == 'S':
                btn.get_style_context().add_class('strike')
            btn.set_focus_on_click(False)
            btn.set_can_focus(False)
            btn.set_relief(Gtk.ReliefStyle.NONE)
            btn.connect('clicked', lambda _b, k=kind, r=arg: apply_insert(self, k, r))
            bar.pack_start(btn, False, False, 0)
        self.theme_btn = Gtk.Button(label='☾')
        self.theme_btn.set_tooltip_text('Dark theme')
        self.theme_btn.set_focus_on_click(False)
        self.theme_btn.set_can_focus(False)
        self.theme_btn.set_relief(Gtk.ReliefStyle.NONE)
        self.theme_btn.connect('clicked', lambda _b: self.toggle_theme())
        bar.pack_end(self.theme_btn, False, False, 0)
        bar.pack_end(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)
        return bar

    def build_search(self):
        """Search in the status bar: entry and icons, styled with the bar itself.

        Only the box children are shown or hidden: the box itself always stays in
        layout, otherwise GTK does not measure its contents.
        """
        box = Gtk.Box(spacing=6)
        self.search_entry = Gtk.Entry()
        self.search_entry.set_width_chars(18)
        self.search_entry.set_tooltip_text(
            'Search (Enter — next, Shift+Enter — previous, Esc — close)')
        self.search_entry.connect('changed', self.on_search_changed)
        self.search_entry.connect('key-press-event', self.on_search_entry_key)
        self.search_entry.set_no_show_all(True)
        box.pack_start(self.search_entry, False, False, 0)
        for glyph, hint, callback in (
                ('←', 'Find previous (Shift+Enter, F3)', self.find_previous),
                ('→', 'Find next (Enter, F3)', self.find_next),
                ('✕', 'Close search (Esc)', self.close_search)):
            btn = Gtk.Button(label=glyph)
            btn.set_tooltip_text(hint)
            btn.set_focus_on_click(False)
            btn.set_can_focus(False)
            btn.set_relief(Gtk.ReliefStyle.NONE)
            btn.set_no_show_all(True)
            btn.connect('clicked', lambda _b, cb=callback: cb())
            box.pack_start(btn, False, False, 0)
        self.search_count = Gtk.Label(label='')
        self.search_count.get_style_context().add_class('state')
        self.search_count.set_no_show_all(True)
        box.pack_start(self.search_count, False, False, 0)
        self.statusbar.pack_start(box, False, False, 0)
        self.search_box = box

    def search_show(self, shown):
        for child in self.search_box.get_children():
            child.set_visible(shown)

    def apply_split(self):
        width = self.paned.get_allocated_width()
        if width > 0:
            self.paned.set_position(int(width * self.conf.split_frac))
        return False

    def apply_font(self):
        css = f'#editor {{ font-family: Monospace; font-size: {self.conf.font_size}pt; }}'
        try:
            self.font_css.load_from_data(css.encode('utf-8'))
        except Exception:
            pass

    def apply_preview_font(self):
        css = f'#preview {{ font-size: {self.conf.font_size}pt; }}'
        try:
            self.pv_css.load_from_data(css.encode('utf-8'))
        except Exception:
            pass

    def set_font_size(self, size):
        size = min(FONT_SIZE_MAX, max(FONT_SIZE_MIN, int(size)))
        if size != self.conf.font_size:
            self.conf.font_size = size
            self.apply_font()
            self.apply_preview_font()
            self.queue_render()

    def zoom_font(self, delta):
        self.set_font_size(self.conf.font_size + delta if delta else FONT_SIZE_DEFAULT)

    def toggle_lines(self):
        self.conf.line_numbers = not self.conf.line_numbers
        self.editor.set_show_line_numbers(self.conf.line_numbers)

    def toggle_theme(self):
        settings = Gtk.Settings.get_default()
        if settings is not None:
            dark = bool(settings.get_property('gtk-application-prefer-dark-theme'))
            settings.set_property('gtk-application-prefer-dark-theme', not dark)

    def update_theme_button(self):
        settings = Gtk.Settings.get_default()
        dark = bool(settings is not None
                    and settings.get_property('gtk-application-prefer-dark-theme'))
        self.theme_btn.set_label('☀' if dark else '☾')
        self.theme_btn.set_tooltip_text('Light theme' if dark else 'Dark theme')

    def pinch_zoom(self, phase, span):
        if phase == 0:
            self._pinch = (span, self.conf.font_size)
            return
        base_span, base = self._pinch
        if base_span > 10:
            self.set_font_size(int(round(base * span / base_span)))

    def watch_theme(self):
        settings = Gtk.Settings.get_default()
        if settings is not None:
            settings.connect('notify::gtk-theme-name', self.on_theme_changed)
            settings.connect('notify::gtk-application-prefer-dark-theme', self.on_theme_changed)
        self.update_theme_button()

    def on_theme_changed(self, *_args):
        self.update_theme_button()
        self.pbuf.set_text('')          # clear old tags from preview text
        table = self.pbuf.get_tag_table()
        for tag in self.ctx['tags'].values():
            table.remove(tag)
        self.ctx['tags'] = {}
        self.render_now()

    def editor_text(self):
        return self.ebuf.get_text(self.ebuf.get_start_iter(), self.ebuf.get_end_iter(), False)

    # ---------------- tabs ----------------

    def make_buffer(self, text):
        buf = GtkSource.Buffer()
        buf.set_highlight_syntax(False)
        buf.create_tag('md_mark', foreground=ACCENT_COLOR)
        buf.create_tag('search_hit', background=ACCENT_COLOR, foreground='#1a1a1a')
        self.set_buf_text(buf, text)
        buf.connect('changed', self.on_changed)
        buf.connect('modified-changed', self.on_modified)
        buf.connect('mark-set', self.on_mark_set)
        return buf

    def set_buf_text(self, buf, text):
        """Fill the buffer without undo history or modified flag."""
        self._loading = True
        buf.begin_not_undoable_action()
        buf.set_text(text)
        buf.end_not_undoable_action()
        buf.set_modified(False)
        highlight_markup(buf)
        self._loading = False

    def new_tab(self):
        tab = Tab()
        tab.buf = self.make_buffer('')
        self.tabs.insert(self.tab_no + 1, tab)
        return self.tab_no + 1

    def switch_tab(self, idx):
        idx = max(0, min(idx, len(self.tabs) - 1))
        cur = self.tabs[self.tab_no] if 0 <= self.tab_no < len(self.tabs) else None
        if cur is not None and cur is not self.tabs[idx]:
            cur.scroll = self.scroll_ed.get_vadjustment().get_value()
        tab = self.tabs[idx]
        self.tab_no = idx
        self.path = tab.path
        self.ebuf = tab.buf
        self.editor.set_buffer(tab.buf)
        self.clear_search()
        if self.search_entry.get_visible() and self.search_entry.get_text():
            self.update_search(keep=True)
        self.update_title()
        self._reveal_tab = True
        self.schedule_tabs()
        self.render_now()
        GLib.idle_add(self.apply_tab_scroll, tab)

    def apply_tab_scroll(self, tab):
        self.scroll_ed.get_vadjustment().set_value(tab.scroll)
        return False

    def close_tab(self, idx):
        """Close tab with save prompt; False — user cancelled."""
        if not 0 <= idx < len(self.tabs):
            return False
        if not self.tab_confirm(idx):
            return False
        del self.tabs[idx]
        if idx == self.tab_no:
            self.tab_no = -1
            if self.tabs:
                self.switch_tab(min(idx, len(self.tabs) - 1))
            else:
                self.new_file()
        elif idx < self.tab_no:
            self.tab_no -= 1
        self.schedule_tabs()
        return True

    def close_current_tab(self):
        return self.close_tab(self.tab_no)

    def cycle_tab(self, step):
        if len(self.tabs) > 1:
            self.switch_tab((self.tab_no + step) % len(self.tabs))

    def tab_capacity(self, width):
        gap = self.tabs_box.get_spacing()
        return max(1, (width + gap) // (TAB_MIN_W + gap))

    def on_tabs_alloc(self, _widget, alloc):
        if not self.tabs:
            return
        shown = min(len(self.tabs), self.tab_capacity(alloc.width))
        if shown != self._tabs_shown:
            self.schedule_tabs()

    def schedule_tabs(self):
        """Rebuild tabs on an idle frame — outside the current button signal."""
        if not self._tabs_idle:
            self._tabs_idle = GLib.idle_add(self.idle_rebuild_tabs)

    def idle_rebuild_tabs(self):
        self._tabs_idle = 0
        self.rebuild_tabs()
        return False

    def scroll_tabs(self, step):
        limit = max(0, len(self.tabs) - self._tabs_shown)
        start = min(limit, max(0, self._tab_start + step))
        if start != self._tab_start:
            self._tab_start = start
            self.schedule_tabs()

    def rebuild_tabs(self):
        """Visible tabs: widgets are created only for the strip width."""
        for child in self.tabs_box.get_children():
            child.destroy()
        shown = min(len(self.tabs),
                    self.tab_capacity(self.tabs_box.get_allocated_width())) if self.tabs else 0
        self._tabs_shown = shown
        if self._reveal_tab and shown:
            if self.tab_no < self._tab_start:
                self._tab_start = self.tab_no
            elif self.tab_no >= self._tab_start + shown:
                self._tab_start = self.tab_no - shown + 1
            self._reveal_tab = False
        if shown:
            self._tab_start = max(0, min(self._tab_start, len(self.tabs) - shown))
        else:
            self._tab_start = 0
        for idx in range(self._tab_start, self._tab_start + shown):
            tab = self.tabs[idx]
            name = os.path.basename(tab.path) if tab.path else 'untitled'
            row = TabItem(spacing=0)
            row.get_style_context().add_class('tab')
            if idx == self.tab_no:
                row.get_style_context().add_class('current')
            title = Gtk.Button(label=tab_label(name, tab.buf.get_modified()))
            title.set_tooltip_text(tab.path or 'new file')
            title.set_focus_on_click(False)
            title.set_can_focus(False)
            title.set_relief(Gtk.ReliefStyle.NONE)
            title.get_style_context().add_class('ttitle')
            label = title.get_child()
            if label is not None:
                label.set_ellipsize(Pango.EllipsizeMode.END)
                label.set_max_width_chars(TAB_LABEL_CHARS)
            title.connect('clicked', lambda _b, i=idx: self.switch_displayed(i))
            close = Gtk.Button(label='✕')
            close.set_tooltip_text('Close tab')
            close.set_focus_on_click(False)
            close.set_can_focus(False)
            close.set_relief(Gtk.ReliefStyle.NONE)
            close.get_style_context().add_class('tclose')
            close.connect('clicked', lambda _b, i=idx: self.close_displayed(i))
            row.pack_start(title, True, True, 0)
            row.pack_start(close, False, False, 0)
            row.show_all()
            self.tabs_box.pack_start(row, False, False, 0)
        self.tabs_prev.set_sensitive(self._tab_start > 0)
        self.tabs_next.set_sensitive(self._tab_start + shown < len(self.tabs))

    def switch_displayed(self, idx):
        if 0 <= idx < len(self.tabs) and idx != self.tab_no:
            self.switch_tab(idx)

    def close_displayed(self, idx):
        if 0 <= idx < len(self.tabs):
            self.close_tab(idx)

    def tab_confirm(self, idx):
        """True — tab can be closed: no edits, saved, or discarded."""
        tab = self.tabs[idx]
        if not tab.buf.get_modified():
            return True
        dlg = Gtk.MessageDialog(transient_for=self.win, modal=True,
                                message_type=Gtk.MessageType.QUESTION,
                                buttons=Gtk.ButtonsType.NONE, text='Save changes?')
        name = os.path.basename(tab.path) if tab.path else 'untitled'
        dlg.set_title(APP)
        dlg.format_secondary_text(f'File "{name}" has been modified.')
        dlg.add_button("Don't save", Gtk.ResponseType.NO)
        dlg.add_button('Cancel', Gtk.ResponseType.CANCEL)
        dlg.add_button('Save', Gtk.ResponseType.YES)
        dlg.set_default_response(Gtk.ResponseType.YES)
        resp = dlg.run()
        dlg.destroy()
        if resp == Gtk.ResponseType.YES:
            return self.save_tab(idx)
        return resp == Gtk.ResponseType.NO

    def quit_check(self):
        for idx in range(len(self.tabs)):
            if not self.tab_confirm(idx):
                return False
        return True

    def quit(self):
        if self.quit_check():
            self.win.close()

    # ---------------- files ----------------

    def load_file(self, path):
        """Open file: into a clean empty tab or a new one (open file — show it)."""
        try:
            apath = os.path.abspath(path)
        except OSError:
            apath = path
        for idx, tab in enumerate(self.tabs):
            if tab.path == apath:
                self.switch_tab(idx)
                self.set_message(f'Already open: {os.path.basename(apath)}')
                return True
        text, info = read_source(path)
        if text is None:
            self.set_message(f'Could not open {os.path.basename(path)}: {info}', error=True)
            return False
        cur = self.tabs[self.tab_no] if 0 <= self.tab_no < len(self.tabs) else None
        if cur is not None and not cur.path and not cur.buf.get_modified() \
                and cur.buf.get_char_count() == 0:
            cur.path, cur.eol = apath, info
            self.set_buf_text(cur.buf, text)
            self.conf.last_dir = os.path.dirname(apath)
            self.switch_tab(self.tab_no)
            self.set_message(f'Opened: {os.path.basename(apath)}')
            return True
        idx = self.new_tab()
        tab = self.tabs[idx]
        tab.path, tab.eol = apath, info
        self.set_buf_text(tab.buf, text)
        self.conf.last_dir = os.path.dirname(apath)
        self.switch_tab(idx)
        self.set_message(f'Opened: {os.path.basename(apath)}')
        return True

    def new_file(self):
        idx = self.new_tab()
        self.switch_tab(idx)
        self.set_message('New file')
        return True

    def save_file(self):
        return self.save_tab(self.tab_no)

    def save_file_as(self):
        return self.save_tab_as(self.tab_no)

    def save_tab(self, idx):
        tab = self.tabs[idx]
        if not tab.path:
            return self.save_tab_as(idx)
        return self.write_tab(idx, tab.path)

    def write_tab(self, idx, path):
        """Write tab text to file atomically; True on success."""
        tab = self.tabs[idx]
        text = tab.buf.get_text(tab.buf.get_start_iter(), tab.buf.get_end_iter(), False)
        err = write_source(path, text, tab.eol)
        if err:
            self.set_message(f'Could not save: {err}', error=True)
            return False
        tab.path = os.path.abspath(path)
        self.conf.last_dir = os.path.dirname(tab.path)
        tab.buf.set_modified(False)
        if idx == self.tab_no:
            self.path = tab.path
            self.update_title()
        self.schedule_tabs()
        self.set_message(f'Saved: {os.path.basename(tab.path)}')
        return True

    def save_tab_as(self, idx):
        tab = self.tabs[idx]
        dlg = Gtk.FileChooserDialog(title='Save as', transient_for=self.win,
                                    action=Gtk.FileChooserAction.SAVE)
        dlg.add_buttons('Cancel', Gtk.ResponseType.CANCEL,
                        'Save', Gtk.ResponseType.ACCEPT)
        dlg.set_do_overwrite_confirmation(True)
        dlg.set_default_response(Gtk.ResponseType.ACCEPT)
        add_md_filters(dlg)
        if tab.path:
            dlg.set_filename(tab.path)
        else:
            folder = os.path.dirname(self.path) if self.path else self.conf.last_dir
            if folder and os.path.isdir(folder):
                dlg.set_current_folder(folder)
            dlg.set_current_name('untitled.md')
        resp = dlg.run()
        path = dlg.get_filename() or ''
        dlg.destroy()
        if resp != Gtk.ResponseType.ACCEPT or not path:
            return False
        return self.write_tab(idx, path)

    def open_file_dialog(self):
        dlg = Gtk.FileChooserDialog(title='Open files', transient_for=self.win,
                                    action=Gtk.FileChooserAction.OPEN)
        dlg.add_buttons('Cancel', Gtk.ResponseType.CANCEL,
                        'Open', Gtk.ResponseType.ACCEPT)
        dlg.set_default_response(Gtk.ResponseType.ACCEPT)
        dlg.set_select_multiple(True)
        add_md_filters(dlg)
        folder = os.path.dirname(self.path) if self.path else self.conf.last_dir
        if folder and os.path.isdir(folder):
            dlg.set_current_folder(folder)
        resp = dlg.run()
        paths = dlg.get_filenames() or []
        dlg.destroy()
        if resp == Gtk.ResponseType.ACCEPT:
            for path in paths:
                self.load_file(path)

    def on_delete(self, *_args):
        if not self.quit_check():
            return True
        self.save_config()
        return False

    def on_destroy(self, *_args):
        self.shutdown()
        Gtk.main_quit()

    def shutdown(self):
        if self.ipc_watch:
            GLib.source_remove(self.ipc_watch)
            self.ipc_watch = 0
        if self.ipc is not None:
            self.ipc.close()
            self.ipc = None
        ipc_release()

    def save_config(self):
        w, h = self.win.get_size()
        if w > 0 and h > 0:
            self.conf.win_w, self.conf.win_h = w, h
        width = self.paned.get_allocated_width()
        if width > 0:
            frac = self.paned.get_position() / width
            self.conf.split_frac = min(SPLIT_FRAC_MAX, max(SPLIT_FRAC_MIN, frac))
        self.conf.save()

    def on_key(self, _widget, event):
        key = latin_keyval(event)
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(event.state & Gdk.ModifierType.SHIFT_MASK)
        alt = bool(event.state & Gdk.ModifierType.MOD1_MASK)
        if key == Gdk.KEY_F3:
            if shift:
                self.find_previous()
            else:
                self.find_next()
            return True
        if key == Gdk.KEY_Escape and self.search_entry.get_visible():
            self.close_search()
            return True
        if key == Gdk.KEY_Menu or (key == Gdk.KEY_F10 and shift):
            self.show_context_menu('editor', None, self.editor)
            return True
        if key in (Gdk.KEY_Alt_L, Gdk.KEY_Alt_R):
            self._alt_armed = True
            return False
        self._alt_armed = False
        for _label, letter, mod, kind, arg in INSERT_SPECS:
            if key != getattr(Gdk, 'KEY_' + letter, None):
                continue
            if mod == 'ctrl' and ctrl and not alt and not shift:
                apply_insert(self, kind, arg)
                return True
            if mod == 'alt' and alt and not ctrl and not shift:
                apply_insert(self, kind, arg)
                return True
        if alt or not ctrl:
            return False
        if key in (Gdk.KEY_o, Gdk.KEY_O) and not shift:
            self.open_file_dialog()
        elif key in (Gdk.KEY_f, Gdk.KEY_F) and not shift:
            self.show_search()
        elif key in (Gdk.KEY_s, Gdk.KEY_S):
            self.save_file()
        elif key in (Gdk.KEY_n, Gdk.KEY_N) and not shift:
            self.new_file()
        elif key in (Gdk.KEY_Tab, Gdk.KEY_KP_Tab, Gdk.KEY_ISO_Left_Tab):
            self.cycle_tab(-1 if shift else 1)
        elif key in (Gdk.KEY_w, Gdk.KEY_W) and not shift:
            self.close_current_tab()
        elif key in (Gdk.KEY_q, Gdk.KEY_Q) and not shift:
            self.quit()
        elif key in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add):
            self.zoom_font(+1)
        elif key in (Gdk.KEY_minus, Gdk.KEY_KP_Subtract):
            self.zoom_font(-1)
        elif key in (Gdk.KEY_0, Gdk.KEY_KP_0):
            self.zoom_font(0)
        else:
            return False
        return True

    def on_key_release(self, _widget, event):
        """Alt release without other keys — show the tag insert menu."""
        if event.keyval in (Gdk.KEY_Alt_L, Gdk.KEY_Alt_R) and self._alt_armed:
            self._alt_armed = False
            self.show_insert_menu()
            return True
        return False

    def on_focus_in(self, *_args):
        """Focus regained: a stale Alt press from the previous session does not trigger."""
        self._alt_armed = False
        return False

    def on_ipc(self, _sock, _cond):
        try:
            conn, _ = self.ipc.accept()
            conn.settimeout(0.5)
            stream = conn.makefile('rb')
            try:
                data = stream.readline()
            finally:
                stream.close()
                conn.close()
            paths = json.loads(data.decode('utf-8'))
        except (OSError, ValueError):
            return True
        for path in paths:
            self.load_file(path)
        self.win.present()
        return True

    def on_panel_key(self, widget, event):
        """Menu key on a pane: only our menu, hide the built-in GTK one."""
        if event.keyval == Gdk.KEY_Menu or (event.keyval == Gdk.KEY_F10
                                            and event.state & Gdk.ModifierType.SHIFT_MASK):
            area = 'editor' if widget is self.editor else 'preview'
            self.show_context_menu(area, None, widget)
            return True
        return False

    def on_entry_button(self, _widget, event):
        if event.type == Gdk.EventType.BUTTON_PRESS and event.button == 3:
            self.show_context_menu('entry', event, self.search_entry)
            return True
        return False

    def on_changed(self, buf):
        if self._loading:
            return
        highlight_markup(buf)
        if self.search_entry.get_visible() and self.search_entry.get_text():
            self.update_search(keep=True)
        self.queue_render()

    def queue_render(self):
        if self.render_timeout:
            GLib.source_remove(self.render_timeout)
        self.render_timeout = GLib.timeout_add(debounce_delay(self.render_ms),
                                               self.on_render_timer)

    def on_render_timer(self):
        self.render_timeout = 0
        self.render_now()
        return False

    def on_modified(self, _buf):
        if self._loading or self.ebuf is None:
            return
        self.update_title()
        self.schedule_tabs()

    def on_mark_set(self, _buf, _iter, mark):
        if self._loading or self.ebuf is None or mark.get_name() != 'insert':
            return
        self.update_status()

    # ---------------- scroll sync ----------------

    def set_scroll(self, adj, value, side):
        """Programmatic scroll recording the expected target value."""
        lo = adj.get_lower()
        hi = max(lo, adj.get_upper() - adj.get_page_size())
        target = min(hi, max(lo, value))
        if abs(adj.get_value() - target) < 0.01:
            return False
        self._expect[side] = target
        adj.set_value(target)
        return True

    def hold_preview(self):
        """Suspend preview sync: layout and scrollbars are not settled yet."""
        if self._pv_hold_id:
            GLib.source_remove(self._pv_hold_id)
        self._pv_hold = True
        self._pv_hold_id = GLib.timeout_add(PREVIEW_SETTLE_MS, self.release_preview_hold)

    def release_preview_hold(self):
        self._pv_hold_id = 0
        self._pv_hold = False
        self.sync_ed_to_pv()
        return False

    def on_pv_alloc(self, _widget, alloc):
        if self._loading:
            return
        size = (alloc.width, alloc.height)
        if size != self._pv_size:
            self._pv_size = size
            self.hold_preview()

    def on_preview_alloc(self, widget, _alloc):
        width = widget.get_allocated_width()
        if width != self._img_alloc_w:
            self._img_alloc_w = width
            if self.ctx.get('images') or self.ctx.get('tables'):
                self.queue_render()

    def sync_ed_to_pv(self):
        if self._syncing:
            return
        anchors = self.ctx['anchors']
        if not anchors:
            self.sync_proportional('ed')
            return
        pos = scroll_pos(self.editor, self.ebuf, self.scroll_ed.get_vadjustment(),
                         self.editor.get_top_margin())
        line, frac = split_line(pos)
        pline = map_line(anchors, line, frac)
        value = scroll_value(self.preview, self.pbuf, pline, self.preview.get_top_margin())
        self._syncing = True
        try:
            self.set_scroll(self.scroll_pv.get_vadjustment(), value, 'pv')
        finally:
            self._syncing = False

    def sync_pv_to_ed(self):
        if self._syncing:
            return
        anchors = self.ctx['anchors']
        if not anchors:
            self.sync_proportional('pv')
            return
        pos = scroll_pos(self.preview, self.pbuf, self.scroll_pv.get_vadjustment(),
                         self.preview.get_top_margin())
        line, frac = split_line(pos)
        sline = map_line(anchors, line, frac, True)
        value = scroll_value(self.editor, self.ebuf, sline, self.editor.get_top_margin())
        self._syncing = True
        try:
            self.set_scroll(self.scroll_ed.get_vadjustment(), value, 'ed')
        finally:
            self._syncing = False

    def sync_proportional(self, side):
        src = self.scroll_ed.get_vadjustment() if side == 'ed' else self.scroll_pv.get_vadjustment()
        dst = self.scroll_pv.get_vadjustment() if side == 'ed' else self.scroll_ed.get_vadjustment()
        src_span = src.get_upper() - src.get_page_size() - src.get_lower()
        dst_span = dst.get_upper() - dst.get_page_size() - dst.get_lower()
        frac = (src.get_value() - src.get_lower()) / src_span if src_span > 0 else 0.0
        value = dst.get_lower() + min(1.0, max(0.0, frac)) * max(0.0, dst_span)
        self.set_scroll(dst, value, 'pv' if side == 'ed' else 'ed')

    def on_ed_scroll(self, adj):
        exp = self._expect['ed']
        self._expect['ed'] = None
        if exp is not None and abs(adj.get_value() - exp) <= SCROLL_EPS_PX:
            return
        if self._syncing or self._rendering:
            return
        self.sync_ed_to_pv()

    def on_pv_scroll(self, adj):
        exp = self._expect['pv']
        self._expect['pv'] = None
        if exp is not None and abs(adj.get_value() - exp) <= SCROLL_EPS_PX:
            return
        if self._syncing or self._rendering or self._pv_hold:
            return
        self.sync_pv_to_ed()

    # ---------------- touch / links ----------------

    def on_editor_tap(self, x, y):
        ex, ey = self.editor.translate_coordinates(self.scroll_ed, 0, 0)
        bx, by = self.editor.window_to_buffer_coords(
            Gtk.TextWindowType.WIDGET, int(x - ex), int(y - ey))
        _ok, it = self.editor.get_iter_at_location(int(bx), int(by))
        self.ebuf.place_cursor(it)
        self.editor.grab_focus()

    def on_preview_tap(self, x, y):
        px, py = self.preview.translate_coordinates(self.scroll_pv, 0, 0)
        return self.link_at_widget(int(x - px), int(y - py))

    def on_preview_button(self, _widget, event):
        if event.type != Gdk.EventType.BUTTON_PRESS:
            return False
        self._alt_armed = False
        if event.button == 3:
            self.show_context_menu('preview', event, self.preview)
            return True
        if event.button != 1:
            return False
        return self.link_at_widget(int(event.x), int(event.y))

    def on_editor_button(self, _widget, event):
        if event.type != Gdk.EventType.BUTTON_PRESS or event.button != 3:
            return False
        self._alt_armed = False
        bounds = self.ebuf.get_selection_bounds()
        bx, by = self.editor.window_to_buffer_coords(
            Gtk.TextWindowType.WIDGET, int(event.x), int(event.y))
        _ok, it = self.editor.get_iter_at_location(int(bx), int(by))
        if not bounds or not (bounds[0].get_offset() <= it.get_offset() <= bounds[1].get_offset()):
            self.ebuf.place_cursor(it)
        self.show_context_menu('editor', event, self.editor)
        return True

    def on_scroll(self, widget, event):
        if widget is self.editor:
            adj = self.scroll_ed.get_vadjustment()
        elif widget is self.preview:
            adj = self.scroll_pv.get_vadjustment()
        else:
            return False
        direction = event.direction
        if direction == Gdk.ScrollDirection.UP:
            delta = -SCROLL_WHEEL_PX
        elif direction == Gdk.ScrollDirection.DOWN:
            delta = SCROLL_WHEEL_PX
        elif direction == Gdk.ScrollDirection.SMOOTH:
            ok, _dx, dy = event.get_scroll_deltas()
            if not ok:
                return False
            delta = dy * SCROLL_WHEEL_PX
        else:
            return False
        if event.state & Gdk.ModifierType.SHIFT_MASK:
            if widget is self.preview:
                return False
            hadj = self.scroll_ed.get_hadjustment()
            lo, hi = hadj.get_lower(), max(hadj.get_lower(), hadj.get_upper() - hadj.get_page_size())
            hadj.set_value(min(hi, max(lo, hadj.get_value() + delta)))
            return True
        lo, hi = adj.get_lower(), max(adj.get_lower(), adj.get_upper() - adj.get_page_size())
        target = min(hi, max(lo, adj.get_value() + delta))
        if abs(target - adj.get_value()) >= 0.01:
            adj.set_value(target)
        return True

    def show_context_menu(self, area, event, widget):
        if self.menu is not None:
            self.menu.destroy()
        self.menu = ContextMenu(self, area, event)
        self.menu.popup(widget, event)

    def show_insert_menu(self, event=None):
        if self.insert_menu is not None:
            self.insert_menu.destroy()
        self.insert_menu = InsertMenu(self)
        self.insert_menu.popup(self.editor, event)

    def status_line(self):
        name = os.path.basename(self.path) if self.path else 'untitled'
        it = self.ebuf.get_iter_at_mark(self.ebuf.get_insert())
        parts = [name + (' •' if self.ebuf.get_modified() else ''),
                 f'line {it.get_line() + 1}, column {it.get_line_offset() + 1}']
        bounds = self.ebuf.get_selection_bounds()
        if bounds:
            parts.append(f'selected {bounds[1].get_offset() - bounds[0].get_offset()}')
        return ' · '.join(parts)

    def link_at_widget(self, x, y, open_link=True):
        bx, by = self.preview.window_to_buffer_coords(Gtk.TextWindowType.WIDGET, x, y)
        _ok, it = self.preview.get_iter_at_location(int(bx), int(by))
        off = it.get_offset()
        for start, end, href in self.ctx['links']:
            if start <= off < end:
                if open_link:
                    self.open_link(href)
                    return True
                return href
        return None if not open_link else False

    def open_link(self, href):
        """http(s)/mailto — via the system, local .md — in the editor."""
        href = (href or '').strip()
        if not href:
            return False
        if SCHEME_RE.match(href):
            if href.lower().startswith(('http:', 'https:', 'mailto:')):
                try:
                    Gtk.show_uri_on_window(self.win, href, Gdk.CURRENT_TIME)
                except Exception as exc:
                    self.set_message(f'Could not open link: {exc}', error=True)
                    return False
                self.set_message(f'Link: {href}')
                return True
            self.set_message(f'Unsupported link: {href}')
            return False
        path = href.split('#', 1)[0].split('?', 1)[0]
        if not path:
            return False
        if not os.path.isabs(path):
            base = os.path.dirname(self.path) if self.path else self.conf.last_dir
            path = os.path.join(base, path)
        if not os.path.isfile(path):
            self.set_message(f'File not found: {href}', error=True)
            return False
        if path.lower().endswith(('.md', '.markdown', '.mdown', '.mkd', '.txt')):
            self.load_file(path)
            return True
        self.set_message(f'Unsupported link: {href}')
        return False

    def on_drop(self, _widget, drag_context, _x, _y, selection, _info, stamp):
        try:
            uris = selection.get_uris()
        except Exception:
            uris = []
        opened = False
        for uri in uris:
            path = uri
            if uri.startswith('file://'):
                try:
                    path = GLib.filename_from_uri(uri)[0]
                except Exception:
                    continue
            if path and os.path.isfile(path) and self.load_file(path):
                opened = True
        Gtk.drag_finish(drag_context, opened, False, stamp)

    # ---------------- search ----------------

    def show_search(self):
        bounds = self.ebuf.get_selection_bounds()
        if bounds:
            self.search_entry.set_text(self.ebuf.get_text(bounds[0], bounds[1], False))
        self.search_show(True)
        self.search_entry.grab_focus()
        self.search_entry.select_region(0, -1)
        if self.search_entry.get_text():
            self.update_search()

    def close_search(self, refocus=True):
        if not self.search_entry.get_visible():
            return
        self.search_show(False)
        self.clear_search()
        if refocus:
            self.editor.grab_focus()

    def clear_search(self):
        tag = self.ebuf.get_tag_table().lookup('search_hit')
        if tag is not None:
            self.ebuf.remove_tag(tag, self.ebuf.get_start_iter(), self.ebuf.get_end_iter())
        self.search_matches = []
        self.search_index = -1
        self.search_count.set_text('')

    def on_search_changed(self, _entry):
        self.update_search()

    def on_search_entry_key(self, _entry, event):
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if event.state & Gdk.ModifierType.SHIFT_MASK:
                self.find_previous()
            else:
                self.find_next()
            return True
        if event.keyval == Gdk.KEY_Escape:
            self.close_search()
            return True
        return False

    def update_search(self, keep=False):
        """Highlight all query occurrences; keep — don't move the cursor."""
        query = self.search_entry.get_text()
        self.clear_search()
        if not query:
            return
        text = self.editor_text()
        low = text.lower()
        needle = query.lower()
        pos = low.find(needle)
        starts = []
        while pos >= 0:
            starts.append(pos)
            pos = low.find(needle, pos + max(1, len(needle)))
        if not starts:
            self.set_message(f'Not found: {query}', error=True)
            return
        start_it = self.ebuf.get_start_iter()
        end_it = self.ebuf.get_end_iter()
        tag = self.ebuf.get_tag_table().lookup('search_hit')
        if tag is None:
            return
        for off in starts:
            self.ebuf.apply_tag(tag, self.ebuf.get_iter_at_offset(off),
                                self.ebuf.get_iter_at_offset(off + len(needle)))
        self.search_matches = starts
        self.search_index = -1
        if keep:
            cursor = self.ebuf.get_iter_at_mark(self.ebuf.get_insert()).get_offset()
            idx = 0
            for i, off in enumerate(starts):
                if off >= cursor:
                    idx = i
                    break
            self.search_index = idx
            self.update_search_count()
        else:
            self.find_next()

    def update_search_count(self):
        if self.search_matches and 0 <= self.search_index < len(self.search_matches):
            self.search_count.set_text(f'{self.search_index + 1}/{len(self.search_matches)}')
            off = self.search_matches[self.search_index]
            line = self.ebuf.get_iter_at_offset(off).get_line()
            self.set_message(f'Found: line {line + 1} · '
                             f'{self.search_index + 1} of {len(self.search_matches)}')
        elif self.search_matches:
            self.search_count.set_text(f'0/{len(self.search_matches)}')

    def search_goto(self, idx):
        off = self.search_matches[idx]
        self.search_index = idx
        mstart = self.ebuf.get_iter_at_offset(off)
        mend = self.ebuf.get_iter_at_offset(off + len(self.search_entry.get_text()))
        self.ebuf.select_range(mstart, mend)
        self.editor.scroll_to_iter(mstart, 0.1, False, 0.0, 0.0)
        self.update_search_count()
        return True

    def find_next(self):
        if not self.search_matches:
            return False
        if self.search_index < 0:
            # nearest match after the cursor, wrapping around
            cursor = self.ebuf.get_iter_at_mark(self.ebuf.get_insert()).get_offset()
            idx = 0
            for i, off in enumerate(self.search_matches):
                if off > cursor:
                    idx = i
                    break
        else:
            idx = (self.search_index + 1) % len(self.search_matches)
        return self.search_goto(idx)

    def find_previous(self):
        if not self.search_matches:
            return False
        if self.search_index < 0:
            idx = len(self.search_matches) - 1
        else:
            idx = (self.search_index - 1) % len(self.search_matches)
        return self.search_goto(idx)

    # ---------------- editing / formatting ----------------

    def _sel_range(self):
        b = self.ebuf.get_selection_bounds()
        if b:
            return b[0].get_offset(), b[1].get_offset()
        off = self.ebuf.get_iter_at_mark(self.ebuf.get_insert()).get_offset()
        return off, off

    def _iter(self, off):
        return self.ebuf.get_iter_at_offset(max(0, off))

    def has_selection(self):
        return bool(self.ebuf.get_selection_bounds())

    def preview_has_selection(self):
        return bool(self.pbuf.get_selection_bounds())

    def copy_selection(self):
        self.ebuf.copy_clipboard(Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD))

    def cut_entry(self):
        self.search_entry.cut_clipboard()

    def copy_entry(self):
        self.search_entry.copy_clipboard()

    def paste_entry(self):
        self.search_entry.paste_clipboard()

    def select_entry(self):
        self.search_entry.select_region(0, -1)

    def copy_preview(self):
        self.pbuf.copy_clipboard(Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD))

    def cut_selection(self):
        self.ebuf.cut_clipboard(Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD), True)

    def paste_clipboard(self):
        self.ebuf.paste_clipboard(Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD), None, True)

    def select_all(self):
        self.ebuf.select_range(self.ebuf.get_start_iter(), self.ebuf.get_end_iter())

    def undo(self):
        if self.ebuf.can_undo():
            self.ebuf.undo()

    def redo(self):
        if self.ebuf.can_redo():
            self.ebuf.redo()

    def format_wrap(self, marker):
        buf = self.ebuf
        s, e = self._sel_range()
        buf.begin_user_action()
        if e > s:
            mlen = len(marker)
            text = buf.get_text(self._iter(s), self._iter(e), False)
            if (len(text) >= 2 * mlen and text.startswith(marker)
                    and text.endswith(marker) and text != marker * 2):
                inner = text[mlen:-mlen]
                buf.delete(self._iter(s), self._iter(e))
                buf.insert(self._iter(s), inner)
                buf.select_range(self._iter(s), self._iter(s + len(inner)))
            elif (s >= mlen and e + mlen <= buf.get_char_count()
                  and buf.get_text(self._iter(s - mlen), self._iter(s), False) == marker
                  and buf.get_text(self._iter(e), self._iter(e + mlen), False) == marker):
                buf.delete(self._iter(e), self._iter(e + mlen))
                buf.delete(self._iter(s - mlen), self._iter(s))
                buf.select_range(self._iter(s - mlen), self._iter(e - mlen))
            else:
                buf.delete(self._iter(s), self._iter(e))
                wrapped = marker + text + marker
                buf.insert(self._iter(s), wrapped)
                buf.select_range(self._iter(s), self._iter(s + len(wrapped)))
        else:
            buf.insert(self._iter(s), marker + marker)
            buf.place_cursor(self._iter(s + len(marker)))
        buf.end_user_action()
        self.editor.grab_focus()

    def format_prefix(self, prefix):
        buf = self.ebuf
        b = buf.get_selection_bounds()
        if b:
            s_line, e_line = b[0].get_line(), b[1].get_line()
            if b[1].get_line_offset() == 0 and e_line > s_line:
                e_line -= 1
        else:
            s_line = e_line = buf.get_iter_at_mark(buf.get_insert()).get_line()
        rows = []
        for line in range(s_line, e_line + 1):
            it = buf.get_iter_at_line(line)
            nx = it.copy()
            nx.forward_to_line_end()
            text = buf.get_text(it, nx, False)
            indent = len(text) - len(text.lstrip(' '))
            rows.append((line, indent, text[indent:]))
        nonempty = [row for row in rows if row[2]]
        if not nonempty:
            self.editor.grab_focus()
            return
        remove = all(row[2].startswith(prefix) for row in nonempty)
        buf.begin_user_action()
        for line, indent, body in reversed(rows):
            if not body:
                continue
            pos = buf.get_iter_at_line(line).get_offset() + indent
            if remove:
                if body.startswith(prefix):
                    buf.delete(self._iter(pos), self._iter(pos + len(prefix)))
            elif not body.startswith(prefix):
                buf.insert(self._iter(pos), prefix)
        buf.end_user_action()
        self.editor.grab_focus()

    def format_heading(self):
        buf = self.ebuf
        b = buf.get_selection_bounds()
        line = b[0].get_line() if b else buf.get_iter_at_mark(buf.get_insert()).get_line()
        it = buf.get_iter_at_line(line)
        nx = it.copy()
        nx.forward_to_line_end()
        text = buf.get_text(it, nx, False)
        indent = len(text) - len(text.lstrip(' '))
        start = it.get_offset() + indent
        body = text[indent:]
        m = re.match(r'#{1,6} ', body)
        buf.begin_user_action()
        if m:
            buf.delete(self._iter(start), self._iter(start + m.end()))
        else:
            buf.insert(self._iter(start), '# ')
        buf.end_user_action()
        self.editor.grab_focus()

    def format_code(self):
        buf = self.ebuf
        b = buf.get_selection_bounds()
        if b and b[0].get_line() != b[1].get_line():
            text = buf.get_text(b[0], b[1], False)
            s = b[0].get_offset()
            buf.begin_user_action()
            buf.delete(b[0], b[1])
            buf.insert(self._iter(s), '```\n' + text + '\n```')
            buf.end_user_action()
            self.editor.grab_focus()
        else:
            self.format_wrap('`')

    def format_codeblock(self):
        buf = self.ebuf
        b = buf.get_selection_bounds()
        if b:
            text = buf.get_text(b[0], b[1], False)
            s = b[0].get_offset()
            buf.begin_user_action()
            buf.delete(b[0], b[1])
            buf.insert(self._iter(s), '```\n' + text + '\n```')
            buf.end_user_action()
        else:
            self.insert_block('```\n\n```\n', cursor_delta=4)
        self.editor.grab_focus()

    def insert_footnote(self):
        """Footnote label [^N] with document-wide sequential numbering."""
        nums = [int(n) for n in re.findall(r'\[\^(\d+)\]', self.editor_text())]
        s, _e = self._sel_range()
        buf = self.ebuf
        buf.begin_user_action()
        buf.insert(self._iter(s), f'[^{max(nums, default=0) + 1}]')
        buf.end_user_action()
        self.editor.grab_focus()

    def insert_container(self):
        self.insert_block('::: note\n\n:::\n', cursor_delta=4, select_len=4)

    def format_link(self):
        buf = self.ebuf
        s, e = self._sel_range()
        label = buf.get_text(self._iter(s), self._iter(e), False) if e > s else ''
        buf.begin_user_action()
        if e > s:
            buf.delete(self._iter(s), self._iter(e))
        buf.insert(self._iter(s), f'[{label}]()')
        buf.place_cursor(self._iter(s + len(label) + 3))
        buf.end_user_action()
        self.editor.grab_focus()

    def format_image(self):
        buf = self.ebuf
        s, _e = self._sel_range()
        buf.begin_user_action()
        buf.insert(self._iter(s), '![]()')
        buf.place_cursor(self._iter(s + 4))
        buf.end_user_action()
        self.editor.grab_focus()

    def insert_block(self, text, cursor_delta=0, select_len=0):
        buf = self.ebuf
        b = buf.get_selection_bounds()
        s = b[0].get_offset() if b else buf.get_iter_at_mark(buf.get_insert()).get_offset()
        before = buf.get_text(self._iter(s - 1), self._iter(s), False) if s > 0 else '\n'
        prefix = '' if before in ('\n', '') else '\n'
        buf.begin_user_action()
        if b:
            buf.delete(b[0], b[1])
        buf.insert(self._iter(s), prefix + text)
        pos = s + len(prefix) + cursor_delta
        if select_len:
            buf.select_range(self._iter(pos), self._iter(pos + select_len))
        else:
            buf.place_cursor(self._iter(pos))
        buf.end_user_action()
        self.editor.grab_focus()

    def insert_table(self):
        self.insert_block('| A | B |\n|---|---|\n|  |  |\n', cursor_delta=2, select_len=1)

    def insert_hr(self):
        self.insert_block('---\n', cursor_delta=4)

    def update_title(self):
        """Window title for the taskbar; the title bar is occupied by tabs."""
        name = os.path.basename(self.path) if self.path else 'untitled'
        mark = ' •' if self.ebuf.get_modified() else ''
        self.win.set_title(f'{name}{mark} — {APP}')

    def update_status(self):
        it = self.ebuf.get_iter_at_mark(self.ebuf.get_insert())
        words, chars = self.counts
        self.pos_label.set_text(
            f'line {it.get_line() + 1}, column {it.get_line_offset() + 1} · '
            f'{words} words · {chars} chars')

    def set_message(self, text, error=False):
        ctx = self.msg_label.get_style_context()
        if error:
            ctx.add_class('error')
        else:
            ctx.remove_class('error')
        self.msg_label.set_text(text)

    def render_now(self):
        if self.render_timeout:
            GLib.source_remove(self.render_timeout)
            self.render_timeout = 0
        t0 = time.monotonic()
        text = self.editor_text()
        blocks, _refs = parse_document(text)
        if not self.ctx['tags']:
            self.ctx['tags'] = build_tags(self.pbuf, theme_palette(self.preview))
        self._rendering = True
        try:
            self.ctx['base_dir'] = (os.path.dirname(self.path) if self.path
                                    else self.conf.last_dir)
            avail = max(0, self.preview.get_allocated_width() - 2 * PREVIEW_MARGIN_PX)
            self.ctx['img_width'] = max(80, avail)
            self.ctx['table_width'] = max(20, int(avail / (self.conf.font_size * 0.72))) \
                if avail else 80
            render_preview(self.pbuf, blocks, self.ctx)
        finally:
            self._rendering = False
        self.hold_preview()
        self.sync_ed_to_pv()
        self.render_ms = (time.monotonic() - t0) * 1000
        self.counts = (len(text.split()), len(text))
        self.update_status()


def gui_main(files=None, ipc=None):
    apply_css()
    Gtk.Window.set_default_icon_name('accessories-text-editor')
    win = MainWindow(files, ipc)
    Gtk.main()
    win.shutdown()
    return 0


# ---------------- entry points ----------------

USAGE = '''os-md.py — markdown editor with live preview

Usage:
  os-md.py [FILE.md ...]    open files in tabs of a single window
  os-md.py render FILE.md   render plain text to stdout
  os-md.py --help           show this help
'''

CLI_COMMANDS = ('render',)


def parse_cli(argv):
    options = {'command': '', 'files': [], 'help': False, 'error': ''}
    for arg in argv:
        if arg in ('--help', '-h'):
            options['help'] = True
        elif arg.startswith('-'):
            options['error'] = f'unknown flag: {arg}'
        elif not options['command'] and arg in CLI_COMMANDS:
            options['command'] = arg
        else:
            options['files'].append(arg)
    return options


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    options = parse_cli(argv)
    if options['help']:
        print(USAGE)
        return 0
    if options['error']:
        print(options['error'], file=sys.stderr)
        print('Help: os-md.py --help', file=sys.stderr)
        return 2
    command = options['command']
    if command == 'render':
        if not options['files']:
            print('render: a file is required', file=sys.stderr)
            return 2
        text, info = read_source(options['files'][0])
        if text is None:
            print(f'{APP}: {options["files"][0]}: {info}', file=sys.stderr)
            return 1
        blocks, _refs = parse_document(text)
        print('\n'.join(render_plain(blocks)))
        return 0
    if not GTK_OK:
        print(f'{APP}: requires python-gobject, GTK 3 and gtksourceview4: {GTK_ERR}',
              file=sys.stderr)
        return 3
    instance = acquire_instance(options['files'])
    if instance == 'sent':
        return 0        # the running editor accepted the files into tabs
    if instance is None:
        print(f'{APP}: window is running but not responding to requests', file=sys.stderr)
        return 1
    return gui_main(options['files'], instance)


if __name__ == '__main__':
    sys.exit(main())
