"""Validate documentation consistency and docs-only diff, not application health."""
import collections
import json
from pathlib import Path
import re
import subprocess

root=Path(__file__).resolve().parents[3]
audit=root/'docs/audit-v2.0.0'
document=json.loads((audit/'findings.json').read_text(encoding='utf-8'))
required=['id','title','severity','confidence','status','component','locations','description','evidence',
 'reproduction_steps','expected_behavior','actual_behavior','impact','recommended_remediation',
 'suggested_regression_tests','estimated_effort','blocks_v2_0_0','related_issues']
rows=document['findings']
assert len(rows)==len({row['id'] for row in rows})==16
assert collections.Counter(row['severity'] for row in rows)=={'High':5,'Medium':9,'Low':2}
assert sum(row['blocks_v2_0_0'] for row in rows)==11
for row in rows:
    assert all(field in row for field in required),row['id']
    for location in row['locations']:
        source=(root/location['path']).read_text(encoding='utf-8-sig').splitlines()
        assert location['anchor'] in source[location['line']-1],location
for path in audit.rglob('*.json'):
    json.loads(path.read_text(encoding='utf-8'))
for path in audit.rglob('*.jsonl'):
    for line in path.read_text(encoding='utf-8').splitlines():json.loads(line)
for name in ['README.md','technical-audit.md','security-audit.md','ui-ux-audit.md','release-readiness.md','test-results.md']:
    assert (audit/name).is_file()
    for target in re.findall(r'\]\(([^)]+)\)',(audit/name).read_text(encoding='utf-8')):
        if not target.startswith(('https://','http://','#')):assert (audit/target.split('#')[0]).exists(),target
assert len((audit/'evidence/reproductions.jsonl').read_text().splitlines())==18
assert len((audit/'evidence/ui-results.jsonl').read_text().splitlines())==26
assert len(list((audit/'screenshots').glob('*.png')))==26
assert len(json.loads((audit/'evidence/route-inventory.json').read_text()))==85
changes=subprocess.check_output(['git','diff',document['baseline_commit'],'--name-only'],cwd=root,text=True).splitlines()
assert all(name.startswith('docs/audit-v2.0.0/') for name in changes),changes
for path in audit.rglob('*'):
    if path.is_file() and path.suffix in {'.md','.json','.jsonl','.py','.dart'}:
        value=path.read_text(encoding='utf-8')
        assert not re.search(r'(?:vrt_|__Host-vorrat_session=)[A-Za-z0-9_-]{43}',value),path
print('PASS: 16 findings, source anchors, JSON/local links, 18 backend probes, 26 UI probes/screenshots, 85 policies, docs-only diff and secret-pattern scan')
