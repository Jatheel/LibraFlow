import asyncio

import pytest

from libraflow.core import Message
from libraflow.engine import Simulation
from libraflow.full import CNP, LOAN, OPS
from libraflow.dashboard import Controller
from libraflow.scenarios import Preset, milestone_matches


@pytest.mark.parametrize('replacement', [True, False])
def test_retrieval_after_four_attempts(tmp_path, replacement):
    async def scenario():
        sim = Simulation(tmp_path)
        await sim.start()
        try:
            for agent in list(sim.models.values()):
                if agent.role == 'librarian':
                    await sim.command('fail', {'name': agent.name})
            reader = sim.models[await sim.reader('AI001', 3, 1, 100, alternatives=False)]
            await sim.step(45)
            task = next(iter(sim.models['computing'].tasks.values()))
            assert task['attempt'] >= 4
            assert reader.fulfilled_at is None
            assert sim.snapshot()['metrics']['recoveries'] == 0
            if replacement:
                await sim.command('staff')
                await sim.step(25)
                assert reader.state == 'borrowed'
                assert task['status'] == 'completed'
                assert sim.snapshot()['metrics']['recoveries'] == 1
            else:
                await sim.step(60)
                assert reader.state == 'unmet'
                assert task['status'] in ('expired', 'cancelled', 'failed')
        finally:
            await sim.stop()

    asyncio.run(scenario())


def test_golden_bargain_and_lost_checkout_confirmation(tmp_path):
    async def scenario():
        sim = Simulation(tmp_path)
        await sim.start()
        try:
            await sim.command('rush', {'count': 0})
            send = sim.runtime.send

            async def drop_confirmation(message):
                if message.content.get('event') != 'checked-out':
                    await send(message)

            sim.runtime.send = drop_confirmation
            reader = sim.models[await sim.reader('AI001', 14, 3, 48, alternatives=False)]
            await sim.step(20)
            section = sim.models['computing']
            proposals = [m['content']['days'] for m in sim.trace.messages
                         if m['thread'] == reader.thread and m['protocol'] == LOAN
                         and m['performative'] == 'propose']
            assert proposals == [5, 9, 7]
            assert reader.state == 'borrowed'
            loan = section.reservations[reader.thread]
            assert loan['checkout_at'] == reader.fulfilled_at > loan['start']
            assert loan['days'] == 7
            assert sim.snapshot()['metrics']['conflicts'] == 0
            handled = [e for e in sim.trace.events if e.get('status') == 'handled']
            assert any(e['content'].get('event') == 'checkout-status' for e in handled)
            assert len({e['event_id'] for e in sim.trace.events}) == len(sim.trace.events)
        finally:
            await sim.stop()

    asyncio.run(scenario())


def test_stale_award_and_checkout_at_end(tmp_path):
    async def scenario():
        sim = Simulation(tmp_path)
        await sim.start()
        try:
            librarian = next(m for m in sim.models.values() if m.role == 'librarian')
            bid = {'section': 'computing', 'attempt': 1, 'copy_id': 'AI001-C01', 'type': 'retrieve'}
            await librarian.handle(Message('computing', librarian.name, 'cfp', 'test-task', bid, CNP))
            await librarian.handle(Message('science', librarian.name, 'accept-proposal', 'test-task', bid, CNP))
            await librarian.handle(Message('computing', librarian.name, 'accept-proposal', 'test-task', {**bid, 'attempt': 2}, CNP))
            assert not librarian.jobs
            await librarian.handle(Message('computing', librarian.name, 'accept-proposal', 'test-task', bid, CNP))
            await librarian.handle(Message('computing', librarian.name, 'accept-proposal', 'test-task', bid, CNP))
            assert len(librarian.jobs) == 1

            section = sim.models['computing']
            section.reservations['test-loan'] = dict(reader='reader_test', copy_id='AI001-C01',
                                                     start=-24, end=0, latest=20, status='reserved', ready=True)
            await section.handle(Message('lending_1', section.name, 'request', 'test-loan',
                                         {'event': 'authorize-checkout', 'reader': 'reader_test', 'copy_id': 'AI001-C01'}, OPS))
            assert section.copies['AI001-C01']['status'] == 'available'
        finally:
            await sim.stop()

    asyncio.run(scenario())


def test_ledger_competing_accepts_and_idempotent_transitions(tmp_path):
    async def scenario():
        sim = Simulation(tmp_path)
        await sim.start()
        section = sim.models['computing']
        copy_id = 'AI001-C01'

        async def loan(reader, performative, thread, content):
            await section.handle(Message(reader, section.name, performative, thread, content, LOAN))

        async def operation(desk, action, thread, reader):
            await section.handle(Message(desk, section.name, 'request', thread,
                                         {'event': action, 'reader': reader, 'copy_id': copy_id}, OPS))

        try:
            need = dict(book='AI001', preferred=2, minimum=2, start=0, latest=24)
            for reader in ('a', 'b'):
                await loan(reader, 'cfp', reader, need)
            for reader in ('a', 'b'):
                await loan(reader, 'accept-proposal', reader, {'offer_id': section.pending[reader][2]['offer_id']})
            assert set(section.reservations) == {'a'}
            first = section.reservations['a']
            first['ready'] = True
            await operation('lending_1', 'authorize-checkout', 'a', 'a')
            await operation('lending_2', 'authorize-checkout', 'a', 'a')
            assert first['status'] == 'on-loan'
            assert first['checkout_at'] == 0

            await loan('b', 'cfp', 'b-next', {**need, 'start': 48, 'latest': 72})
            await loan('b', 'accept-proposal', 'b-next', {'offer_id': section.pending['b-next'][2]['offer_id']})
            await loan('a', 'request', 'a', {'event': 'extend', 'copy_id': copy_id, 'hours': 24})
            assert first['end'] == section.reservations['b-next']['start'] == 48

            await operation('returns', 'register-return', 'a', 'a')
            await operation('returns', 'register-return', 'a', 'a')
            assert section.copies[copy_id]['status'] == 'returned'
            task_id, task = next(iter(section.tasks.items()))
            assert len(section.tasks) == 1
            task.update(status='assigned', attempt=2, winner='librarian_1', deadline=10)
            completed = {'event': 'completed', 'attempt': 1, 'copy_id': copy_id}
            await section.handle(Message('librarian_1', section.name, 'inform', task_id, completed, CNP))
            assert section.copies[copy_id]['status'] == 'returned'
            await section.stop_task(task_id, task, 'cancelled')
            await section.handle(Message('librarian_1', section.name, 'inform', task_id,
                                         {**completed, 'attempt': 2}, CNP))
            assert section.copies[copy_id]['status'] == 'returned'
        finally:
            await sim.stop()

    asyncio.run(scenario())


def test_dashboard_commands_and_actual_staff_milestone(tmp_path):
    async def test():
        dashboard = Controller(tmp_path, 'local', 42)
        loop = asyncio.create_task(dashboard.run())

        async def receipt(command_id):
            async with asyncio.timeout(8):
                while True:
                    result = dashboard.snapshot.get('commands', {}).get(command_id)
                    if result and result['status'] != 'queued':
                        return result
                    await asyncio.sleep(.02)

        try:
            dashboard.enqueue('reset', 'reset', {'scenario': 'staff'})
            assert (await receipt('reset'))['status'] == 'applied'
            old_run = dashboard.snapshot['run_id']
            assert not dashboard.snapshot['running']
            assert dashboard.snapshot['metrics']['requests'] == 1
            dashboard.enqueue('fail-idle', 'fail_active', {})
            assert (await receipt('fail-idle'))['status'] == 'failed'

            dashboard.enqueue('step', 'step', {})
            dashboard.enqueue('step', 'step', {})
            dashboard.enqueue('next-step', 'step', {})
            assert (await receipt('step'))['hour'] == 1
            assert (await receipt('next-step'))['hour'] == 2

            dashboard.enqueue('award', 'milestone', {'name': 'award'})
            await receipt('award')
            async with asyncio.timeout(8):
                while dashboard.snapshot['running']:
                    await asyncio.sleep(.02)
            event_id = dashboard.snapshot['milestone_event']
            event = next(e for e in dashboard.publication[1] if e['event_id'] == event_id)
            assert milestone_matches(event, 'award')
            dashboard.enqueue('fail', 'fail_active', {})
            assert (await receipt('fail'))['status'] == 'applied'
            assert not dashboard.sim.models[event['receiver']].online

            dashboard.enqueue('new-run', 'reset', {'scenario': 'negotiation'})
            assert (await receipt('new-run'))['status'] == 'applied'
            assert dashboard.snapshot['run_id'] != old_run
            assert dashboard.snapshot['hour'] == 0
            assert all(e['run_id'] != old_run for e in dashboard.publication[1])
        finally:
            dashboard.stop = True
            await loop

    asyncio.run(test())


@pytest.mark.parametrize('name', ['normal', 'scarce', 'exam', 'late', 'on-time'])
def test_scenario_presets(tmp_path, name):
    async def test():
        sim = Simulation(tmp_path)
        await sim.start()
        try:
            preset = Preset(name)
            await preset.load(sim)
            for _ in range(115):
                await sim.step()
                await preset.advance(sim)
            metrics = sim.snapshot()['metrics']
            assert metrics['conflicts'] == 0
            assert sim.models[preset.first].fulfilled_at is not None
            assert metrics['requests'] == {'normal': 1, 'scarce': 2, 'exam': 6, 'late': 3, 'on-time': 3}[name]
            if name == 'normal':
                assert sim.models[preset.first].state == 'completed'
                assert sim.models['computing'].copies['AI001-C01']['status'] == 'available'
            if name == 'exam':
                assert sim.models['computing'].demand == 'high'
            if name == 'late':
                assert sim.models[preset.first].returned_at >= 96
                assert any(r['status'] == 'cancelled' for r in sim.models['computing'].reservations.values())
            if name == 'on-time':
                assert sim.models[preset.first].returned_at < 55
        finally:
            await sim.stop()

    asyncio.run(test())
