"""Viva presets inject requests and environmental events through the simulation."""

PRESETS = {
    'normal': 'Follow one exact copy through checkout, return and shelving.',
    'negotiation': 'Follow a 14-day AI001 request under high demand and inspect both concessions.',
    'scarce': 'Observe two exact-copy requests competing for the only AI001 copy.',
    'staff': 'Pause at an award, disconnect the assigned librarian, then add staff.',
    'exam': 'Observe a normal offer before the exam rush changes local demand.',
    'late': 'Delay the first AI001 loan and inspect the next reservation and shared staff effects.',
    'on-time': 'Use the same arrivals as Late return with the original return time.',
}

MILESTONES = {
    'offer': 'Loan offer',
    'counteroffer': 'Reader counteroffer',
    'acceptance': 'Loan acceptance',
    'reservation': 'Reservation committed',
    'award': 'Task award',
    'completion': 'Task completion',
    'checkout': 'Physical checkout',
    'return': 'Physical return',
    'timeout': 'Task retry or expiry',
}


def milestone_matches(event, name):
    if name == 'timeout':
        return event['kind'] == 'decision' and event['action'] in ('waiting-for-staff', 'expired', 'failed')
    if event.get('status') != 'handled':
        return False
    protocol = event['protocol']
    performative = event['performative']
    action = event['content'].get('event')
    if name == 'offer':
        return protocol == 'libraflow-loan-v1' and performative == 'propose' and event['sender_role'] == 'section'
    if name == 'counteroffer':
        return protocol == 'libraflow-loan-v1' and performative == 'propose' and event['sender_role'] == 'reader'
    if name == 'acceptance':
        return protocol == 'libraflow-loan-v1' and performative == 'accept-proposal'
    if name == 'award':
        return protocol == 'fipa-contract-net' and performative == 'accept-proposal'
    expected = {'reservation': 'reserved', 'completion': 'completed',
                'checkout': 'checkout-authorized', 'return': 'return-registered'}
    return performative == 'inform' and action == expected.get(name) and not event['content'].get('duplicate')


class Preset:
    def __init__(self, name):
        self.name = name
        self.first = None
        self.staged = False
        self.status = ''

    async def load(self, sim):
        if self.name == 'negotiation':
            await sim.command('rush', {'count': 0})
            self.first = await sim.reader('AI001', 14, 3, 48, alternatives=False)
        elif self.name in ('normal', 'staff', 'scarce', 'late', 'on-time'):
            self.first = await sim.reader('AI001', 2, 1, 72, alternatives=False)
        elif self.name == 'exam':
            self.first = await sim.reader('AI001', 7, 2, 48, alternatives=False)
        await sim.settle()

    async def advance(self, sim):
        if self.staged or self.name not in ('scarce', 'exam', 'late', 'on-time'):
            return
        first = sim.models[self.first]
        if self.name == 'scarce' and first.agreement:
            await sim.reader('AI001', 4, 1, 72, alternatives=False)
            self.status = 'Second exact-copy request submitted.'
        elif self.name == 'exam' and any(milestone_matches(e, 'offer') for e in sim.trace.events):
            await sim.command('rush')
            self.status = 'Exam demand injected after the initial offer.'
        elif self.name in ('late', 'on-time') and first.fulfilled_at is not None:
            due = first.agreement['end']
            await sim.reader('AI001', 2, 1, 72, start=due, alternatives=False)
            await sim.reader('MA001', 2, 1, 72, start=due, alternatives=False)
            if self.name == 'late':
                await sim.command('delay', {'name': first.name, 'hours': 48})
            self.status = 'Follow-up requests submitted for AI001 and MA001.'
        elif sim.clock.hour > first.deadline:
            self.status = 'Initial condition was unmet before the reader deadline.'
        else:
            return
        self.staged = True
        await sim.settle()
