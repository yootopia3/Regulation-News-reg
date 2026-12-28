"""Pack verified source items into one existing publication, without another model pass."""
from dataclasses import dataclass
import unicodedata

from .models import Finding, Findings, InspectionError
from .notice_sections import SourceItem


@dataclass
class AnalyzedItem:
    source: SourceItem
    finding: Finding
    matches: list[dict]


def _width(text):
    # The existing web validator counts UTF-16 units.
    return len(text.encode('utf-16-le')) // 2


def _compact(text):
    return ''.join(c for c in unicodedata.normalize('NFKC', text).lower()
                   if not c.isspace() and not unicodedata.category(c).startswith('P')
                   and unicodedata.category(c) != 'Cf')


def check_original_fields(items, private_texts):
    """Apply the copy guard before adding labels, which can interrupt a split quote.

    The web publisher still validates the final report against the live source.
    """
    fields, quotes = [], set()
    for item in items:
        fields.extend([item.finding.title, item.finding.summary])
        for match in item.matches:
            quotes.update(_compact(e['quote']) for e in match['evidence'])
            fields.append(match['related_work'])
            for check in match['checks']:
                fields.extend([check['question'], check['evidence_to_request']])
    fields = list(map(_compact, fields))
    output = ''.join(fields)
    for quote in quotes:
        if len(quote) < 8:
            continue
        remaining = quote
        for field in fields:
            if len(field) >= 4:
                remaining = remaining.replace(field, '', 1)
        if quote in output or not remaining:
            raise InspectionError('private_quote_review_required')
    windows = {output[i:i+24] for i in range(len(output)-23)}
    for text in map(_compact, private_texts):
        if ((8 <= len(text) < 24 and text in output)
                or any(text[i:i+24] in windows for i in range(len(text)-23))):
            raise InspectionError('private_quote_review_required')


def _merge_department(parts):
    row = dict(parts[0][1])
    if len({m.get('department_ref') for _, m in parts}) != 1:
        return None
    for key, maximum in [('related_work', 160), ('rationale', 500)]:
        row[key] = ' / '.join(f'[{label}] {m[key].strip()}' for label, m in parts)
        if _width(row[key]) > maximum:
            return None
    row['checks'] = [{**c, 'question': f'[{label}] {c["question"].strip()}'}
                     for label, m in parts for c in m['checks']]
    if len(row['checks']) > 6 or any(_width(c['question']) > 400 for c in row['checks']):
        return None
    row['evidence'] = []
    for _, match in parts:
        for evidence in match['evidence']:
            if evidence not in row['evidence']:
                row['evidence'].append(evidence)
    if len(row['evidence']) > 5:
        return None
    if 'duty_ids' in row:
        # The existing export derives a check's duties from its department.
        # Combining different selections would attribute both to every question.
        if any(set(m['duty_ids']) != set(row['duty_ids']) or m['duty_basis'] != row['duty_basis']
               for _, m in parts):
            return None
    return row


def _group(items):
    section = items[0].source.section
    if any(i.source.section != section for i in items):
        return None
    nums = '·'.join(str(i.source.number) for i in items)
    title = f'[{section} {nums}] ' + ' / '.join(i.finding.title for i in items)
    summary = '\n'.join(f'[{i.source.label} · {i.source.span}쪽] {i.finding.summary}' for i in items)
    if _width(title) > 160 or _width(summary) > 1000:
        return None
    departments = {}
    for item in items:
        for match in item.matches:
            departments.setdefault(match['department'], []).append((item.source.label, match))
    if len(departments) > 5:
        return None
    matches = [_merge_department(parts) for parts in departments.values()]
    if any(m is None for m in matches):
        return None
    if _width('; '.join(m['related_work'] for m in matches)) > 500:
        return None
    return {'title': title, 'summary': summary,
            'evidence': [i.finding.evidence[0] for i in items]}, matches


def _partition(items):
    # Dynamic programming avoids a greedy merge stranding an unmergeable last item.
    # Prefer smaller groups, then common departments.
    best = [{0: ((0, 0), [])}] + [{} for _ in items]
    for end in range(1, len(items) + 1):
        for size in range(1, min(5, end) + 1):
            group = _group(items[end-size:end])
            if not group:
                continue
            for count, (cost, groups) in best[end-size].items():
                if count >= 30:
                    continue
                score = cost[0] + size**2, cost[1] + len(group[1])
                previous = best[end].get(count+1)
                if previous is None or score < previous[0]:
                    best[end][count+1] = score, [*groups, group]
    if best[-1]:
        return min(best[-1].values(), key=lambda pair: pair[0])[1]


def one_report(items: list[AnalyzedItem]):
    groups = _partition(items)
    if not groups:
        # Alternating duties of one department cannot be merged as neighbours.
        # Try identical responsibilities together, keeping every original label.
        order = {item.source.section: n for n, item in enumerate(items)}

        def by_role(item):
            roles = sorted((m['department'], sorted(m.get('duty_ids', [])), m.get('department_ref', ''))
                           for m in item.matches)
            return order[item.source.section], roles, item.source.number

        groups = _partition(sorted(items, key=by_role))
    if not groups:
        raise InspectionError('numbered_report_limit')
    findings, matches = [], []
    for n, (fields, rows) in enumerate(groups, 1):
        fid = f'F{n}'
        findings.append(Finding(id=fid, **fields))
        matches.extend({**m, 'finding_id': fid} for m in rows)
    if (sum(len(f.evidence) for f in findings) != len(items)
            or sum(len(m['checks']) for m in matches) !=
            sum(len(m['checks']) for i in items for m in i.matches)):
        raise InspectionError('finding_coverage_failed')
    return Findings(findings=findings), matches, set()
