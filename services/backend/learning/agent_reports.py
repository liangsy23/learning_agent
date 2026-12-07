"""Present actual native reports without executing their HTML."""
import re
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urlsplit


class ReferenceLinks(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.current, self.anchor = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == "li":
            value = dict(attrs).get("id", "")
            self.anchor = value if re.fullmatch(r"ref-[a-zA-Z0-9_-]{1,120}", value) else None
        if tag == "a":
            href = dict(attrs).get("href", "")
            if urlsplit(href).scheme in ("https", "http"):
                self.current = {"url": href, "title": ""}
                if self.anchor:
                    self.current["anchors"] = [self.anchor]

    def handle_data(self, text):
        if self.current is not None:
            self.current["title"] += text

    def handle_endtag(self, tag):
        if tag == "a" and self.current is not None:
            prior = next((v for v in self.links if v["url"] == self.current["url"]), None)
            if prior is None:
                self.links.append(self.current)
            elif self.current.get("anchors"):
                prior["anchors"] = list(dict.fromkeys(prior.get("anchors", []) + self.current["anchors"]))
            self.current = None
        if tag == "li":
            self.anchor = None


def report_document(text):
    # Native 1.7.4 appends HTML references to its Markdown. Preserve only real
    # links as data; the shared viewer sanitizes the Markdown independently.
    pattern = r'<details\b[^>]*\bid=["\x27]references["\x27][^>]*>[\s\S]*?</details>'
    references = ReferenceLinks()
    for match in re.finditer(pattern, text, re.IGNORECASE):
        references.feed(match.group())
    body = re.sub(pattern, "", text, flags=re.IGNORECASE).strip()
    body = re.sub(r"<br\s*/?>", "\n", body, flags=re.IGNORECASE)
    heading = re.search(r"^#\s+(.+)$", body, re.MULTILINE)
    return {"title": unescape(heading.group(1))[:160] if heading else "研究报告",
            "markdown": body, "references": references.links}
