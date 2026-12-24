"""Small bounded HTML tree for public procurement listings; scripts never execute."""
import re
from html.parser import HTMLParser


class Element:
    def __init__(self, tag, attrs=(), parent=None):
        self.tag, self.attrs, self.parent, self.children = tag, dict(attrs), parent, []

    def all(self, tag=None, cls=None):
        for child in self.children:
            if isinstance(child, Element):
                if (tag is None or child.tag == tag) and (cls is None or cls in child.attrs.get('class', '').split()):
                    yield child
                yield from child.all(tag, cls)

    def first(self, tag=None, cls=None):
        return next(self.all(tag, cls), None)

    def text(self):
        if self.tag in ('script', 'style', 'noscript'):
            return ''
        parts = [child.text() if isinstance(child, Element) else child for child in self.children]
        return re.sub(r'\s+', ' ', ' '.join(parts)).strip()

    def has(self, cls):
        return cls in self.attrs.get('class', '').split()


class Tree(HTMLParser):
    VOID = {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.root=Element('root'); self.stack=[self.root]; self.count=0
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.count += 1
        if self.count > 100000 or len(self.stack)>180:
            raise ValueError('Слишком сложная структура страницы')
        if tag in ('tr','td','th','li','option') and self.stack[-1].tag == tag:
            self.stack.pop()
        node=Element(tag, attrs, self.stack[-1]); self.stack[-1].children.append(node)
        if tag not in self.VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1,0,-1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, value):
        if self.stack[-1].tag not in ('script','style'):
            self.stack[-1].children.append(value)
