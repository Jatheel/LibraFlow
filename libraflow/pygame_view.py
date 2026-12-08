"""Optional Pygame view: same real engine; no scripted metrics."""
import asyncio
from .engine import Simulation

async def launch(root,transport,seed):
    import pygame
    pygame.init();screen=pygame.display.set_mode((1160,760));pygame.display.set_caption('LibraFlow | Agent simulation');font=pygame.font.SysFont('Arial',18);small=pygame.font.SysFont('Arial',14);big=pygame.font.SysFont('Arial',30,bold=True);sim=Simulation(root,transport,seed);await sim.start();playing=False;done=False;frame=0
    def text(s,x,y,c=(28,48,48),f=font):screen.blit(f.render(str(s),True,c),(x,y))
    def card(rect,color=(255,255,255)):
        pygame.draw.rect(screen,color,rect,border_radius=10);pygame.draw.rect(screen,(213,224,218),rect,1,border_radius=10)
    try:
        while not done:
            for e in pygame.event.get():
                if e.type==pygame.QUIT:done=True
                if e.type==pygame.KEYDOWN:
                    if e.key==pygame.K_ESCAPE:done=True
                    elif e.key==pygame.K_SPACE:playing=not playing
                    elif e.key==pygame.K_RIGHT:await sim.step()
                    elif e.key==pygame.K_d:await sim.command('demo')
                    elif e.key==pygame.K_r:await sim.command('rush')
                    elif e.key==pygame.K_f:await sim.command('fail')
                    elif e.key==pygame.K_n:await sim.command('staff')
                    elif e.key==pygame.K_l:await sim.command('delay')
                    elif e.key==pygame.K_e:await sim.command('extend')
            if playing and frame%5==0:await sim.step()
            snap=sim.snapshot();m=snap['metrics'];screen.fill((239,245,241));text('LibraFlow',25,15,f=big);text(f'{transport.upper()} | Hour {snap["hour"]} | '+('RUNNING' if playing else 'PAUSED'),25,55)
            for i,(label,value) in enumerate([('Agents',m['active']),('Fulfilled',f'{m["fulfilled"]}/{m["requests"]}'),('Conflicts',m['conflicts']),('Messages',m['messages'])]):
                x=25+i*155;card((x,90,145,72));text(label,x+12,100,f=small);text(value,x+12,123,f=big)
            for i,s in enumerate(a for a in snap['agents'] if a['role']=='section'):
                x=25+(i%2)*310;y=178+(i//2)*176;card((x,y,300,164));text(s['name'].title(),x+12,y+12);text(s['demand']+' demand' if s['online'] else 'OFFLINE',x+12,y+39,f=small)
                for j,b in enumerate(s['copies'].values()):
                    bx=x+12+(j%8)*34;by=y+67+(j//8)*31;color={'available':(58,145,108),'on-loan':(194,148,70),'returned':(99,125,175)}.get(b['status'],(180,90,90));pygame.draw.rect(screen,color,(bx,by,23,24),border_radius=3)
                text(f'{len(s["reservations"])} reservation records',x+12,y+139,f=small)
            card((660,90,475,580));text('Live message space',675,105,f=big)
            for i,msg in enumerate(snap['messages'][-13:][::-1]):
                y=149+i*38;text(f'H{msg["time"]}  {msg["sender"]} → {msg["receiver"]}',675,y,f=small);text(msg['performative'].upper()+' · '+msg['protocol'],675,y+17,(18,106,87),small)
            card((25,540,610,130));text('Librarian workload',37,552)
            for i,l in enumerate(a for a in snap['agents'] if a['role']=='librarian'):
                if i>=5:break
                x=37+i*117;text(l['name'],x,586,f=small);pygame.draw.rect(screen,(219,228,223),(x,612,103,10),border_radius=4);pygame.draw.rect(screen,(18,106,87) if l['online'] else (173,56,56),(x,612,int(103*l['workload']),10),border_radius=4);text(l['state'] if l['online'] else 'offline',x,626,f=small)
            text('SPACE Run/Pause   → Step   D Demo   R Exam rush   F Fail staff   N New staff   L Late return   E Extension',25,695,f=small);text('Browser dashboard includes full agent inspection, arbitrary requests and experiments.',25,723,f=small)
            pygame.display.flip();frame+=1;await asyncio.sleep(.035)
    finally:await sim.stop();pygame.quit()
