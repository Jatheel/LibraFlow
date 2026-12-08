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
CHECKOUT_ALLOWANCE=12  # Simulated hours for retrieval and desk processing.
FUTURE_CHECKOUT_ALLOWANCE=24  # Also allow time to return and reshelve the copy.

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
        event='register' if self.last_heartbeat<0 else 'heartbeat'
        await self.send('directory','inform','register-'+self.name,{'role':self.role,'event':event},DIR)
    async def heartbeat(self):
        if self.role not in ('directory','environment') and self.now-self.last_heartbeat>=4:
            await self.register()
            self.last_heartbeat=self.now
    async def tick(self): await self.heartbeat()
    async def handle(self,m): pass
    def observe(self,action,thread,**evidence):
        runtime=getattr(self.transport,'runtime',self.transport)
        if hasattr(runtime,'trace'):
            runtime.trace.event('decision',sender=self.name,sender_role=self.role,
                                action=action,thread=thread,**evidence)
    def snapshot(self): return dict(name=self.name,role=self.role,state=self.state,reason=self.reason,online=self.online)
    def save(self): self.store.save(self.name,self.snapshot())

class Directory(Model):
    role='directory'
    def __init__(self,*a): super().__init__(*a); self.registry={}
    async def handle(self,m):
        if m.protocol!=DIR:return
        if m.performative=='inform' and m.content.get('event') in ('register','heartbeat'):
            self.registry[m.sender]={'role':m.content['role'],'last':self.now}
            self.state='monitoring'
        elif m.performative=='query-ref':
            names=sorted(n for n,v in self.registry.items() if v['role']==m.content['role'] and self.now-v['last']<=12)
            await self.send(m.sender,'inform',m.thread,{'role':m.content['role'],'agents':names},DIR)
        elif m.performative=='cancel' and m.sender=='environment':self.registry.pop(m.content['name'],None)
    def snapshot(self):return {**super().snapshot(),'registry':self.registry}

class Reader(Model):
    role='reader'
    def __init__(self,*a,need,baseline=False,interactive=False):
        super().__init__(*a); self.need=need; self.baseline=baseline; self.thread=uid('loan'); self.offers={}; self.sections=[]; self.counters=[]; self.agreement=None; self.rounds=0; self.started=self.now; self.deadline=need['latest']; self.next_action=0; self.extension=False; self.fulfilled_at=None; self.returned_at=None; self.delay=0; self.chosen=None; self.last_request=-100
        self.counter=None;self.return_desk=None;self.operation=None;self.total_rounds=0;self.attempts=0
        self.interactive=interactive
        self.search_alternatives=False
        self.amendment=None
        self.availability=None
    def utility(self,o):
        return .45*clamp(o['days']/self.need['preferred'])+.35*(1-clamp((o['start']-self.need['start'])/max(1,self.deadline-self.need['start'])))+.2*o['match']
    async def begin(self):
        self.attempts+=1
        self.state='discovering'; self.last_request=self.now; self.next_action=self.now+3; self.offers={}; self.rounds=0; self.thread=uid('loan'); self.chosen=None
        await self.discover('section',self.thread)
    async def request_offers(self):
        self.state='requesting'; self.next_action=self.now+3; self.offers={}
        need=self.need
        if self.interactive:
            need={**need,'interactive':True,'alternatives_only':self.search_alternatives}
            if not self.search_alternatives:need['alternatives']=[]
        for s in self.sections:
            await self.send(s,'cfp',self.thread,need,LOAN)
    async def choose(self):
        if self.interactive:
            await self.choose_availability()
            return
        feasible=[(s,o) for s,o in self.offers.items() if o and self.need['minimum']<=o['days']<=self.need['preferred'] and self.need['start']<=o['start']<=self.deadline and self.now<o['end'] and o['match']>0]
        scores=[dict(section=s,**o,utility=round(self.utility(o),3)) for s,o in feasible]
        evidence=dict(need=self.need,candidates=scores,rejected=sorted(set(self.offers)-{s for s,_ in feasible}),
                      weights={'duration':.45,'wait':.35,'match':.2})
        if not feasible:
            self.observe('wait for feasible offer',self.thread,**evidence,reason='No offer satisfies duration, timing and match bounds')
            self.state='waiting'; self.reason='No feasible offer; retry until latest start'; self.next_action=self.now+3;return
        s,o=max(feasible,key=lambda pair:(self.utility(pair[1]),-pair[1]['start'],pair[0]))
        self.chosen=s; self.reason=f'Offer utility {self.utility(o):.3f}'
        if not self.baseline and o['days']<self.need['preferred'] and self.rounds<1:
            days=(o['days']+self.need['preferred'])//2
            self.observe('counteroffer',self.thread,**evidence,selected=s,days=days,reason='Ask for a duration closer to the reader preference')
            self.rounds+=1; self.total_rounds+=1;self.state='negotiating'; self.next_action=self.now+3
            await self.send(s,'propose',self.thread,{'offer_id':o['offer_id'],'days':days},LOAN);return
        self.observe('accept offer',self.thread,**evidence,selected=s,reason='Highest feasible reader utility')
        await self.accept_offer(s,o)
    async def accept_offer(self,section,offer):
        self.state='accepting'; self.next_action=self.now+3
        await self.send(section,'accept-proposal',self.thread,{'offer_id':offer['offer_id']},LOAN)
        for other,offer in self.offers.items():
            if other!=section and offer: await self.send(other,'reject-proposal',self.thread,{'offer_id':offer['offer_id']},LOAN)
    async def choose_availability(self):
        offers=[(section,offer) for section,offer in self.offers.items() if offer]
        section,offer=min(offers,key=lambda pair:(pair[1]['start'],-pair[1]['days'],pair[0]),default=(None,None))
        if (offer and not self.baseline and not offer['future'] and offer['days']<self.need['preferred']
                and self.rounds==0):
            days=(offer['days']+self.need['preferred'])//2
            if days>offer['days']:
                self.chosen=section
                self.rounds+=1;self.total_rounds+=1;self.state='negotiating';self.next_action=self.now+3
                self.observe('counteroffer',self.thread,selected=section,days=days,reason='Ask for a longer loan before presenting the offer')
                await self.send(section,'propose',self.thread,{'offer_id':offer['offer_id'],'days':days},LOAN)
                return
        self.chosen=section
        self.availability=dict(id=uid('choice'),offer=offer,section=section,alternatives=self.search_alternatives,
                               notice=self.amendment)
        self.amendment=None
        self.state='awaiting-approval'
        self.reason='Waiting for your decision' if offer else 'No feasible availability date is known'
        self.observe('await user decision',self.thread,selected=offer,reason=self.reason)
        self.save()
    async def decide_availability(self,c):
        if self.state!='awaiting-approval' or c.get('choice')!=self.availability['id']:return
        action=c['action'];offer=self.availability['offer']
        if action=='accept' and offer:
            self.availability=None
            self.observe('accept offer',self.thread,selected=self.chosen,reason='Reader received user approval for these terms')
            await self.accept_offer(self.chosen,offer)
        elif action=='cancel' or (action=='alternatives' and not self.search_alternatives):
            for section,proposal in self.offers.items():
                if proposal:await self.send(section,'reject-proposal',self.thread,{'offer_id':proposal['offer_id']},LOAN)
            self.availability=None
            if action=='cancel':
                self.state='cancelled';self.reason='Request cancelled';self.save()
            else:
                self.search_alternatives=True
                await self.begin()
    async def handle(self,m):
        c=m.content;p=m.performative
        if m.sender=='environment':
            if c.get('event')=='borrow-decision' and self.interactive and m.thread==self.thread:
                await self.decide_availability(c)
            if c.get('event')=='delay': self.delay=int(c.get('hours',24));self.reason='Simulated late return'
            if c.get('event')=='extend' and self.state=='borrowed' and self.agreement:
                await self.send(self.chosen,'request',self.thread,{'event':'extend','hours':24*3,'copy_id':self.agreement['copy_id'],'operation':m.message_id},LOAN)
            return
        if m.thread!=self.thread:return
        if m.protocol==DIR and m.sender=='directory' and p=='inform':
            if c['role']=='section' and self.state=='discovering':
                self.sections=c['agents']; await self.request_offers()
                if not self.sections: await self.choose()
            elif c['role']=='lending' and self.state=='checkout':
                self.counters=c['agents']; self.offers={}; self.next_action=self.now+3
                for a in self.counters:await self.send(a,'query-ref',self.thread,{'event':'queue'},OPS)
            elif c['role']=='return' and self.state=='returning':
                if c['agents']:
                    self.return_desk=c['agents'][0];self.operation=uid('return')
                    await self.send(self.return_desk,'request',self.thread,{'event':'return','section':self.chosen,'copy_id':self.agreement['copy_id'],'operation':self.operation},OPS)
            return
        if m.protocol==LOAN:
            if p in ('propose','refuse') and self.state in ('requesting','negotiating'):
                if m.sender not in self.sections:return
                if self.state=='negotiating' and m.sender!=self.chosen:return
                if not (self.interactive and self.state=='negotiating' and p=='refuse'):
                    self.offers[m.sender]=c if p=='propose' else None
                if self.state=='negotiating' or len(self.offers)>=len(self.sections):await self.choose()
            elif p=='inform' and c.get('event')=='reserved' and self.state=='accepting' and m.sender==self.chosen and c.get('offer_id')==self.offers[self.chosen]['offer_id']:
                self.agreement=c;self.state='reserved';self.reason='Section committed reservation'
                if self.interactive:self.deadline=c['latest']
                self.save()
            elif p=='inform' and c.get('event')=='extended' and self.state=='borrowed' and m.sender==self.chosen:self.agreement['end']=c['end'];self.reason='Extension agreed'
            elif p=='refuse' and c.get('event')=='extend' and m.sender==self.chosen:self.reason=c['reason']
            elif p=='inform' and c.get('event')=='ready' and self.state=='reserved' and m.sender==self.chosen:self.agreement['ready']=True
            elif p=='failure' and self.state in ('accepting','reserved','checkout') and m.sender==self.chosen:
                self.agreement=None;self.state='waiting';self.next_action=self.now+1;self.reason=c.get('reason','Reservation invalidated')
                if self.interactive:
                    self.amendment=self.reason
                    await self.begin()
        elif m.protocol==OPS:
            if p=='inform' and c.get('event')=='queue' and self.state=='checkout' and self.counter is None and m.sender in self.counters:
                self.offers[m.sender]=c
                if len(self.offers)>=len(self.counters):await self.checkout()
            elif self.state=='checkout' and m.sender==self.counter and c.get('operation')==self.operation:
                if p=='inform' and c.get('event')=='checked-out':
                    self.confirm_checkout(c)
                elif p=='failure':self.next_action=self.now
            elif self.state=='checkout' and m.sender==self.chosen and p=='inform' and c.get('event')=='checkout-status' and c.get('operation')==self.operation:
                if c['status']=='on-loan':self.confirm_checkout(c)
                else:self.state='reserved';self.next_action=self.now+1
            elif p=='inform' and c.get('event')=='returned' and self.state=='returning' and m.sender==self.return_desk and c.get('operation')==self.operation:
                self.state='completed';self.returned_at=self.now;self.reason='Loan returned';self.save()
    def confirm_checkout(self,c):
        self.state='borrowed';self.fulfilled_at=c['checkout_at'];self.agreement['end']=c['end']
        self.agreement['checkout_at']=self.fulfilled_at
        self.reason='Checkout authorized by section';self.save()
    async def checkout(self):
        if not self.offers:return
        self.counter=min(self.offers,key=lambda k:(self.offers[k]['queue'],k));self.operation=uid('checkout');self.offers={};self.next_action=self.now+5
        await self.send(self.counter,'request',self.thread,{'event':'checkout','section':self.chosen,'copy_id':self.agreement['copy_id'],'operation':self.operation},OPS)
    async def tick(self):
        await super().tick()
        if self.state=='idle':await self.begin()
        elif not self.interactive and self.state in ('discovering','requesting','negotiating','accepting','waiting') and self.now>self.deadline:
            self.state='unmet';self.reason='Latest start passed';self.save()
        elif self.state=='requesting' and self.now>=self.next_action:await self.choose()
        elif self.state=='negotiating' and self.now>=self.next_action:await self.choose()
        elif self.state=='accepting' and self.now>=self.next_action:
            self.next_action=self.now+3
            if self.chosen in self.offers and self.offers[self.chosen]:
                if self.interactive and self.now>self.offers[self.chosen]['latest']:
                    self.amendment='The section could not confirm your offer.'
                    await self.begin()
                else:await self.send(self.chosen,'accept-proposal',self.thread,{'offer_id':self.offers[self.chosen]['offer_id']},LOAN)
        elif self.interactive and self.state=='discovering' and self.now>=self.next_action:await self.choose()
        elif self.state in ('discovering','waiting') and self.now>=self.next_action:await self.begin()
        elif self.state=='reserved' and self.agreement:
            if self.now>self.deadline:
                await self.send(self.chosen,'cancel',self.thread,{'copy_id':self.agreement['copy_id']},LOAN);self.state='unmet';self.reason='Checkout deadline missed';self.save()
            elif self.now>=self.agreement['end']:
                self.agreement=None;self.state='waiting';self.next_action=self.now+1
                self.reason='Reserved interval ended; seek another feasible interval'
            elif self.now>=self.agreement['start'] and self.agreement.get('ready'):
                self.state='checkout';self.counter=None;self.counters=[];self.offers={};self.next_action=self.now+5;await self.discover('lending',self.thread)
        elif self.state=='checkout' and self.now>=self.next_action:
            if self.counter and self.now<=self.deadline+12:
                self.next_action=self.now+3
                await self.send(self.chosen,'query-ref',self.thread,{'event':'checkout-status','operation':self.operation},OPS)
            elif self.now>self.deadline:
                await self.send(self.chosen,'cancel',self.thread,{'copy_id':self.agreement['copy_id']},LOAN);self.state='unmet';self.reason='Checkout deadline missed'
            elif self.offers:await self.checkout()
            else:self.state='reserved'
        elif self.state=='borrowed' and self.now>=self.agreement['end']+self.delay:
            self.state='returning';self.next_action=self.now+4;await self.discover('return',self.thread)
        elif self.state=='returning' and self.now>=self.next_action:self.next_action=self.now+4;await self.discover('return',self.thread)
    def snapshot(self):return {**super().snapshot(),'need':self.need,'agreement':self.agreement,'thread':self.thread,'fulfilled_at':self.fulfilled_at,'returned_at':self.returned_at,'created':self.started,'deadline':self.deadline,'rounds':self.rounds,'total_rounds':self.total_rounds,'attempts':self.attempts,'utility':round(self.utility(self.agreement),3) if self.agreement else None,'availability':self.availability}

class Section(Model):
    role='section'
    def __init__(self,*a,copies,baseline=False):
        super().__init__(*a); self.copies=copies;self.baseline=baseline;self.reservations={};self.pending={};self.tasks={};self.demand='normal';self.completed_tasks=0;self.recoveries=0;self.librarians=[]
    def available(self,copy,start,end,exclude=None):
        return not any(t!=exclude and r['copy_id']==copy and r['status'] in ('reserved','on-loan') and start<r['end'] and r['start']<end for t,r in self.reservations.items())
    def overdue_copies(self):
        return {r['copy_id'] for r in self.reservations.values() if r['status']=='on-loan' and self.now>=r['end']}
    def next_slot(self,copy,start,hours):
        book=self.copies[copy]
        if book['reference'] or book['status'] not in ('available','on-loan'):return None
        claims=[r for r in self.reservations.values() if r['copy_id']==copy and r['status'] in ('reserved','on-loan')]
        loans=[r for r in claims if r['status']=='on-loan']
        if any(r['end']<=self.now for r in loans) or (book['status']=='on-loan' and not loans):return None
        # Walk the ledger boundaries. A known due hour is a forecast until the copy returns.
        start=max(start,self.now,max((r['end'] for r in loans),default=self.now))
        for r in sorted(claims,key=lambda r:r['start']):
            if start+hours<=r['start']:break
            start=max(start,r['end'])
        return start
    def availability_offer(self,n,limit):
        immediate_hours=min(CHECKOUT_ALLOWANCE,n['latest']-n['start'])
        best=None
        for copy,book in sorted(self.copies.items()):
            exact=book['book']==n['book']
            if (n['alternatives_only'] and book['book'] not in n['alternatives']) or (not n['alternatives_only'] and not exact):continue
            for days in range(min(n['preferred'],limit),n['minimum']-1,-1):
                checkout_hours=immediate_hours
                start=self.next_slot(copy,n['start'],days*24+checkout_hours)
                if start is None:break
                if start>self.now:
                    checkout_hours=FUTURE_CHECKOUT_ALLOWANCE
                    start=self.next_slot(copy,start,days*24+checkout_hours)
                if best is None or (start,-days)<(best['start'],-best['days']):
                    best=dict(copy_id=copy,book=book['book'],start=start,end=start+days*24+checkout_hours,days=days,
                              match=1 if exact else .65,latest=start+checkout_hours,future=start>self.now)
        if best:best['offer_id']=uid('offer')
        return best
    def find(self,n,limit):
        # Evaluate feasible local alternatives. A section does not inspect other sections.
        # Exact match, locally preferred duration and early service are soft objectives.
        best=None; best_score=-1; candidates=[]; rejected={'reference or damaged':0,'overlapping interval':0,'physical loan overdue':0}
        overdue=self.overdue_copies()
        for days in range(min(n['preferred'],limit),n['minimum']-1,-1):
            for copy,b in sorted(self.copies.items()):
                match=1 if b['book']==n['book'] else .65 if b['book'] in n.get('alternatives',[]) else 0
                if not match:continue
                if b.get('reference') or b['status']=='damaged':
                    rejected['reference or damaged']+=1;continue
                if copy in overdue:
                    rejected['physical loan overdue']+=1;continue
                for start in range(max(n['start'],self.now),n['latest']+1):
                    if not self.available(copy,start,start+days*24):
                        rejected['overlapping interval']+=1;continue
                    score=.5*match+.3*clamp(days/min(n['preferred'],limit))+.2*(1-clamp((start-n['start'])/max(1,n['latest']-n['start'])))
                    candidate=dict(copy_id=copy,book=b['book'],start=start,end=start+days*24,days=days,match=match,section_utility=round(score,3))
                    candidates.append(candidate)
                    if score>best_score:best_score=score;best=candidate.copy()
                    break
        if best:best['offer_id']=uid('offer')
        return best,sorted(candidates,key=lambda o:-o['section_utility'])[:5],rejected
    async def offer(self,m,n,limit):
        if n.get('interactive'):
            o=self.availability_offer(n,limit)
            self.observe('propose availability' if o else 'refuse availability',m.thread,
                         need=n,limit=limit,selected=o,reason='Earliest feasible slot in the local copy ledger' if o else 'No feasible local availability date is known')
            if o:self.pending[m.thread]=(m.sender,n,o,self.now+12)
            await self.send(m.sender,'propose' if o else 'refuse',m.thread,
                            {'event':'availability',**(o or {'reason':'No feasible local availability date is known'})},LOAN)
            return
        o,candidates,rejected=self.find(n,limit)
        self.observe('propose loan' if o else 'refuse loan',m.thread,need=n,demand=self.demand,limit=limit,
                     candidates=candidates,rejected=rejected,selected=o,
                     weights={'match':.5,'duration':.3,'wait':.2},
                     reason='Highest feasible section utility' if o else 'No copy and interval satisfy the local ledger and duration bounds')
        if not o:await self.send(m.sender,'refuse',m.thread,{'reason':'No locally feasible loan'},LOAN);return
        self.pending[m.thread]=(m.sender,n,o,self.now+12)
        await self.send(m.sender,'propose',m.thread,{**o,'reason':'Local demand '+self.demand+'; section utility '+str(o['section_utility'])},LOAN)
    async def handle(self,m):
        p,t,c=m.performative,m.thread,m.content
        if m.sender=='environment':
            if c.get('event')=='rush':self.demand='high';self.reason='Exam demand changed local policy'
            elif c.get('event')=='normal':self.demand='normal'
            return
        if m.protocol==DIR and m.sender=='directory' and p=='inform' and c.get('role')=='librarian':
            task_id, _, attempt=t.partition(':')
            task=self.tasks.get(task_id)
            if task and str(task['attempt'])==attempt and task['status']=='discovering':
                self.librarians=c['agents']
                targets=self.librarians[:1] if self.baseline else self.librarians
                task.update(status='bidding',deadline=self.now+3,bids={},targets=targets)
                for a in targets:await self.send(a,'cfp',task_id,{'type':task['type'],'copy_id':task['copy_id'],'section':self.name,'attempt':task['attempt']},CNP)
            return
        if m.protocol==CNP:
            task=self.tasks.get(t)
            if not task or c.get('attempt')!=task['attempt']:return
            if p=='propose' and task['status']=='bidding' and m.sender in task['targets']:task['bids'][m.sender]=c
            elif (p=='inform' and c.get('event')=='completed' and c.get('copy_id')==task['copy_id']
                  and task['status']=='assigned' and m.sender==task['winner'] and self.now<=task['deadline']
                  and self.now<=task['expires'] and (task['type']=='shelve' or self.reservations[task['loan']]['status']=='reserved')):
                task['status']='completed';self.completed_tasks+=1;self.reason='Contract completed by '+m.sender
                task['completed_at']=self.now
                if task['attempt']>1:self.recoveries+=1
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
                    if p=='accept-proposal' and r['reader']==m.sender and r['offer_id']==c.get('offer_id'):
                        if r['status']=='reserved' and self.now<=r['latest'] and self.now<r['end']:
                            await self.send(m.sender,'inform',t,{**r,'event':'reserved'},LOAN)
                        else:
                            await self.send(m.sender,'failure',t,{'reason':'Reservation no longer active'},LOAN)
                    return
                item=self.pending.get(t)
                if not item or item[0]!=m.sender or item[2]['offer_id']!=c.get('offer_id') or self.now>item[3]:await self.send(m.sender,'failure',t,{'reason':'Stale offer'},LOAN);return
                reader,n,o,_=item
                if p=='reject-proposal':self.pending.pop(t,None);return
                if p=='propose':
                    # A high-demand 5-day preference is soft: section may concede up to
                    # 7 days after a counteroffer, provided its own ledger permits it.
                    limit=14 if self.demand=='normal' else 7
                    if n.get('interactive'):n={**n,'negotiated':True}
                    await self.offer(m,n,min(int(c['days']),limit));return
                if n.get('interactive'):
                    limit=14 if self.baseline or self.demand=='normal' else (7 if n.get('negotiated') else 5)
                    start=max(o['start'],self.now)
                    valid=(self.now<=o['latest'] and o['days']<=limit
                           and self.next_slot(o['copy_id'],start,o['end']-start)==start)
                else:
                    valid=(self.now<=n['latest'] and self.now<o['end'] and self.available(o['copy_id'],o['start'],o['end'])
                           and self.copies[o['copy_id']]['status']!='damaged' and o['copy_id'] not in self.overdue_copies())
                if not valid:await self.send(m.sender,'failure',t,{'reason':'Availability changed before confirmation'},LOAN);return
                self.pending.pop(t,None);r={**o,'reader':reader,'status':'reserved','ready':False,'latest':o.get('latest',n['latest'])};self.reservations[t]=r;self.save()
                await self.send(reader,'inform',t,{**r,'event':'reserved'},LOAN)
            elif p=='cancel' and t in self.reservations and self.reservations[t]['reader']==m.sender and self.reservations[t]['status']=='reserved':self.reservations[t]['status']='cancelled';self.save()
            elif p=='request' and c.get('event')=='extend':
                r=self.reservations.get(t);end=r['end']+c['hours'] if r else 0
                if r and r['reader']==m.sender and r['status']=='on-loan' and c.get('operation') in r.get('extensions',[]):
                    await self.send(m.sender,'inform',t,{'event':'extended','end':r['end']},LOAN);return
                if r and r['reader']==m.sender and r['copy_id']==c.get('copy_id') and r['status']=='on-loan' and c['hours']>0 and end-r['start']<=14*24 and self.available(r['copy_id'],r['start'],end,t):
                    r['end']=end
                    if c.get('operation'):r.setdefault('extensions',[]).append(c['operation'])
                    self.save();await self.send(m.sender,'inform',t,{'event':'extended','end':end},LOAN)
                else:await self.send(m.sender,'refuse',t,{'event':'extend','reason':'Extension would violate policy or another reservation'},LOAN)
            return
        if m.protocol==OPS and p=='query-ref' and c.get('event')=='checkout-status':
            r=self.reservations.get(t)
            if r and r['reader']==m.sender:
                await self.send(m.sender,'inform',t,{'event':'checkout-status','status':r['status'],'checkout_at':r.get('checkout_at'),'end':r['end'],'operation':c.get('operation')},OPS)
        if m.protocol==OPS and p=='request':
            r=self.reservations.get(t);event=c.get('event');reader=c.get('reader')
            if event=='authorize-checkout' and m.sender in ('lending_1','lending_2'):
                duplicate=bool(r and r['reader']==reader and r['copy_id']==c.get('copy_id') and r['status']=='on-loan')
                if duplicate:ok=True
                else:
                    ok=bool(r and r['reader']==reader and r['copy_id']==c.get('copy_id') and r['status']=='reserved' and r['ready'] and r['start']<=self.now<r['end'] and self.now<=r['latest'] and self.copies[r['copy_id']]['status']=='available')
                    if ok:
                        r.update(status='on-loan',checkout_at=self.now)
                        if 'future' in r:r['end']=self.now+r['days']*24
                        self.copies[r['copy_id']]['status']='on-loan';self.save()
                await self.send(m.sender,'inform' if ok else 'failure',t,{'event':'checkout-authorized','reader':reader,'ok':ok,'duplicate':duplicate,'checkout_at':r['checkout_at'] if ok else None,'end':r['end'] if ok else None,'operation':c.get('operation')},OPS)
            elif event=='register-return' and m.sender=='returns':
                ok=bool(r and r['reader']==reader and r['copy_id']==c.get('copy_id') and r['status'] in ('on-loan','returned'))
                duplicate=ok and r['status']=='returned'
                if ok and r['status']=='on-loan':
                    r['status']='returned';self.copies[r['copy_id']]['status']='returned';self.save();await self.new_task(t,r,'shelve')
                await self.send(m.sender,'inform' if ok else 'failure',t,{'event':'return-registered','reader':reader,'ok':ok,'duplicate':duplicate,'operation':c.get('operation')},OPS)
    async def new_task(self,loan,r,kind):
        t=uid('task')
        expires=min(r['latest'],r['end']-1) if kind=='retrieve' else self.now+168
        task=dict(type=kind,copy_id=r['copy_id'],loan=loan,attempt=0,created=self.now,expires=expires,bids={})
        self.tasks[t]=task
        await self.start_attempt(t,task)
    async def start_attempt(self,t,task):
        task.update(status='discovering',attempt=task['attempt']+1,deadline=self.now+3,bids={},winner=None)
        await self.discover('librarian',f"{t}:{task['attempt']}")
    async def stop_task(self,t,task,status):
        if task['status']=='assigned':
            await self.send(task['winner'],'cancel',t,{'attempt':task['attempt']},CNP)
        task['status']=status
        self.observe(status,t,attempt=task['attempt'],loan=task['loan'],reason='Task attempt ended without completion')
        self.save()
    async def tick(self):
        await super().tick()
        for t,r in list(self.reservations.items()):
            if r['status']=='reserved':
                if self.now>r['latest'] or self.now>=r['end']:
                    r['status']='expired';await self.send(r['reader'],'failure',t,{'reason':'Reservation expired'},LOAN);continue
                # If preceding physical loan overruns, invalidate impacted reservation; reader retries.
                if self.now>=r['start']+2 and self.copies[r['copy_id']]['status']=='on-loan':
                    r['status']='cancelled';await self.send(r['reader'],'failure',t,{'reason':'Previous copy not returned'},LOAN);continue
                if self.now>=r['start'] and not r['ready'] and self.copies[r['copy_id']]['status']=='available' and not any(x['loan']==t and x['type']=='retrieve' and x['status']!='completed' for x in self.tasks.values()):await self.new_task(t,r,'retrieve')
        for t,task in list(self.tasks.items()):
            if task['status'] in ('completed','failed','cancelled','expired'):continue
            if task['type']=='retrieve' and self.reservations[task['loan']]['status']!='reserved':
                await self.stop_task(t,task,'cancelled');continue
            if self.now>task['expires']:
                await self.stop_task(t,task,'expired');continue
            if self.now<task['deadline']:continue
            if task['status']=='waiting-for-staff':
                await self.start_attempt(t,task);continue
            if task['status']=='bidding' and task['bids']:
                feasible={n:b for n,b in task['bids'].items() if self.now+b['hours']<=task['expires']}
                if not feasible:
                    await self.stop_task(t,task,'failed');continue
                winner=min(feasible,key=lambda n:(feasible[n]['cost'],n));task.update(status='assigned',winner=winner,deadline=self.now+max(5,feasible[winner]['hours']+3))
                self.observe('award task',t,attempt=task['attempt'],loan=task['loan'],selected=winner,
                             candidates=task['bids'],rejected=sorted(set(task['bids'])-set(feasible)),reason='Lowest cost among bids that can finish by the deadline')
                for a in task['bids']:await self.send(a,'accept-proposal' if a==winner else 'reject-proposal',t,{'copy_id':task['copy_id'],'type':task['type'],'attempt':task['attempt']},CNP)
            elif task['status'] in ('bidding','assigned','discovering'):
                if self.baseline:
                    await self.stop_task(t,task,'failed');continue
                await self.stop_task(t,task,'waiting-for-staff')
                task['deadline']=self.now+min(8,max(0,task['attempt']-1)*2)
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
            if c.get('section')!=m.sender:return
            if self.jobs or self.offers or self.workload>=.9:
                self.observe('refuse task',t,attempt=c['attempt'],workload=self.workload,reason='No free job or bid capacity')
                await self.send(m.sender,'refuse',t,{'attempt':c['attempt'],'reason':'No capacity'},CNP);return
            penalty=0 if c['section'] in self.skills else .5
            cost=.5*clamp(self.hours/6)+.3*self.workload+.2*penalty
            self.offers[key]=(m.sender,self.now+5)
            bid=dict(cost=round(cost,3),hours=self.hours,load=self.workload,skill_penalty=penalty,attempt=c['attempt'])
            self.observe('bid for task',t,**bid,weights={'hours':.5,'load':.3,'skill penalty':.2},reason='Local capacity is available')
            await self.send(m.sender,'propose',t,bid,CNP)
        elif p=='accept-proposal' and key in self.offers and self.offers[key][0]==m.sender and self.now<=self.offers[key][1] and not self.jobs:
            self.offers.pop(key);self.jobs[key]=(m.sender,self.now+self.hours,c);self.state='working';self.reason='Accepted task '+t
        elif p in ('reject-proposal','cancel'):
            if key in self.offers and self.offers[key][0]==m.sender:self.offers.pop(key)
            if p=='cancel' and key in self.jobs and self.jobs[key][0]==m.sender:self.jobs.pop(key)
            self.state='working' if self.jobs else 'idle'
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
        if m.protocol!=OPS:return
        c=m.content;t=m.thread
        if m.performative=='query-ref':await self.send(m.sender,'inform',t,{'event':'queue','queue':len(self.queue)},OPS)
        elif m.performative=='request' and c.get('event')=='checkout':
            self.queue[t]=(m.sender,c['section'],self.now+4,c.get('operation'));self.state='working';await self.send(c['section'],'request',t,{'event':'authorize-checkout','reader':m.sender,'copy_id':c['copy_id'],'operation':c.get('operation')},OPS)
        elif c.get('event')=='checkout-authorized' and t in self.queue:
            r,s,_,operation=self.queue[t]
            if m.sender!=s or c.get('reader')!=r or c.get('operation')!=operation or m.performative not in ('inform','failure'):return
            self.queue.pop(t);self.completed+=int(c['ok'] and not c.get('duplicate'));await self.send(r,'inform' if c['ok'] else 'failure',t,{**c,'event':'checked-out'},OPS);self.state='idle' if not self.queue else 'working';self.save()
    async def tick(self):
        await super().tick()
        for t,(r,s,deadline,operation) in list(self.queue.items()):
            if self.now>=deadline:self.queue.pop(t);await self.send(r,'failure',t,{'reason':'Checkout timeout','operation':operation},OPS)
        self.state='working' if self.queue else 'idle'
    def snapshot(self):return {**super().snapshot(),'queue':len(self.queue),'completed':self.completed}

class Return(Model):
    role='return'
    def __init__(self,*a):super().__init__(*a);self.queue={};self.completed=0
    async def handle(self,m):
        if m.protocol!=OPS:return
        c=m.content;t=m.thread
        if m.performative=='request' and c.get('event')=='return':
            self.queue[t]=(m.sender,c['section'],self.now+4,c.get('operation'));await self.send(c['section'],'request',t,{'event':'register-return','reader':m.sender,'copy_id':c['copy_id'],'operation':c.get('operation')},OPS)
        elif c.get('event')=='return-registered' and t in self.queue:
            r,s,_,operation=self.queue[t]
            if m.sender!=s or c.get('reader')!=r or c.get('operation')!=operation or m.performative not in ('inform','failure'):return
            self.queue.pop(t);self.completed+=int(c['ok'] and not c.get('duplicate'));await self.send(r,'inform' if c['ok'] else 'failure',t,{**c,'event':'returned'},OPS);self.save()
    async def tick(self):
        await super().tick()
        for t,(r,s,deadline,operation) in list(self.queue.items()):
            if self.now>=deadline:self.queue.pop(t);await self.send(r,'failure',t,{'reason':'Return timeout','operation':operation},OPS)
    def snapshot(self):return {**super().snapshot(),'queue':len(self.queue),'completed':self.completed}
