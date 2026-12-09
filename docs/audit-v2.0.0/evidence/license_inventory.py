"""Installed runtime license metadata; no downloads or license interpretation."""
import importlib.metadata
import json
from pathlib import Path

packages=[]
database=Path('/lib/apk/db/installed')
if database.exists():
    for block in database.read_text().split('\n\n'):
        fields=dict(line.split(':',1) for line in block.splitlines() if ':' in line)
        if 'P' in fields:packages.append({key:fields.get(source) for key,source in [('name','P'),('version','V'),('license_metadata','L')]})
python=[]
for dist in importlib.metadata.distributions():
    python.append({'name':dist.metadata['Name'],'version':dist.version,
        'license_expression':dist.metadata.get('License-Expression'),
        'license_metadata_excerpt':(dist.metadata.get('License') or '')[:160]})
Path('/audit/evidence/runtime-licenses.json').write_text(json.dumps({'os':packages,'python':sorted(python,key=lambda row:row['name'].lower()),
    'note':'Installed metadata, not a complete transitive source/license compatibility certification. OCR license is bundled separately in /app/ocr-data/LICENSE.'},indent=2)+'\n')
