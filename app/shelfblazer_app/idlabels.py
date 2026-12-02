"""How record IDs are shown to people (design section 17.2).

A personal record's key carries its owner (``ST-P17~U7F3K2QA``); that is what files, links and addresses use. People see ``ST-P17``,
and ``ST-P17[AG]`` (the owner's initials, ``views.owner_tags``; the full name on hover) when it is someone else's (``shelfblazer.ids.label``). Pages are written with the keys and this module turns the
keys in the *visible* text of a finished page into labels: text between tags, and the title, aria-label, alt and placeholder of a tag;
never an address (href, action), a value or a data attribute, nor script, style or the hidden text of an import. One place, so that no
template has to remember it; ``tests/test_visibility_matrix.py`` and ``test_collections_app.py`` check that no key leaks into the text.

Here too, an element that shows a personal ID (class ``rid`` or ``idtag``) gets the class ``personal`` and says whose it is on hover, so
that ``PL-P3`` is not mistaken for ``PL-3`` (static/style.css; the record picker does the same in static/picker.js).
"""
import re
from html import escape

from shelfblazer import ids

_OPAQUE = re.compile(r"(<script\b.*?</script>|<style\b.*?</style>|<textarea\b[^>]*\bhidden\b[^>]*>.*?</textarea>)", re.S | re.I)
_TAG = re.compile(r"(<[^>]+>)")
_ID_TAG = re.compile(rf'<(?:a|code|span)\b[^<>]*\bclass="(?:rid|idtag)\b[^<>]*>(?=\s*({ids.PATTERN}))')   # up to the ID it holds
_ATTR = re.compile(r'(\b(?:title|aria-label|alt|placeholder)=")([^"]*)(")')


def labels(html, viewer_uid, name, tag=None):
    """``html`` with the keys of personal records in its visible text shown as labels for this viewer; ``name(uid)`` gives a display name,
    ``tag(uid)`` the short one put into the label (the display name without it)."""
    if "~" not in html:
        return html

    def safe_name(uid):
        return escape((tag or name)(uid))         # the page is already rendered: what is put into it here must be escaped here

    def text(t):
        return ids.IN_TEXT.sub(lambda m: ids.label(m.group(0), viewer_uid, safe_name) if m.group(4) else m.group(0), t)

    def mark(m):
        """The opening tag of an ID element holding a personal key, marked as personal; that of a lab ID as it was."""
        owner = ids.owner_of(m.group(1))
        if not owner:
            return m.group(0)
        whose = "In your collection" if owner == viewer_uid else f"In {name(owner)}'s collection"
        opening = re.sub(r'\bclass="([^"]*)"', r'class="\1 personal"', m.group(0), count=1)
        return opening if " title=" in opening else f'{opening[:-1]} title="{escape(whose)}">'

    def in_tag(t):
        return _ATTR.sub(lambda m: m.group(1) + text(m.group(2)) + m.group(3), t)
    out = []
    for block in _OPAQUE.split(html):
        if _OPAQUE.fullmatch(block):
            out.append(block)
            continue
        block = _ID_TAG.sub(mark, block)
        out.append("".join(in_tag(part) if part.startswith("<") else text(part) for part in _TAG.split(block)))
    return "".join(out)
