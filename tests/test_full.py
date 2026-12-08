import asyncio
from libraflow.engine import Simulation

def test_loan_and_return(tmp_path):
    async def scenario():
        s=Simulation(tmp_path,step_delay=.035);await s.start()
        try:
            n=await s.reader('AI001',2,1,48,alternatives=False);await s.step(70);snap=s.snapshot();r=s.models[n]
            assert r.state=='completed',r.snapshot()
            assert snap['metrics']['fulfilled']==1 and snap['metrics']['conflicts']==0
            assert s.models['computing'].copies['AI001-C01']['status']=='available'
        finally:await s.stop()
    asyncio.run(scenario())

def test_negotiation(tmp_path):
    async def scenario():
        s=Simulation(tmp_path,step_delay=.035);await s.start()
        try:
            await s.command('demo');await s.step(35);r=s.snapshot();assert r['metrics']['conflicts']==0
            assert r['metrics']['negotiations']>=1 and r['metrics']['fulfilled']>=2
            assert any(m['performative']=='accept-proposal' and m['protocol']=='fipa-contract-net' for m in s.trace.messages)
        finally:await s.stop()
    asyncio.run(scenario())

def test_failure_and_replacement(tmp_path):
    async def scenario():
        s=Simulation(tmp_path,step_delay=.035);await s.start()
        try:
            n=await s.reader('AI001',2,1,72,alternatives=False)
            for _ in range(20):
                await s.step();tasks=list(s.models['computing'].tasks.values())
                if any(t['status']=='assigned' for t in tasks):break
            t=next(t for t in tasks if t['status']=='assigned');winner=t['winner'];await s.command('fail',{'name':winner});new=await s.add_staff();await s.step(35)
            assert not s.models[winner].online and new in s.models['directory'].registry
            assert s.snapshot()['metrics']['recoveries']>=1 and s.models[n].fulfilled_at is not None,s.models[n].snapshot()
        finally:await s.stop()
    asyncio.run(scenario())

def test_late_return_and_extension(tmp_path):
    async def scenario():
        s=Simulation(tmp_path,step_delay=.035);await s.start()
        try:
            n=await s.reader('AI001',2,1,48,alternatives=False);await s.step(20);assert s.models[n].state=='borrowed'
            await s.command('extend',{'name':n});await s.step(2);assert s.models[n].agreement['end']>=120
            await s.command('delay',{'name':n,'hours':48});await s.step(110);assert s.models[n].state=='borrowed'
            await s.step(60);assert s.models[n].state=='completed'
        finally:await s.stop()
    asyncio.run(scenario())

def test_reference_restriction(tmp_path):
    async def scenario():
        s=Simulation(tmp_path,step_delay=.025);await s.start()
        try:
            n=await s.reader('RF001',2,1,10,alternatives=False);await s.step(20);assert s.models[n].state=='unmet';assert s.snapshot()['metrics']['fulfilled']==0
        finally:await s.stop()
    asyncio.run(scenario())
