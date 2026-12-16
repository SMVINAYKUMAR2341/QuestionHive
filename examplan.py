"""Academic planning and auditable local retrieval. No model calls here."""
from collections import Counter
import hashlib
import json
import re

import coengine


def words(text):
    return set(re.findall(r'\w+', (text or '').casefold())) - set(
        'of in or and on from the to as is an this that what for how a with explain define discuss describe'.split())


def focus_terms(topic):
    tokens = words(topic)
    general = set('cloud computing overview introduction types definition concepts characteristics components core key main services service technologies technology tools applications challenges features data big models use cases'.split())
    focused = tokens-general
    return focused or tokens


def aligned(topic, text):
    def roots(tokens):
        return {w[:6] if len(w)>6 else w.rstrip('s') if len(w)>4 else w for w in tokens}
    return bool(roots(focus_terms(topic)) & roots(words(text)))


def overlap(query, text):
    tokens = words(query)
    return len(tokens & words(text)) / max(1,len(tokens))


def plan(s, row):
    module = row.get('module','')
    topics = s.get('analysis',{}).get(module,{}).get('topics',[])
    topic = row.get('topic','').strip()
    if not topic or not any(topic.casefold()==t.strip().casefold() for t in topics):
        raise ValueError(f'{row["label"]}: select a listed syllabus topic in module {module} or add it in Syllabus.')
    catalog = s.get('catalog',{})
    statements = {x['code']:x['text'] for x in catalog.get('statements',[])}
    codes = [c.strip() for c in row.get('co','').split(',') if c.strip()]
    suggested = bool(row.get('co_suggested'))
    if not codes and statements:
        hints = [c.strip() for x in s['rows'] if x.get('module')==module and x.get('co_printed')
                 for c in x.get('co','').split(',')]
        ranked = coengine.suggest_cos(catalog, topic+' '+row.get('original',''),row.get('bl',''),hints,top=1)
        if not ranked:
            title = s['analysis'][module].get('title','')
            ranked = coengine.suggest_cos(catalog, topic+' '+title,top=1)
        codes = [x['code'] for x in ranked]
        suggested = bool(codes)
    missing = [c for c in codes if not statements.get(c)]
    if statements and (missing or not codes):
        raise ValueError(row['label']+': select a course outcome with a statement in Outcomes.')
    return dict(module=module,topic=topic,codes=codes,suggested=suggested,
                outcomes={c:statements[c] for c in codes if c in statements},
                approved_mapping=bool(s.get('approved')),marks=row['marks'],level=row.get('bl') or 'L2',
                difficulty=row.get('difficulty') or 'Medium',kind=row.get('qtype') or 'Theory',
                group=row.get('group'),attempt=s.get('attempts',{}).get(row.get('group'),1))


def retrieve(index,topic,module,heading='',outcome='',kind='',past=()):
    query = ' '.join([topic,heading])
    preference=getattr(index,'topic_preferences',{}).get(str(module)+'|'+topic)
    pool = index.search(query,module,k=20,preference=preference)
    ranked = []
    seen = set()
    cues = {'Numerical':'example calculate solution','Programming':'code program algorithm',
            'Theory':'definition concept','Case study':'example case study','Derivation':'derive proof'}
    for p in pool:
        text = p['text']
        key = ' '.join(text.casefold().split())
        if not key or key in seen:
            continue
        seen.add(key)
        chapter = p['source'].partition(' · ')[2]
        relevance = overlap(topic,text)
        if not relevance or not aligned(topic,text):
            continue
        parts = dict(topic=30*relevance,tfidf=20*min(1,p.get('cosine',p['score'])),
                     wording=15*overlap(query,text),outcome=15*overlap(outcome,text),
                     chapter=10*max(overlap(topic,chapter),int(bool(p.get('preferred')))),
                     format=5*overlap(cues.get(kind,kind),text),
                     history=5*max((overlap(q,text) for q in past),default=0))
        ranked.append(dict(p,rank=round(sum(parts.values()),2),
                           factors={k:round(v,2) for k,v in parts.items()}))
    return sorted(ranked,key=lambda p:-p['rank'])


def history(s):
    records = s.get('past_records') or [dict(source='Previous papers',text=t) for t in s.get('past_lines',[])]
    topics = [(m,t) for m,a in s.get('analysis',{}).items() for t in a.get('topics',[])]
    results = []
    counts = Counter()
    papers = {}
    years = {}
    distributions = {}
    duplicates = {}
    for r in records:
        year = re.search(r'(?<!\d)(?:19|20)\d{2}(?!\d)',r['source'])
        period = str(r.get('year') or (year[0] if year else r['source']))
        years.setdefault(period,Counter())
        dist=distributions.setdefault(period,{key:Counter() for key in ('marks','levels','types','choices')})
        summary = papers.setdefault(r['source'],dict(count=0,levels=Counter(),marks=Counter(),types=Counter(),
                                                    choices=Counter(),alternatives=0))
        summary['count']+=1
        for key,field in [('levels','level'),('marks','marks'),('types','kind'),('choices','choice')]:
            if r.get(field):
                summary[key][str(r[field])]+=1
                dist[key][str(r[field])]+=1
        if r.get('alternative'):
            dist['choices']['OR alternative']+=1
        summary['alternatives']+=int(bool(r.get('alternative')))
        hit = max(((overlap(t,r['text']),m,t) for m,t in topics),default=(0,'',''))
        topic = hit[2] if hit[0]>=.5 else ''
        if topic:
            counts[topic]+=1
            years.setdefault(period,Counter())[topic]+=1
        normalized = ' '.join(re.findall(r'\w+',r['text'].casefold()))
        duplicates.setdefault(normalized,[]).append(r['source'])
        summary.setdefault('wording',Counter()).update(re.findall(r'(?i)^(define|write|explain|discuss|compare|calculate|derive|list|design|what|how|why)\b',normalized))
        if not r.get('kind'):
            inferred='Numerical' if re.search(r'\b(calculate|compute|solve|evaluate the expression)\b',normalized) else 'Other / unclassified'
            summary['types'][inferred]+=1
            dist['types'][inferred]+=1
        results.append(dict(r,topic=topic,period=period))
    dated=sorted(y for y in years if re.fullmatch(r'(19|20)\d{2}',y))
    trends=[]
    for prev,now in zip(dated,dated[1:]):
        old,new=set(years[prev]),set(years[now])
        trends.append(dict(previous=prev,current=now,recurring=sorted(old&new),
                           added=sorted(new-old),absent=sorted(old-new)))
    return dict(records=results,frequency=counts,papers=papers,years=years,trends=trends,distributions=distributions,
                repeated={k:v for k,v in duplicates.items() if k and len(set(v))>1},
                unmatched=[t for _,t in topics if not counts[t]])


def fingerprint(row):
    fields = ('question','marks','topic','module','co','bl','difficulty','qtype','refs')
    content = {k:row.get(k) for k in fields}
    if row.get('qtype')=='Situation-based':
        content['scenario']=row.get('scenario','')
    if row.get('qtype')=='MCQ':
        if row.get('mcq_style'):
            content['style']=row['mcq_style']
        if row.get('mcq_style')=='Situation-based':
            content['scenario']=row.get('scenario','')
        if any(x.get('explanation') for x in row.get('steps',[])):
            content['explanations']=[x.get('explanation','') for x in row['steps']]
    content['steps'] = [[step.get(k) for k in ('answer','marks','quote','source','formula')] for step in row.get('steps',[])]
    return hashlib.sha256(json.dumps(content,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def assess(plan,q,steps,issues,reviewed,comparison,cognitive_level=None):
    answer = ' '.join(x['answer'] for x in steps)
    supported = bool(steps) and all(x.get('source') and x.get('support',0)>=.45 for x in steps)
    outcome = ' '.join(plan['outcomes'].values())
    valid_marks = sum(x['marks'] for x in steps)==plan['marks'] and all(x['marks']>0 for x in steps)
    verbs = {'L1':'list name define identify state','L2':'explain describe summarize illustrate',
             'L3':'apply calculate solve demonstrate implement','L4':'compare analyze analyse differentiate contrast',
             'L5':'justify evaluate assess critique','L6':'design create develop formulate'}
    flags = [
        ('Topic terms in question',20,aligned(plan['topic'],q)),
        ('Passage support for every step',20,supported),
        ('Examiner returned no concern',15,reviewed),
        ('Outcome terms overlap',10,bool(words(outcome)&words(q+' '+answer))),
        ('Examiner cognitive demand' if cognitive_level else 'Bloom verb match',10,
         cognitive_level==plan['level'] if cognitive_level else bool(set(verbs.get(plan['level'],'').split())&set(re.findall(r'\w+',q.lower())))),
        ('Mark allocation',10,valid_marks),
        ('Originality screen',10,comparison<.6),
        ('Complete wording',5,len(q.split())>=4 and bool(answer.strip()))]
    checks = [dict(name=name,weight=weight,passed=bool(ok)) for name,weight,ok in flags]
    score = sum(x['weight'] for x in checks if x['passed'])
    if not supported:
        issues.append('Missing or weak textbook evidence. Verify each marking step.')
    if not flags[0][2]:
        issues.append('Check alignment with the selected syllabus topic.')
    if not flags[3][2]:
        issues.append('Check the course outcome and its relationship to the answer.')
    if plan['suggested']:
        issues.append('Confirm the suggested course outcome.')
    if comparison>=.6:
        issues.append('Review the closest matching question for repetition.')
    if not valid_marks:
        issues.append('Check the marking steps and allocated marks.')
    if score<90:
        issues.append('Review failed academic checks in Generation evidence.')
    return dict(score=score,checks=checks,decision='Repair' if score<75 else
                'Review' if issues or score<90 else 'Ready for faculty approval')
