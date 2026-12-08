"""Controller-level integration tests for the simplified borrowing flow."""
import asyncio
from libraflow.dashboard import Controller


def test_borrow_flow(tmp_path):
    async def scenario():
        c=Controller(tmp_path,'local',42)
        c.speed=20
        task=asyncio.create_task(c.run())
        try:
            async def wait_for(predicate,timeout=12):
                async def poll():
                    while not predicate(c.snapshot):await asyncio.sleep(.05)
                await asyncio.wait_for(poll(),timeout)
            await wait_for(lambda s:'agents' in s)
            c.commands.put(('borrow',dict(book='AI001',preferred=3,minimum=3,wait=48,alternatives=False)))
            await wait_for(lambda s:s.get('last_borrow') and not s['running'] and any(a['name']==s['last_borrow'] and a['state']=='borrowed' for a in s['agents']))
            snap=c.snapshot
            reader=next(a for a in snap['agents'] if a['name']==snap['last_borrow'])
            assert reader['agreement']['days']==3 and reader['rounds']==0
            assert any(m['protocol']=='fipa-contract-net' and m['performative']=='accept-proposal' for m in snap['borrow_messages'])
            assert snap['metrics']['conflicts']==0
            # The exact same single-copy title cannot be immediately borrowed again.
            old=reader['name']
            c.commands.put(('borrow',dict(book='AI001',preferred=3,minimum=3,wait=8,alternatives=False)))
            await wait_for(lambda s:s.get('last_borrow')!=old and not s['running'] and any(a['name']==s['last_borrow'] and a['state']=='unmet' for a in s['agents']))
            assert c.snapshot['metrics']['conflicts']==0
        finally:
            c.stop=True
            await task
    asyncio.run(scenario())
