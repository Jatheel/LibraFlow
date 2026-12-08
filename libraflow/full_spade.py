"""SPADE endpoints for v1 models. Requires SPADE 4.1.4. Local transport is separate."""
import json
from spade.agent import Agent
from spade.behaviour import CyclicBehaviour
from spade.message import Message as XMessage
from .core import Message

class Endpoint(Agent):
    def __init__(self,model,runtime):
        super().__init__(model.name+'@localhost','libraflow-local-demo');self.model=model;self.runtime=runtime;model.transport=self
    class Inbox(CyclicBehaviour):
        last=-1
        async def run(self):
            try:
                m=await self.receive(timeout=.03)
                model=self.agent.model
                if m is not None:
                    msg=Message(str(m.sender).split('@')[0],model.name,m.get_metadata('performative'),
                                m.thread,json.loads(m.body),m.get_metadata('protocol'),m.get_metadata('message_id'))
                    await self.agent.runtime.trace.handle(model,msg)
                    self.agent.runtime.pending.pop(msg.message_id,None)
                if self.last!=model.now:
                    hour=model.now
                    before=model.state
                    await model.tick()
                    self.agent.runtime.trace.transition(model,before)
                    self.last=hour
            except Exception as e:self.agent.runtime.failures.append(f'{self.agent.model.name}: {e!r}');self.kill()
    async def setup(self):self.inbox=self.Inbox();self.add_behaviour(self.inbox)
    async def send(self,m):
        trace=self.runtime.trace
        m=trace.begin(m)
        if m.receiver not in self.runtime.endpoints:
            trace.record(m,'failed',reason='SPADE endpoint unavailable')
            return
        out=XMessage(to=m.receiver+'@localhost',sender=str(self.jid),body=json.dumps(m.content),thread=m.thread)
        out.set_metadata('performative',m.performative)
        out.set_metadata('protocol',m.protocol)
        out.set_metadata('message_id',m.message_id)
        self.runtime.pending[m.message_id]=m
        try:
            # Use the XMPP client directly: SPADE behaviour.send can route in-process.
            out.prepare(self.client).send()
        except Exception as exc:
            self.runtime.pending.pop(m.message_id,None)
            trace.record(m,'failed',reason=str(exc))
            raise
        trace.record(m,'routed')
class SpadeRuntime:
    def __init__(self,trace):self.trace=trace;self.endpoints={};self.failures=[];self.pending={}
    async def add(self,m):
        e=Endpoint(m,self);self.endpoints[m.name]=e;await e.start(auto_register=True)
    async def remove(self,name):
        if name in self.endpoints:
            e=self.endpoints.pop(name);e.model.online=False;await e.stop()
            for key,m in list(self.pending.items()):
                if m.receiver==name:
                    self.trace.record(m,'failed',reason='Endpoint disconnected before handling')
                    self.pending.pop(key)
    async def stop(self):
        for n in list(self.endpoints):await self.remove(n)
    def errors(self):return self.failures[:]
    def settled(self,hour):
        return not self.pending and all(e.inbox.last==hour for e in self.endpoints.values())
