"""Read top-level FSS item numbers before any model sees the notice."""
from dataclasses import dataclass, field
import re

from .models import InspectionError, Page

# Never normalize the body used for quotes. Spaces are immaterial only in labels.
KINDS = r'경영유의사항|개선사항|위반사항|지적사항|제재사항|조치요구사항|기타사항'
SECTION = re.compile(rf'(?:[가-하][.)]|\([가-하]\))?({KINDS})(?:[(:：]?(?:총)?(\d+)건\)?)?')
COUNT = re.compile(rf'({KINDS})[:：(]?(?:총)?(\d+)건')
COMBINED = re.compile(rf'(?:{KINDS})(?:(?:및|와|과|·|,|/)(?:{KINDS}))+[:：(]?(?:총|합계)?(\d+)건')
TOTAL = re.compile(r'(?:(?:지적사항|조치사항)[:：]?)?(?:총|합계)[:：]?(\d+)건')
BODY = re.compile(r'(?:\d+[.)])?(?:조치|제재|검사)대상사실[:：]?')
COVER = re.compile(r'\d+[.)](?:금융기관명|회사명|기관명|조치일|조치내용|조치내역|조치사항|제재일|제재내용)')
NUMBER = re.compile(r'^\s*(?:[(（]\s*(\d{1,3})\s*[)）]|(\d{1,3})[)）]|'
                    r'(\d{1,3})\.(?!\s*(?:\d{1,4}\.|까지|부터)))')
MAX_ITEMS = 30 * 5  # one independent evidence selection per original item


@dataclass
class SourceItem:
    section: str
    number: int
    parts: list[tuple[int, str]] = field(default_factory=list)

    @property
    def label(self):
        return f'{self.section} {self.number}'

    @property
    def span(self):
        start, end = self.parts[0][0], self.parts[-1][0]
        return str(start) if start == end else f'{start}~{end}'


def numbered_items(pages: list[Page]) -> list[SourceItem]:
    """Return [] for ordinary notices. An ambiguous large notice must not use the 30-item path."""
    rows = [(p.number, line) for p in pages for line in p.text.splitlines()]
    compact = [re.sub(r'\s+', '', line) for _, line in rows]
    body = next((i + 1 for i, text in enumerate(compact) if BODY.fullmatch(text)), 0)
    # An outer style can change at a section boundary. Do not select a single
    # document-wide style and silently drop the other sections.
    sections = {i: match for i, text in enumerate(compact) if i >= body and
                (match := SECTION.fullmatch(text))}
    first_section = min(sections, default=len(rows))
    ordinals = {}
    for i, (_, line) in enumerate(rows):
        marker = NUMBER.match(line)
        if i < body or not marker:
            continue
        if not body and not ordinals and i < first_section and COVER.match(compact[i]):
            continue
        ordinals[i] = marker.lastindex, int(marker[marker.lastindex])
    first = min(ordinals, default=len(rows))
    header = compact[:first]
    cover_text = ''.join(header)
    totals = [int(n) for n in COMBINED.findall(cover_text)]
    totals.extend(int(m[1]) for line in header if (m := TOTAL.fullmatch(line)))
    declared = [(kind, int(n)) for kind, n in COUNT.findall(COMBINED.sub('', cover_text))]
    if sections and all(m[1] != '지적사항' for m in sections.values()):
        totals.extend(n for kind, n in declared if kind == '지적사항')
        declared = [(kind, n) for kind, n in declared if kind != '지적사항']
    declared.extend((m[1], int(m[2])) for m in sections.values() if m[2])
    # A single wrapped day or a body count of transactions is not a finding count.
    if max([sum(dict(declared).values()), len(ordinals), *totals,
            *(n for _, n in ordinals.values() if len(ordinals) > 1)]) <= 30:
        return []
    if len(ordinals) > MAX_ITEMS:
        raise InspectionError('numbered_report_limit')
    if not ordinals:
        raise InspectionError('numbered_source_review')
    if any(p.number != i for i, p in enumerate(pages, 1)):
        raise InspectionError('numbered_source_review')

    expected = dict(declared)
    section = next(iter(expected)) if len(expected) == 1 else '지적사항'
    counts, items, headings = {}, [], set()
    style = None
    current = None
    for i, (page, line) in enumerate(rows):
        if i in sections:
            section = sections[i][1]
            if section in headings or section in counts:
                raise InspectionError('numbered_source_review')
            headings.add(section)
            current = None
            style = None
            continue
        if i in ordinals:
            marker, n = ordinals[i]
            if (style and style != marker) or n != counts.get(section, 0) + 1:
                raise InspectionError('numbered_source_review')
            style = marker
            counts[section] = n
            current = SourceItem(section, n)
            items.append(current)
        if current is not None:
            if current.parts and current.parts[-1][0] == page:
                line = current.parts.pop()[1] + '\n' + line
            current.parts.append((page, line))

    if (len(items) <= 30 or headings - set(counts) or any(n != len(items) for n in totals)
            or any(counts.get(kind, 0) != n for kind, n in declared)
            or (expected and set(counts) - set(expected))):
        raise InspectionError('numbered_source_review')
    return items
