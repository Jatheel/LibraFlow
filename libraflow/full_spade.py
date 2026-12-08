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
                m=await self.receive(timeout=.1)
                model=self.agent.model
                if m is not None:
                    await model.handle(Message(str(m.sender).split('@')[0],model.name,m.get_metadata('performative'),m.thread,json.loads(m.body),m.get_metadata('protocol')))
                if self.last!=model.now:self.last=model.now;await model.tick()
            except Exception as e:self.agent.runtime.failures.append(f'{self.agent.model.name}: {e!r}');self.kill()
    async def setup(self):self.inbox=self.Inbox();self.add_behaviour(self.inbox)
    async def send(self,m):
        ok=m.receiver in self.runtime.endpoints;self.runtime.trace.record(m,ok)
        if not ok:return
        out=XMessage(to=m.receiver+'@localhost');out.thread=m.thread;out.set_metadata('performative',m.performative);out.set_metadata('protocol',m.protocol);out.body=json.dumps(m.content);await self.inbox.send(out)
class SpadeRuntime:
    def __init__(self,trace):self.trace=trace;self.endpoints={};self.failures=[]
    async def add(self,m):
        e=Endpoint(m,self);self.endpoints[m.name]=e;await e.start(auto_register=True)
    async def remove(self,name):
        if name in self.endpoints:
            e=self.endpoints.pop(name);e.model.online=False;await e.stop()
    async def stop(self):
        for n in list(self.endpoints):await self.remove(n)
    def errors(self):return self.failures[:]
