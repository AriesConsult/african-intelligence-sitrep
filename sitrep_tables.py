"""Five-table SitRep extractor, using exactly the extracted PDF tables and provenance.

Every value is tied to a report, page, table and original PDF hash. Unavailable
or ambiguous cells are NOT zero. Does not change the INRB case/death baseline.
"""
from __future__ import annotations
import re, unicodedata
from collections import defaultdict
from datetime import date
from candidates import parsed_numeric

SCHEMA='bdbv-sitrep-tables-v1'
PROVINCES={
    'ituri':'Ituri','nord-kivu':'Nord-Kivu','haut-uele':'Haut-Uélé',
    'tshopo':'Tshopo','sud-kivu':'Sud-Kivu','bas-uele':'Bas-Uélé',
    'sud-ubangi':'Sud-Ubangi','nord-ubangi':'Nord-Ubangi',
}

def norm(s):
    s=''.join(c for c in unicodedata.normalize('NFKD',str(s or '').lower()) if not unicodedata.combining(c))
    return re.sub(r'\s+',' ',s.replace('\n',' ').replace('’',"'")).strip()

def scope_of(s):
    s=re.sub(r'[\s-]+','-',norm(s).replace("'",''))
    return PROVINCES.get(s)

def count(s):
    v,u=parsed_numeric(s)
    if u!='count' or not v:return None
    try:
        x=int(v)
        return x if x>=0 and x<50000000 and x==float(v) else None
    except ValueError:return None

def percent(s):
    v,u=parsed_numeric(s)
    return float(v) if u=='percent' and v else None

def ok_rate(n,d,p,tolerance=.65):
    return n is not None and d is not None and 0<=n<=d and d>0 and p is not None and abs(100*n/d-p)<=tolerance

def fraction(s):
    m=re.search(r'(?<!\d)(\d[\d\s]*)\s*/\s*(\d[\d\s]*)(?!\d)',str(s))
    if not m:return None
    a=count(m.group(1));b=count(m.group(2))
    return (a,b) if a is not None and b is not None and b>0 and a<=b else None

def table(doc,number,page=None):
    # Prefer line-grid extraction for actual tabular rows; skip text-grid impostors.
    rx=re.compile(r'\btableau\s*'+str(number)+r'\s*[.:]',re.I)
    candidates=[]
    for t in doc.get('tables',[]):
        if page and t.get('page')!=page:continue
        header=(t.get('title_context') or '')+' '+' '.join(' '.join(str(c or '') for c in r) for r in t.get('rows',[])[:2])
        if rx.search(header) or (number==1 and t.get('page')==2 and any('nouveaux cas' in norm(' '.join(r)) for r in t.get('rows',[])[:5])):
            if t.get('extractor')=='pdfplumber-lines':candidates.append(t)
    if not candidates:return None
    return sorted(candidates,key=lambda t:(len(t.get('rows',[])),-t['page']),reverse=True)[0]

def cell_prov(t,row):
    return {'page':t['page'],'table_id':t['table_id'],'source_row':row}

def report_base(doc):
    try:assert date.fromisoformat(doc['report_date']).year==2026
    except (ValueError,KeyError,AssertionError,TypeError):raise ValueError('Invalid report date')
    if not isinstance(doc.get('report_number'),int):raise ValueError('Missing report number')
    if not re.fullmatch('[a-f0-9]{64}',doc.get('sha256','')):raise ValueError('Missing PDF fingerprint')
    return {'schema_version':SCHEMA,'report_number':doc['report_number'],'date':doc['report_date'],
            'source_url':doc['source_url'],'source_sha256':doc['sha256'],
            'source_role':'INSP original SitRep; corroborated by INRB archive',
            'status':'VALIDATED_WHERE_RECONCILED','tables':{},'quality_flags':[]}


def _table1_grid_values(row):
    """Decode visually ordered case/death cells when PDF grid adds empty columns.
    Require exactly three count cells and one unambiguous CFR before the zone fraction.
    """
    values=[str(v or '').strip() for v in row[1:]]
    pct_positions=[(i,percent(v)) for i,v in enumerate(values) if percent(v) is not None]
    if len(pct_positions)!=1:return None
    position,cfr=pct_positions[0]
    raw=[v for v in values[:position] if v]
    if len(raw)!=3:return None
    figures=[count(v) for v in raw]
    if any(v is None for v in figures):return None
    return figures[0],figures[1],figures[2],cfr

def _table1_split_total(rows,i):
    """Combine adjacent non-overlapping printed total cells, never arbitrary rows."""
    if i<1 or norm(rows[i][0]) not in ('total','total general'):
        return None
    above=rows[i-1]
    if not above or norm(above[0]):return None
    width=max(len(above),len(rows[i]))
    combined=['']*width
    combined[0]=rows[i][0]
    for j in range(1,width):
        a=str(above[j] or '').strip() if j<len(above) else ''
        b=str(rows[i][j] or '').strip() if j<len(rows[i]) else ''
        if a and b and a!=b:return None
        combined[j]=a or b
    return combined

def table_1(doc,output):
    t=table(doc,1)
    if not t:return None
    rows=[]; national=None;flags=[]
    for i,r in enumerate(t['rows']):
        if len(r)<5:continue
        if not norm(r[0]) and norm(r[1]) in ('total','total general'):
            r=[r[1],'',*r[2:]]
        p=scope_of(r[0]);is_total=bool(re.fullmatch('total(?: general)?',norm(r[0]))) or (not norm(r[0]) and count(r[2]) is not None and count(r[3]) is not None and i>=6)
        if not p and not is_total:continue
        nc,c,d,pct=(count(r[1]),count(r[2]),count(r[3]),percent(r[4]))
        # The national total may have its CFR shifted one blank cell right
        # (confirmed in original INSP SitRep 174), with 'Total' on next line.
        # Restrict this fallback to an already identified unlabeled total.
        if is_total and not p and pct is None and len(r)>5 and not norm(r[4]):
            pct=percent(r[5])
        # Some official PDFs print extra blank grid columns, and the national
        # total may be split across adjacent rows. Only promote a unique
        # visually ordered tuple after the published CFR independently matches.
        if None in (nc,c,d,pct) or d>c or not ok_rate(d,c,pct):
            logical=_table1_grid_values(r)
            if logical is None and is_total:
                combined=_table1_split_total(t['rows'],i)
                if combined is not None:logical=_table1_grid_values(combined)
            if logical is not None:
                ln,lc,ld,lp=logical
                if ld<=lc and ok_rate(ld,lc,lp):
                    nc,c,d,pct=logical
        if None in (nc,c,d,pct) or d>c or not ok_rate(d,c,pct):
            # The national Total caption can occupy a line below the numeric row.
            if is_total and national is not None:continue
            flags.append({'reason':'table1_invalid_case_death_rate','row':i,'province':p});continue
        row={'scope':p or 'DRC','new_cases_24h':nc,'cumulative_cases':c,'cumulative_deaths':d,
             'reported_cfr_pct':pct,'source':cell_prov(t,i)}
        # Cell can contain split/misaligned zone totals; only accept unambiguous fractions.
        zone_cells=[str(v) for v in r[5:] if re.search(r'\d+\s*/\s*\d+',str(v))]
        zone=fraction(zone_cells[0]) if len(zone_cells)==1 else None
        if zone and len(re.findall(r'\d+\s*/\s*\d+',zone_cells[0]))==1:
            row['health_zones_affected']=zone[0]
            row['health_zones_total']=zone[1]
        if p:rows.append(row)
        else:national=row
    if len(rows)<2 or national is None:return {'status':'REVIEW_REQUIRED','rows':rows,'flags':flags+[{'reason':'table1_missing_provincial_or_national_totals'}]}
    for key in ('new_cases_24h','cumulative_cases','cumulative_deaths'):
        if sum(x[key] for x in rows)!=national[key]:flags.append({'reason':'table1_province_national_disagreement','field':key})
    if flags:
        return {'status':'REVIEW_REQUIRED','rows':rows,'national':national,'flags':flags}
    return {'status':'MACHINE_VALIDATED','rows':rows,'national':national,'flags':[],'reconciliation':'province counts sum to national totals; reported CFR independently matches'}

def table_2(doc,output):
    # Table 2 is across two pages: page 2 line-grid, page 3 clean text-grid.
    first=table(doc,2)
    if not first:return None
    compact_headers=[i for i,r in enumerate(first['rows'][:6])
                     if len(r)==8 and [norm(x) for x in r[1:4]]==['cas (n)','deces (n)','letalite']]
    compact=len(compact_headers)==1
    continuation=[t for t in doc.get('tables',[]) if t['page']==first['page']+1
                  and len(t.get('rows',[]))>40 and max(map(len,t['rows']))==8]
    grids=[t for t in continuation if t.get('extractor')=='pdfplumber-lines']
    if compact and len(grids)==1:
        other=grids[0]
    else:
        other=next((t for t in continuation if t.get('extractor')=='pdfplumber-text'),None)
    if not other:
        return {'status':'REVIEW_REQUIRED','rows':[],'flags':[{'reason':'table2_continuation_not_extractable'}]}
    records=[];provrows=[];unallocated=[];issues=[];province=None
    def add(label,c,d,pct,source,nc=None,dc=None,dh=None,dt=None):
        nonlocal province
        if not label:return
        p=scope_of(label)
        # Tshopo is simultaneously a province and one of its health zones.
        t1=output['tables'].get('table_1') or {}
        known={v['scope']:v for v in t1.get('rows',[])}
        if p and province==p and known.get(p) and c!=known[p]['cumulative_cases']:
            p=None
        if norm(label)=='a ventiler' and province and d is not None:
            unallocated.append({'province':province,'unallocated_deaths':d,'source':source});return
        if p:province=p
        if norm(label) in ('total','na') or not province:return
        if c is None or d is None or pct is None or d>c or not ok_rate(d,c,pct):return
        row={'province':province,'health_zone':None if p else label,'scope':'province' if p else 'health_zone',
             'cumulative_cases':c,'cumulative_deaths':d,'reported_cfr_pct':pct,'source':source}
        if p:
            if all(x is not None for x in (nc,dc,dh,dt)) and dc+dh==dt:
                row.update(new_cases_24h=nc,community_deaths_24h=dc,cte_deaths_24h=dh,deaths_24h=dt)
            provrows.append(row)
        else:records.append(row)
    start=compact_headers[0]+1 if compact else 4
    for i,r in enumerate(first['rows'][start:],start=start):
        if not r or not norm(r[0]):continue
        label=r[0].strip().replace('\n',' ')
        if compact:
            if len(r)!=8:continue
            add(label,count(r[1]),count(r[2]),percent(r[3]),cell_prov(first,i),
                *(count(value) for value in r[4:8]))
            continue
        c=count(r[1]) if len(r)>1 else None
        d=next((count(r[k]) for k in (3,4) if k<len(r) and count(r[k]) is not None),None)
        pct=percent(r[5]) if len(r)>5 else None
        # Table 2 page 2 has merged daily-outcome cells: do not attribute to zones.
        nc=count(r[7]) if len(r)>7 else None
        dc=count(r[9]) if len(r)>9 else None
        dh=count(r[10]) if len(r)>10 else None
        dt=count(r[11]) if len(r)>11 else None
        add(label,c,d,pct,cell_prov(first,i),nc,dc,dh,dt)
    parts=[other]
    national1=(output['tables'].get('table_1') or {}).get('national')
    if compact and national1 and not any(r and norm(r[0])=='total' for r in other['rows']):
        tail=[t for t in doc.get('tables',[]) if t['page']==other['page']+1
              and t.get('extractor')=='pdfplumber-lines' and 1<=len(t['rows'])<=10
              and all(len(r)==8 for r in t['rows'])
              and norm(t['rows'][-1][0])=='total'
              and count(t['rows'][-1][1])==national1['cumulative_cases']
              and count(t['rows'][-1][2])==national1['cumulative_deaths']]
        if len(tail)==1:parts.extend(tail)
    pending=''
    for part,i,r in ((p,i,r) for p in parts for i,r in enumerate(p['rows'])):
        if not r or not norm(r[0]):continue
        name=r[0].strip().replace('\n',' ')
        if all(not norm(x) for x in r[1:]):
            if len(name)<35:pending=name
            continue
        if pending:
            name=(pending+ (' ' if not pending.endswith('-') else '') +name).replace('- ','-')
            pending=''
        c=count(r[1]) if len(r)>1 else None
        d=count(r[2]) if len(r)>2 else None
        pct=percent(r[3]) if len(r)>3 else None
        nc=count(r[4]) if len(r)>4 else None
        dc=count(r[5]) if len(r)>5 else None
        dh=count(r[6]) if len(r)>6 else None
        dt=count(r[7]) if len(r)>7 else None
        add(name,c,d,pct,cell_prov(part,i),nc,dc,dh,dt)
    # Avoid duplicate province/zone collisions and conflicting rows.
    distinct={};duplicates=[]
    for row in records:
        key=(row['province'],norm(row['health_zone']))
        if key in distinct:duplicates.append(key)
        distinct[key]=row
    if duplicates:issues.append({'reason':'duplicate_health_zone','items':duplicates})
    t1=output['tables'].get('table_1')
    if t1 and t1['status']=='MACHINE_VALIDATED':
        known={r['scope']:r for r in t1['rows']}
        for row in provrows:
            expected=known.get(row['province'])
            if expected and (row['cumulative_cases']!=expected['cumulative_cases'] or row['cumulative_deaths']!=expected['cumulative_deaths']):
                issues.append({'reason':'table2_table1_provincial_disagreement','province':row['province']})
    elif not t1:issues.append({'reason':'table1_unavailable_for_crosscheck'})
    national=next((r for part in parts for r in part['rows'] if r and norm(r[0])=='total'),None)
    if national and t1 and t1.get('national'):
        if count(national[1])!=t1['national']['cumulative_cases'] or count(national[2])!=t1['national']['cumulative_deaths']:
            issues.append({'reason':'table2_table1_national_disagreement'})
    if len(distinct)<10:issues.append({'reason':'too_few_healthzones_for_complete_table'})
    # A collection of internally consistent *rows* is not necessarily a complete
    # national table. Historically, the first page often captures only the end
    # of Ituri, silently omitting dozens of affected health zones.
    if not t1 or t1.get('status')!='MACHINE_VALIDATED' or not t1.get('national'):
        issues.append({'reason':'table2_full_coverage_cannot_be_crosschecked_with_validated_table1'})
    else:
        expected={r['scope']:r for r in t1.get('rows',[]) if r.get('cumulative_cases',0)>0}
        actual={r['province']:r for r in provrows}
        for p in sorted(set(expected)-set(actual)):
            issues.append({'reason':'table2_missing_province_total','province':p})
        for p in sorted(set(actual)-set(expected)):
            issues.append({'reason':'table2_unexpected_province_total','province':p})
        if len(actual)!=len(provrows):
            issues.append({'reason':'table2_duplicate_province_totals'})
        for p,reported in expected.items():
            if p not in actual:continue
            z=[r for r in distinct.values() if r['province']==p]
            sum_cases=sum(r['cumulative_cases'] for r in z)
            sum_deaths=sum(r['cumulative_deaths'] for r in z)
            pending=sum(u['unallocated_deaths'] for u in unallocated if u['province']==p)
            if sum_cases!=reported['cumulative_cases']:
                issues.append({'reason':'table2_healthzone_cases_do_not_reconcile','province':p,
                               'sum':sum_cases,'reported':reported['cumulative_cases']})
            if sum_deaths+pending!=reported['cumulative_deaths']:
                issues.append({'reason':'table2_healthzone_deaths_do_not_reconcile','province':p,
                               'sum':sum_deaths,'unallocated':pending,'reported':reported['cumulative_deaths']})
        expected_zones=t1['national'].get('health_zones_affected')
        if expected_zones is not None and len(distinct)!=expected_zones:
            issues.append({'reason':'table2_affected_healthzone_count_mismatch',
                           'parsed':len(distinct),'reported':expected_zones})
    return {'status':'REVIEW_REQUIRED' if issues else 'MACHINE_VALIDATED','rows':list(distinct.values()),
            'province_totals':provrows,'unallocated_deaths':unallocated,'flags':issues,
            'coverage_reconciliation':'all affected province totals and health-zone case/death sums required',
            'note':'Health-zone cumulative fields only; daily merged PDF cells are not assigned to zones.'}


def _table3_explicit_11_columns(t):
    """Official 11-column alert grid, preserving the printed 19 Nov layout.
    The published table has no separate not-investigated column; never invent one.
    A province/total may have its label and numeric cells split over three rows.
    """
    cells=t.get('rows',[])
    if not cells or max(map(len,cells))!=11:return None
    if not any('alertes recues' in norm(' '.join(str(v or '') for v in row))
               for row in cells[:8]):return None
    keys={1:'received_alive',2:'received_deceased',3:'alerts_received',
          4:'suspected_alive',5:'suspected_deceased',
          6:'not_suspected_alive',7:'not_suspected_deceased',
          9:'suspects_investigated',10:'suspects_transferred'}
    records=[];national=None;flags=[];gaps=[]
    def merge(group,label):
        out=['']*11;out[0]=label
        for j in range(1,11):
            vals={str(r[j] or '').strip() for r in group if j<len(r) and str(r[j] or '').strip()}
            if len(vals)>1:return None
            out[j]=next(iter(vals),'')
        return out
    i=0
    while i<len(cells):
        row=cells[i];label=str(row[0] or '').strip() if row else ''
        prov=scope_of(label);is_total=norm(label) in ('total','total general')
        used=[i]
        if not prov and norm(label) in ('nord','sud','total') and i+2<len(cells):
            middle,ending=cells[i+1],cells[i+2]
            candidate=label+' '+str(ending[0] or '')
            if not norm(middle[0]) and (scope_of(candidate) or norm(candidate)=='total general'):
                joined=merge([row,middle,ending],candidate)
                if joined is not None:
                    row=joined;label=candidate;prov=scope_of(label)
                    is_total=norm(label)=='total general'
                    used=[i,i+1,i+2]
                    i+=2
        i+=1
        if not prov and not is_total:continue
        values={name:(count(row[j]) if j<len(row) else None) for j,name in keys.items()}
        if any(v is None for v in values.values()):
            if prov:gaps.append({'reason':'table3_partial_province_row','province':prov,'source_rows':used})
            else:flags.append({'reason':'table3_incomplete_printed_total'})
            continue
        n=values['suspected_alive']+values['suspected_deceased']
        neg=values['not_suspected_alive']+values['not_suspected_deceased']
        if (values['received_alive']+values['received_deceased']!=values['alerts_received']
            or n+neg!=values['alerts_received']
            or values['suspects_investigated']!=n
            or values['suspects_transferred']>values['suspects_investigated']):
            flags.append({'reason':'table3_inconsistent_printed_pipeline','province':prov or 'DRC'})
            continue
        values['suspected_alerts']=n
        values['not_suspected_alerts']=neg
        values['alerts_not_yet_verified']=0
        values['scope']=prov or 'DRC'
        values['source']=cell_prov(t,used[0])
        if len(used)>1:values['source']['source_rows']=used
        if prov:
            if any(r['scope']==prov for r in records):flags.append({'reason':'table3_duplicate_province','province':prov})
            records.append(values)
        elif national is None:national=values
        else:flags.append({'reason':'table3_duplicate_national_total'})
    if national is None or len(records)<4:
        flags.append({'reason':'table3_national_total_missing_or_insufficient_provinces'})
    else:
        for name in keys.values():
            if sum(r[name] for r in records)!=national[name]:
                flags.append({'reason':'table3_provincial_sum_incomplete_or_disagrees','metric':name})
    return {'status':'MACHINE_VALIDATED' if not flags else 'REVIEW_REQUIRED',
            'rows':records,'national':national,'flags':flags,'reporting_gaps':gaps,
            'note':'Printed 11-column alerts grid; no missing values were converted to zeros; provincial totals reconciled.'}

def table_3(doc,output):
    t=table(doc,3)
    if not t:return None
    eleven=_table3_explicit_11_columns(t)
    if eleven is not None:return eleven
    records=[];national=None;flags=[];missing=[]
    for i,r in enumerate(t['rows']):
        if len(r)<12:continue
        prov=scope_of(r[0]);last=not norm(r[0]) and all(count(r[x]) is not None for x in (1,2,3)) and i>=10
        if not prov and not last:continue
        fields={
            'received_alive':count(r[1]),'received_deceased':count(r[2]),'alerts_received':count(r[3]),
            'suspected_alive':count(r[4]),'suspected_deceased':count(r[5]),
            'not_suspected_alive':count(r[7]),'not_suspected_deceased':count(r[8]),
            'suspects_investigated':count(r[9]),'suspects_not_investigated':count(r[10]),
            'suspects_transferred':count(r[11]),
        }
        if any(v is None for v in fields.values()):
            if prov:missing.append({'reason':'table3_no_report','province':prov,'source_row':i})
            continue
        rec=fields|{'scope':prov or 'DRC','source':cell_prov(t,i)}
        n=fields['suspected_alive']+fields['suspected_deceased']
        neg=fields['not_suspected_alive']+fields['not_suspected_deceased']
        if (fields['received_alive']+fields['received_deceased']!=fields['alerts_received']
            or n+neg>fields['alerts_received']
            or fields['suspects_investigated']+fields['suspects_not_investigated']!=n
            or fields['suspects_transferred']>fields['suspects_investigated']):
            flags.append({'reason':'table3_inconsistent_pipeline','province':prov or 'DRC'});continue
        rec['suspected_alerts']=n;rec['not_suspected_alerts']=neg
        rec['alerts_not_yet_verified']=fields['alerts_received']-n-neg
        if prov:records.append(rec)
        else:national=rec
    if national is None:flags.append({'reason':'table3_national_total_missing'})
    else:
        keys=['received_alive','received_deceased','alerts_received','suspected_alive','suspected_deceased','not_suspected_alive','not_suspected_deceased','suspects_investigated','suspects_not_investigated','suspects_transferred']
        for k in keys:
            if sum(r[k] for r in records)!=national[k]:flags.append({'reason':'table3_provincial_sum_incomplete_or_disagrees','metric':k})
    return {'status':'MACHINE_VALIDATED' if not flags else 'REVIEW_REQUIRED','rows':records,'national':national,
            'flags':flags,'reporting_gaps':missing,'note':'Only reporting provinces are summed; ND is never zero.'}

CONTACT_HEADERS={
    'province': ('province','dps'),
    'contacts_to_follow': ('contacts sous suivi','contacts a suivre'),
    'contacts_seen': ('contacts vus','contacts suivis'),
    'contact_follow_up_rate': ('taux de suivi',),
}

def _contact_header(t):
    headers=[]
    for row in t['rows'][:7]:
        positions={}
        for key,synonyms in CONTACT_HEADERS.items():
            matches=[i for i,value in enumerate(row)
                     if norm(value) in synonyms]
            if len(matches)==1:positions[key]=matches[0]
        if len(positions)==4 and len(set(positions.values()))==4:
            ids=[positions[k] for k in CONTACT_HEADERS]
            if ids==sorted(ids):headers.append(positions)
    return headers[0] if len(headers)==1 else None

def _compact_contact_grid(t, header):
    """Resolve empty visual spacer cells while retaining original row indices."""
    header_values=list(header.values())
    rows=[['']*4 for _ in t['rows']]
    found_header=False
    for i, row in enumerate(t['rows']):
        cells=[value for value in row if norm(value)]
        if not found_header:
            if len(cells)==4 and len(row)>max(header_values) and cells==[row[j] for j in header_values]:
                rows[i]=cells
                found_header=True
            continue
        if not cells:continue
        first=norm(cells[0])
        is_label=scope_of(first) or first in ('total','total general')
        if is_label and len(cells) in (1,4):
            rows[i]=cells if len(cells)==4 else [*cells,'','','']
        elif len(cells)==3 and i+1<len(t['rows']):
            following=[v for v in t['rows'][i+1] if norm(v)]
            if len(following)!=1 or not (scope_of(following[0]) or norm(following[0]) in ('total','total general')):
                return None
            rows[i]=['',*cells]
        else:
            return None
    return {**t,'rows':rows} if found_header else None

def table_4(doc,output):
    """Find a contact grid by its caption or four distinct printed headings."""
    numbered=table(doc,4)
    legacy=None
    if numbered is not None:
        title=norm(numbered.get('title_context'))
        if 'poe/poc' not in title and 'poc/poe' not in title:
            header=_contact_header(numbered)
            if header:
                legacy=_parse_contact_grid(doc,numbered,header)
                if legacy['status']=='MACHINE_VALIDATED':return legacy
            else:
                legacy={'status':'REVIEW_REQUIRED','rows':[],'flags':[{'reason':'table4_ambiguous_or_missing_header'}]}
    candidates=[]
    for original in doc.get('tables',[]):
        if original.get('extractor')!='pdfplumber-lines':continue
        header=_contact_header(original)
        if header is None:continue
        compact=_compact_contact_grid(original,header)
        if compact is None:continue
        result=_parse_contact_grid(doc,compact,{key:i for i,key in enumerate(CONTACT_HEADERS)},continuations=False)
        if result['status']=='MACHINE_VALIDATED':candidates.append(result)
    if len(candidates)==1:return candidates[0]
    if len(candidates)>1:
        return {'status':'REVIEW_REQUIRED','rows':[],'flags':[{'reason':'table4_ambiguous_contact_grid'}]}
    return legacy

def _parse_contact_grid(doc,t,pos,continuations=True):
    rows=[];national=None;flags=[];gaps=[]
    source_rows=[(i,row,pos,t) for i,row in enumerate(t['rows'])]
    # If the report breaks the contact grid across pages, the continuation
    # can shift its column origins by one. Require a unique arithmetic match
    # on a printed Total row before considering those rows part of the table.
    next_parts=[part for part in doc.get('tables',[])
        if continuations and part.get('page')==t['page']+1
        and part.get('extractor')=='pdfplumber-lines'
        and len(part.get('rows',[]))<=10
        and any(norm(row[0]) in ('total','total general') for row in part.get('rows',[]) if row)]
    matches=[]
    for part in next_parts:
        for delta in range(-2,3):
            shifted={k:v+delta for k,v in pos.items()}
            if min(shifted.values())<0:continue
            totals=[row for row in part['rows'] if row and
                    norm(row[0]) in ('total','total general')]
            for total in totals:
                if max(shifted.values())>=len(total):continue
                d=count(total[shifted['contacts_to_follow']])
                n=count(total[shifted['contacts_seen']])
                rate=percent(total[shifted['contact_follow_up_rate']])
                if ok_rate(n,d,rate):matches.append((part,shifted))
    if len(matches)==1:
        part,shifted=matches[0]
        source_rows.extend((i,row,shifted,part) for i,row in enumerate(part['rows']))
    elif len(matches)>1:
        flags.append({'reason':'table4_ambiguous_page_continuation'})
    for i,r,coords,source_table in source_rows:
        if max(coords.values())>=len(r):continue
        label=str(r[coords['province']] or '').strip()
        prov=scope_of(label)
        is_total=norm(label) in ('total','total general')
        # pdfplumber may place the printed Province header in a merged,
        # centered cell one grid column to the right of the body labels.
        # Accept only a directly adjacent, unequivocal province/Total label
        # when the nominal province cell is empty. Numeric columns still come
        # exclusively from the uniquely identified printed header.
        if not prov and not is_total and coords['province'] > 0 and not norm(label):
            alternate=str(r[coords['province']-1] or '').strip()
            alternate_province=scope_of(alternate)
            alternate_total=norm(alternate) in ('total','total general')
            if alternate_province or alternate_total:
                label=alternate
                prov=alternate_province
                is_total=alternate_total
        if not prov and not is_total:continue
        d_raw=r[coords['contacts_to_follow']]
        n_raw=r[coords['contacts_seen']]
        pct_raw=r[coords['contact_follow_up_rate']]
        # SitRep 178: the line-grid extractor places numerical cells on the
        # preceding row and the province name on the following row, with the
        # intermediary cells genuinely blank. Combine only adjacent rows from
        # the SAME source table, and only when the preceding row has no label
        # and supplies an arithmetically valid complete numerical tuple.
        # This never guesses missing numbers or bypasses national sum checks.
        if (not any(norm(x) for x in (d_raw,n_raw,pct_raw)) and i>0):
            previous=source_table['rows'][i-1]
            if (max(coords.values())<len(previous)
                and not norm(previous[coords['province']])
                and (coords['province']==0 or not norm(previous[coords['province']-1]))):
                pd=previous[coords['contacts_to_follow']]
                pn=previous[coords['contacts_seen']]
                pp=previous[coords['contact_follow_up_rate']]
                nd=count(pd);nn=count(pn);pr=percent(pp)
                if ((nd is not None and nn is not None)
                    and ((nd>0 and ok_rate(nn,nd,pr))
                         or (nd==0 and nn==0 and norm(pp) in ('na','nd','n/a','')))):
                    d_raw,n_raw,pct_raw=pd,pn,pp
        d=count(d_raw);n=count(n_raw);pct=percent(pct_raw)
        if prov and d is None and n is None and all(norm(x) in ('na','nd','n/a','') for x in (d_raw,n_raw,pct_raw)):
            gaps.append({'scope':prov,'reason':'contact_reporting_missing','source':cell_prov(source_table,i)})
            continue
        undefined=norm(pct_raw) in ('na','nd','n/a','')
        if (n is None or d is None or n>d
            or (d>0 and not ok_rate(n,d,pct))
            or (d==0 and (n!=0 or not undefined))):
            flags.append({'reason':'table4_invalid_rate_or_denominator','row':i,'scope':prov or 'DRC'})
            continue
        rec={'scope':prov or 'DRC','contacts_to_follow':d,'contacts_seen':n,
             'contact_follow_up_rate':pct if d>0 else None,'source':cell_prov(source_table,i)}
        if prov:rows.append(rec)
        elif national is not None:flags.append({'reason':'table4_duplicate_national_total'})
        else:national=rec
    if continuations and national is None and not any(f.get('reason')=='table4_ambiguous_page_continuation' for f in flags):
        # A subset of SitReps prints the Total as the FIRST TEXT LINE of the
        # following page without PDF grid lines. Read that line only, require
        # a unique fully numerical tuple, and then enforce province summation.
        follow=[page for page in doc.get('pages',[]) if page.get('page')==t['page']+1]
        if len(follow)==1:
            first=str(follow[0].get('text') or '').splitlines()
            first=first[0] if first else ''
            match=re.fullmatch(r'[ \t]*Total[ \t]{2,}(\d{1,3}(?: \d{3})*)[ \t]{2,}(\d{1,3}(?: \d{3})*)[ \t]{2,}(\d+(?:[.,]\d+)?)\s*%',first,re.I)
            if match:
                d=count(match.group(1));n=count(match.group(2));pct=percent(match.group(3)+'%')
                if ok_rate(n,d,pct):
                    national={'scope':'DRC','contacts_to_follow':d,'contacts_seen':n,
                              'contact_follow_up_rate':pct,
                              'source':{'page':follow[0]['page'],
                                        'table_id':'next-page-printed-contact-total','source_row':0}}
    if continuations and national is None:
        # The archived review queue sometimes stores table candidates without
        # doc['pages']. The next page's PDF title context retains the printed
        # two-row "Total" / count-count-rate sequence. Require a UNIQUE match.
        candidates=[]
        for part in doc.get('tables',[]):
            if part.get('page')!=t['page']+1 or part.get('extractor')!='pdfplumber-text':
                continue
            ctx=str(part.get('title_context') or '').splitlines()
            if len(ctx)<2 or norm(ctx[0])!='total':continue
            match=re.fullmatch(r'(\d{1,3}(?: \d{3})*)\s+(\d{1,3}(?: \d{3})*)\s+(\d+(?:[.,]\d+)?)%',ctx[1].strip())
            if not match:continue
            d=count(match.group(1));n=count(match.group(2));pct=percent(match.group(3)+'%')
            if ok_rate(n,d,pct):
                candidates.append({'scope':'DRC','contacts_to_follow':d,'contacts_seen':n,
                                   'contact_follow_up_rate':pct,'source':{'page':part['page'],
                                   'table_id':part['table_id'],'source_row':0}})
        if len(candidates)==1:national=candidates[0]
        elif len(candidates)>1:flags.append({'reason':'table4_ambiguous_printed_continuation'})
    scopes=[row['scope'] for row in rows]+[gap['scope'] for gap in gaps]
    if len(scopes)!=len(set(scopes)):
        flags.append({'reason':'table4_duplicate_province'})
    if national is None or len(rows)<4:
        flags.append({'reason':'table4_missing_national_or_provinces'})
    else:
        for key in ('contacts_to_follow','contacts_seen'):
            if sum(r[key] for r in rows)!=national[key]:
                flags.append({'reason':'table4_provincial_sum_mismatch','field':key})
    return {'status':'MACHINE_VALIDATED' if not flags else 'REVIEW_REQUIRED','rows':rows,'national':national,
            'flags':flags,'reporting_gaps':gaps,
            'note':'Coordinates derived from printed header; ND omitted, never zero. Zero contacts => undefined rate.'}

def table_5(doc,output):
    t=table(doc,5)
    original_number=5
    # SitRep table numbers changed over time: before November, Table 4 is
    # often the PoE/PoC grid. Identify it by heading AND province-column header.
    if not t:
        earlier=table(doc,4)
        title=norm((earlier or {}).get('title_context') or '')
        if earlier and ('poe/poc' in title or 'poc/poe' in title):
            t=earlier
            original_number=4
    if not t:return None
    h=next((r for r in t['rows'] if r and norm(r[0])=='indicateurs'),None)
    if not h or len(h)<7:return {'status':'REVIEW_REQUIRED','rows':[],'flags':[{'reason':'table5_no_header'}]}
    headings=[]
    for hdr in h[1:]:
        p=scope_of(hdr)
        headings.append(p or ('DRC' if norm(hdr)=='global' else None))
    if len(headings)!=6 or any(x is None for x in headings) or headings[-1]!='DRC':
        return {'status':'REVIEW_REQUIRED','rows':[],'flags':[{'reason':'table5_bad_province_columns'}]}
    records={x:{} for x in headings};flags=[]
    metrics={'completude des rapports':'reporting_completeness','poc/poe strategiques':'strategic_poe_count',
             'nombre des voyageurs passes':'travellers_passed',
             'nombre de personnes passees aux poe/poc':'travellers_passed',
             '% des poe/poc strategiques fonctionnels':'strategic_poe_functional_pct',
             'nombre de corps sans vie interceptes ce jour':'poe_bodies_intercepted',
             'nombre d alertes notifiees':'poe_alerts_notified','proportion des voyageurs screenes':'travellers_screened_pct',
             '% des voyageurs ayant lave les mains':'handwashing_pct',
             '% des voyageurs sensibilises':'travellers_sensitized_pct',
             'nombre d\'alertes notifiees':'poe_alerts_notified'}
    percentage_names={'travellers_screened_pct','handwashing_pct','travellers_sensitized_pct','strategic_poe_functional_pct'}
    for i,r in enumerate(t['rows']):
        label=norm(r[0]) if r else ''
        key=metrics.get(label)
        if not key or len(r)<7:continue
        for j,p in enumerate(headings,1):
            raw=str(r[j]).strip();value=None;extra={}
            if key=='reporting_completeness':
                frac=fraction(raw);pctmatch=re.search(r'(\d+(?:[.,]\d+)?)\s*%',raw)
                pct=percent(pctmatch.group(0)) if pctmatch else None
                if frac and ok_rate(frac[0],frac[1],pct):
                    value=pct;extra={'reports_received':frac[0],'reports_expected':frac[1]}
                else:flags.append({'reason':'table5_bad_reporting_fraction','scope':p})
            elif key in percentage_names:value=percent(raw)
            else:value=count(raw)
            if value is None:
                if norm(raw) not in ('na','nd','n/a',''):flags.append({'reason':'table5_unparseable_cell','row':i,'scope':p,'raw':raw[:50]})
                continue
            records[p][key]=value
            if extra:records[p].update(extra)
            records[p].setdefault('source',cell_prov(t,i))
    # Table 5 continues onto the following page. Only read the line-grid
    # continuation; PDF text-grid can split words and merge numeric columns.
    continuation=next((part for part in doc.get('tables',[])
        if part.get('page')==t['page']+1 and part.get('extractor')=='pdfplumber-lines'
        and any('corps sans vie' in norm(row[0]) for row in part.get('rows',[]) if row)),None)
    if continuation:
        metric_map={
            'nombre des corps sans vie interceptes':'poe_bodies_intercepted',
            '% des cas suspects transferes au ct/cte':'poe_suspects_transferred_pct',
            '% de corps sans vie swabes/securises':'poe_bodies_swabbed_pct',
            '% des cas suspects investigues dans 24 h':'poe_suspects_investigated_24h_pct',
        }
        for i,row in enumerate(continuation['rows']):
            if len(row)<7:continue
            key=metric_map.get(norm(row[0]))
            if not key:continue
            for j,p in enumerate(headings,1):
                raw=str(row[j]).replace('\n',' ')
                if key.endswith('_pct'):
                    f=fraction(raw)
                    m=re.search(r'(\d+(?:[.,]\d+)?)\s*%',raw)
                    rate=percent(m.group(0)) if m else None
                    # Unqualified 0% is not a measured success rate if the
                    # denominator is absent or zero.
                    if f and ok_rate(f[0],f[1],rate):
                        records[p][key]=rate
                        records[p][key.replace('_pct','_number')]=f[0]
                        records[p][key.replace('_pct','_denominator')]=f[1]
                    elif f or (rate is not None and rate>0):
                        flags.append({'reason':'table5_continuation_ratio_unverified','scope':p,'metric':key})
                else:
                    value=count(raw)
                    if value is not None:records[p][key]=value
        if all('poe_bodies_intercepted' in records[p] for p in headings):
            if sum(records[p]['poe_bodies_intercepted'] for p in headings[:-1])!=records['DRC']['poe_bodies_intercepted']:
                flags.append({'reason':'table5_body_interception_count_disagreement'})
    else:
        # Not all historical SitReps use a separate continuation page.
        records['DRC']['continuation_extract_status']='not_extracted_or_not_present'
    main=list(records.values())
    for metric in ('travellers_passed','poe_alerts_notified','reports_received','reports_expected'):
        if metric in records['DRC'] and all(metric in records[p] for p in headings[:-1]):
            if sum(records[p][metric] for p in headings[:-1])!=records['DRC'][metric]:
                flags.append({'reason':'table5_province_national_disagreement','field':metric})
    return {'status':'MACHINE_VALIDATED' if not flags else 'REVIEW_REQUIRED',
            'rows':[{'scope':p,**v} for p,v in records.items()], 'flags':flags,
            'original_table_number':original_number,
            'note':'Percentages without denominator remain reported percentages only; zero-event success rates are undefined. Page 6 continuation included when extractable.'}

def extract_five_tables(doc):
    result=report_base(doc)
    for n,fn in ((1,table_1),(2,table_2),(3,table_3),(4,table_4),(5,table_5)):
        try:
            t=fn(doc,result)
            if t is None:result['quality_flags'].append({'reason':'table_missing','number':n});continue
            result['tables']['table_'+str(n)]=t
            for flag in t.get('flags',[]):result['quality_flags'].append({'table':n,**flag})
        except Exception as e:
            result['quality_flags'].append({'table':n,'reason':'parser_exception','detail':str(e)[:200]})
    present=sum(bool(t.get('rows')) for t in result['tables'].values())
    if present<5 or any(t.get('status')=='REVIEW_REQUIRED' for t in result['tables'].values()):
        result['status']='PARTIAL_REVIEW_REQUIRED'
    result['tables_available']=len(result['tables'])
    result['tables_machine_validated']=sum(t['status']=='MACHINE_VALIDATED' for t in result['tables'].values())
    return result
