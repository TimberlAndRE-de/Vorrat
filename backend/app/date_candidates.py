"""Conservative DE/EN label parsing. Candidates are never inventory writes."""
import re
from datetime import date

MONTHS = {
    'jan':1,'january':1,'januar':1,'feb':2,'february':2,'februar':2,
    'mar':3,'march':3,'märz':3,'maerz':3,'mär':3,'apr':4,'april':4,
    'may':5,'mai':5,'jun':6,'june':6,'juni':6,'jul':7,'july':7,'juli':7,
    'aug':8,'august':8,'sep':9,'sept':9,'september':9,'oct':10,'october':10,'okt':10,'oktober':10,
    'nov':11,'november':11,'dec':12,'december':12,'dez':12,'dezember':12,
}
LABELS = [
    ('production', r'\b(?:mfg|prod(?:uced|uction)?|hergestellt|abgefüllt|packed)\b'),
    ('lot', r'\b(?:lot|charge|batch)\b'),
    ('best_before', r'\b(?:mhd|bbe|mindestens\s+haltbar|best\s+before)\b'),
    ('use_by', r'\b(?:use\s+by|(?:zu\s+)?verbrauchen\s+bis)\b'),
    ('expiration', r'\b(?:exp|expiry|expiration)\b'),
]


def year(value):
    number = int(value)
    return number + 2000 if number < 100 else number


def label(text, start):
    line = text[text.rfind('\n',0,start)+1:start]
    hits = [(match.start(), kind) for kind, pattern in LABELS for match in re.finditer(pattern,line,re.I)]
    return max(hits)[1] if hits else 'unknown'


def candidate(y, m, d, raw, kind='unknown', ambiguous=False):
    try:
        if not 1900 <= y <= 2199: return None
        if d is not None and d < 1: return None
        date(y,m,d or 1)
    except ValueError:
        return None
    return {'date':date(y,m,d).isoformat() if d else None,'year':y,'month':m,'day':d,
            'precision':'day' if d else 'month','raw':raw[:80], 'kind':kind,'ambiguous':ambiguous,
            'selectable':kind not in {'production','lot'}}


def parse_dates(text):
    text = text[:16384]
    results, occupied = [], []
    def add(match, y, m, d, ambiguous=False):
        item = candidate(y,m,d,match.group(),label(text,match.start()),ambiguous)
        if item and item not in results: results.append(item)
    for match in re.finditer(r'(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)',text):
        add(match,*map(int,match.groups()));occupied.append(match.span())
    for match in re.finditer(r'(?<!\d)(\d{1,2})([./-])(\d{1,2})\2(\d{4}|\d{2})(?!\d)',text):
        if any(a < match.end() and match.start() < b for a,b in occupied): continue
        d, separator, m, y = match.groups(); y=year(y); d=int(d);m=int(m)
        ambiguous=separator=='/' and 1<=d<=12 and 1<=m<=12 and d!=m
        add(match,y,m,d,ambiguous)
        if separator=='/' and (ambiguous or m>12): add(match,y,d,m,ambiguous)
        occupied.append(match.span())
    names='|'.join(sorted(MONTHS,key=len,reverse=True))
    for pattern, order in [(rf'(?<!\w)(\d{{1,2}})\.?\s+({names})\.?\s+(\d{{4}}|\d{{2}})(?!\d)', 'dmy'),
                           (rf'\b({names})\.?\s+(\d{{1,2}}),?\s+(\d{{4}}|\d{{2}})(?!\d)', 'mdy')]:
        for match in re.finditer(pattern,text,re.I):
            first,second,y=match.groups();m=MONTHS[(second if order=='dmy' else first).casefold()];d=int(first if order=='dmy' else second)
            add(match,year(y),m,d);occupied.append(match.span())
    for pattern, reverse in [(r'(?<![\d.])(\d{1,2})[./](\d{4}|\d{2})(?!\d)',False),
                             (r'(?<!\d)(\d{4})-(\d{2})(?![\d-])',True),
                             (rf'\b({names})\.?\s+(\d{{4}})(?!\d)',False)]:
        for match in re.finditer(pattern,text,re.I):
            if any(a < match.end() and match.start() < b for a,b in occupied): continue
            first,second=match.groups()
            y=year(first if reverse else second);m=int(second) if reverse else MONTHS.get(first.casefold(),int(first) if first.isdigit() else 0)
            add(match,y,m,None)
    return results[:16]
