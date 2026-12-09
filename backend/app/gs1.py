"""Explicit GS1 element strings only; ordinary EAN/QR never imply dates."""
import re
from fastapi import HTTPException
from app.date_candidates import candidate


def interpret(code, symbology=None):
    code=code.strip()
    explicit=code.startswith((']d2',']C1','(01)'))
    structured=explicit or (symbology in {'dataMatrix','code128'} and '\x1d' in code and code.startswith('01'))
    if not structured: return {'structured':False,'barcode':code,'candidates':[],'lot':None}
    text=code[3:] if code.startswith((']d2',']C1')) else code
    fields={}
    try:
        if text.startswith('('):
            matches=list(re.finditer(r'\((01|10|11|15|17)\)([^()]*)',text))
            if ''.join(m.group() for m in matches)!=text: raise ValueError()
            parts=[m.groups() for m in matches]
        else:
            parts=[]
            while text:
                text=text.lstrip('\x1d');ai=text[:2];text=text[2:]
                if ai in {'01','11','15','17'}:
                    length=14 if ai=='01' else 6
                    value,text=text[:length],text[length:]
                    if len(value)!=length: raise ValueError()
                elif ai=='10':
                    value,separator,text=text.partition('\x1d')
                    if not separator:text=''
                else: raise ValueError()
                parts.append((ai,value))
        for ai,value in parts:
            if ai in fields or (ai=='10' and not 1<=len(value)<=20): raise ValueError()
            fields[ai]=value
        gtin=fields['01']
        if not re.fullmatch(r'\d{14}',gtin): raise ValueError()
        check=(10-sum(int(n)*(3 if i%2==0 else 1) for i,n in enumerate(reversed(gtin[:-1])))%10)%10
        if check!=int(gtin[-1]): raise ValueError()
        dates=[]
        for ai,kind in [('11','production'),('15','best_before'),('17','expiration')]:
            if ai not in fields: continue
            value=fields[ai]
            if not re.fullmatch(r'\d{6}',value): raise ValueError()
            item=candidate(2000+int(value[:2]),int(value[2:4]),int(value[4:]) or None,value,kind)
            if item is None: raise ValueError()
            item['application_identifier']=ai;dates.append(item)
        return {'structured':True,'barcode':gtin[1:] if gtin.startswith('0') else gtin,'gtin':gtin,'candidates':dates,'lot':fields.get('10')}
    except (ValueError,KeyError):
        raise HTTPException(422,'invalid_gs1') from None
