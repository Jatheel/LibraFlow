"""Agent decisions are independent of the message transport."""
from dataclasses import dataclass, asdict
from itertools import count
import time

_ids = count(1)

@dataclass(frozen=True)
class Message:
    sender: str
    receiver: str
    performative: str
    thread: str
    content: dict
    protocol: str = 'libraflow-loan-v1'
    message_id: str = ''

class Agent:
    def __init__(self, name):
        self.name = name
        self.transport = None
        self.state = 'idle'

    async def send(self, receiver, performative, thread, content, protocol='libraflow-loan-v1'):
        await self.transport.send(Message(self.name, receiver, performative, thread, content, protocol))

    async def handle(self, msg):
        raise NotImplementedError

    async def tick(self):
        pass

@dataclass(frozen=True)
class Need:
    book: str
    start: int
    latest_start: int
    preferred: int
    minimum: int

class Reader(Agent):
    def __init__(self, name, need, section='computing'):
        super().__init__(name)
        self.need = need
        self.section = section
        self.thread = f'loan-{name}'
        self.countered = False
        self.agreement = None

    async def request(self):
        self.state = 'requesting'
        await self.send(self.section, 'cfp', self.thread, asdict(self.need))

    def utility(self, offer):
        n = self.need
        duration = min(offer['days']/n.preferred, 1)
        wait = offer['start'] - n.start
        satisfaction = 1 - min(wait/max(1, n.latest_start-n.start), 1)
        return .45*duration + .35*satisfaction + .20

    async def handle(self, msg):
        if msg.sender != self.section or msg.thread != self.thread:
            return
        c = msg.content
        if msg.performative == 'propose':
            n = self.need
            if not (n.start <= c['start'] <= n.latest_start and n.minimum <= c['days'] <= n.preferred):
                self.state = 'unmet'
                await self.send(self.section, 'reject-proposal', self.thread, {'offer_id': c['offer_id']})
                return
            score = self.utility(c)
            if c['days'] < n.preferred and not self.countered:
                self.countered = True
                self.state = 'negotiating'
                revised = (n.preferred + c['days']) // 2
                await self.send(self.section, 'propose', self.thread, {'offer_id': c['offer_id'], 'days': revised, 'start': c['start'], 'reason': 'Prefer longer access', 'utility_of_current_offer': round(score,3)})
            else:
                self.state = 'accepting'
                await self.send(self.section, 'accept-proposal', self.thread, {'offer_id': c['offer_id'], 'utility': round(score,3)})
        elif msg.performative == 'inform' and c.get('event') == 'reserved':
            self.agreement = c
            self.state = 'reserved'
        elif msg.performative in ('refuse','failure'):
            self.state = 'unmet'

class Section(Agent):
    """Sole owner of reservations. One serialized mailbox protects allocation."""
    def __init__(self, name, inventory, librarians, bid_window=.5):
        super().__init__(name)
        self.inventory = inventory  # copy ID -> book ID
        self.librarians = list(librarians)
        self.reservations = []
        self.pending = {}
        self.tasks = {}
        self.bid_window = bid_window

    def feasible(self, copy, start, end):
        return not any(r['copy_id']==copy and start < r['end'] and r['start'] < end for r in self.reservations)

    def find_offer(self, need, max_days):
        # Prefer longer loans, then earlier starts, then stable copy IDs.
        for days in range(min(need.preferred,max_days), need.minimum-1,-1):
            for start in range(need.start,need.latest_start+1):
                for copy, book in sorted(self.inventory.items()):
                    if book == need.book and self.feasible(copy,start,start+days):
                        return {'copy_id':copy,'start':start,'days':days,'end':start+days,'offer_id':f'offer-{next(_ids)}'}
        return None

    async def offer(self, reader, thread, need, max_days, reason):
        offer = self.find_offer(need,max_days)
        if not offer:
            self.pending.pop(thread,None)
            await self.send(reader,'refuse',thread,{'reason':'No feasible interval'})
            return
        self.pending[thread] = (reader, need, offer)
        await self.send(reader,'propose',thread,{**offer,'reason':reason})

    async def handle(self, msg):
        c, t, p = msg.content, msg.thread, msg.performative
        if msg.protocol == 'fipa-contract-net':
            task = self.tasks.get(t)
            if not task or msg.sender not in self.librarians:
                return
            if p == 'propose' and task['status']=='bidding':
                task['bids'][msg.sender] = c
            elif p == 'inform' and task['status']=='assigned' and msg.sender==task['winner']:
                task['status']='completed'
            elif p == 'failure' and task['status']=='assigned' and msg.sender==task['winner']:
                task['status']='failed'
            return
        if p == 'cfp':
            if any(r['thread']==t for r in self.reservations):
                return
            need = Need(**c)
            if not (0 <= need.start <= need.latest_start <= 365 and 1 <= need.minimum <= need.preferred <= 14):
                await self.send(msg.sender,'refuse',t,{'reason':'Invalid request or exceeds loan policy'})
                return
            await self.offer(msg.sender,t,need,need.preferred,'Best available local interval')
        elif p in ('propose','accept-proposal','reject-proposal'):
            pending = self.pending.get(t)
            if not pending or pending[0]!=msg.sender or pending[2]['offer_id']!=c.get('offer_id'):
                await self.send(msg.sender,'failure',t,{'reason':'Stale or unknown offer'})
                return
            reader, need, offer = pending
            if p=='reject-proposal':
                self.pending.pop(t,None)
            elif p=='propose':
                await self.offer(reader,t,need,min(int(c['days']),need.preferred),'Rechecked existing reservations; cannot overlap another loan')
            else:
                if not self.feasible(offer['copy_id'],offer['start'],offer['end']):
                    await self.offer(reader,t,need,need.preferred,'Availability changed before acceptance')
                    return
                self.pending.pop(t,None)
                r = {**offer,'reader':reader,'thread':t,'book':need.book}
                self.reservations.append(r)
                await self.send(reader,'inform',t,{**r,'event':'reserved'})
                if r['start']==0:
                    await self.advertise(r)

    async def advertise(self,r):
        t = 'task-'+r['thread']
        self.tasks[t]={'status':'bidding','bids':{},'deadline':time.monotonic()+self.bid_window,'copy_id':r['copy_id']}
        for librarian in self.librarians:
            await self.send(librarian,'cfp',t,{'type':'retrieve','copy_id':r['copy_id'],'section':self.name},'fipa-contract-net')

    async def tick(self):
        for t, task in list(self.tasks.items()):
            if task['status']=='bidding' and time.monotonic()>=task['deadline']:
                if not task['bids']:
                    task['status']='unassigned'
                    continue
                winner=min(task['bids'],key=lambda a:(task['bids'][a]['cost'],a))
                task.update(status='assigned',winner=winner)
                for a in task['bids']:
                    await self.send(a,'accept-proposal' if a==winner else 'reject-proposal',t,{'copy_id':task['copy_id']},'fipa-contract-net')

class Librarian(Agent):
    def __init__(self,name,minutes,workload,skill_penalty=0):
        super().__init__(name)
        self.minutes=minutes
        self.workload=workload
        self.skill_penalty=skill_penalty
        self.offers=set()

    async def handle(self,msg):
        if msg.protocol!='fipa-contract-net': return
        p,t=msg.performative,msg.thread
        if p=='cfp':
            if self.workload>=.9 or self.offers or self.state=='working':
                await self.send(msg.sender,'refuse',t,{'reason':'Capacity unavailable'},msg.protocol)
                return
            cost=.5*min(self.minutes/10,1)+.3*self.workload+.2*self.skill_penalty
            self.offers.add(t)
            await self.send(msg.sender,'propose',t,{'cost':round(cost,3),'minutes':self.minutes,'workload':self.workload},msg.protocol)
        elif p=='reject-proposal':
            self.offers.discard(t)
        elif p=='accept-proposal' and t in self.offers:
            self.offers.remove(t)
            self.state='working'
            # Retrieval is abstracted as a simulated service, not physical motion.
            await self.send(msg.sender,'inform',t,{'event':'retrieved','copy_id':msg.content['copy_id']},msg.protocol)
            self.state='idle'
