"""Dependency-free local web monitor. UI observes snapshots and submits environmental events."""
import asyncio, csv, io, json, threading, queue, time, webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from uuid import uuid4
from .engine import Simulation, compare
from .scenarios import PRESETS, MILESTONES, Preset, milestone_matches

STATIC=Path(__file__).parent/'static'
class Controller:
    def __init__(self,root,transport,seed):
        self.root=Path(root);self.transport=transport;self.seed=seed;self.commands=queue.Queue();self.snapshot={'loading':True};self.running=False;self.speed=4;self.stop=False;self.error='';self.comparison=[];self.benchmark_running=False;self.generation=0
        self.command_lock=threading.Lock()
        self.receipts={}
        self.milestone=None
        self.milestone_result=''
        self.cursor={}
        self.publication=(self.snapshot, ())
    def enqueue(self,command_id,kind,args):
        with self.command_lock:
            if command_id in self.receipts:return
            if self.commands.qsize()>=32:raise ValueError('Command queue is full')
            self.receipts[command_id]={'status':'queued','kind':kind}
            self.commands.put((command_id,kind,args))
            for key,receipt in list(self.receipts.items())[:-100]:
                if receipt['status']!='queued':self.receipts.pop(key)
    async def new(self,baseline=False,scenario='manual'):
        self.running=False
        self.last_borrow=None
        self.borrow_auto=None
        self.milestone=None
        self.milestone_result=''
        self.milestone_event=None
        self.cursor={}
        self.generation+=1
        while (self.root/f'run-{self.generation:03}').exists():self.generation+=1
        self.sim=Simulation(self.root/f'run-{self.generation:03}',self.transport,self.seed,baseline)
        await self.sim.start()
        self.preset=Preset(scenario)
        await self.preset.load(self.sim)
        self.error=''
    async def advance(self):
        await self.sim.step()
        await self.preset.advance(self.sim)
    def check_milestone(self):
        if not self.milestone:return
        name,until=self.milestone
        event=next((e for e in self.sim.trace.events if e['event_id']>self.cursor.get(name,0) and milestone_matches(e,name)),None)
        if event:
            self.cursor[name]=event['event_id']
            self.milestone_result=f"{MILESTONES[name]} at H{event['time']}"
            self.milestone_event=event['event_id']
        elif self.sim.clock.hour>=until:
            self.milestone_result=f'{MILESTONES[name]} was not observed by H{until}'
        else:return
        self.running=False
        self.milestone=None
    async def apply(self,kind,args):
        if kind=='borrow':
            reader=self.sim.models.get(self.last_borrow)
            if reader and reader.interactive and reader.state not in ('borrowed','completed','unmet','cancelled'):
                raise ValueError('Finish or cancel the current borrowing request first')
            self.last_borrow=await self.sim.command('reader',args)
            self.milestone=None
            self.borrow_auto='checkout'
            self.running=True
            self.error=''
            if args.get('interactive'):await self.sim.settle()
        elif kind=='borrow-decision':
            if args.get('run_id')!=self.sim.trace.run_id or args.get('name')!=self.last_borrow:
                raise ValueError('That borrowing request is no longer current')
            await self.sim.command(kind,args)
            self.milestone=None
            self.borrow_auto='checkout'
            self.running=True
            self.error=''
        elif kind=='return-flow':
            reader=self.sim.models.get(self.last_borrow)
            if reader is None or reader.state not in ('borrowed','returning'):
                raise ValueError('No active loan to return')
            self.milestone=None
            self.borrow_auto='return'
            self.running=True
            self.error=''
        elif kind=='play':
            if args.get('resume_borrow'):
                reader=self.sim.models.get(self.last_borrow)
                if reader and self.borrow_auto is None:
                    self.borrow_auto='return' if reader.state=='returning' else 'pickup'
            else:
                self.borrow_auto=None
            self.milestone=None;self.running=True
        elif kind=='pause':
            self.milestone=None;self.running=False
        elif kind=='step':
            self.milestone=None;self.running=False
            await self.advance()
        elif kind=='speed':self.speed=max(1,min(20,int(args['speed'])))
        elif kind=='reset':
            scenario=args.get('scenario','manual')
            if scenario!='manual' and scenario not in PRESETS:raise ValueError('Unknown scenario')
            await self.sim.stop()
            await self.new(bool(args.get('baseline',False)),scenario)
        elif kind=='milestone':
            name=args.get('name')
            if name not in MILESTONES:raise ValueError('Unknown milestone')
            self.borrow_auto=None
            self.milestone=(name,self.sim.clock.hour+120)
            self.milestone_result=f'Looking for {MILESTONES[name].lower()}'
            self.milestone_event=None
            self.running=True
            self.check_milestone()
        elif kind=='benchmark':
            if self.benchmark_running:raise ValueError('Comparison is already running')
            self.benchmark_running=True
            threading.Thread(target=self.benchmark,daemon=True).start()
        elif kind=='fail_active':
            if self.running:raise ValueError('Pause before disconnecting assigned staff')
            active={t['winner'] for m in self.sim.models.values() if m.role=='section'
                    for t in m.tasks.values() if t['status']=='assigned'}
            worker=next((m.name for m in self.sim.models.values() if m.name in active and m.online and m.jobs),None)
            if worker is None:raise ValueError('No librarian is executing an assigned task')
            await self.sim.command('fail',{'name':worker})
        else:
            await self.sim.command(kind,args)
    def pause_borrow_if_ready(self):
        reader=self.sim.models.get(self.last_borrow)
        if reader is None or not self.borrow_auto:return
        finished={'completed','unmet','cancelled','awaiting-approval'}
        if self.borrow_auto in ('checkout','pickup'):
            finished.add('borrowed')
        future_reserved=(self.borrow_auto=='checkout' and reader.state=='reserved'
                         and reader.agreement.get('future') and reader.agreement['start']>self.sim.clock.hour)
        if reader.state in finished or future_reserved:
            self.running=False
            self.borrow_auto=None
    def update_borrow(self,messages):
        self.pause_borrow_if_ready()
        reader=self.sim.models.get(self.last_borrow)
        if reader is None:return []
        threads={m['thread'] for m in messages
                 if reader.name in (m['sender'],m['receiver']) and not m['thread'].startswith('register-')}
        threads.update(key for model in self.sim.models.values() if model.role=='section'
                       for key,task in model.tasks.items() if task['loan'] in threads)
        return [m for m in messages if m['thread'] in threads][-150:]
    async def run(self):
        next_step=0
        try:
            await self.new()
            while not self.stop:
                try:
                    command=self.commands.get_nowait()
                except queue.Empty:pass
                else:
                    # Older in-process callers submit (kind, args) directly.
                    if len(command)==2:
                        kind,args=command
                        command_id=None
                    else:
                        command_id,kind,args=command
                    try:
                        await self.apply(kind,args)
                        receipt={'status':'applied','kind':kind,'hour':self.sim.clock.hour}
                    except Exception as e:
                        receipt={'status':'failed','kind':kind,'error':str(e)}
                    if command_id is not None:
                        with self.command_lock:self.receipts[command_id]=receipt
                    elif receipt['status']=='failed':
                        self.error=receipt['error']
                self.pause_borrow_if_ready()
                now=time.monotonic()
                if self.running and now>=next_step:
                    try:
                        await self.advance()
                        self.check_milestone()
                        next_step=now+1/self.speed
                    except Exception as e:self.running=False;self.error=str(e)
                trace=self.sim.trace
                statuses={e['message_id']:e['status'] for e in trace.events if e['kind']=='message'}
                messages=[{**m,'status':statuses.get(m['message_id'],m['status'])} for m in trace.messages]
                borrow_messages=self.update_borrow(messages)
                with self.command_lock:receipts=self.receipts.copy()
                self.snapshot={**self.sim.snapshot(),'running':self.running,'speed':self.speed,'error':self.error,
                               'messages':messages[-250:],
                               'last_borrow':self.last_borrow,'borrow_messages':borrow_messages,
                               'comparison':self.comparison,'benchmark_running':self.benchmark_running,
                               'output':str(self.sim.root),'commands':receipts,'scenario':self.preset.name,
                               'presets':PRESETS,'scenario_status':self.preset.status,'milestones':MILESTONES,
                               'milestone_result':self.milestone_result,'milestone_event':getattr(self,'milestone_event',None)}
                self.publication=(self.snapshot,tuple(self.sim.trace.events))
                await asyncio.sleep(.035)
        finally:
            if hasattr(self,'sim'):await self.sim.stop()
    def benchmark(self):
        try:self.comparison=asyncio.run(compare(self.root/'benchmark'/uuid4().hex,seeds=3,hours=240))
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
        url=urlparse(self.path)
        p=url.path
        controller=self.server.controller
        snap,events=controller.publication
        if p=='/api/state':
            query=parse_qs(url.query)
            try:since=max(0,int(query.get('since',['0'])[0]))
            except ValueError:self.respond(400,b'{"error":"Invalid cursor"}');return
            run=snap.get('run_id')
            reset=query.get('run',[''])[0]!=run
            window=[e for e in events if reset or e['event_id']>since]
            public={k:v for k,v in snap.items() if 'since' not in query or k not in ('messages','events')}
            self.respond(200,json.dumps(dict(public,evidence=window,history_truncated=bool(events and events[0]['event_id']>(0 if reset else since)+1))).encode());return
        if p in ('/api/trace.jsonl','/api/summary.json','/api/metrics.csv','/api/comparison.csv') and snap.get('run_id'):
            if p=='/api/trace.jsonl':
                self.respond(200,(Path(snap['output'])/'messages.jsonl').read_bytes(),'application/x-ndjson');return
            if p=='/api/summary.json':
                self.respond(200,json.dumps({k:snap[k] for k in ('run_id','seed','hour','transport','scenario','metrics','agents')},indent=2).encode());return
            rows=snap['comparison'] if p=='/api/comparison.csv' else [
                {**{k:snap[k] for k in ('run_id','seed','hour','transport','scenario')},**snap['metrics']}]
            output=io.StringIO()
            if rows:
                writer=csv.DictWriter(output,fieldnames=list(rows[0]))
                writer.writeheader();writer.writerows(rows)
            self.respond(200,output.getvalue().encode(),'text/csv; charset=utf-8');return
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
            if kind not in {'play','pause','step','speed','reset','reader','borrow','borrow-decision','return-flow','rush','normal','staff','fail','fail_active','delay','extend','demo','benchmark','milestone'} or not isinstance(args,dict):raise ValueError('Unknown command')
            command_id=req.get('command_id',uuid4().hex)
            if not isinstance(command_id,str) or not command_id or len(command_id)>80:raise ValueError('Invalid command ID')
            self.server.controller.enqueue(command_id,kind,args)
            self.respond(202,json.dumps({'queued':True,'status':'queued','command_id':command_id}).encode())
        except Exception as e:self.respond(400,json.dumps({'error':str(e)}).encode())

async def serve(root,transport,seed,port=8765,open_browser=True):
    c=Controller(root,transport,seed);server=Server(('127.0.0.1',port),Handler);server.controller=c
    t=threading.Thread(target=server.serve_forever,daemon=True);t.start();url=f'http://127.0.0.1:{port}';print('LibraFlow dashboard:',url,flush=True);print('Stop with Ctrl+C. Data:',root,flush=True)
    if open_browser:webbrowser.open(url)
    try:await c.run()
    finally:server.shutdown();server.server_close()
