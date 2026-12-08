import argparse, asyncio, json, sys
from pathlib import Path
from libraflow.engine import experiment, compare

async def run(args):
    if args.mode=='dashboard':
        from libraflow.dashboard import serve
        await serve(args.output,args.transport,args.seed,args.port,not args.no_browser)
    elif args.mode=='pygame':
        from libraflow.pygame_view import launch
        await launch(args.output,args.transport,args.seed)
    elif args.mode=='compare':
        if args.transport!='local':raise ValueError('Paired experiments use local transport; specify --transport local')
        print(json.dumps(await compare(args.output,args.seeds,args.hours),indent=2))
    else:
        print(json.dumps(await experiment(args.output,args.seed,False,args.transport,args.hours,.04 if args.transport=='local' else .6),indent=2))

def main():
    p=argparse.ArgumentParser(description='LibraFlow V2 — Multi-Agent Library Simulator')
    p.add_argument('--transport',choices=['spade','local'],default='spade');p.add_argument('--mode',choices=['dashboard','pygame','demo','compare'],default='dashboard');p.add_argument('--output',default='runs');p.add_argument('--seed',type=int,default=42);p.add_argument('--seeds',type=int,default=3);p.add_argument('--hours',type=int,default=240);p.add_argument('--port',type=int,default=8765);p.add_argument('--no-browser',action='store_true');a=p.parse_args()
    try:
        if a.transport=='spade':
            try:import spade
            except ImportError:p.exit(1,'Install SPADE from requirements.txt, or run python main.py --transport local\n')
            spade.run(run(a),embedded_xmpp_server=True)
        else:asyncio.run(run(a))
    except KeyboardInterrupt:pass
if __name__=='__main__':main()
