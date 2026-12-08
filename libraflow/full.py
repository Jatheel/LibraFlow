"""LibraFlow v1: autonomous agent models, independent of transport.
Time is measured in simulated hours. One writer per resource; messages only.
"""
import asyncio, json, sqlite3, random, time, uuid
from dataclasses import asdict
from pathlib import Path
from .core import Message

def uid(prefix): return prefix+'-'+uuid.uuid4().hex[:10]
def clamp(v): return max(0,min(1,v))
LOAN='libraflow-loan-v1'; CNP='fipa-contract-net'; DIR='libraflow-directory'; OPS='libraflow-operations'

class Store:
    def __init__(self, root):
        self.root=Path(root); self.root.mkdir(parents=True,exist_ok=True)
    def save(self, name, data):
        with sqlite3.connect(self.root/(name+'.db')) as db:
            db.execute('CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)')
            db.execute('INSERT OR REPLACE INTO state VALUES (1,?)',(json.dumps(data),))

class Clock:
    hour=0

class Model:
    role='agent'
    def __init__(self,name,clock,store):
        self.name=name; self.clock=clock; self.store=store; self.transport=None
        self.online=True; self.state='idle'; self.reason='Initialized'; self.last_heartbeat=-100
    @property
    def now(self): return self.clock.hour
    async def send(self,to,p,thread,content,protocol=OPS):
        await self.transport.send(Message(self.name,to,p,thread,content,protocol))
    async def discover(self, role, thread):
        await self.send('directory','query-ref',thread,{'role':role},DIR)
    async def register(self):
        await self.send('directory','inform','register-'+self.name,{'role':self.role,'event':'register'},DIR)
    async def heartbeat(self):
        if self.role not in ('directory','environment') and self.now-self.last_heartbeat>=4:
            self.last_heartbeat=self.now
            await self.register()
    async def tick(self): await self.heartbeat()
    async def handle(self,m): pass
    def snapshot(self): return dict(name=self.name,role=self.role,state=self.state,reason=self.reason,online=self.online)
    def save(self): self.store.save(self.name,self.snapshot())

class Directory(Model):
    role='directory'
    def __init__(self,*a): super().__init__(*a); self.registry={}
    async def handle(self,m):
        if m.protocol!=DIR:return
        if m.performative=='inform' and m.content.get('event')=='register':
            self.registry[m.sender]={'role':m.content['role'],'last':self.now}
            self.state='monitoring'
        elif m.performative=='query-ref':
            names=sorted(n for n,v in self.registry.items() if v['role']==m.content['role'] and self.now-v['last']<=12)
            await self.send(m.sender,'inform',m.thread,{'role':m.content['role'],'agents':names},DIR)
        elif m.performative=='cancel' and m.sender=='environment':self.registry.pop(m.content['name'],None)
    def snapshot(self):return {**super().snapshot(),'registry':self.registry}

class Reader(Model):
    role='reader'
    def __init__(self,*a,need,baseline=False):
        super().__init__(*a); self.need=need; self.baseline=baseline; self.thread=uid('loan'); self.offers={}; self.sections=[]; self.counters=[]; self.agreement=None; self.rounds=0; self.started=self.now; self.deadline=need['latest']; self.next_action=0; self.extension=False; self.fulfilled_at=None; self.returned_at=None; self.delay=0; self.chosen=None; self.last_request=-100
    def utility(self,o):
        return .45*clamp(o['days']/self.need['preferred'])+.35*(1-clamp((o['start']-self.need['start'])/max(1,self.deadline-self.need['start'])))+.2*o['match']
    async def begin(self):
        self.state='discovering'; self.last_request=self.now; self.next_action=self.now+3; self.offers={}; self.rounds=0; self.thread=uid('loan'); self.chosen=None
        await self.discover('section',self.thread)
    async def request_offers(self):
        self.state='requesting'; self.next_action=self.now+3; self.offers={}
        for s in self.sections:
            await self.send(s,'cfp',self.thread,self.need,LOAN)
    async def choose(self):
        feasible=[(s,o) for s,o in self.offers.items() if o and self.need['minimum']<=o['days']<=self.need['preferred'] and self.need['start']<=o['start']<=self.deadline and o['match']>0]
        if not feasible:
            self.state='waiting'; self.reason='No feasible offer; retry until latest start'; self.next_action=self.now+3;return
        s,o=max(feasible,key=lambda pair:(self.utility(pair[1]),-pair[1]['start'],pair[0]))
        self.chosen=s; self.reason=f'Offer utility {self.utility(o):.3f}'
        if not self.baseline and o['days']<self.need['preferred'] and self.rounds<1:
            self.rounds+=1; self.state='negotiating'; self.next_action=self.now+3
            await self.send(s,'propose',self.thread,{'offer_id':o['offer_id'],'days':(o['days']+self.need['preferred'])//2},LOAN);return
        self.state='accepting'; self.next_action=self.now+3
        await self.send(s,'accept-proposal',self.thread,{'offer_id':o['offer_id']},LOAN)
        for other,offer in self.offers.items():
            if other!=s and offer: await self.send(other,'reject-proposal',self.thread,{'offer_id':offer['offer_id']},LOAN)
    async def handle(self,m):
        c=m.content;p=m.performative
        if m.sender=='environment':
            if c.get('event')=='delay': self.delay=int(c.get('hours',24));self.reason='Simulated late return'
            if c.get('event')=='extend' and self.state=='borrowed' and self.agreement:
                await self.send(self.chosen,'request',self.thread,{'event':'extend','hours':24*3,'copy_id':self.agreement['copy_id']},LOAN)
            return
        if m.thread!=self.thread:return
        if m.protocol==DIR and m.sender=='directory':
            if c['role']=='section' and self.state=='discovering':
                self.sections=c['agents']; await self.request_offers()
                if not self.sections: await self.choose()
            elif c['role']=='lending' and self.state=='checkout':
                self.counters=c['agents']; self.offers={}; self.next_action=self.now+3
                for a in self.counters:await self.send(a,'query-ref',self.thread,{'event':'queue'},OPS)
            elif c['role']=='return' and self.state=='returning':
                if c['agents']:await self.send(c['agents'][0],'request',self.thread,{'event':'return','section':self.chosen,'copy_id':self.agreement['copy_id']},OPS)
            return
        if m.protocol==LOAN:
            if p in ('propose','refuse') and self.state in ('requesting','negotiating'):
                if self.state=='negotiating' and m.sender!=self.chosen:return
                self.offers[m.sender]=c if p=='propose' else None
                if self.state=='negotiating' or len(self.offers)>=len(self.sections):await self.choose()
            elif p=='inform' and c.get('event')=='reserved' and self.state=='accepting' and m.sender==self.chosen:
                self.agreement=c;self.state='reserved';self.reason='Section committed reservation';self.save()
            elif p=='inform' and c.get('event')=='extended' and self.state=='borrowed':self.agreement['end']=c['end'];self.reason='Extension agreed'
            elif p=='refuse' and c.get('event')=='extend':self.reason=c['reason']
            elif p=='inform' and c.get('event')=='ready' and self.state=='reserved' and m.sender==self.chosen:self.agreement['ready']=True
            elif p=='failure' and self.state in ('accepting','reserved','checkout'):
                self.agreement=None;self.state='waiting';self.next_action=self.now+1;self.reason=c.get('reason','Reservation invalidated')
        elif m.protocol==OPS:
            if p=='inform' and c.get('event')=='queue' and self.state=='checkout':
                self.offers[m.sender]=c
                if len(self.offers)>=len(self.counters):await self.checkout()
            elif p=='inform' and c.get('event')=='checked-out' and self.state=='checkout':
                self.state='borrowed'; self.fulfilled_at=self.now;self.reason='Checkout authorized by section';self.save()
            elif p=='failure' and self.state=='checkout':self.state='reserved';self.next_action=self.now+1
            elif p=='inform' and c.get('event')=='returned' and self.state=='returning':self.state='completed';self.returned_at=self.now;self.reason='Loan returned';self.save()
    async def checkout(self):
        if not self.offers:return
        counter=min(self.offers,key=lambda k:(self.offers[k]['queue'],k)); self.offers={};self.next_action=self.now+5
        await self.send(counter,'request',self.thread,{'event':'checkout','section':self.chosen,'copy_id':self.agreement['copy_id']},OPS)
    async def tick(self):
        await super().tick()
        if self.state=='idle':await self.begin()
        elif self.state in ('discovering','requesting','negotiating','accepting','waiting') and self.now>self.deadline:
            self.state='unmet';self.reason='Latest start passed';self.save()
        elif self.state=='requesting' and self.now>=self.next_action:await self.choose()
        elif self.state=='negotiating' and self.now>=self.next_action:await self.choose()
        elif self.state=='accepting' and self.now>=self.next_action:
            self.next_action=self.now+3
            if self.chosen in self.offers and self.offers[self.chosen]:await self.send(self.chosen,'accept-proposal',self.thread,{'offer_id':self.offers[self.chosen]['offer_id']},LOAN)
        elif self.state in ('discovering','waiting') and self.now>=self.next_action:await self.begin()
        elif self.state=='reserved' and self.agreement:
            if self.now>self.deadline:
                await self.send(self.chosen,'cancel',self.thread,{'copy_id':self.agreement['copy_id']},LOAN);self.state='unmet';self.reason='Checkout deadline missed';self.save()
            elif self.now>=self.agreement['start'] and self.agreement.get('ready'):
                self.state='checkout';self.next_action=self.now+5;await self.discover('lending',self.thread)
        elif self.state=='checkout' and self.now>=self.next_action:
            if self.now>self.deadline:
                await self.send(self.chosen,'cancel',self.thread,{'copy_id':self.agreement['copy_id']},LOAN);self.state='unmet';self.reason='Checkout deadline missed'
            elif self.offers:await self.checkout()
            else:self.state='reserved'
        elif self.state=='borrowed' and self.now>=self.agreement['end']+self.delay:
            self.state='returning';self.next_action=self.now+4;await self.discover('return',self.thread)
        elif self.state=='returning' and self.now>=self.next_action:self.next_action=self.now+4;await self.discover('return',self.thread)
    def snapshot(self):return {**super().snapshot(),'need':self.need,'agreement':self.agreement,'fulfilled_at':self.fulfilled_at,'returned_at':self.returned_at,'created':self.started,'deadline':self.deadline,'rounds':self.rounds,'utility':round(self.utility(self.agreement),3) if self.agreement else None}

class Section(Model):
    role='section'
    def __init__(self,*a,copies,baseline=False):
        super().__init__(*a); self.copies=copies;self.baseline=baseline;self.reservations={};self.pending={};self.tasks={};self.demand='normal';self.completed_tasks=0;self.recoveries=0;self.librarians=[]
    def available(self,copy,start,end,exclude=None):
        return not any(t!=exclude and r['copy_id']==copy and r['status'] in ('reserved','on-loan') and start<r['end'] and r['start']<end for t,r in self.reservations.items())
    def find(self,n,limit):
        # Evaluate feasible local alternatives. A section does not inspect other sections.
        # Exact match, locally preferred duration and early service are soft objectives.
        best=None; best_score=-1
        for days in range(min(n['preferred'],limit),n['minimum']-1,-1):
            for copy,b in sorted(self.copies.items()):
                match=1 if b['book']==n['book'] else .65 if b['book'] in n.get('alternatives',[]) else 0
                if not match or b.get('reference') or b['status']=='damaged':continue
                for start in range(max(n['start'],self.now),n['latest']+1):
                    if not self.available(copy,start,start+days*24):continue
                    score=.5*match+.3*clamp(days/min(n['preferred'],limit))+.2*(1-clamp((start-n['start'])/max(1,n['latest']-n['start'])))
                    if score>best_score:
                        best_score=score;best=dict(copy_id=copy,book=b['book'],start=start,end=start+days*24,days=days,match=match,section_utility=round(score,3))
                    break
        if best:best['offer_id']=uid('offer')
        return best
    async def offer(self,m,n,limit):
        o=self.find(n,limit)
        if not o:await self.send(m.sender,'refuse',m.thread,{'reason':'No locally feasible loan'},LOAN);return
        self.pending[m.thread]=(m.sender,n,o,self.now+12)
        await self.send(m.sender,'propose',m.thread,{**o,'reason':'Local demand '+self.demand+'; section utility '+str(o['section_utility'])},LOAN)
    async def handle(self,m):
        p,t,c=m.performative,m.thread,m.content
        if m.sender=='environment':
            if c.get('event')=='rush':self.demand='high';self.reason='Exam demand changed local policy'
            elif c.get('event')=='normal':self.demand='normal'
            return
        if m.protocol==DIR and c.get('role')=='librarian':
            self.librarians=c['agents']; task=self.tasks.get(t)
            if task and task['status']=='discovering':
                task.update(status='bidding',deadline=self.now+3,bids={})
                targets=self.librarians[:1] if self.baseline else self.librarians
                for a in targets:await self.send(a,'cfp',t,{'type':task['type'],'copy_id':task['copy_id'],'section':self.name,'attempt':task['attempt']},CNP)
            return
        if m.protocol==CNP:
            task=self.tasks.get(t)
            if not task or c.get('attempt')!=task['attempt']:return
            if p=='propose' and task['status']=='bidding' and m.sender in self.librarians:task['bids'][m.sender]=c
            elif p=='inform' and task['status']=='assigned' and m.sender==task['winner']:
                task['status']='completed';self.completed_tasks+=1;self.reason='Contract completed by '+m.sender
                r=self.reservations.get(task['loan']); b=self.copies[task['copy_id']]
                if task['type']=='retrieve' and r and r['status']=='reserved':
                    r['ready']=True;await self.send(r['reader'],'inform',task['loan'],{'event':'ready'},LOAN)
                elif task['type']=='shelve' and b['status']=='returned':b['status']='available'
                self.save()
            elif p=='failure' and task['status']=='assigned' and m.sender==task['winner']:task['deadline']=self.now
            return
        if m.protocol==LOAN:
            if p=='cfp':
                if t in self.reservations:return
                if not (1<=c['minimum']<=c['preferred']<=14 and c['start']<=c['latest']):await self.send(m.sender,'refuse',t,{'reason':'Invalid loan parameters'},LOAN);return
                limit=14 if self.baseline or self.demand=='normal' else 5
                n=dict(c)
                if self.baseline:n['minimum']=n['preferred'];n['alternatives']=[]
                await self.offer(m,n,limit)
            elif p in ('propose','accept-proposal','reject-proposal'):
                if t in self.reservations:
                    r=self.reservations[t]
                    if p=='accept-proposal' and r['reader']==m.sender:await self.send(m.sender,'inform',t,{**r,'event':'reserved'},LOAN)
                    return
                item=self.pending.get(t)
                if not item or item[0]!=m.sender or item[2]['offer_id']!=c.get('offer_id') or self.now>item[3]:await self.send(m.sender,'failure',t,{'reason':'Stale offer'},LOAN);return
                reader,n,o,_=item
                if p=='reject-proposal':self.pending.pop(t,None);return
                if p=='propose':
                    # A high-demand 5-day preference is soft: section may concede up to
                    # 7 days after a counteroffer, provided its own ledger permits it.
                    limit=14 if self.demand=='normal' else 7
                    await self.offer(m,n,min(int(c['days']),limit));return
                if self.now>n['latest'] or not self.available(o['copy_id'],o['start'],o['end']) or self.copies[o['copy_id']]['status']=='damaged':await self.send(m.sender,'failure',t,{'reason':'Offer no longer feasible'},LOAN);return
                self.pending.pop(t,None);r={**o,'reader':reader,'status':'reserved','ready':False,'latest':n['latest']};self.reservations[t]=r;self.save()
                await self.send(reader,'inform',t,{**r,'event':'reserved'},LOAN)
            elif p=='cancel' and t in self.reservations and self.reservations[t]['reader']==m.sender and self.reservations[t]['status']=='reserved':self.reservations[t]['status']='cancelled';self.save()
            elif p=='request' and c.get('event')=='extend':
                r=self.reservations.get(t);end=r['end']+c['hours'] if r else 0
                if r and r['reader']==m.sender and r['status']=='on-loan' and end-r['start']<=14*24 and self.available(r['copy_id'],r['start'],end,t):
                    r['end']=end;self.save();await self.send(m.sender,'inform',t,{'event':'extended','end':end},LOAN)
                else:await self.send(m.sender,'refuse',t,{'event':'extend','reason':'Extension would violate policy or another reservation'},LOAN)
            return
        if m.protocol==OPS and p=='request':
            r=self.reservations.get(t);event=c.get('event');reader=c.get('reader')
            if event=='authorize-checkout':
                if r and r['reader']==reader and r['copy_id']==c.get('copy_id') and r['status']=='on-loan':ok=True
                else:
                    ok=bool(r and r['reader']==reader and r['copy_id']==c.get('copy_id') and r['status']=='reserved' and r['ready'] and self.now>=r['start'] and self.now<=r['latest'] and self.copies[r['copy_id']]['status']=='available')
                    if ok:r['status']='on-loan';self.copies[r['copy_id']]['status']='on-loan';self.save()
                await self.send(m.sender,'inform' if ok else 'failure',t,{'event':'checkout-authorized','reader':reader,'ok':ok},OPS)
            elif event=='register-return':
                ok=bool(r and r['reader']==reader and r['copy_id']==c.get('copy_id') and r['status'] in ('on-loan','returned'))
                if ok and r['status']=='on-loan':
                    r['status']='returned';self.copies[r['copy_id']]['status']='returned';self.save();await self.new_task(t,r,'shelve')
                await self.send(m.sender,'inform' if ok else 'failure',t,{'event':'return-registered','reader':reader,'ok':ok},OPS)
    async def new_task(self,loan,r,kind):
        t=uid('task');self.tasks[t]=dict(type=kind,copy_id=r['copy_id'],loan=loan,status='discovering',attempt=1,deadline=self.now+3,bids={});await self.discover('librarian',t)
    async def tick(self):
        await super().tick()
        for t,r in list(self.reservations.items()):
            if r['status']=='reserved':
                if self.now>r['latest']:
                    r['status']='expired';await self.send(r['reader'],'failure',t,{'reason':'Reservation expired'},LOAN);continue
                # If preceding physical loan overruns, invalidate impacted reservation; reader retries.
                if self.now>=r['start']+2 and self.copies[r['copy_id']]['status']=='on-loan':
                    r['status']='cancelled';await self.send(r['reader'],'failure',t,{'reason':'Previous copy not returned'},LOAN);continue
                if self.now>=r['start'] and not r['ready'] and self.copies[r['copy_id']]['status']=='available' and not any(x['loan']==t and x['type']=='retrieve' and x['status']!='completed' for x in self.tasks.values()):await self.new_task(t,r,'retrieve')
        for t,task in list(self.tasks.items()):
            if self.now<task['deadline']:continue
            if task['status']=='bidding' and task['bids']:
                winner=min(task['bids'],key=lambda n:(task['bids'][n]['cost'],n));task.update(status='assigned',winner=winner,deadline=self.now+max(5,task['bids'][winner]['hours']+3))
                for a in task['bids']:await self.send(a,'accept-proposal' if a==winner else 'reject-proposal',t,{'copy_id':task['copy_id'],'type':task['type'],'attempt':task['attempt']},CNP)
            elif task['status'] in ('bidding','assigned','discovering'):
                if task['status']=='assigned':
                    await self.send(task['winner'],'cancel',t,{'attempt':task['attempt']},CNP);self.recoveries+=1
                if self.baseline or task['attempt']>=4:task['status']='failed';continue
                task.update(status='discovering',attempt=task['attempt']+1,deadline=self.now+3,bids={});await self.discover('librarian',t)
        for t,item in list(self.pending.items()):
            if self.now>item[3]:self.pending.pop(t,None)
    def snapshot(self):return {**super().snapshot(),'copies':self.copies,'reservations':self.reservations,'tasks':self.tasks,'demand':self.demand,'completed_tasks':self.completed_tasks,'recoveries':self.recoveries}

class Librarian(Model):
    role='librarian'
    def __init__(self,*a,hours,workload,skills):super().__init__(*a);self.hours=hours;self.workload=workload;self.skills=skills;self.offers={};self.jobs={};self.completed=0
    async def handle(self,m):
        if m.protocol!=CNP:return
        c,t,p=m.content,m.thread,m.performative; key=(t,c['attempt'])
        if p=='cfp':
            if self.jobs or self.offers or self.workload>=.9:
                await self.send(m.sender,'refuse',t,{'attempt':c['attempt'],'reason':'No capacity'},CNP);return
            penalty=0 if c['section'] in self.skills else .5
            cost=.5*clamp(self.hours/6)+.3*self.workload+.2*penalty
            self.offers[key]=(m.sender,self.now+5)
            await self.send(m.sender,'propose',t,{'cost':round(cost,3),'hours':self.hours,'attempt':c['attempt']},CNP)
        elif p=='accept-proposal' and key in self.offers and not self.jobs:
            self.offers.pop(key);self.jobs[key]=(m.sender,self.now+self.hours,c);self.state='working';self.reason='Accepted task '+t
        elif p in ('reject-proposal','cancel'):self.offers.pop(key,None);self.jobs.pop(key,None);self.state='working' if self.jobs else 'idle'
    async def tick(self):
        await super().tick()
        for k,v in list(self.offers.items()):
            if self.now>v[1]:self.offers.pop(k,None)
        for k,(sender,end,c) in list(self.jobs.items()):
            if self.now>=end:
                self.jobs.pop(k);self.completed+=1;self.state='idle';await self.send(sender,'inform',k[0],{'event':'completed','attempt':k[1],'copy_id':c['copy_id']},CNP);self.save()
    def snapshot(self):return {**super().snapshot(),'workload':min(1,self.workload+(.2 if self.jobs else 0)),'completed':self.completed,'jobs':[k[0] for k in self.jobs],'skills':self.skills}

class Lending(Model):
    role='lending'
    def __init__(self,*a):super().__init__(*a);self.queue={};self.completed=0
    async def handle(self,m):
        c=m.content;t=m.thread
        if m.performative=='query-ref':await self.send(m.sender,'inform',t,{'event':'queue','queue':len(self.queue)},OPS)
        elif m.performative=='request' and c.get('event')=='checkout':
            self.queue[t]=(m.sender,c['section'],self.now+4);self.state='working';await self.send(c['section'],'request',t,{'event':'authorize-checkout','reader':m.sender,'copy_id':c['copy_id']},OPS)
        elif c.get('event')=='checkout-authorized' and t in self.queue:
            r,s,_=self.queue[t]
            if m.sender!=s:return
            self.queue.pop(t);self.completed+=int(c['ok']);await self.send(r,'inform' if c['ok'] else 'failure',t,{'event':'checked-out','ok':c['ok']},OPS);self.state='idle' if not self.queue else 'working';self.save()
    async def tick(self):
        await super().tick()
        for t,(r,s,deadline) in list(self.queue.items()):
            if self.now>=deadline:self.queue.pop(t);await self.send(r,'failure',t,{'reason':'Checkout timeout'},OPS)
    def snapshot(self):return {**super().snapshot(),'queue':len(self.queue),'completed':self.completed}

class Return(Model):
    role='return'
    def __init__(self,*a):super().__init__(*a);self.queue={};self.completed=0
    async def handle(self,m):
        c=m.content;t=m.thread
        if m.performative=='request' and c.get('event')=='return':
            self.queue[t]=(m.sender,c['section'],self.now+4);await self.send(c['section'],'request',t,{'event':'register-return','reader':m.sender,'copy_id':c['copy_id']},OPS)
        elif c.get('event')=='return-registered' and t in self.queue:
            r,s,_=self.queue[t]
            if m.sender!=s:return
            self.queue.pop(t);self.completed+=int(c['ok']);await self.send(r,'inform' if c['ok'] else 'failure',t,{'event':'returned','ok':c['ok']},OPS);self.save()
    async def tick(self):
        await super().tick()
        for t,(r,s,deadline) in list(self.queue.items()):
            if self.now>=deadline:self.queue.pop(t);await self.send(r,'failure',t,{'reason':'Return timeout'},OPS)
    def snapshot(self):return {**super().snapshot(),'queue':len(self.queue),'completed':self.completed}
