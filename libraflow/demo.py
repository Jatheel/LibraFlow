import asyncio
from .core import Reader, Section, Librarian, Need
from .runtime import LocalTransport, Trace

async def wait_for(predicate, timeout=15):
    async def poll():
        while not predicate():
            await asyncio.sleep(.025)
    await asyncio.wait_for(poll(),timeout)

async def run_demo(transport='local', log='logs/messages.jsonl', verbose=True):
    trace=Trace(log,verbose)
    # Reader B reserves a future interval first; A then needs the same copy today.
    b=Reader('reader_b',Need('AI001',5,5,7,3))
    a=Reader('reader_a',Need('AI001',0,0,14,5))
    section=Section('computing',{'AI001-C01':'AI001'},['librarian_1','librarian_2'],bid_window=1.5 if transport=='spade' else .15)
    l1=Librarian('librarian_1',4,.8)
    l2=Librarian('librarian_2',6,.2)
    if transport=='spade':
        from .spade_runtime import SpadeTransport
        runtime=SpadeTransport(trace)
    else:
        runtime=LocalTransport(trace)
    try:
        await runtime.start([section,l1,l2,b,a])
        await b.request()
        await wait_for(lambda: b.state in ('reserved','unmet'))
        await a.request()
        await wait_for(lambda: a.state in ('reserved','unmet'))
        await wait_for(lambda: section.tasks and all(t['status'] in ('completed','unassigned','failed') for t in section.tasks.values()))
        result={'reservations':section.reservations,'tasks':section.tasks,'reader_a':a.state,'reader_b':b.state,'messages':len(trace.messages)}
        if verbose:
            print('\n--- RUN SUMMARY ---')
            for r in result['reservations']:
                print(f"{r['reader']}: {r['copy_id']} days [{r['start']}, {r['end']})")
            for t, task in result['tasks'].items():
                print(f"{t}: {task['status']} / {task.get('winner','none')}")
            print(f"Messages: {result['messages']}")
        return result
    finally:
        await runtime.stop()
