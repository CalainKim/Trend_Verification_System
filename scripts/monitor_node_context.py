"""Search observations and editorial references keyed by ontology node ID."""

from datetime import date, timedelta
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SEARCH_SNAPSHOT = ROOT / 'private/monitor/search-interest-20261209-raw.json'
REFERENCE = ROOT / 'data/salomon-sheer-shell-reference.json'
MOCKNECK_PILOT = ROOT / 'data/mockneck-search-pilot.json'
QUERIES = {'expression:주우재': '주우재', 'brand:살로몬': '살로몬', 'detail.sheer_shell': '시어쉘',
           'tops.neck.mock': '모크넥'}
WEEK = timedelta(days=7)


def load_json(path, default):
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding='utf8'))


def weekly_points(sample, column, through):
    last_day = min(through, date.fromisoformat(sample['end']))
    if sample['resolution'] != 'WEEK':
        return []
    points = []
    for row in sample['response']['timelineData']:
        week = date(1970, 1, 1) + timedelta(seconds=int(row['time']))
        if row.get('isPartial') or week + timedelta(days=6) > last_day:
            continue
        value = row['value'][column] if row['hasData'][column] else None
        points.append((week, value))
    return sorted(points)


def search_interest(node, through):
    query = QUERIES.get(node)
    if not query:
        return None
    metadata = dict(query=query, source='Google Trends', scope='한국 웹 검색 · 의류', checked='2026-12-09')
    samples = load_json(SEARCH_SNAPSHOT, [])
    matching = [x for x in samples if x['geo']=='KR' and x['category']==68 and x['property']=='web'
                and query in (x.get('queries') or [x.get('query')])]
    if not matching:
        return archived_search_interest(node, through) or dict(metadata, status='unavailable')
    # Prefer an independently normalized query when it has measured values.
    matching.sort(key=lambda x: x.get('query') != query)
    for sample in matching:
        column = (sample.get('queries') or [sample['query']]).index(query)
        points = weekly_points(sample, column, through)
        if not any(value for _, value in points):
            continue
        recent = points[-8:]
        comparable = (len(recent)==8 and all(value is not None for _,value in recent)
                      and all(b[0]-a[0]==WEEK for a,b in zip(recent,recent[1:])))
        result = dict(metadata, status='available', latestWeek=points[-1][0].isoformat(),
                      points=[dict(week=week.isoformat(), value=value) for week,value in points[-12:]])
        if comparable:
            previous = sum(value for _,value in recent[:4])/4
            current = sum(value for _,value in recent[4:])/4
            result.update(previousMean=round(previous,2), currentMean=round(current,2),
                          percent=round(100*(current/previous-1),1) if previous else None)
        return result
    return archived_search_interest(node, through) or dict(metadata, status='insufficient')


def archived_search_interest(node, through):
    pilot = load_json(MOCKNECK_PILOT, {})
    if node != pilot.get('watchNode'):
        return None
    sample = pilot['search']
    rows = [(week,value) for week,value in sample['weeks']
            if date.fromisoformat(week)+timedelta(days=6)<=through]
    if not rows:
        return None
    result = dict(query=sample['query'], source=sample['source'], scope=sample['scope'],
                  checked=pilot['checked'], status='available', latestWeek=rows[-1][0],
                  points=[dict(week=week,value=value) for week,value in rows])
    if len(rows)==8:
        previous = round(sum(value for _,value in rows[:4])/4,1)
        current = round(sum(value for _,value in rows[4:])/4,1)
        result.update(previousMean=previous, currentMean=current,
                      percent=round(100*(current/previous-1)) if previous else None)
    return result


def search_watch_nodes(through):
    pilot = load_json(MOCKNECK_PILOT, {})
    if not pilot:
        return set()
    last_week = date.fromisoformat(pilot['search']['weeks'][-1][0])
    return {pilot['watchNode']} if through >= last_week+timedelta(days=6) else set()


def reference_view(record, node, through):
    if node not in record.get('nodes', []):
        return None
    visible = [x for x in record['sources'] if x['date'] <= through.isoformat()]
    if len(visible) != len(record['sources']):
        return None
    return dict(path=record['path'], qualification=record.get('qualification',''), links=record.get('links',[]),
                evidence=[{field:x[field] for field in ('source','document','date','role','claim','quote')} for x in visible])


def editorial_reference(node, through):
    return reference_view(load_json(REFERENCE, {}), node, through)


def pilot_references(node, through):
    pilot = load_json(MOCKNECK_PILOT, {})
    return [ref for record in pilot.get('references',[]) if (ref:=reference_view(record,node,through))]
