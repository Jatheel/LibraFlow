import asyncio

import pytest

from libraflow.dashboard import Controller
from libraflow.full import CNP, LOAN


@pytest.fixture
def borrowing(tmp_path):
    def run(scenario):
        async def exercise():
            controller = Controller(tmp_path, 'local', 42)
            await controller.new()
            try:
                await scenario(controller, controller.sim)
            finally:
                await controller.sim.stop()

        asyncio.run(exercise())

    return run


async def request(controller, book='AI001', preferred=3, minimum=1):
    await controller.apply('borrow', dict(book=book, preferred=preferred, minimum=minimum, interactive=True))
    reader = controller.sim.models[controller.last_borrow]
    controller.pause_borrow_if_ready()
    assert reader.state == 'awaiting-approval'
    assert not controller.running
    return reader


async def decide(controller, reader, action):
    await controller.apply('borrow-decision', dict(run_id=controller.sim.trace.run_id,
                           name=reader.name, choice=reader.availability['id'], action=action))
    controller.pause_borrow_if_ready()


def test_available_now_waits_for_approval_and_checks_out(borrowing):
    async def scenario(controller, sim):
        reader = await request(controller)
        offer = reader.availability['offer']
        assert offer['start'] == sim.clock.hour and not offer['future']
        assert offer['days'] == 3
        assert not sim.models['computing'].reservations
        await decide(controller, reader, 'accept')
        await sim.step(12)
        controller.pause_borrow_if_ready()
        assert reader.state == 'borrowed' and not controller.running
        assert reader.agreement['end'] - reader.fulfilled_at == 72
        assert any(e.get('status') == 'handled' and e.get('performative') == 'accept-proposal'
                   and e.get('protocol') == CNP for e in sim.trace.events)

    borrowing(scenario)


def test_forecast_skips_current_loan_and_future_reservation(borrowing):
    async def scenario(controller, sim):
        first = sim.models[await sim.reader('AI001', 1, 1, alternatives=False)]
        next_reader = sim.models[await sim.reader('AI001', 2, 2, start=24, alternatives=False)]
        await sim.step(10)
        assert first.state == 'borrowed' and next_reader.state == 'reserved'
        first_due = first.agreement['end']
        reserved_end = next_reader.agreement['end']
        reader = await request(controller)
        assert reader.availability['offer']['start'] == reserved_end > first_due
        assert reserved_end > reader.need['latest']
        assert reader.thread not in sim.models['computing'].reservations
        await decide(controller, reader, 'accept')
        assert reader.state == 'reserved' and not controller.running
        assert reader.agreement['start'] == reserved_end
        assert reader.deadline > reserved_end and reader.need['latest'] < reserved_end
        await controller.apply('play', {'resume_borrow': True})
        await sim.step(reserved_end - sim.clock.hour + 18)
        controller.pause_borrow_if_ready()
        assert reader.state == 'borrowed' and not controller.running
        assert reader.agreement['end'] - reader.fulfilled_at == 72

    borrowing(scenario)


def test_forecast_uses_earliest_copy_when_all_are_reserved(borrowing):
    async def scenario(controller, sim):
        section = sim.models['computing']
        for days in (4, 2, 3):
            await sim.reader('PY001', days, days, alternatives=False)
            await sim.step(1)
        reservations = [r for r in section.reservations.values() if r['book'] == 'PY001']
        assert len({r['copy_id'] for r in reservations}) == 3
        earliest = min(reservations, key=lambda r: r['end'])
        reader = await request(controller, 'PY001')
        offer = reader.availability['offer']
        assert offer['future'] and offer['start'] == earliest['end']
        assert offer['copy_id'] == earliest['copy_id']

    borrowing(scenario)


def test_shorter_loan_negotiates_but_requires_approval(borrowing):
    async def scenario(controller, sim):
        await sim.command('rush', {'count': 0})
        reader = await request(controller, preferred=14, minimum=3)
        assert reader.availability['offer']['days'] == 7
        assert reader.need['preferred'] == 14 and not reader.agreement
        assert [m['content']['days'] for m in sim.trace.messages if m['thread'] == reader.thread
                and m['protocol'] == LOAN and m['performative'] == 'propose'] == [5, 9, 7]
        await sim.step(25)
        assert reader.state == 'awaiting-approval' and reader.thread not in sim.models['computing'].reservations
        await decide(controller, reader, 'cancel')
        assert reader.state == 'cancelled' and not controller.running
        assert sim.snapshot()['metrics']['pending'] == 0

    borrowing(scenario)


@pytest.mark.parametrize('book', ['RF001', 'AI001'])
def test_unavailable_for_reference_or_overdue_copy(borrowing, book):
    async def scenario(controller, sim):
        if book == 'AI001':
            name = await sim.reader(book, 1, 1, alternatives=False)
            await sim.step(10)
            await sim.command('delay', {'name': name, 'hours': 48})
            await sim.step(15)
            assert sim.models[name].state == 'borrowed'
        reader = await request(controller, book)
        assert reader.availability['offer'] is None
        await decide(controller, reader, 'alternatives')
        assert reader.state == 'awaiting-approval' and reader.availability['alternatives']
        if book == 'AI001':
            assert reader.availability['offer']['book'] == 'AI002'
            assert not reader.agreement
            await decide(controller, reader, 'accept')
            assert reader.agreement['book'] == 'AI002'
        else:
            assert reader.availability['offer'] is None
            await decide(controller, reader, 'cancel')
            assert reader.state == 'cancelled'

    borrowing(scenario)


def test_acceptance_revalidates_and_requires_approval_of_updated_offer(borrowing):
    async def scenario(controller, sim):
        reader = await request(controller)
        old_thread, old_choice = reader.thread, reader.availability['id']
        competitor = sim.models[await sim.reader('AI001', 1, 1, alternatives=False)]
        await sim.settle()
        assert competitor.state == 'reserved'
        await decide(controller, reader, 'accept')
        assert reader.state == 'awaiting-approval' and not controller.running
        assert reader.availability['offer']['start'] == competitor.agreement['end']
        assert reader.availability['notice'] and reader.availability['id'] != old_choice
        assert not reader.agreement
        assert old_thread not in sim.models['computing'].reservations
        with pytest.raises(ValueError, match='no longer current'):
            await controller.apply('borrow-decision', dict(run_id=sim.trace.run_id, name=reader.name,
                                                          choice=old_choice, action='accept'))
        assert reader.state == 'awaiting-approval'

    borrowing(scenario)
