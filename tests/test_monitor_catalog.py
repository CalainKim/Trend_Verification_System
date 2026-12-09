import json
from contextlib import closing
from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import monitor_catalog as catalog


@pytest.fixture
def sample(tmp_path,monkeypatch):
    export=tmp_path/'export'
    export.mkdir()
    vocab=[dict(id='tops.tshirt',label='티셔츠',axis='item',groups=['tops']),
           dict(id='outerwear.puffer',label='패딩',axis='item',groups=['outerwear']),
           dict(id='tops.neck.henley',label='헨리넥',axis='neck',groups=['tops']),
           dict(id='detail.a',label='A',axis='detail',groups=['tops','outerwear']),
           dict(id='detail.b',label='B',axis='detail',groups=['tops']),
           dict(id='outerwear.market_name.sheer_shell',label='시어쉘',axis='market_name',groups=['outerwear'],requires_items=['outerwear.puffer'])]
    (export/'vocabulary.json').write_text(json.dumps(vocab),encoding='utf8')
    file=tmp_path/'catalog.sqlite'
    with closing(sqlite3.connect(file)) as db, db:
        db.execute('CREATE TABLE products(sku TEXT PRIMARY KEY,name TEXT,item TEXT,family TEXT,claims TEXT)')
        for sku,item,claims in [('A/1','tops.tshirt',{'detail.a':'a','detail.b':'b','tops.neck.henley':'henley neck'}),
                                ('B/1','outerwear.puffer',{'detail.a':'a','outerwear.market_name.sheer_shell':'시어쉘'}),
                                ('A/2','tops.tshirt',{})]:
            db.execute('INSERT INTO products VALUES(?,?,?,?,?)',(sku,sku,item,'',json.dumps(claims)))
    registry=tmp_path/'registry.json'
    monkeypatch.setattr(catalog,'paths',lambda:(file,export,registry))
    monkeypatch.setattr(catalog,'issue_nodes',lambda:{})
    monkeypatch.setattr(catalog,'definitions',lambda:{'detail.sheer_shell':{'replaces':'outerwear.market_name.sheer_shell'}})
    catalog.saved_catalog.cache_clear()
    return file,registry


def test_unique_products_axis_union_and_pagination(sample):
    result=catalog.view({})
    assert result['total']==3 and result['tagged']==2
    detail=next(n for n in result['nodes'] if n['id']=='axis/detail')
    assert detail['count']==2  # A/1 is in both A and B; never sum tag counts.
    assert catalog.view({'node':'group/tops'})['selection']['count']==2
    first=catalog.view({'node':'axis/detail','limit':'1'})
    second=catalog.view({'node':'axis/detail','limit':'1','offset':'1'})
    assert first['products'][0]['sku']!=second['products'][0]['sku']
    assert first['selection']['count']==second['selection']['count']==2
    assert catalog.view({'node':'detail.a','item':'tops.tshirt'})['selection']['count']==1


def test_explicit_replacement_preserves_original_evidence(sample):
    result=catalog.view({'center':'detail.sheer_shell'})
    assert result['mapping']['targets']==['outerwear.market_name.sheer_shell']
    assert result['selection']['count']==1
    assert any(e['id']=='outerwear.market_name.sheer_shell' and e['quote']=='시어쉘' for e in result['products'][0]['evidence'])
    assert any(e['source']=='outerwear.puffer' and e['target']=='outerwear.market_name.sheer_shell' and e['kind']=='applies' for e in result['edges'])


def test_unresolved_and_missing_catalog_are_not_zero(sample):
    assert catalog.view({'center':'expression:new'})['selection']['count'] is None
    sample[0].unlink()
    result=catalog.view({'node':'detail.a'})
    assert result['available'] is False and result['selection']['status']=='uncomputed'
    assert result['selection']['count'] is None and result['nodes']


def test_registration_persists_scope_alias_history_and_conflict(sample):
    request=dict(revision=0,name='새 디테일',definition='옷의 새로운 디테일',axis='detail',groups=['tops'],requiresItems=['tops.tshirt'],sourceId='expression:new')
    saved=catalog.register(request)
    result=catalog.view({'center':'expression:new'})
    node=next(n for n in result['nodes'] if n['id']==saved['id'])
    assert node['count'] is None and node['requires']==['tops.tshirt']
    assert len(result['registry'][0]['history'])==1
    with pytest.raises(catalog.RegistrationError) as conflict:
        catalog.register(request)
    assert conflict.value.status==409
    linked=catalog.register({**request,'revision':1,'conceptId':'detail.a','definition':'기존 A와 같은 의미로 검토함'})
    assert linked['id']=='detail.a'
    result=catalog.view({'center':'expression:new'})
    assert result['selection']['count']==2
    assert len(result['registry'][0]['history'])==2
    node=next(n for n in result['nodes'] if n['id']=='detail.a')
    assert '새 디테일' in node['aliases']
    assert result['registry'][0]['groups']==['tops','outerwear']
    assert json.loads(sample[1].read_text(encoding='utf8'))['revision']==2


def test_registration_cannot_reassign_person_or_invalid_scope(sample):
    base=dict(revision=0,name='디테일',definition='확인한 의미',axis='detail',groups=['tops'],requiresItems=[])
    with pytest.raises(ValueError):catalog.register({**base,'sourceId':'person:someone'})
    with pytest.raises(ValueError):catalog.register({**base,'requiresItems':['outerwear.puffer']})
    with pytest.raises(ValueError):catalog.register({**base,'conceptId':'tops.tshirt'})


def test_person_only_navigates_evidenced_relations(sample,monkeypatch):
    import monitor_api
    monkeypatch.setattr(catalog,'issue_nodes',lambda:{'person:test':dict(id='person:test',kind='person',label='인물')})
    monkeypatch.setattr(monitor_api,'request_data',lambda params:dict(relations=[dict(other='detail.a',now=3),dict(other='detail.b',now=0)]))
    result=catalog.view({'center':'person:test'})
    assert result['mapping']['related']==['detail.a']
    assert result['selection']['count'] is None and not result['products']


def test_detected_new_detail_can_join_existing_concept(sample,monkeypatch):
    monkeypatch.setattr(catalog,'issue_nodes',lambda:{'detail.new':dict(id='detail.new',kind='detail',label='새 디테일')})
    catalog.register(dict(revision=0,name='새 디테일',definition='A와 같은 특징임을 확인',axis='detail',groups=['tops'],requiresItems=[],conceptId='detail.a',sourceId='detail.new'))
    assert catalog.view({'center':'detail.new'})['selection']['count']==2


def test_cross_group_concept_keeps_members_and_union_count(sample):
    file=sample[0]
    vocabulary=file.parent/'export'/'vocabulary.json'
    values=json.loads(vocabulary.read_text(encoding='utf8'))
    for group in ['tops','outerwear']:
        values.append(dict(id=group+'.length.crop',label='크롭',axis='length',groups=[group]))
    vocabulary.write_text(json.dumps(values),encoding='utf8')
    with closing(sqlite3.connect(file)) as db, db:
        db.execute('UPDATE products SET claims=? WHERE sku=?',(json.dumps({'tops.length.crop':'크롭','outerwear.length.crop':'크롭'}),'A/1'))
    result=catalog.view({'center':'shared:length:crop'})
    assert result['selection']['count']==1
    combined=next(n for n in result['nodes'] if n['id']=='shared:length:crop')
    assert combined['count']==1 and combined['groups']==['outerwear','tops']
    assert len([e for e in result['edges'] if e['source']=='shared:length:crop'])==2
