"""Check one self-contained HTML file without rendering it.

Reads the markup, <style> blocks and inline styles in a single file. It does not
follow linked local stylesheets or scripts, and it does not understand React,
Tailwind or other source files that need a build step.
"""

import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit


TITLES = (
    "Raw colors outside tokens", "Named CSS colors",
    "Light and dark from one token set", "Theme token coverage", "Small text",
    "Type scale spread", "Em dash in visible text", "Sparkle and starburst",
    "Placeholder content", "Motion safety", "Phone fit", "Icon stroke weights",
    "Tabular numbers", "External requests", "Names for images and controls",
    "Document basics",
)
LEVELS = ("FAIL", "WARN", "PASS", "INFO", "SKIP")
VOID = set("area base br col embed hr img input link meta param source track wbr".split())
HIDDEN_TEXT = {"script", "style", "template", "noscript"}
SVG_COLORS = {"fill", "stroke", "stop-color", "flood-color", "color"}
TEXT_ATTRIBUTES = {"alt", "title", "aria-label", "placeholder"}
NAMED_COLORS = set("""
aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond
blue blueviolet brown burlywood cadetblue chartreuse chocolate coral cornflowerblue
cornsilk crimson cyan darkblue darkcyan darkgoldenrod darkgray darkgreen darkgrey
darkkhaki darkmagenta darkolivegreen darkorange darkorchid darkred darksalmon
darkseagreen darkslateblue darkslategray darkslategrey darkturquoise darkviolet
deeppink deepskyblue dimgray dimgrey dodgerblue firebrick floralwhite forestgreen
fuchsia gainsboro ghostwhite gold goldenrod gray green greenyellow grey honeydew
hotpink indianred indigo ivory khaki lavender lavenderblush lawngreen lemonchiffon
lightblue lightcoral lightcyan lightgoldenrodyellow lightgray lightgreen lightgrey
lightpink lightsalmon lightseagreen lightskyblue lightslategray lightslategrey
lightsteelblue lightyellow lime limegreen linen magenta maroon mediumaquamarine
mediumblue mediumorchid mediumpurple mediumseagreen mediumslateblue
mediumspringgreen mediumturquoise mediumvioletred midnightblue mintcream mistyrose
moccasin navajowhite navy oldlace olive olivedrab orange orangered orchid
palegoldenrod palegreen paleturquoise palevioletred papayawhip peachpuff peru pink
plum powderblue purple rebeccapurple red rosybrown royalblue saddlebrown salmon
sandybrown seagreen seashell sienna silver skyblue slateblue slategray slategrey
snow springgreen steelblue tan teal thistle tomato turquoise violet wheat white
whitesmoke yellow yellowgreen
""".split())
COLOR_FUNCTIONS = {"rgb", "rgba", "hsl", "hsla", "oklch", "oklab", "color"}
SPARKLE = re.compile(
    r"[\u2728\u2726\u2727\u2729\u272a\u2734-\u2739\u2747\U0001f31f\U0001f4ab]"
    r"|(?<![^\W_])(?:sparkles?|starburst|twinkle)(?![^\W_])", re.I,
)
PLACEHOLDER = re.compile(
    r"\b(?:TODO|TBD|FIXME|XXX)\b|\bXX%(?!\w)|\$X\b"
    r"|\b(?:lorem\s+ipsum|dolor\s+sit\s+amet|john\s+doe|jane\s+doe|"
    r"yourcompany|placeholder\s+text)\b", re.I,
)
# Common in real docs and demos, so only --strict-placeholders reports them.
SAMPLE_NAMES = re.compile(r"\b(?:acme|example\.com)\b", re.I)
CASE_SENSITIVE = {"TODO", "TBD", "FIXME", "XXX"}
NUMERIC_TEXT = re.compile(r"(?:[+-]?\$?|\$[+-])(?:\d+(?:[.,]\d+)*|\.\d+)[%xkM]?")
NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?"
DIMENSION = re.compile(rf"({NUMBER})(px|pt|rem|em)", re.I)
SIZES = {"px": 11, "pt": 8.5, "rem": 0.6875, "em": 0.6875}
VIEWBOXES = {("0", "0", size, size): f"{size}x{size}" for size in ("24", "20", "16")}
ATTRIBUTES = re.compile(r"""([^\s=/<>"']+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?""")
ENTITY = re.compile(r"&(?:#[xX][0-9a-fA-F]+;?|#\d+;?|[^\t\n\f <&#;]{1,32};?)")
QUOTED = r'''"(?:\\[\s\S]|[^"\\])*(?:"|$)|'(?:\\[\s\S]|[^'\\])*(?:'|$)'''
COMMENT_OR_STRING = re.compile(r"/\*[\s\S]*?(?:\*/|$)|" + QUOTED)
CSS_PUNCTUATION = re.compile(QUOTED + r"|\\[\s\S]|[()\[\]{};]")
DECLARATION = re.compile(r"\s*((?:--)?[-a-zA-Z_\u0080-\uffff][\w-]*)\s*:\s*")
VALUE_TOKEN = re.compile(QUOTED + r"|\\[\s\S]|#[\w-]+|[-\w]+\(?|[()]")
HEX_COLOR = re.compile(r"#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})", re.I)
VAR_TERM = re.compile(rf"VAR|{NUMBER}(?:%|deg|grad|rad|turn)?|[\s*/,()+-]+", re.I)
ALPHA = re.compile(rf"\s*(?:/|,)\s*{NUMBER}%?\s*$", re.I)
IMPORT = re.compile(r"@import\s+", re.I)
EXTERNAL = re.compile(r"(?:https?:)?//", re.I)
MEDIA_THEME = re.compile(r"\(\s*prefers-color-scheme\s*:\s*(dark|light)\s*\)", re.I)
DATA_THEME = re.compile(
    r"""\[\s*data-theme\s*=\s*(?:"(dark|light)"|'(dark|light)'|(dark|light))"""
    r"\s*(?:[is]\s*)?\]", re.I,
)
MOTION_MEDIA = re.compile(
    r"@media\s*\(\s*prefers-reduced-motion\s*:\s*(reduce|no-preference)\s*\)", re.I,
)
MIN_WIDTH = re.compile(r"\(\s*min-width\s*:", re.I)
KEYFRAMES = re.compile(r"@(?:-\w+-)?keyframes\b", re.I)
SELECTOR_PART = re.compile(QUOTED + r"|\\[\s\S]|[()\[\],]")
SELECTOR_BOUNDARY = re.compile(QUOTED + r"|\\[\s\S]|[()\[\]]|[\s>+~]+")
ROOT_SELECTOR = re.compile(r"^(?:html|body|:root)(?=$|[.#:\[])", re.I)
ANIMATION = {"animation", "animation-name"}


def compact(value):
    # Remove control characters that could interfere with terminal output.
    return " ".join("".join(
        char if char.isprintable() else " " for char in value
    ).split())


def snippet(value, start, end):
    left = max(0, start - 20)
    right = min(len(value), max(end + 20, start + 21))
    return ("…" if left else "") + value[left:right] + ("…" if right < len(value) else "")


@dataclass
class Span:
    text: str
    start: int
    entities: tuple = ()

    def offset(self, index):
        entity = bisect_right(self.entities, (index, float("inf"))) - 1
        if entity >= 0:
            _, decoded_end, raw_start, raw_end = self.entities[entity]
            if index < decoded_end:
                return self.start + raw_start
            index += raw_end - decoded_end
        return self.start + index


def decoded_span(value, start):
    if "&" not in value:
        return Span(value, start)
    parts = []
    entities = []
    cursor = shift = 0
    for match in ENTITY.finditer(value):
        decoded = unescape(match[0])
        if decoded == match[0]:
            continue
        parts.extend((value[cursor:match.start()], decoded))
        decoded_start = match.start() - shift
        decoded_end = decoded_start + len(decoded)
        entities.append((decoded_start, decoded_end, match.start(), match.end()))
        cursor = match.end()
        shift = cursor - decoded_end
    parts.append(value[cursor:])
    return Span("".join(parts), start, tuple(entities))


@dataclass
class Element:
    tag: str
    start: int
    attrs: dict
    visible: bool
    in_svg: bool
    in_title: bool
    children: list = field(default_factory=list)
    has_text: bool = False
    style_start: int = 0

    def value(self, name):
        attr = self.attrs.get(name)
        return attr.text if attr else ""


class Document(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=False)
        self.source = source
        self.lines = [0] + [match.end() for match in re.finditer("\n", source)]
        self.elements = []
        self.text = []
        self.styles = []
        self.stack = []
        self.pending = None
        self.feed(source)
        self.close()
        self.flush_text()
        # HTMLParser can retain an unterminated raw-text element at EOF.
        if self.stack and self.stack[-1].tag == "style":
            element = self.stack[-1]
            if element.style_start < len(source):
                self.add_style(element.style_start, len(source))

    def source_offset(self):
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def finding(self, offset, value):
        return bisect_right(self.lines, offset), compact(value)[:100]

    def flush_text(self):
        if self.pending is None:
            return
        start, end = self.pending
        self.pending = None
        parent = self.stack[-1] if self.stack else None
        if parent and parent.tag == "style":
            return
        visible = not parent or parent.visible
        is_title = bool(parent and parent.in_title)
        if visible or is_title:
            span = decoded_span(self.source[start:end], start)
            self.text.append((span, visible, is_title))
            if span.text.strip():
                for element in reversed(self.stack):
                    if element.tag == "title" or visible:
                        if element.has_text:
                            break
                        element.has_text = True
                    if element.tag == "title":
                        break

    def add_style(self, start, end):
        self.styles.append(Span(self.source[start:end], start))

    def open_element(self, tag, attrs, closed=False):
        self.flush_text()
        start = self.source_offset()
        raw = self.get_starttag_text()
        name_end = re.match(r"<[^\s/>]+", raw).end()
        positions = list(ATTRIBUTES.finditer(raw, name_end))
        attributes = {}
        for index, (name, value) in enumerate(attrs):
            if name in attributes:
                continue
            match = positions[index] if index < len(positions) else None
            if match and match[1].lower() != name:
                match = None
            group = next((i for i in (2, 3, 4) if match and match[i] is not None), None)
            if group is not None:
                attributes[name] = decoded_span(match[group], start + match.start(group))
            else:
                attributes[name] = Span(value or "", start + (match.start() if match else 0))
        parent = self.stack[-1] if self.stack else None
        in_svg = tag == "svg" or bool(parent and parent.in_svg and parent.tag != "foreignobject")
        visible = ((not parent or parent.visible) and tag not in HIDDEN_TEXT
                   and not (in_svg and tag == "defs"))
        node = Element(tag, start, attributes, visible, in_svg,
                       tag == "title" or bool(parent and parent.in_title))
        self.elements.append(node)
        if parent:
            parent.children.append(node)
        if tag == "style":
            node.style_start = start + len(raw)
        if tag not in VOID and not closed:
            self.stack.append(node)

    def handle_starttag(self, tag, attrs):
        self.open_element(tag, attrs)

    def handle_startendtag(self, tag, attrs):
        self.open_element(tag, attrs, closed=True)

    def handle_endtag(self, tag):
        self.flush_text()
        for index in range(len(self.stack) - 1, -1, -1):
            element = self.stack[index]
            if element.tag == tag:
                if tag == "style":
                    self.add_style(element.style_start, self.source_offset())
                del self.stack[index:]
                break

    def handle_data(self, data):
        start = self.source_offset()
        self.pending = (self.pending[0] if self.pending else start, start + len(data))

    def reference(self, name, prefix):
        start = self.source_offset()
        end = start + len(prefix) + len(name)
        if self.source[end:end + 1] == ";":
            end += 1
        self.handle_data(self.source[start:end])

    def handle_entityref(self, name):
        self.reference(name, "&")

    def handle_charref(self, name):
        self.reference(name, "&#")

    def handle_comment(self, data):
        self.flush_text()

    def handle_decl(self, decl):
        self.flush_text()

    def handle_pi(self, data):
        self.flush_text()

    def unknown_decl(self, data):
        self.flush_text()

    def parse_marked_section(self, index, report=1):
        try:
            return super().parse_marked_section(index, report)
        except (AssertionError, NotImplementedError):  # Older HTMLParser versions (3.9) reject unknown marked sections.
            end = self.rawdata.find(">", index)
            if end >= 0:
                self.flush_text()
            return end + 1 if end >= 0 else -1


@dataclass
class Declaration:
    name: str
    value: str
    span: Span
    index: int
    value_index: int

    @property
    def token(self):
        return self.name.startswith("--")

    def offset(self, value_index=0):
        return self.span.offset(self.value_index + value_index)

    def example(self, document):
        return document.finding(self.span.offset(self.index), f"{self.name}: {self.value}")


@dataclass
class Rule:
    header: str
    offset: int
    inline: bool = False
    themes: frozenset = frozenset()
    reduced: bool = False
    wide: bool = False
    declarations: list = field(default_factory=list)
    guarded: bool = False
    in_keyframes: bool = False


def strip_comments(value):
    return COMMENT_OR_STRING.sub(
        lambda match: re.sub(r"[^\r\n]", " ", match[0])
        if match[0].startswith("/*") else match[0], value,
    )


def parse_css(span, inline_tag=""):
    code = strip_comments(span.text)
    root = Rule(inline_tag, span.start, bool(inline_tag))
    rules = [root]
    stack = [root]
    imports = []
    start = 0
    group = []
    value_braces = 0

    def declaration(end):
        part = code[start:end]
        match = DECLARATION.match(part)
        if match:
            name = match[1]
            value = re.sub(r"\s*!\s*important\s*$", "", part[match.end():], flags=re.I).strip()
            stack[-1].declarations.append(Declaration(
                name if name.startswith("--") else name.lower(), value, span,
                start + match.start(1), start + match.end(),
            ))
        elif IMPORT.match(part.lstrip()):
            imports.append((part.lstrip(), start + len(part) - len(part.lstrip()), span))

    for match in CSS_PUNCTUATION.finditer(code):
        char = match[0]
        if char in ("(", "["):
            group.append(")" if char == "(" else "]")
        elif group and char == group[-1]:
            group.pop()
        elif not group and char == "{":
            custom = DECLARATION.match(code, start, match.start())
            if value_braces or (custom and custom[1].startswith("--")):
                value_braces += 1
                continue
            header = code[start:match.start()].strip()
            parent = stack[-1]
            media = bool(re.match(r"@media\b", header, re.I))
            motion_media = MOTION_MEDIA.fullmatch(header) if media else None
            preference = motion_media[1].lower() if motion_media else ""
            themes = set(parent.themes)
            if media:
                themes.update((theme.lower(), "media") for theme in MEDIA_THEME.findall(header))
            elif not header.startswith("@"):
                themes.update((next(filter(None, theme)).lower(), "selector")
                              for theme in DATA_THEME.findall(header))
            rule = Rule(
                header, span.offset(start + len(code[start:match.start()])
                                    - len(code[start:match.start()].lstrip())),
                root.inline, frozenset(themes), parent.reduced or preference == "reduce",
                parent.wide or (media and bool(MIN_WIDTH.search(header))),
                guarded=parent.guarded or preference == "no-preference",
                in_keyframes=parent.in_keyframes or bool(KEYFRAMES.match(header)),
            )
            stack.append(rule)
            rules.append(rule)
            start = match.end()
        elif not group and char == "}" and value_braces:
            value_braces -= 1
        elif not group and not value_braces and char in (";", "}"):
            declaration(match.start())
            if char == "}" and len(stack) > 1:
                stack.pop()
            start = match.end()
    declaration(len(code))
    return rules, imports


def value_tokens(value):
    """Yield CSS words, strings, and complete functions with their offsets."""
    tokens = list(VALUE_TOKEN.finditer(value))
    ends = {}
    opened = []
    for index, token in enumerate(tokens):
        if token[0].endswith("(") and not token[0].startswith(("\\", '"', "'")):
            opened.append(index)
        elif token[0] == ")" and opened:
            ends[opened.pop()] = index
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if index in ends:
            close = tokens[ends[index]]
            yield token[0][:-1], token.start(), close.end(), token.end(), close.start()
            index = ends[index] + 1
        else:
            yield token[0], token.start(), token.end(), None, None
            index += 1


def variable_color(args):
    def calculated(value):
        terms = []
        cursor = 0
        for word, start, end, inner, _ in value_tokens(value):
            if word.lower() == "var" and inner is not None:
                terms.extend((value[cursor:start], "VAR"))
                cursor = end
        if not terms:
            return False
        expression = "".join(terms) + value[cursor:]
        position = 0
        while position < len(expression):
            match = VAR_TERM.match(expression, position)
            if not match:
                return False
            position = match.end()
        return True

    parts = []
    cursor = 0
    for word, start, end, inner, close in value_tokens(args):
        if inner is None:
            continue
        if word.lower() == "var" or (word.lower() == "calc" and calculated(args[inner:close])):
            parts.append(args[cursor:start])
            cursor = end
    if not parts:
        return False
    tail = args[cursor:]
    return all(not part.strip(" \t\n\r\f,/") for part in parts) and (
        not tail.strip() or bool(ALPHA.fullmatch(tail))
    )


def colors(value):
    """Yield (raw or named, offset, spelling) outside strings, references and vars."""
    pending = [(value, 0)]
    while pending:
        piece, base = pending.pop()
        for word, start, end, inner, close in value_tokens(piece):
            name = word.lower()
            if inner is not None:
                if name in COLOR_FUNCTIONS:
                    if not variable_color(piece[inner:close]):
                        yield "raw", base + start, piece[start:end]
                elif name not in {"var", "url"}:
                    pending.append((piece[inner:close], base + inner))
            elif name in NAMED_COLORS or HEX_COLOR.fullmatch(word):
                yield "named" if name in NAMED_COLORS else "raw", base + start, word


def color_and_theme_checks(document, rules, profile, max_raw_colors):
    raw, named, theme_colors, gaps = [], [], [], []
    scopes = defaultdict(dict)
    token_count = 0
    for rule in rules:
        for scope in rule.themes:
            scopes[scope]
        for decl in rule.declarations:
            if decl.token:
                token_count += 1
                for scope in rule.themes:
                    scopes[scope].setdefault(decl.name, decl)
                continue
            matches = list(colors(decl.value))
            for kind, index, spelling in matches:
                findings = raw if kind == "raw" else named
                findings.append(document.finding(decl.offset(index), f"{decl.name}: {spelling}"))
            if rule.themes and (matches or decl.name in SVG_COLORS or decl.name.endswith("-color")):
                theme_colors.append(decl.example(document))
    for element in document.elements:
        if element.in_svg:
            for name, span in element.attrs.items():
                if name in SVG_COLORS:
                    for kind, index, spelling in colors(span.text):
                        findings = raw if kind == "raw" else named
                        findings.append(document.finding(span.offset(index), f"{name}={spelling}"))

    for theme in ("dark", "light"):
        media = scopes.get((theme, "media"))
        selector = scopes.get((theme, "selector"))
        if media is not None and selector is not None:
            for present, other, missing in ((media, selector, "[data-theme]"),
                                            (selector, media, "@media")):
                for token in sorted(present.keys() - other.keys()):
                    decl = present[token]
                    gaps.append(document.finding(decl.span.offset(decl.index),
                                                 f"{theme}: {token} missing from {missing}"))

    over_limit = max_raw_colors is not None and len(raw) > max_raw_colors
    yield result(1, "FAIL" if over_limit else warn(raw),
                 f"{len(raw)} raw colors outside tokens."
                 + (f" The limit is {max_raw_colors}." if over_limit else "")
                 + (" Put colors in tokens." if raw else ""), raw)
    yield result(2, warn(named), f"{len(named)} named colors outside tokens.", named)
    if profile == "email":
        yield skipped(3)
        yield skipped(4)
        return
    if not token_count:
        yield result(3, "INFO", "no color tokens found")
    else:
        has_overrides = any(scopes.values())
        findings = theme_colors.copy()
        if not has_overrides:
            summary = "No light or dark theme re-declares tokens."
            if theme_colors:
                summary += f" {len(theme_colors)} color declarations are outside tokens in theme blocks."
            findings.append((1, "No light or dark token override"))
        else:
            summary = (f"{len(theme_colors)} color declarations outside tokens in theme blocks."
                       if theme_colors else "Theme overrides re-declare tokens.")
        yield result(3, warn(findings), summary, findings)
    yield result(4, warn(gaps), f"{len(gaps)} differences between matching theme mechanisms.", gaps)


def size_and_text_checks(document, rules, no_em_dashes, no_sparkles, strict_placeholders):
    small = []
    sizes = set()
    for rule in rules:
        for decl in rule.declarations:
            if decl.name != "font-size":
                continue
            value = compact(decl.value).lower()
            if value:
                sizes.add(value)
            match = DIMENSION.fullmatch(value)
            if match and float(match[1]) < SIZES[match[2]]:
                small.append(decl.example(document))
    yield result(5, warn(small), f"{len(small)} font sizes are below the minimum.", small)
    yield result(6, "INFO", f"{len(sizes)} distinct font sizes: "
                 + ", ".join(sorted(sizes)[:20]), count=len(sizes))

    dashes, sparkles, placeholders, numeric = [], [], [], []
    for span, visible, title in document.text:
        if visible or title:
            find_text(document, span, re.finditer("—", span.text), dashes)
        if visible or title:
            find_text(document, span, SPARKLE.finditer(span.text), sparkles)
        if visible:
            matches = (match for match in PLACEHOLDER.finditer(span.text)
                       if match[0].upper() not in CASE_SENSITIVE or match[0] in CASE_SENSITIVE)
            find_text(document, span, matches, placeholders)
            if strict_placeholders:
                find_text(document, span, SAMPLE_NAMES.finditer(span.text), placeholders)
            value = span.text.strip()
            if NUMERIC_TEXT.fullmatch(value) and sum(char.isdecimal() for char in value) >= 2:
                numeric.append(document.finding(span.offset(len(span.text) - len(span.text.lstrip())),
                                                span.text))
    for element in document.elements:
        for name, span in element.attrs.items():
            if name in TEXT_ATTRIBUTES or (name == "content" and element.tag == "meta"
                                           and element.value("name").strip().lower() == "description"):
                find_text(document, span, re.finditer("—", span.text), dashes)
            find_text(document, span, SPARKLE.finditer(span.text), sparkles)
    if no_em_dashes:
        yield result(7, "FAIL" if dashes else "PASS", f"{len(dashes)} em dashes.", dashes)
    else:
        yield skipped(7, "Optional rule. Turn it on with --no-em-dashes.")
    if no_sparkles:
        yield result(8, "FAIL" if sparkles else "PASS",
                     f"{len(sparkles)} sparkle or starburst matches.", sparkles)
    else:
        yield skipped(8, "Optional rule. Turn it on with --no-sparkles.")
    yield result(9, "FAIL" if placeholders else "PASS", f"{len(placeholders)} placeholders.", placeholders)

    tabular = any(
        ("tabular-nums" in decl.value.lower().split()
         and decl.name in {"font-variant-numeric", "font-variant"})
        or (decl.name == "font-feature-settings"
            and re.search(r"""["']tnum["'](?!\s+(?:off|0)\b)""", decl.value, re.I))
        for rule in rules if not rule.inline for decl in rule.declarations
    )
    findings = numeric if len(numeric) >= 8 and not tabular else []
    yield result(13, warn(findings), f"{len(numeric)} numeric text nodes. "
                 + ("Tabular numbers declared." if tabular else "No tabular numbers declared."), findings)


def selector_parts(header):
    parts = []
    start = depth = 0
    for match in SELECTOR_PART.finditer(header):
        if match[0] in ("(", "["):
            depth += 1
        elif match[0] in (")", "]"):
            depth = max(0, depth - 1)
        elif match[0] == "," and not depth:
            parts.append(compact(header[start:match.start()]))
            start = match.end()
    parts.append(compact(header[start:]))
    return parts


def motion_check(document, rules, profile):
    if profile == "email":
        return skipped(10)
    unguarded, hidden = [], []
    restores = defaultdict(dict)
    has_reduced = any(rule.reduced for rule in rules if not rule.inline)
    for rule in rules:
        if rule.inline or rule.guarded or rule.in_keyframes:
            continue
        if not has_reduced:
            unguarded.extend(decl.example(document) for decl in rule.declarations
                             if decl.name in ANIMATION and decl.value.lower() not in {"", "none"})
            continue
        if rule.header.startswith("@") or not rule.header:
            continue
        props = {decl.name: decl for decl in rule.declarations}
        selectors = selector_parts(rule.header)
        if rule.reduced:
            for selector in selectors:
                restores[selector].update(props)
        elif "animation" in props and props["animation"].value.lower() not in {"", "none"}:
            for name in ("opacity", "visibility"):
                decl = props.get(name)
                if decl and hides(name, decl.value):
                    hidden.append((decl, selectors))
    if unguarded:
        return result(10, "FAIL", "No prefers-reduced-motion: reduce block for unguarded animations.",
                      unguarded)
    risks = [decl.example(document) for decl, selectors in hidden
             if any(not restores_visibility(restores[selector], decl.name) for selector in selectors)]
    if risks:
        return result(10, "WARN",
                      f"{len(risks)} animated opacity or visibility declarations lack a restore.", risks)
    return result(10, "PASS", "Reduced-motion block found." if has_reduced else "No unguarded animations.")


def hides(name, value):
    if name == "visibility":
        return value.lower() == "hidden"
    return bool(re.fullmatch(NUMBER + "%?", value, re.I)) and float(value.rstrip("%")) == 0


def restores_visibility(props, name):
    decl = props.get(name)
    if decl and decl.value and decl.value.lower() != "collapse" and not hides(name, decl.value):
        return True
    return any(prop in props and props[prop].value.lower() not in {"", "none"}
               for prop in ANIMATION)


def targets_root(selector):
    depth = last = 0
    for match in SELECTOR_BOUNDARY.finditer(selector):
        char = match[0]
        if char in ("(", "["):
            depth += 1
        elif char in (")", "]"):
            depth = max(0, depth - 1)
        elif not depth and (char[0].isspace() or char[0] in ">+~"):
            last = match.end()
    return bool(ROOT_SELECTOR.match(selector[last:]))


def phone_check(document, rules):
    findings = []
    if not any(node.tag == "meta" and node.value("name").strip().lower() == "viewport"
               for node in document.elements):
        findings.append((1, "Missing viewport meta tag"))
    for rule in rules:
        has_max = any(decl.name == "max-width" for decl in rule.declarations)
        root = any(targets_root(part) for part in selector_parts(rule.header))
        for decl in rule.declarations:
            value = decl.value.lower()
            width = decl.name == "width" if rule.inline else (
                decl.name in {"width", "min-width"} and not rule.wide and not has_max
            )
            if width and (match := DIMENSION.fullmatch(value)) and match[2] == "px":
                if float(match[1]) > 375:
                    findings.append(decl.example(document))
            if root and decl.name in {"overflow", "overflow-x"}:
                if value.split()[:1] == ["hidden"]:
                    findings.append(decl.example(document))
    return result(11, warn(findings), f"{len(findings)} phone-fit issues.", findings)


def normalize_number(value):
    if not re.fullmatch(NUMBER, value, re.I):
        return value
    try:
        number = Decimal(value)
        if not number:
            return "0"
        sign, digits, exponent = number.as_tuple()
        # Trim equivalent precision without rounding or expanding large exponents.
        significant = "".join(str(digit) for digit in digits).rstrip("0")
        power = exponent + len(digits) - len(significant)
        normalized = Decimal((sign, tuple(map(int, significant)), power))
        if -6 <= normalized.adjusted() <= 10:
            return format(normalized, "f")
        return str(normalized)
    except (InvalidOperation, ValueError, OverflowError):
        return value


def icon_check(document):
    references = set()
    for node in document.elements:
        if node.in_svg and node.tag == "use":
            target = (node.value("href") or node.value("xlink:href")).strip()
            if target.startswith("#") and len(target) > 1:
                references.add(target[1:])
    groups = defaultdict(list)
    symbols = set()
    for node in document.elements:
        if node.tag == "symbol" and node.in_svg and node.value("id") in references:
            if node.value("id") in symbols:
                continue
            symbols.add(node.value("id"))
        elif node.tag != "svg":
            continue
        viewbox = tuple(normalize_number(part) for part in re.split(r"[\s,]+", node.value("viewbox").strip()))
        group = VIEWBOXES.get(viewbox)
        if not group:
            continue
        widths = set()
        own = node.value("stroke-width").strip()
        if own:
            widths.add(normalize_number(own))
        else:
            children = list(node.children)
            while children:
                child = children.pop()
                if child.tag in {"svg", "defs", "symbol", "foreignobject"}:
                    continue
                width = child.value("stroke-width").strip()
                if width:
                    widths.add(normalize_number(width))
                children.extend(child.children)
        if widths:
            groups[group].append((widths, node.start))
    descriptions = []
    findings = []
    for group, icons in sorted(groups.items()):
        values = Counter(next(iter(widths)) if len(widths) == 1 else "mixed" for widths, _ in icons)
        if len(values) > 1 or "mixed" in values:
            descriptions.append(group + " " + ", ".join(f"{value} ({count})"
                                                        for value, count in sorted(values.items())))
            for widths, offset in icons:
                label = ", ".join(sorted(widths))
                findings.append(document.finding(offset, f"{group} icon, stroke-width: {label}"))
    return result(12, warn(findings), "; ".join(descriptions)
                  or "Stroke widths are consistent within each icon size.", findings)


def unquote(value):
    if value[:1] in {'"', "'"} and value[-1:] == value[:1]:
        return value[1:-1]
    return value


def css_urls(value, quoted_url=False):
    pending = [(value, 0, quoted_url)]
    while pending:
        piece, base, allow_string = pending.pop()
        for token, start, end, inner, close in value_tokens(piece):
            if inner is not None and token.lower() == "url":
                yield unquote(piece[inner:close].strip()), base + start
            elif inner is not None:
                pending.append((piece[inner:close], base + inner, False))
            elif allow_string and token.startswith(('"', "'")):
                yield unquote(token), base + start


def external_check(document, rules, imports):
    hosts = set()
    findings = []

    def add(url, offset):
        url = url.strip()
        if not EXTERNAL.match(url):
            return
        try:
            host = urlsplit(url).hostname
        except ValueError:
            host = None
        if host:
            hosts.add(host)
        before_fragment, marker, fragment = url.partition("#")
        without_query, query, _ = before_fragment.partition("?")
        display = without_query + ("?…" if query else "") + marker + fragment
        findings.append(document.finding(offset, display))

    for node in document.elements:
        if node.tag in {"script", "img", "iframe", "video", "audio", "source"}:
            attr = node.attrs.get("src")
        elif node.tag == "link" and set(node.value("rel").lower().split()) & {
            "stylesheet", "preload", "preconnect", "icon"
        }:
            attr = node.attrs.get("href")
        else:
            attr = None
        if attr:
            add(attr.text, attr.offset(len(attr.text) - len(attr.text.lstrip())))
    for rule in rules:
        for decl in rule.declarations:
            font_src = rule.header.lower() == "@font-face" and decl.name == "src"
            for url, index in css_urls(decl.value, quoted_url=font_src):
                add(url, decl.offset(index))
    for statement, index, span in imports:
        start = IMPORT.match(statement).end()
        for url, relative in css_urls(statement[start:], quoted_url=True):
            add(url, span.offset(index + start + relative))

    summary = f"{len(findings)} external requests"
    if hosts:
        summary += " to " + ", ".join(sorted(hosts))
    return result(14, warn(findings), summary + ".", findings)


def names_and_basics_checks(document):
    unnamed = []
    html = None
    title = False
    for node in document.elements:
        if node.tag == "html" and html is None:
            html = node
        if node.tag == "title" and not node.in_svg and node.visible and node.has_text:
            title = True
        if node.tag == "img" and "alt" not in node.attrs:
            unnamed.append(document.finding(node.start, "<img> is missing alt"))
        if node.tag in {"a", "button"} and not node.has_text and not any(
            node.value(name).strip() for name in ("aria-label", "aria-labelledby", "title")
        ):
            unnamed.append(document.finding(node.start, f"<{node.tag}> has no visible text or label"))
        if node.tag == "svg" and node.value("role").strip().lower() == "img":
            if not node.value("aria-label").strip() and not any(
                child.tag == "title" and child.has_text for child in node.children
            ):
                unnamed.append(document.finding(node.start, '<svg role="img"> has no title or aria-label'))
    yield result(15, warn(unnamed), f"{len(unnamed)} images or controls need names.", unnamed)
    missing = []
    if not title:
        missing.append((1, "Non-empty document title"))
    if html and not html.value("lang").strip():
        missing.append(document.finding(html.start, "Language on <html>"))
    yield result(16, "INFO" if missing else "PASS",
                 "Missing " + ", ".join(label.lower() for _, label in missing) + "."
                 if missing else "Document basics are present.", missing)


def find_text(document, span, matches, findings):
    for match in matches:
        findings.append(document.finding(span.offset(match.start()),
                                         snippet(span.text, match.start(), match.end())))


def warn(findings):
    return "WARN" if findings else "PASS"


def result(number, level, summary, findings=(), count=None):
    return {
        "id": f"C{number:02}", "title": TITLES[number - 1], "level": level,
        "summary": compact(summary), "count": len(findings) if count is None else count,
        "examples": [{"line": line, "snippet": example}
                     for line, example in sorted(findings, key=lambda item: item[0])[:5]],
    }


def skipped(number, reason="skipped for the email profile"):
    return result(number, "SKIP", reason)


def audit(source, file_name, profile="page", *, max_raw_colors=None, no_em_dashes=False,
          no_sparkles=False, strict_placeholders=False):
    document = Document(source)
    rules, imports = [], []
    for span in document.styles:
        style_rules, style_imports = parse_css(span)
        rules.extend(style_rules)
        imports.extend(style_imports)
    for node in document.elements:
        if "style" in node.attrs:
            inline_rules, _ = parse_css(node.attrs["style"], inline_tag=node.tag)
            rules.extend(inline_rules)

    checks = [
        *color_and_theme_checks(document, rules, profile, max_raw_colors),
        *size_and_text_checks(document, rules, no_em_dashes, no_sparkles, strict_placeholders),
        motion_check(document, rules, profile),
        phone_check(document, rules),
        icon_check(document),
        external_check(document, rules, imports),
        *names_and_basics_checks(document),
    ]
    checks.sort(key=lambda check: check["id"])
    levels = Counter(check["level"] for check in checks)
    return {
        "file": file_name, "profile": profile,
        "summary": {level: levels[level] for level in LEVELS}, "checks": checks,
    }


def text_report(report):
    summary = report["summary"]
    totals = ", ".join(f"{summary[level]} {level}" for level in LEVELS)
    yield f"PAGE CHECK {compact(report['file'])}: {totals}"
    for level in ("FAIL", "WARN", "INFO"):
        for check in report["checks"]:
            if check["level"] != level:
                continue
            yield f"{level} {check['id']} {check['title']}: {check['summary']}"
            for example in check["examples"]:
                yield f"  line {example['line']}: {example['snippet']}"
            remaining = check["count"] - len(check["examples"])
            if remaining > 0 and check["examples"]:
                yield f"  ... and {remaining} more"
    skips = [check["id"] for check in report["checks"] if check["level"] == "SKIP"]
    if skips:
        yield "SKIP: " + ", ".join(skips)
    yield "PASS: " + ", ".join(check["id"] for check in report["checks"] if check["level"] == "PASS")


def limit(value):
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Exit codes: 0 no FAIL, 1 at least one FAIL, 2 the file or options could not be read.",
    )
    parser.add_argument("file", type=Path, help="the HTML file to check")
    parser.add_argument("--profile", choices=("page", "email"), default="page",
                        help="email skips the theme and motion checks (default: page)")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    style = parser.add_argument_group("optional style rules, all off by default")
    style.add_argument("--no-em-dashes", action="store_true", help="fail on em dashes in visible text")
    style.add_argument("--no-sparkles", action="store_true", help="fail on sparkle and starburst icons")
    style.add_argument("--max-raw-colors", type=limit, metavar="N",
                       help="fail when more than N colors are written outside tokens")
    style.add_argument("--strict-placeholders", action="store_true",
                       help='also treat "acme" and "example.com" as leftover placeholders')
    args = parser.parse_args(argv)
    try:
        source = args.file.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError, ValueError) as error:
        reason = error.strerror if isinstance(error, OSError) and error.strerror else str(error)
        print(f"page-checker: cannot read {compact(args.file.name)}: {compact(reason)}", file=sys.stderr)
        return 2
    report = audit(
        source, args.file.name, args.profile, max_raw_colors=args.max_raw_colors,
        no_em_dashes=args.no_em_dashes, no_sparkles=args.no_sparkles,
        strict_placeholders=args.strict_placeholders,
    )
    if args.json:
        print(json.dumps(report))
    else:
        print("\n".join(text_report(report)))
    return int(report["summary"]["FAIL"] > 0)


if __name__ == "__main__":
    sys.exit(main())
