"""WordPress HTML to Dev.to Markdown, standard library only."""
from __future__ import annotations

import html
import re
from html.parser import HTMLParser

_VOID = {"br", "hr", "img", "input", "meta", "link", "col"}
_TABLE_TAGS = {"table"}


def escape_liquid(s: str) -> str:
    """Wrap prose containing Liquid openers in raw tags so Dev.to leaves it alone.

    Not used for code: Dev.to (Forem) already wraps code blocks and inline code in raw tags
    itself, and a second wrapping would nest them (a Liquid error) or show as text.
    """
    if "{%" in s or "{{" in s:
        return "{% raw %}" + s + "{% endraw %}"
    return s


def _esc_text(s: str) -> str:
    s = s.replace("\\", "\\\\")
    for ch in "*_`":
        s = s.replace(ch, "\\" + ch)
    # Entities were unescaped; put angle brackets back so prose like "the <div> tag" stays text.
    return s.replace("<", "&lt;").replace(">", "&gt;")


def _attrs_str(attrs) -> str:
    return "".join(
        f' {k}="{html.escape(v or "", quote=True)}"' if v is not None else f" {k}"
        for k, v in attrs
    )


class _Converter(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks: list[str] = []
        self.buf: list[str] = []      # inline text of the current block
        self.stack: list[tuple] = []  # open elements we care about
        self.lists: list[dict] = []   # {"ordered": bool, "n": int}
        self.link_href: list[str] = []
        self.pre: list[str] | None = None
        self.pre_lang = ""
        self.raw: list[str] | None = None  # raw html capture (tables)
        self.raw_depth = 0
        self.quote = 0

    # ---- helpers
    def _li(self):
        """The innermost open list item, as a mutable ["li", emitted], or None."""
        for el in reversed(self.stack):
            if el[0] == "li":
                return el
            if el[0] != "code":
                return None
        return None

    def _emit_li(self, li, text: str):
        indent = "    " * max(len(self.lists) - 1, 0)
        if not li[1]:
            lst = self.lists[-1] if self.lists else {"ordered": False, "n": 0}
            lst["n"] += 1
            marker = f"{lst['n']}. " if lst["ordered"] else "- "
            self.blocks.append(("LI", indent + marker + text))
            li[1] = True
        elif text:
            self.blocks.append(("LI", indent + "   " + text))

    def _flush(self, prefix: str = ""):
        text = "".join(self.buf).strip()
        self.buf = []
        if text:
            if self.quote:
                text = "\n".join("> " + ln for ln in text.splitlines())
            self.blocks.append(prefix + text)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self.raw is not None:
            self.raw.append(f"<{tag}{_attrs_str(attrs)}>")
            if tag in _TABLE_TAGS:
                self.raw_depth += 1
            return
        if tag in _TABLE_TAGS:
            self._flush()
            self.raw = [f"<{tag}{_attrs_str(attrs)}>"]
            self.raw_depth = 1
            return
        if self.pre is not None:
            if tag == "code":
                m = re.search(r"(?:language|lang)-(\w+)", a.get("class") or "")
                if m:
                    self.pre_lang = m.group(1)
            elif tag == "br":
                self.pre.append("\n")
            return
        if tag == "pre":
            self._flush()
            self.pre = []
            self.pre_lang = ""
        elif re.fullmatch(r"h[1-6]", tag):
            self._flush()
            self.stack.append((tag,))
        elif tag in ("p", "div"):
            if self._li() is not None:
                if self.buf:
                    self.buf.append(" ")
            else:
                self._flush()
        elif tag == "blockquote":
            self._flush()
            self.quote += 1
        elif tag in ("ul", "ol"):
            li = self._li()
            if li is not None:  # nested list: the parent item's text goes out first
                text = "".join(self.buf).strip()
                self.buf = []
                if text or not li[1]:
                    self._emit_li(li, text)
            else:
                self._flush()
            self.lists.append({"ordered": tag == "ol", "n": 0, "items": []})
        elif tag == "li":
            self._flush()
            self.stack.append(["li", False])
        elif tag in ("em", "i"):
            self.buf.append("*")
        elif tag in ("strong", "b"):
            self.buf.append("**")
        elif tag == "code":
            self.buf.append("`")
            self.stack.append(("code", len(self.buf)))
        elif tag == "a":
            self.link_href.append(a.get("href") or "")
            self.buf.append("[")
        elif tag == "img":
            alt = (a.get("alt") or "").replace("]", "")
            self.buf.append(f"![{alt}]({a.get('src') or ''})")
        elif tag == "br":
            self.buf.append("  \n")
        elif tag == "hr":
            self._flush()
            self.blocks.append("---")

    def handle_endtag(self, tag):
        if self.raw is not None:
            self.raw.append(f"</{tag}>")
            if tag in _TABLE_TAGS:
                self.raw_depth -= 1
                if self.raw_depth == 0:
                    self.blocks.append(escape_liquid("".join(self.raw)))
                    self.raw = None
            return
        if self.pre is not None:
            if tag == "pre":
                code = "".join(self.pre).strip("\n")
                self.blocks.append(f"```{self.pre_lang}\n{code}\n```")
                self.pre = None
            return
        if re.fullmatch(r"h[1-6]", tag):
            self._flush("#" * int(tag[1]) + " ")
            if self.stack and self.stack[-1][0] == tag:
                self.stack.pop()
        elif tag in ("p", "div"):
            if self._li() is None:
                self._flush()
        elif tag == "blockquote":
            self._flush()
            self.quote = max(0, self.quote - 1)
        elif tag == "li":
            li = self._li()
            text = "".join(self.buf).strip()
            self.buf = []
            if li is not None:
                if text or not li[1]:
                    if text or li[1]:
                        self._emit_li(li, text)
                while self.stack and self.stack[-1][0] != "li":
                    self.stack.pop()
                if self.stack:
                    self.stack.pop()
            elif text:
                self.blocks.append(("LI", "- " + text))
        elif tag in ("ul", "ol"):
            self._flush()
            if self.lists:
                self.lists.pop()
            self.blocks.append(("LISTEND",))
        elif tag in ("em", "i"):
            self.buf.append("*")
        elif tag in ("strong", "b"):
            self.buf.append("**")
        elif tag == "code":
            if self.stack and self.stack[-1][0] == "code":
                self.stack.pop()
            self.buf.append("`")
        elif tag == "a":
            href = self.link_href.pop() if self.link_href else ""
            self.buf.append(f"]({href})")

    def handle_data(self, data):
        if self.raw is not None:
            self.raw.append(html.escape(data, quote=False))
        elif self.pre is not None:
            self.pre.append(data)
        elif self.stack and self.stack[-1][0] == "code":
            self.buf.append(data)  # inline code: no markdown or Liquid escaping (Dev.to does it)
        else:
            data = re.sub(r"\s+", " ", data)
            self.buf.append(escape_liquid(_esc_text(data)))


def html_to_markdown(source: str) -> str:
    p = _Converter()
    p.feed(source)
    p.close()
    p._flush()
    out: list[str] = []
    for b in p.blocks:
        if isinstance(b, tuple):
            if b[0] == "LI":
                if out and isinstance(out[-1], list):
                    out[-1].append(b[1])
                else:
                    out.append([b[1]])
            continue
        out.append(b)
    return "\n\n".join("\n".join(b) if isinstance(b, list) else b for b in out).strip() + "\n"
