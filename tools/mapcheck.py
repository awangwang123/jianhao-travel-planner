# -*- coding: utf-8 -*-
"""Collect generated map rasters by SVG and enclosing route-book section."""
from html.parser import HTMLParser


class MapParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.sections = []
        self.svg = []
        self.maps = []
        self.baseimg_count = 0
        self.route_count = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "section":
            self.sections.append(a.get("id") or "")
        elif tag == "svg":
            classes = (a.get("class") or "").split()
            self.route_count += "route-svg" in classes
            sources = [] if "zoomable" in classes else None
            self.svg.append(sources)
            if sources is not None:
                identity = next((x for x in reversed(self.sections) if x), "未命名区块")
                self.maps.append((identity, sources))
        elif tag == "image" and self.svg:
            href = a.get("href") or a.get("xlink:href") or ""
            self.baseimg_count += href.startswith("data:image/png;base64,")
            if self.svg[-1] is not None:
                self.svg[-1].append(href)

    def handle_endtag(self, tag):
        if tag == "section" and self.sections:
            self.sections.pop()
        elif tag == "svg" and self.svg:
            self.svg.pop()


def inspect_basemaps(html):
    parser = MapParser()
    parser.feed(html)
    parser.close()
    return parser
