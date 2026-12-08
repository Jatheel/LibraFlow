'use strict';

const $ = id => document.getElementById(id);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
}[c]));
const pretty = value => String(value ?? '').replaceAll('_', ' ');
const show = (value, unit = '') => value == null ? 'N/A' : value + unit;
const labels = {
  normal: 'Normal loan', negotiation: 'Negotiation', scarce: 'Scarce copy',
  staff: 'Staff failure', exam: 'Exam rush', late: 'Late return', 'on-time': 'On-time control'
};
const roleInfo = {
  reader: ['Library user', 'Obtain a suitable loan by latest start', 'Agreement and waiting time', 'Titles, sections and desks', 'Negotiate, request checkout and return', 'Offers, queues, clock and confirmation'],
  section: ['Library collection', 'Allocate its copies and coordinate retrieval and shelving', 'Match, duration, availability', 'Local copies, readers and staff', 'Offer, reserve, authorize, award', 'Demand, requests, bids and completions'],
  librarian: ['Library operations', 'Complete feasible work at local cost', 'Time, load and skill cost', 'Tasks and section owners', 'Bid, refuse and complete work', 'CFP, award, cancellation and clock'],
  lending: ['Library operations', 'Process valid checkouts', 'Valid transactions and queue size', 'Reader queue and owning sections', 'Query authorization and confirm', 'Reader requests and section replies'],
  return: ['Library operations', 'Register returned copies', 'Valid returns and queue size', 'Reader queue and owning sections', 'Register and acknowledge returns', 'Reader requests and section replies'],
  directory: ['Library services', 'Keep service discovery current', 'Fresh matching entries', 'Service registry', 'Register, expire and answer queries', 'Registrations, heartbeats and clock'],
  environment: ['Demo operator', 'Apply scenario inputs', 'Requested inputs and clock', 'Simulated library', 'Introduce demand and availability changes', 'Operator controls']
};

let state = {}, tab = 'overview', selected = '', thread = '', selectedEvent = null;
let events = [], olderHistoryMissing = false, busy = '', commandStarting = false, lastMilestone = '';
const markup = new WeakMap();

function html(node, value) {
  if (markup.get(node) === value) return;
  const open = new Set([...node.querySelectorAll('details[open]')].map(d => d.querySelector('summary')?.textContent));
  markup.set(node, value);
  node.innerHTML = value;
  for (const detail of node.querySelectorAll('details')) {
    if (open.has(detail.querySelector('summary')?.textContent)) detail.open = true;
  }
}

function keyed(parent, rows, render, tag = 'div') {
  const existing = new Map([...parent.children].map(node => [node.dataset.key, node]));
  let next = parent.firstElementChild;
  for (const [key, value] of rows) {
    const node = existing.get(key) || document.createElement(tag);
    node.dataset.key = key;
    const focused = node.contains(document.activeElement);
    if (!focused) html(node, render(value));
    if (node !== next) parent.insertBefore(node, next);
    next = node.nextElementSibling;
    existing.delete(key);
  }
  for (const node of existing.values()) node.remove();
}

function status(text) {
  $('commandStatus').textContent = text;
}

async function command(kind, args = {}) {
  if (busy || commandStarting || !state.run_id) return;
  commandStarting = true;
  status(`${pretty(kind)} queued…`);
  try {
    const id = crypto.randomUUID();
    const response = await fetch('/api/command', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({kind, args, command_id: id})
    });
    const data = await response.json();
    if (!response.ok) throw Error(data.error);
    busy = data.command_id;
  } catch (error) {
    status(error.message);
  } finally {
    commandStarting = false;
  }
}

function setTab(name) {
  tab = name;
  document.querySelectorAll('.tab').forEach(section => section.hidden = section.id !== tab);
  document.querySelectorAll('[data-tab]').forEach(button => {
    const active = button.dataset.tab === tab;
    button.classList.toggle('selected', active);
    if (active) $('heading').textContent = button.textContent.trim().slice(2).trim();
    button.setAttribute('aria-current', active ? 'page' : 'false');
  });
  draw();
}

function agentButton(name, detail = '', node = false) {
  const label = esc(pretty(name));
  return `<button type="button" class="${node ? 'agent-node' : 'text-button'}" data-agent="${esc(name)}" aria-pressed="${name === selected}">${label}${detail ? `<small>${esc(detail)}</small>` : ''}</button>`;
}

function threadButton(id, label = 'Open conversation') {
  return id ? `<button class="text-button" data-thread="${esc(id)}">${esc(label)}</button>` : '';
}

function downloadTimeline() {
  const related = new Set([thread, ...taskContext(thread).map(t => t.key)]);
  const header = ['run_id', 'event_id', 'time', 'kind', 'sender', 'receiver', 'thread', 'protocol', 'performative', 'status', 'summary'];
  const records = evidenceRows(events).filter(e => related.has(e.thread)).map(e => ({...e, summary: describe(e)}));
  const field = value => '"' + String(value ?? '').replaceAll('"', '""') + '"';
  const text = [header.join(','), ...records.map(e => header.map(key => field(e[key])).join(','))].join('\r\n');
  const url = URL.createObjectURL(new Blob([text], {type: 'text/csv;charset=utf-8'}));
  const link = document.createElement('a');
  link.href = url;
  link.download = `libraflow-${thread}-timeline.csv`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function options(node, items, placeholder) {
  const previous = node.value;
  html(node, `<option value="">${esc(placeholder)}</option>` + items.map(a =>
    `<option value="${esc(a.name)}">${esc(pretty(a.name))}</option>`).join(''));
  if (items.some(a => a.name === previous)) node.value = previous;
}

function describe(event) {
  if (event.kind === 'decision') return event.action;
  if (event.kind === 'state') return `${event.before} → ${event.after}`;
  if (event.kind === 'external') return `${event.action} · ${event.detail}`;
  const c = event.content;
  const p = event.performative;
  if (event.protocol === 'libraflow-loan-v1') {
    if (p === 'cfp') return `Requests ${c.book} for ${c.preferred}d, minimum ${c.minimum}d, latest start H${c.latest}`;
    if (p === 'propose') return event.sender_role === 'reader'
      ? `Counters for ${c.days} days`
      : `Offers ${c.days} days for ${c.copy_id} · H${c.start}–H${c.end}`;
    if (p === 'accept-proposal') return 'Accepts loan offer';
    if (c.event === 'reserved') return `Confirms ${c.days} days reserved · H${c.start}–H${c.end}`;
    if (c.event === 'ready') return 'Copy ready for checkout';
  }
  if (event.protocol === 'fipa-contract-net') {
    const what = `attempt ${c.attempt}`;
    if (p === 'cfp') return `Calls for bids to ${c.type} ${c.copy_id} · ${what}`;
    if (p === 'propose') return `Bids ${c.hours}h · cost ${c.cost} · ${what}`;
    if (p === 'accept-proposal') return `Awards ${c.type} · ${what}`;
    if (p === 'reject-proposal') return `Rejects bid · ${what}`;
    if (p === 'cancel') return `Cancels assignment · ${what}`;
    if (c.event === 'completed') return `Reports task completion · ${what}`;
    return `${c.reason || p} · ${what}`;
  }
  if (c.event === 'checked-out' || c.event === 'checkout-authorized') {
    return c.ok ? `Checked out at H${c.checkout_at} · ${c.end - c.checkout_at}h remaining` : 'Checkout declined';
  }
  if (c.event === 'return-registered') return c.ok ? 'Section registered physical return' : 'Return declined';
  if (c.event === 'returned') return 'Desk confirms return';
  return c.reason || c.event || p;
}

function isHeartbeat(event) {
  return event.content?.event === 'heartbeat';
}

function receivedMessages(source = events) {
  return source.filter(e => e.kind === 'message' && e.status === 'handled');
}

function evidenceRows(source) {
  return source.filter(e => (e.status === 'handled' || e.status === 'failed' || e.kind !== 'message') && !isHeartbeat(e));
}

function drawFloor() {
  const agents = state.agents;
  function nodes(id, roles, detail) {
    keyed($(id), agents.filter(a => roles.includes(a.role)).map(a => [a.name, a]),
      a => agentButton(a.name, a.online ? detail(a) : 'Offline', true));
  }
  nodes('readers', ['reader'], a => `${a.need.book} · ${a.state}`);
  nodes('workload', ['librarian', 'lending', 'return'], a => a.role === 'librarian'
    ? `${a.state} · ${Math.round(a.workload * 100)}% load` : `${a.queue} in queue`);
  nodes('services', ['directory', 'environment'], a => a.role === 'directory' ? 'Service discovery' : 'Scenario inputs');
  keyed($('floor'), agents.filter(a => a.role === 'section').map(a => [a.name, a]), a => {
    const copies = Object.values(a.copies);
    const reservations = Object.values(a.reservations).filter(r => r.status === 'reserved');
    return `<div class="section">${agentButton(a.name, a.online ? `${a.demand} demand` : 'Offline', true)}
      <div class="shelves">${copies.map(copy => `<div class="shelf ${copy.status === 'on-loan' ? 'loan' : copy.status === 'returned' ? 'return' : ''}" title="${esc(copy.title + ' · ' + copy.status)}"><i></i><i></i><i></i></div>`).join('')}</div>
      <div class="sectionmeta"><span>${copies.filter(copy => copy.status === 'available').length}/${copies.length} physically available</span><span>${reservations.length} reserved</span></div></div>`;
  });
  options($('failTarget'), agents.filter(a => a.online && !['reader', 'environment'].includes(a.role)), 'Choose agent');
  options($('borrowerTarget'), agents.filter(a => a.state === 'borrowed'), 'Choose borrower');
}

function animateFlow(batch) {
  if (tab !== 'overview') return;
  const incoming = receivedMessages(batch).filter(e => !isHeartbeat(e));
  const substantive = incoming.filter(e => e.receiver_role !== 'directory' && e.sender_role !== 'directory');
  const flow = substantive.length ? substantive : incoming;
  if (!flow.length) return;
  const last = flow.at(-1);
  $('flowCaption').textContent = `H${last.time} · ${pretty(last.sender)} → ${pretty(last.receiver)} · ${last.performative} · ${describe(last)}${incoming.length > 1 ? ` · ${incoming.length} handled this poll` : ''}`;
  if (!$('motion').checked || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const svg = $('links');
  const graph = $('topology').getBoundingClientRect();
  for (const event of flow.slice(-2)) {
    const source = $('topology').querySelector(`[data-agent="${CSS.escape(event.sender)}"]`);
    const target = $('topology').querySelector(`[data-agent="${CSS.escape(event.receiver)}"]`);
    if (!source || !target) continue;
    const a = source.getBoundingClientRect(), b = target.getBoundingClientRect();
    const line = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    const x1 = a.x + a.width / 2 - graph.x, x2 = b.x + b.width / 2 - graph.x;
    const y1 = (a.y < b.y ? a.bottom : a.top) - graph.y;
    const y2 = (a.y < b.y ? b.top : b.bottom) - graph.y;
    line.setAttribute('d', `M${x1} ${y1} Q${x1 + 24} ${(y1 + y2) / 2} ${x2} ${y2}`);
    line.setAttribute('marker-end', 'url(#arrow)');
    if (event.protocol === 'libraflow-directory') line.classList.add('discovery-link');
    svg.append(line);
    setTimeout(() => line.remove(), 750);
  }
}

function currentLoan(id) {
  return state.agents.flatMap(a => Object.entries(a.reservations || {}).map(([key, loan]) => ({...loan, key, section: a.name})))
    .find(r => r.key === id);
}

function taskContext(id) {
  return state.agents.flatMap(a => Object.entries(a.tasks || {}).map(([key, task]) => ({...task, key, section: a.name})))
    .filter(t => t.key === id || t.loan === id);
}

function loanEvidence(loan) {
  if (!loan) return '';
  const copyLoans = Object.entries(state.agents.find(a => a.name === loan.section).reservations)
    .filter(([, other]) => other.copy_id === loan.copy_id).sort((a, b) => a[1].start - b[1].start);
  return `<h3>${esc(loan.copy_id)} reservation ledger</h3><div class="tablewrap"><table><thead><tr><th>Reader</th><th>Reserved interval</th><th>Physical checkout</th><th>Status</th></tr></thead><tbody>
    ${copyLoans.map(([id, r]) => `<tr><td>${threadButton(id, pretty(r.reader))}</td><td>H${r.start}–H${r.end}</td>
      <td>${r.checkout_at == null ? 'Pending' : `H${r.checkout_at} · ${r.end - r.checkout_at}h to due`}</td><td>${esc(r.status)}</td></tr>`).join('')}
    </tbody></table></div>`;
}

function contractEvidence(task, entries) {
  const bids = entries.filter(e => e.thread === task.key && e.protocol === 'fipa-contract-net' &&
    ['propose', 'refuse'].includes(e.performative) && e.status === 'handled');
  const rows = bids.map(e => {
    const c = e.content;
    const outcome = entries.find(a => a.thread === task.key && a.receiver === e.sender &&
      a.content?.attempt === c.attempt && ['accept-proposal', 'reject-proposal'].includes(a.performative) && a.status === 'handled');
    return `<tr><td>${c.attempt}</td><td>${esc(pretty(e.sender))}</td><td>${show(c.hours, 'h')}</td>
      <td>${show(c.load)}</td><td>${show(c.skill_penalty)}</td><td>${show(c.cost)}</td>
      <td>${esc(c.reason || (outcome ? outcome.performative === 'accept-proposal' ? 'Awarded' : 'Rejected' : 'No award observed'))}</td></tr>`;
  }).join('');
  return `<h3>${esc(task.type)} · ${esc(task.copy_id)}</h3>
    <p>${esc(task.status)} · attempt ${task.attempt} ${task.winner ? `· ${esc(pretty(task.winner))}` : ''} ${threadButton(task.key, 'Task thread')} ${threadButton(task.loan, 'Loan thread')}</p>
    ${rows ? `<div class="tablewrap"><table><thead><tr><th>Try</th><th>Librarian</th><th>ETA</th><th>Load</th><th>Skill penalty</th><th>Cost</th><th>Outcome</th></tr></thead><tbody>${rows}</tbody></table></div><p class="muted">The section ranks feasible bids by cost. Load and skill can outweigh a shorter ETA.</p>` : '<p>Waiting for recorded bids.</p>'}`;
}

function decisionEvidence(event) {
  if (!event) return '';
  const {need, candidates, rejected, weights, selected: choice} = event;
  const rows = Array.isArray(candidates) ? candidates : [];
  return `<div class="decision"><b>${esc(event.action)}</b><p>${esc(event.reason)}</p>
    ${event.demand ? `<p>${esc(event.demand)} demand · local limit ${event.limit} days</p>` : ''}
    ${need ? `<p>${need.minimum}–${need.preferred} days · start H${need.start}–H${need.latest}</p>` : ''}
    ${choice ? `<p>Selected ${esc(typeof choice === 'string' ? pretty(choice) : choice.copy_id)}</p>` : ''}
    ${weights ? `<p>Weights · ${Object.entries(weights).map(([k, v]) => `${esc(k)} ${v}`).join(' · ')}</p>` : ''}
    ${rows.length ? `<ul>${rows.map(row => `<li>${esc(pretty(row.section || row.copy_id))} · ${row.days} days · H${row.start} · utility ${row.utility ?? row.section_utility}</li>`).join('')}</ul>` : ''}
    ${rejected && Object.keys(rejected).length ? `<p>Rejected · ${esc(Array.isArray(rejected) ? rejected.join(', ') : Object.entries(rejected).map(([k, v]) => `${k}: ${v}`).join(' · '))}</p>` : ''}
    </div>`;
}

function eventLine(event) {
  const people = event.receiver ? `${pretty(event.sender)} → ${pretty(event.receiver)}` : pretty(event.sender);
  return `<button data-event="${event.event_id}" class="event-button ${event.event_id === selectedEvent ? 'selected' : ''}">
    <small>H${event.time} · ${esc(people)}${event.status === 'failed' ? ' · FAILED' : ''}</small>
    ${esc(describe(event))}</button>`;
}

function drawEvidence(id) {
  const panel = $(id);
  const chosen = events.find(e => e.event_id === selectedEvent);
  const loan = currentLoan(thread);
  const tasks = taskContext(thread);
  const related = new Set([thread, ...tasks.map(t => t.key)]);
  const entries = evidenceRows(events.filter(e => related.has(e.thread)))
    .filter(e => e.kind !== 'message' || e.protocol !== 'libraflow-directory');
  const timeline = events.filter(e => {
    if (!related.has(e.thread) || e.protocol === 'libraflow-directory') return false;
    if (e.kind === 'decision') return ['waiting-for-staff', 'expired', 'failed'].includes(e.action);
    if (!['received', 'failed'].includes(e.status)) return false;
    if (e.protocol === 'libraflow-loan-v1' && loan && ![e.sender,e.receiver].includes(loan.section)) return false;
    return !['queue', 'checkout-status'].includes(e.content?.event);
  });
  if (!panel.firstChild) panel.innerHTML = '<div class="thread-context"></div><div class="timeline"></div><div class="thread-details"></div>';
  const [context, lines, detail] = panel.children;
  html(context, thread ? `<p class="muted thread-name">${esc(thread)}</p>${entries.length ? '<button type="button" class="text-button" data-download-timeline>Timeline CSV</button>' : ''}` : '<p>Select a recent event or open a conversation in Message space.</p>');
  keyed(lines, timeline.slice(-55).map(e => [String(e.event_id), e]), eventLine);
  if (!detail.contains(document.activeElement)) html(detail, thread ? [
    !entries.length ? '<p>Waiting for retained conversation evidence.</p>' : '',
    olderHistoryMissing ? '<p class="muted">Older events are available in the full trace.</p>' : '',
    chosen?.kind === 'decision' ? decisionEvidence(chosen) : '',
    chosen?.kind === 'message' ? `<p><b>${esc(chosen.performative)}</b> · ${esc(chosen.status)}${chosen.reason ? ` · ${esc(chosen.reason)}` : ''}</p><pre>${esc(JSON.stringify(chosen.content, null, 2))}</pre>` : '',
    chosen?.kind === 'state' ? `<p>${esc(chosen.reason)}</p>` : '',
    loanEvidence(loan), ...tasks.map(t => contractEvidence(t, entries))
  ].join('') : chosen ? eventLine(chosen) : '');
}

function drawMessages() {
  const search = $('filter').value.toLowerCase();
  const p = $('performative').value, statusFilter = $('messageStatus').value;
  const latest = new Map();
  for (const e of events) {
    if (e.kind !== 'message' || statusFilter && e.status !== statusFilter) continue;
    latest.set(e.message_id, e);
  }
  const rows = [...latest.values()].filter(e => ($('heartbeats').checked || !isHeartbeat(e)) &&
    (!p || e.performative === p) && JSON.stringify(e).toLowerCase().includes(search));
  $('messageCount').textContent = `${rows.length} matches in window · ${state.metrics.messages} sends`;
  keyed($('messagesBody'), rows.slice(-120).reverse().map(e => [e.message_id, e]), e =>
    `<td>H${e.time}</td><td>${agentButton(e.sender)} → ${esc(pretty(e.receiver))}</td><td>${esc(e.performative)}
    <small>${esc(e.status)}</small></td><td>${threadButton(e.thread, e.protocol)}
    <details><summary>${esc(describe(e))}</summary><pre>${esc(JSON.stringify(e.content, null, 2))}</pre></details></td>`, 'tr');
  drawEvidence('messageEvidence');
}

function agentContext(agent) {
  const [master, goal, performance, environment, actuators, sensors] = roleInfo[agent.role];
  const last = events.findLast(e => e.sender === agent.name && e.kind === 'decision');
  const recent = receivedMessages().filter(e => e.receiver === agent.name || e.sender === agent.name).filter(e => !isHeartbeat(e)).slice(-5).reverse();
  const knowledge = agent.need ? `${agent.need.book} · prefers ${agent.need.preferred} days · minimum ${agent.need.minimum} · latest H${agent.deadline}`
    : agent.copies ? `${Object.keys(agent.copies).length} copies · ${agent.demand} demand · ${Object.keys(agent.tasks).length} tasks`
      : agent.skills ? `${Math.round(agent.workload * 100)}% load · skills ${agent.skills.join(', ')}`
        : agent.registry ? `${Object.keys(agent.registry).length} recorded registrations`
          : agent.queue == null ? 'Scenario, seed and clock' : `${agent.queue} queued · ${agent.completed} completed`;
  const associated = Object.keys(agent.tasks || {}).map(id => threadButton(id, id));
  if (agent.thread && (agent.agreement || agent.need)) associated.push(threadButton(agent.thread, 'Reader loan thread'));
  return `<h3>${esc(pretty(agent.name))} · ${esc(agent.role)}</h3><p>${agent.online ? esc(agent.state) : 'Offline'} · ${esc(agent.reason)}</p>
    <dl class="agent-facts"><dt>Serves</dt><dd>${master}</dd><dt>Goal</dt><dd>${goal}</dd><dt>Local knowledge</dt><dd>${esc(knowledge)}</dd>
    <dt>Latest input</dt><dd>${esc(recent.find(e => e.receiver === agent.name) ? describe(recent.find(e => e.receiver === agent.name)) : 'Waiting for a recorded message')}</dd></dl>
    ${associated.length ? `<div class="buttons">${associated.slice(-8).join('')}</div>` : ''}
    ${decisionEvidence(last)}
    <details><summary>PEAS</summary><dl class="agent-facts"><dt>Performance</dt><dd>${performance}</dd><dt>Environment</dt><dd>${environment}</dd><dt>Actuators</dt><dd>${actuators}</dd><dt>Sensors</dt><dd>${sensors}</dd></dl></details>
    <details><summary>Relevant messages</summary>${recent.map(eventLine).join('') || '<p>None observed.</p>'}</details>`;
}

function drawAgents() {
  let agent = state.agents.find(a => a.name === selected) || state.agents.find(a => a.role === 'section');
  keyed($('agentList'), state.agents.map(a => [a.name, a]), a => agentButton(a.name, `${a.role} · ${a.online ? a.state : 'offline'}`, true));
  $('agentTitle').textContent = 'Local agent state';
  $('agentDescription').textContent = 'Observer view';
  if (!$('agentSummary').contains(document.activeElement)) html($('agentSummary'), agentContext(agent));
  $('agentDetails').textContent = JSON.stringify(agent, null, 2);
}

function drawAnalytics() {
  const names = {
    book_utilization: 'Loan copy-hours utilized', average_wait: 'Mean arrival-to-checkout (fulfilled only)',
    deadline_satisfaction: 'All requests checked out by deadline', negotiations: 'Reader counteroffers',
    negotiation_attempts: 'Loan conversations opened', agreements: 'Reservations committed',
    recoveries: 'Tasks completed after a retry', recovery_attempts: 'Contract retry attempts',
    recovery_latency: 'Mean recovered task age at completion', messages: 'Message sends attempted',
    average_service_wait: 'Mean service wait (fulfilled only)', agreement_rate: 'Reservations per loan conversation',
    recovery_success: 'Retried tasks completed', messages_handled: 'Messages handled by recipients'
  };
  const units = {book_utilization: '%', fulfillment: '%', deadline_satisfaction: '%', average_wait: 'h',
    average_service_wait: 'h', agreement_rate: '%', recovery_success: '%', recovery_latency: 'h'};
  html($('metrics'), Object.entries(state.metrics).map(([key, value]) =>
    `<div class="metric"><span>${esc(names[key] || pretty(key))}</span><b>${show(value, units[key])}</b></div>`).join(''));
  $('benchmark').textContent = state.benchmark_running ? 'Experiments running…' : 'Run paired experiments';
  $('benchmark').disabled = state.benchmark_running;
  const rows = state.comparison || [];
  $('comparisonExport').hidden = !rows.length;
  html($('comparison'), rows.length ? `<h3>Paired results · Local transport · 240 simulated hours</h3><div class="tablewrap"><table>
    <thead><tr><th>Seed</th><th>Policy</th><th>Fulfilled</th><th>Mean wait</th><th>Sends</th><th>Conflicts</th></tr></thead>
    <tbody>${rows.map(r => `<tr><td>${r.seed}</td><td>${esc(r.mode)}</td><td>${show(r.fulfillment, '%')}</td>
    <td>${show(r.average_wait, 'h')}</td><td>${r.messages}</td><td>${r.conflicts}</td></tr>`).join('')}</tbody></table></div>` : '');
}

function draw() {
  if (!state.agents?.length) return;
  const metrics = state.metrics;
  $('transport').textContent = (state.transport === 'spade' ? 'SPADE / XMPP' : 'Local async transport') + (state.baseline ? ' · Baseline' : ' · MAS');
  $('clock').textContent = `Day ${Math.floor(state.hour / 24) + 1} · ${String(state.hour % 24).padStart(2, '0')}:00`;
  $('runConfig').textContent = `H${state.hour} simulated · Seed ${state.seed} · Run ${state.run_id.slice(0, 8)}`;
  $('runStatus').textContent = state.running ? 'RUNNING' : 'PAUSED';
  $('error').textContent = state.error || state.errors.join('; ');
  $('error').hidden = !$('error').textContent;
  $('playPause').textContent = state.running ? 'Pause' : 'Play';
  if (document.activeElement !== $('speed')) $('speed').value = state.speed;
  $('milestoneStatus').textContent = [state.milestone_result, state.scenario_status].filter(Boolean).join(' · ');
  $('presetHelp').textContent = state.presets[state.scenario] || 'Choose a scenario or add a reader under Advanced controls.';
  $('staffControls').hidden = state.scenario !== 'staff';
  keyed($('presets'), Object.keys(state.presets).map(s => [s, s]), s =>
    `<button data-scenario="${s}" aria-pressed="${state.scenario === s}">${labels[s]}</button>`);
  if (!$('milestone').options.length) {
    html($('milestone'), Object.entries(state.milestones).map(([key, value]) => `<option value="${key}">${esc(value)}</option>`).join(''));
  }
  if (!$('book').options.length) {
    html($('book'), Object.entries(state.catalog).map(([key, title]) => `<option value="${esc(key)}">${esc(key + ' · ' + title)}</option>`).join(''));
  }
  if (tab === 'messages') drawMessages();
  if (tab === 'agents') drawAgents();
  if (tab === 'analytics') drawAnalytics();
  if (tab !== 'overview') return;
  html($('stats'), [
    ['Active agents', metrics.active], ['Fulfilled', `${metrics.fulfilled} / ${metrics.requests}`],
    ['Mean service wait', show(metrics.average_service_wait, 'h')], ['Reservation conflicts', metrics.conflicts],
    ['Recovered tasks', metrics.recoveries]
  ].map(([label, value]) => `<div class="stat"><span>${label}</span><b>${value}</b></div>`).join(''));
  drawFloor();
  const recent = evidenceRows(events).filter(e => e.protocol !== 'libraflow-directory').slice(-9).reverse();
  keyed($('events'), recent.map(e => [String(e.event_id), e]), eventLine);
  drawEvidence('liveEvidence');
  const agent = state.agents.find(a => a.name === selected);
  $('liveInspector').hidden = !agent;
  if (agent && !$('liveAgent').contains(document.activeElement)) html($('liveAgent'), agentContext(agent));
}

document.addEventListener('click', event => {
  const button = event.target.closest('button');
  if (!button) return;
  if (button.hasAttribute('data-download-timeline')) downloadTimeline();
  const {scenario, cmd, tab: targetTab, agent, thread: targetThread, event: eventId} = button.dataset;
  if (scenario) command('reset', {scenario});
  if (cmd) command(cmd);
  if (targetTab) setTab(targetTab);
  if (agent) {
    selected = agent;
    if (tab === 'messages') setTab('agents');
    else draw();
    if (tab === 'overview') $('liveInspector').open = true;
  }
  if (targetThread || eventId) {
    selectedEvent = Number(eventId) || null;
    thread = targetThread || events.find(e => e.event_id === selectedEvent)?.thread || '';
    if (tab === 'agents' || tab === 'analytics') setTab('overview');
    else draw();
  }
});
document.addEventListener('keydown', event => {
  if (tab !== 'overview' || event.repeat || event.altKey || event.ctrlKey || event.metaKey ||
      event.target.closest('button, input, select, textarea, a, summary, [contenteditable]')) return;
  if (event.key === ' ') {
    event.preventDefault();
    command(state.running ? 'pause' : 'play');
  } else if (event.key === 'ArrowRight') {
    event.preventDefault();
    command('step');
  }
});
$('playPause').onclick = () => command(state.running ? 'pause' : 'play');
$('resetScenario').onclick = () => command('reset', {scenario: state.scenario, baseline: state.baseline});
$('nextMilestone').onclick = () => command('milestone', {name: $('milestone').value});
$('speed').onchange = () => command('speed', {speed: Number($('speed').value)});
$('resetBase').onclick = () => command('reset', {baseline: true});
$('benchmark').onclick = () => command('benchmark');
for (const id of ['filter', 'performative', 'messageStatus', 'heartbeats']) $(id).oninput = () => state.agents && drawMessages();
$('request').onsubmit = event => {
  event.preventDefault();
  command('reader', {book: $('book').value, preferred: Number($('preferred').value),
    minimum: Number($('minimum').value), wait: Number($('wait').value), alternatives: $('alternatives').checked});
};
for (const [id, kind, target] of [
  ['failSpecific', 'fail', 'failTarget'], ['delaySpecific', 'delay', 'borrowerTarget'],
  ['extendSpecific', 'extend', 'borrowerTarget']
]) $(id).onclick = () => $(target).value ? command(kind, {name: $(target).value}) : status('Select an agent first.');

async function poll() {
  try {
    const response = await fetch(`/api/state?run=${state.run_id || ''}&since=${state.event_id || 0}`);
    if (!response.ok) throw Error(`HTTP ${response.status}`);
    const next = await response.json();
    const attached = Boolean(state.run_id);
    const reset = next.run_id !== state.run_id;
    if (reset) {
      events = []; olderHistoryMissing = false; selected = ''; thread = ''; selectedEvent = null; lastMilestone = '';
      $('flowCaption').textContent = 'Waiting for agent traffic.';
      $('links').querySelectorAll(':scope > path').forEach(line => line.remove());
    }
    const batch = next.evidence || [];
    events.push(...batch);
    olderHistoryMissing ||= next.history_truncated || events.length > 4000;
    events = events.slice(-4000);
    state = next;
    const receipt = next.commands?.[busy];
    if (receipt && receipt.status !== 'queued') {
      status(receipt.status === 'failed' ? receipt.error : `${pretty(receipt.kind)} applied at H${receipt.hour}.`);
      busy = '';
    }
    const key = `${next.milestone_event || ''}`;
    if (next.milestone_event && lastMilestone !== key) {
      const event = events.find(e => e.event_id === next.milestone_event);
      if (event) {
        selectedEvent = events.find(e => e.message_id && e.message_id === event.message_id && e.status === 'received')?.event_id || event.event_id;
        thread = event.thread;
      }
    }
    lastMilestone = key;
    if (!thread) thread = evidenceRows(events).findLast(e => e.thread?.startsWith('loan-') || e.thread?.startsWith('task-'))?.thread || '';
    draw();
    // A newly attached dashboard can inspect history without animating it.
    if (attached) animateFlow(batch);
  } catch (error) {
    $('error').hidden = false;
    $('error').textContent = 'Connection error · ' + error.message;
  }
  setTimeout(poll, 350);
}

poll();
