"""Dependency-free local web monitor. UI observes snapshots and submits environmental events."""
import asyncio, json, threading, queue, time, webbrowser, csv
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
from .engine import Simulation, compare

STATIC=Path(__file__).parent/'static'
class Controller:
    def __init__(self,root,transport,seed):
        self.root=Path(root);self.transport=transport;self.seed=seed;self.commands=queue.Queue();self.snapshot={'loading':True};self.running=False;self.speed=4;self.stop=False;self.error='';self.comparison=[];self.benchmark_running=False;self.generation=0;self.step_once=False
    async def new(self,baseline=False):
        self.generation+=1;self.sim=Simulation(self.root/f'run-{self.generation:03}',self.transport,self.seed,baseline, .05 if self.transport=='local' else .6);await self.sim.start();self.running=False;self.error=''
    async def run(self):
        await self.new();next_step=0
        try:
            while not self.stop:
                try:
                    while True:
                        kind,args=self.commands.get_nowait()
                        try:
                            if kind=='play':self.running=True
                            elif kind=='pause':self.running=False
                            elif kind=='step':self.step_once=True
                            elif kind=='speed':self.speed=max(1,min(20,int(args['speed'])))
                            elif kind=='reset':await self.sim.stop();await self.new(bool(args.get('baseline',False)))
                            elif kind=='benchmark':
                                if not self.benchmark_running:
                                    self.benchmark_running=True
                                    threading.Thread(target=self.benchmark,daemon=True).start()
                            else:await self.sim.command(kind,args)
                        except Exception as e:self.error=str(e)
                except queue.Empty:pass
                now=time.monotonic()
                if self.step_once or (self.running and now>=next_step):
                    self.step_once=False
                    try:await self.sim.step();next_step=time.monotonic()+1/self.speed
                    except Exception as e:self.running=False;self.error=str(e)
                self.snapshot={**self.sim.snapshot(),'running':self.running,'speed':self.speed,'error':self.error,'comparison':self.comparison,'benchmark_running':self.benchmark_running,'output':str(self.sim.root)}
                await asyncio.sleep(.035)
        finally:await self.sim.stop()
    def benchmark(self):
        try:self.comparison=asyncio.run(compare(self.root/'benchmark',seeds=3,hours=240))
        except Exception as e:self.error='Benchmark: '+str(e)
        finally:self.benchmark_running=False

class Server(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=True
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def respond(self,status,data,content_type='application/json'):
        self.send_response(status);self.send_header('Content-Type',content_type);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(data)
    def do_GET(self):
        p=urlparse(self.path).path
        if p=='/api/state':self.respond(200,json.dumps(self.server.controller.snapshot).encode());return
        files={'/':('index.html','text/html; charset=utf-8'),'/style.css':('style.css','text/css; charset=utf-8'),'/app.js':('app.js','application/javascript; charset=utf-8')}
        if p in files:
            file,typ=files[p];self.respond(200,(STATIC/file).read_bytes(),typ)
        else:self.respond(404,b'Not found','text/plain')
    def do_POST(self):
        if self.path!='/api/command':self.respond(404,b'{}');return
        try:
            size=int(self.headers.get('Content-Length',0))
            if size>8192:raise ValueError('Request too large')
            req=json.loads(self.rfile.read(size));kind=req['kind'];args=req.get('args',{})
            if kind not in {'play','pause','step','speed','reset','reader','rush','normal','staff','fail','delay','extend','demo','benchmark'} or not isinstance(args,dict):raise ValueError('Unknown command')
            self.server.controller.commands.put((kind,args));self.respond(202,b'{"queued":true}')
        except Exception as e:self.respond(400,json.dumps({'error':str(e)}).encode())

async def serve(root,transport,seed,port=8765,open_browser=True):
    c=Controller(root,transport,seed);server=Server(('127.0.0.1',port),Handler);server.controller=c
    t=threading.Thread(target=server.serve_forever,daemon=True);t.start();url=f'http://127.0.0.1:{port}';print('LibraFlow dashboard:',url,flush=True);print('Stop with Ctrl+C. Data:',root,flush=True)
    if open_browser:webbrowser.open(url)
    try:await c.run()
    finally:server.shutdown();server.server_close()
