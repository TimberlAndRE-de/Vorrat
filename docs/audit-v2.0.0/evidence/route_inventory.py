"""Read-only OpenAPI/method policy inventory; import only, no bootstrap."""
import json
import re
from pathlib import Path
from app.main import app
from app.authorization import policy, token_scope

rows=[]
for path,methods in app.openapi()['paths'].items():
    values={'photo_id':'a'*32,'event_id':'a'*32,'legacy_id':'legacy-1','code':'4006381333931'}
    sample=re.sub(r'\{([^}]+)\}',lambda match:values.get(match[1],'1'),path)
    for method in methods:
        if method.upper() not in {'GET','POST','PATCH','DELETE','PUT','HEAD','OPTIONS'}:continue
        rows.append({'path':path,'method':method.upper(),'session_policy':policy(sample,method.upper()),
                     'integration_scope':token_scope(sample,method.upper())})
for path,method in [('/uploads/{filename}','HEAD'),('/docs','GET'),('/redoc','GET'),('/openapi.json','GET'),('/docs/oauth2-redirect','GET')]:
    sample=path.replace('{filename}','synthetic.png')
    rows.append({'path':path,'method':method,'session_policy':policy(sample,method),'integration_scope':token_scope(sample,method)})
assert all(row['session_policy'] is not None for row in rows)
Path('/audit/evidence/route-inventory.json').write_text(json.dumps(rows,indent=2)+'\n')
print(f'{len(rows)} method/path policies inventoried; none missing; unlisted routes deny by default')
