"""Local test transport; never call another agent's decision methods to send a message."""
import asyncio
from dataclasses import asdict
import json
from pathlib import Path

class Trace:
    def __init__(self, path=None, verbose=True):
        self.messages=[]
        self.path=Path(path) if path else None
        self.verbose=verbose
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text('',encoding='utf-8')

    def record(self,msg):
        self.messages.append(msg)
        if self.verbose:
            print(f'{msg.sender:14} -> {msg.receiver:14} {msg.performative.upper():17} {json.dumps(msg.content)}',flush=True)
        if self.path:
            with self.path.open('a',encoding='utf-8') as f:
                f.write(json.dumps(asdict(msg))+'\n')

class LocalTransport:
    def __init__(self,trace):
        self.trace=trace
        self.queues={}
        self.tasks=[]

    async def start(self,agents):
        for agent in agents:
            self.queues[agent.name]=asyncio.Queue()
            agent.transport=self
        for agent in agents:
            self.tasks.append(asyncio.create_task(self.loop(agent)))

    async def send(self,msg):
        self.trace.record(msg)
        await self.queues[msg.receiver].put(msg)

    async def loop(self,agent):
        while True:
            try:
                msg=await asyncio.wait_for(self.queues[agent.name].get(), timeout=.025)
            except asyncio.TimeoutError:
                pass
            else:
                await agent.handle(msg)
            await agent.tick()

    async def stop(self):
        for task in self.tasks:
            task.cancel()
        results=await asyncio.gather(*self.tasks,return_exceptions=True)
        for r in results:
            if isinstance(r,Exception):
                raise r
