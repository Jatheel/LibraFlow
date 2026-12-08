"""Runtime, environment events, monitoring, and paired experiments."""
import asyncio, json, random, time, copy, csv
from collections import Counter, deque
from dataclasses import asdict, replace
from uuid import uuid4
from pathlib import Path
from .core import Message
from .full import Model, Directory, Reader, Section, Librarian, Lending, Return, Store, Clock, DIR, OPS

class Trace:
    def __init__(self,root):
        self.messages=deque(maxlen=1000)
        self.events=deque(maxlen=4000)
        self.run_id=uuid4().hex
        self.event_id=0
        self.message_count=0
        self.transport_counts=Counter()
        self.roles={}
        root=Path(root)
        root.mkdir(parents=True,exist_ok=True)
        self.file=root/'messages.jsonl'
        self.stream=self.file.open('w',encoding='utf8')
    def event(self,kind,**fields):
        self.event_id+=1
        event=dict(run_id=self.run_id,event_id=self.event_id,time=self.clock.hour,kind=kind,**fields)
        line=json.dumps(event)
        self.events.append(json.loads(line))
        self.stream.write(line+'\n')
        return event
    def record(self,m,status,**fields):
        self.transport_counts[status]+=1
        event=self.event('message',**asdict(m),sender_role=self.roles.get(m.sender),
                         receiver_role=self.roles.get(m.receiver),status=status,**fields)
        if status=='attempted':
            self.message_count+=1
            self.messages.append(event)
    def begin(self,m):
        m=replace(m,message_id=f'{self.run_id}:{self.message_count+1}')
        self.record(m,'attempted')
        return m
    async def handle(self,model,m):
        self.record(m,'received')
        before=model.state
        try:
            await model.handle(m)
        except Exception as exc:
            self.record(m,'failed',reason=str(exc))
            raise
        self.record(m,'handled')
        self.transition(model,before,m.thread)
    def transition(self,model,before,thread=''):
        if model.state!=before:
            self.event('state',sender=model.name,sender_role=model.role,thread=thread or getattr(model,'thread',''),
                       before=before,after=model.state,reason=model.reason)

class LocalRuntime:
    def __init__(self,trace):self.trace=trace;self.models={};self.queues={};self.tasks={};self.ticks={}
    async def add(self,m):
        self.models[m.name]=m;self.queues[m.name]=asyncio.Queue();m.transport=self
        self.tasks[m.name]=asyncio.create_task(self.loop(m))
    async def loop(self,m):
        last=-1
        while True:
            try:msg=await asyncio.wait_for(self.queues[m.name].get(),.015)
            except asyncio.TimeoutError:pass
            else:await self.trace.handle(m,msg)
            if m.now!=last:
                last=m.now
                before=m.state
                await m.tick()
                self.trace.transition(m,before)
                self.ticks[m.name]=last
    async def send(self,m):
        m=self.trace.begin(m)
        task=self.tasks.get(m.receiver)
        if task and not task.done():
            self.trace.record(m,'routed')
            await self.queues[m.receiver].put(m)
        else:self.trace.record(m,'failed',reason='Local mailbox unavailable')
    def settled(self,hour):
        return all(self.ticks.get(n)==hour and self.queues[n].empty() for n in self.tasks)
    async def remove(self,name):
        if name in self.tasks:
            task=self.tasks.pop(name)
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)
            self.models[name].online=False
            inbox=self.queues.pop(name)
            while not inbox.empty():
                self.trace.record(inbox.get_nowait(),'failed',reason='Endpoint disconnected before handling')
    async def stop(self):
        for n in list(self.tasks):await self.remove(n)
    def errors(self):return [f'{n}: {t.exception()}' for n,t in self.tasks.items() if t.done() and not t.cancelled() and t.exception()]

class Environment(Model):
    role='environment'
    async def tick(self):pass

CATALOG={'computing':[('AI001','Artificial Intelligence: A Modern Approach'),('AI002','Introduction to Artificial Intelligence'),('PY001','Python Programming'),('DB001','Database Systems')], 'maths':[('MA001','Discrete Mathematics'),('MA002','Applied Mathematics'),('ST001','Probability and Statistics')], 'science':[('SC001','Physics Fundamentals'),('SC002','Environmental Science'),('CH001','Chemistry Principles')], 'reference':[('AI003','AI Concepts and Methods'),('RF001','Science Encyclopedia'),('RF002','Research Methods')]}
TITLES={i:t for books in CATALOG.values() for i,t in books}
class Simulation:
    def __init__(self,root,transport='local',seed=42,baseline=False,step_delay=None):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True);self.store=Store(self.root/'agents');self.clock=Clock();self.clock.hour=0;self.trace=Trace(self.root);self.trace.clock=self.clock;self.transport=transport;self.baseline=baseline;self.seed=seed;self.rng=random.Random(seed);self.models={};self.events=[];self.reader_index=0;self.staff_index=0;self.loan_hours=0;self.eligible_hours=0;self.step_delay=step_delay if step_delay is not None else (.05 if transport=='local' else .8)
        if transport=='spade':
            from .full_spade import SpadeRuntime
            self.runtime=SpadeRuntime(self.trace)
        else:self.runtime=LocalRuntime(self.trace)
    async def add(self,model):
        self.models[model.name]=model;self.trace.roles[model.name]=model.role
        await self.runtime.add(model);model.save();return model
    async def start(self):
        self.env=await self.add(Environment('environment',self.clock,self.store));await self.add(Directory('directory',self.clock,self.store))
        for section,books in CATALOG.items():
            copies={}
            for b,title in books:
                for i in range(1,2 if b=='AI001' else 4):copies[f'{b}-C{i:02}']={'book':b,'title':title,'status':'available','reference':b=='RF001'}
            await self.add(Section(section,self.clock,self.store,copies=copies,baseline=self.baseline))
        for hours,workload,skills in [(2,.6,['computing','maths']),(3,.15,['computing','science']),(2,.35,['maths','reference'])]:await self.add_staff(hours,workload,skills,False)
        for n in ['lending_1','lending_2']:await self.add(Lending(n,self.clock,self.store))
        await self.add(Return('returns',self.clock,self.store));await self.settle()
    async def add_staff(self,hours=2,workload=.1,skills=None,record=True):
        self.staff_index+=1;n=f'librarian_{self.staff_index}';await self.add(Librarian(n,self.clock,self.store,hours=hours,workload=workload,skills=skills or list(CATALOG)))
        if record:self.event('join',n)
        return n
    def event(self,kind,detail):
        self.events.append({'hour':self.clock.hour,'kind':kind,'detail':detail})
        if len(self.events)>100:self.events.pop(0)
        self.trace.event('external',sender='environment',sender_role='environment',action=kind,detail=detail)
    async def reader(self,book='AI001',preferred=14,minimum=3,wait=24,start=None,alternatives=True,interactive=False):
        if book not in TITLES:raise ValueError('Unknown book')
        if not 1<=minimum<=preferred<=14 or not 8<=wait<=336:raise ValueError('Invalid loan duration or waiting hours (8–336)')
        self.reader_index+=1;n=f'reader_{self.reader_index:02}';start=self.clock.hour if start is None else start
        alt={'AI001':['AI002','AI003'],'MA001':['MA002']}.get(book,[]) if alternatives else []
        await self.add(Reader(n,self.clock,self.store,need={'book':book,'preferred':preferred,'minimum':minimum,'start':start,'latest':start+wait,'alternatives':alt},baseline=self.baseline,interactive=interactive));self.event('request',n+' '+book);return n
    async def command(self,kind,args=None):
        args=args or {};self.event(kind,str(args))
        if kind=='reader':return await self.reader(**args)
        if kind=='staff':return await self.add_staff()
        if kind=='borrow-decision':
            reader=self.models.get(args['name'])
            availability=getattr(reader,'availability',None)
            action=args.get('action')
            if not availability or args.get('choice')!=availability['id']:
                raise ValueError('That availability response is no longer current')
            if action not in ('accept','alternatives','cancel') or (action=='accept' and not availability['offer']) or (action=='alternatives' and availability['alternatives']):
                raise ValueError('Choose an available request action')
            await self.env.send(reader.name,'inform',reader.thread,{'event':kind,'action':action,'choice':availability['id']})
        elif kind in ('rush','normal'):
            for s in CATALOG:await self.env.send(s,'inform','event',{'event':kind})
            if kind=='rush':
                for _ in range(max(0,min(30,int(args.get('count',5))))):await self.reader(book=self.rng.choice(['AI001','MA001','PY001']),preferred=7,minimum=2,wait=48)
        elif kind=='fail':
            name=args.get('name') or next((n for n,m in self.models.items() if m.role=='librarian' and m.online and m.state=='working'),next((n for n,m in self.models.items() if m.role=='librarian' and m.online),None))
            if not name or name not in self.models or not self.models[name].online or self.models[name].role not in ('librarian','lending','return','directory','section'):
                raise ValueError('Choose an online service agent to disconnect')
            await self.runtime.remove(name);await self.env.send('directory','cancel','event',{'name':name},DIR);self.event('offline',name)
        elif kind in ('delay','extend'):
            name=args.get('name') or next((n for n,m in self.models.items() if m.role=='reader' and m.state=='borrowed'),None)
            if not name or name not in self.models or self.models[name].role!='reader' or self.models[name].state!='borrowed':
                raise ValueError('Choose a reader with a physical loan')
            await self.env.send(name,'inform','event',{'event':kind,'hours':int(args.get('hours',48))})
        elif kind=='demo':
            # Two overlapping requests for the single exact copy; different deadlines.
            await self.reader('AI001',7,3,24,start=self.clock.hour+144,alternatives=False)
            await self.reader('AI001',14,3,24,alternatives=False)
            await self.reader('MA001',4,2,36)
            await self.reader('PY001',3,1,36)
        await self.settle()
    async def settle(self):
        deadline=asyncio.get_running_loop().time()+3
        while True:
            errors=self.runtime.errors()
            if errors:raise RuntimeError('; '.join(errors))
            if self.runtime.settled(self.clock.hour):return
            if asyncio.get_running_loop().time()>=deadline:
                raise RuntimeError(f'{self.transport} endpoints did not settle at simulated hour {self.clock.hour}')
            await asyncio.sleep(min(.005,self.step_delay))
    async def step(self,n=1):
        for _ in range(n):
            await self.settle()
            self.clock.hour+=1
            await self.settle()
            copies=[b for m in self.models.values() if m.role=='section' for b in m.copies.values() if not b['reference'] and b['status']!='damaged']
            self.loan_hours+=sum(b['status']=='on-loan' for b in copies);self.eligible_hours+=len(copies)
            errors=self.runtime.errors()
            if errors:raise RuntimeError('; '.join(errors))
    def snapshot(self):
        agents=[copy.deepcopy(m.snapshot()) for m in self.models.values()];readers=[m for m in agents if m['role']=='reader'];sections=[m for m in agents if m['role']=='section'];staff=[m for m in agents if m['role']=='librarian' and m['online']];fulfilled=[r for r in readers if r['fulfilled_at'] is not None]; waits=[r['fulfilled_at']-r['created'] for r in fulfilled];workloads=[r['workload'] for r in staff];avg=sum(workloads)/len(workloads) if workloads else 0
        conflicts=0
        for s in sections:
            rs=[r for r in s['reservations'].values() if r['status'] in ('reserved','on-loan')]
            conflicts+=sum(a['copy_id']==b['copy_id'] and a['start']<b['end'] and b['start']<a['end'] for i,a in enumerate(rs) for b in rs[i+1:])
        tasks=[t for s in sections for t in s['tasks'].values()]
        recovered=[t for t in tasks if t['attempt']>1 and t['status']=='completed']
        ratio=lambda value,total:round(value/total,1) if total else None
        metrics=dict(book_utilization=ratio(100*self.loan_hours,self.eligible_hours),requests=len(readers),fulfilled=len(fulfilled),unmet=sum(r['state']=='unmet' for r in readers),pending=len(readers)-len(fulfilled)-sum(r['state']=='unmet' for r in readers),fulfillment=ratio(100*len(fulfilled),len(readers)),average_wait=ratio(sum(waits),len(waits)),deadline_satisfaction=ratio(100*sum(r['fulfilled_at']<=r['deadline'] for r in fulfilled),len(readers)),messages=self.trace.message_count,conflicts=conflicts,recoveries=len(recovered),recovery_attempts=sum(max(0,t['attempt']-1) for t in tasks),recovery_latency=ratio(sum(t['completed_at']-t['created'] for t in recovered),len(recovered)),tasks_completed=sum(s['completed_tasks'] for s in sections),task_attempts=sum(t['attempt'] for t in tasks),workload_sd=round((sum((w-avg)**2 for w in workloads)/len(workloads))**.5,3) if workloads else None,active=sum(m['online'] and m['role']!='environment' for m in agents),negotiations=sum(r['total_rounds'] for r in readers),negotiation_attempts=sum(r['attempts'] for r in readers),agreements=sum(len(s['reservations']) for s in sections))
        metrics.update(
            cancelled=sum(r['state']=='cancelled' for r in readers),
            average_service_wait=ratio(sum(r['fulfilled_at']-max(r['created'],r['need']['start']) for r in fulfilled),len(fulfilled)),
            agreement_rate=ratio(100*metrics['agreements'],metrics['negotiation_attempts']),
            recovery_success=ratio(100*len(recovered),sum(t['attempt']>1 for t in tasks)),
            messages_handled=self.trace.transport_counts['handled'],
            message_failures=self.trace.transport_counts['failed'],
        )
        metrics['pending']-=metrics['cancelled']
        self.trace.stream.flush()
        return dict(run_id=self.trace.run_id,event_id=self.trace.event_id,hour=self.clock.hour,seed=self.seed,transport=self.transport,baseline=self.baseline,agents=agents,metrics=metrics,messages=list(self.trace.messages)[-250:],events=self.events[:],catalog=TITLES,errors=self.runtime.errors())
    async def stop(self):
        try:
            for m in self.models.values():m.save()
            snap=self.snapshot()
            (self.root/'summary.json').write_text(json.dumps(snap,indent=2),encoding='utf8')
            return snap
        finally:
            try:await self.runtime.stop()
            finally:self.trace.stream.close()

async def experiment(root,seed=42,baseline=False,transport='local',hours=360,delay=.015):
    sim=Simulation(root,transport,seed,baseline,delay)
    try:
        await sim.start()
        await sim.command('demo');await sim.step(10);await sim.command('rush',{'count':5});await sim.step(8);await sim.command('fail',{'name':'librarian_2'});await sim.step(10);await sim.command('staff');await sim.step(max(0,hours-28));return sim.snapshot()['metrics']
    finally:await sim.stop()

async def compare(root,seeds=3,hours=240):
    rows=[];root=Path(root);root.mkdir(parents=True,exist_ok=True)
    for seed in range(seeds):
        for base in (True,False):
            r=await experiment(root/f'{seed}-{"baseline" if base else "mas"}',seed,base,hours=hours);rows.append({'seed':seed,'mode':'baseline' if base else 'mas',**r})
    with (root/'comparison.csv').open('w',newline='',encoding='utf8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    return rows
