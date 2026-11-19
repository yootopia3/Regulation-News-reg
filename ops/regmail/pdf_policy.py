"""Prefer a fetched PDF over a new same-named HWP variant, per user policy."""
import re
import unicodedata
from .delivery import c


def stem(item):
    name = unicodedata.normalize('NFC', item['name']).casefold()
    suffix = '.' + item['extension']
    if not name.endswith(suffix):
        return None
    return re.sub(r'\s+', ' ', name[:-len(suffix)]).strip() or None


def prefer_pdf(values, baseline, delivered_values):
    result, notices = [], []
    for value in values:
        original = value['original']
        if not original:
            result.append(value)
            continue
        prior = delivered_values.get(value['article']['id'])
        retained = set()
        if value['article']['id'] in baseline.get('records', {}):
            c.require(prior and c.digest(prior) == baseline['records'][value['article']['id']],
                      'delivery_guard_mismatch', 409)
            retained = {f['sha256'] for f in (prior['original'] or {}).get('files', [])
                        if f['status'] == 'available'}
        pdfs = {stem(f) for f in original['files']
                if f['status'] == 'available' and f['kind'] == 'attachment' and f['extension'] == 'pdf'} - {None}
        kept, removed = [], []
        for item in original['files']:
            replace = (item['status'] == 'available' and item['kind'] == 'attachment'
                       and item['extension'] in ('hwp', 'hwpx') and stem(item) in pdfs
                       and item['sha256'] not in retained)
            (removed if replace else kept).append(item)
        if removed:
            value = c.envelope({**value, 'original': {**original, 'files': kept}})
            names = ', '.join(f['name'] for f in removed)
            notices.append('PDF 우선 적용: ' + value['article']['title'] + ' — 같은 이름의 PDF를 포함하고 새 HWP/HWPX 제외: ' + names)
        result.append(value)
    return result, notices
