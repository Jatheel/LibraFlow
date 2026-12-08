"""Real SPADE adapter. Install requirements and use main.py --transport spade."""
import json
from spade.agent import Agent as SpadeAgent
from spade.behaviour import CyclicBehaviour
from spade.message import Message as SpadeMessage
from .core import Message

class Endpoint(SpadeAgent):
    def __init__(self, model, trace):
        super().__init__(f'{model.name}@localhost','libraflow-local-demo')
        self.model=model
        self.trace=trace
        self.model.transport=self

    class Inbox(CyclicBehaviour):
        async def run(self):
            incoming=await self.receive(timeout=.1)
            if incoming is not None:
                msg=Message(str(incoming.sender).split('@')[0], self.agent.model.name,
                    incoming.get_metadata('performative'), incoming.thread,
                    json.loads(incoming.body), incoming.get_metadata('protocol'))
                await self.agent.model.handle(msg)
            await self.agent.model.tick()

    async def setup(self):
        self.inbox=self.Inbox()
        self.add_behaviour(self.inbox)

    async def send(self,msg):
        # Behaviours send messages using the SPADE API; not direct Python calls.
        outgoing=SpadeMessage(to=f'{msg.receiver}@localhost')
        outgoing.thread=msg.thread
        outgoing.set_metadata('performative',msg.performative)
        outgoing.set_metadata('protocol',msg.protocol)
        outgoing.body=json.dumps(msg.content)
        await self.inbox.send(outgoing)
        self.trace.record(msg)

class SpadeTransport:
    def __init__(self,trace):
        self.trace=trace
        self.endpoints=[]

    async def start(self,agents):
        for model in agents:
            endpoint=Endpoint(model,self.trace)
            self.endpoints.append(endpoint)
            await endpoint.start(auto_register=True)

    async def stop(self):
        for endpoint in reversed(self.endpoints):
            await endpoint.stop()
