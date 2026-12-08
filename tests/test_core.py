import asyncio
from libraflow.core import Need, Reader, Section
from libraflow.demo import run_demo

def test_utility():
    r=Reader('reader',Need('AI001',0,5,14,5))
    assert r.utility({'days':14,'start':0})==1.0
    assert r.utility({'days':5,'start':3}) < r.utility({'days':7,'start':0})

def test_intervals():
    s=Section('computing',{'copy1':'AI001'},[])
    s.reservations.append({'copy_id':'copy1','start':5,'end':12})
    assert s.feasible('copy1',0,5)
    assert not s.feasible('copy1',0,6)
    offer=s.find_offer(Need('AI001',0,0,14,5),14)
    assert offer['days']==5
    assert s.find_offer(Need('AI001',0,0,14,6),14) is None

def test_end_to_end():
    r=asyncio.run(run_demo('local',None,False))
    assert r['reader_a']==r['reader_b']=='reserved'
    assert [(x['start'],x['end']) for x in r['reservations']]==[(5,12),(0,5)]
    assert list(r['tasks'].values())[0]['status']=='completed'
    assert list(r['tasks'].values())[0]['winner']=='librarian_2'
    assert r['messages']>=12
