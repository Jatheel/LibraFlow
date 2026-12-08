# Architecture and lecture alignment

## Source mapping (provided course materials)

- Multi Agent Systems-2026.pptx, slides 6–16: distributed, interconnected, dynamic, uncertain complex systems. The library models local ownership, asynchronous interaction, changing demand, arrivals and delayed returns.
- Slides 33–38, 52–75: situatedness, autonomy, adaptivity, sociability, rational agents and PEAS. Reader, section and librarian agents evaluate local alternatives; desks and directory maintain internal state. The agents are programmed, not learning agents.
- Slides 78–90: loosely coupled MAS and cooperative/self-interested views. Shared service goals with individual preferences; library agents need not know global state.
- Slides 93–102: agent platforms, FIPA and ACL. SPADE was listed on slide 95. The adapter uses ACL-style performative/protocol/thread metadata, not a claim of full formal FIPA compliance.
- Slides 109–115: Request–Resource–Message architecture, common/personal ontology. Directory supports registration, discovery and presence. Direct logical resource-request messages bypass directory allocation. The shared JSON vocabulary and catalog constitute structured domain knowledge; private state is kept by each agent.
- Slides 118–130: essential communication, coordination and negotiation. Peer-to-peer messages, application-level multicast calls for proposals, Contract-Net-style task allocation, and bounded duration constraint relaxation. No full blackboard or formal BDI implementation is claimed.
- Slides 131–132: interaction effects and decentralized architecture. Staff failure can trigger rebidding and other agents take over. A significant remote cascade from a small change is a potential butterfly effect, not established merely by the presence of dependencies.

Senior examples: ROMS.pdf pages 4–6 (SPADE, FIPA, RRM, operational agent roles), Multi Agent System - Presentation.pdf pages 3–6 (resource exchange, Mesa/Pygame visualization), Network-load-balancing-using-MAS.pdf pages 4–7 (distributed resource decisions), MAS.pdf pages 4–5 (ACL communication and cooperative adaptation). These examples inform choices; their marks and exact implementation are unknown.

## Six roles and ownership

| Agent | Owns | Observes | Acts | Objective |
|---|---|---|---|---|
| Reader | Need, preferences, offers, agreement | proposals, notifications, clock | request, counteroffer, accept, checkout, return | utility and deadline |
| Section | copies, reservations, local tasks | requests, demand, bids, returns | offer, reserve, authorize, contract, reissue | match, time, duration and capacity |
| Librarian | skill set, base load, bids, job | CFP, awards, deadlines | bid, refuse, execute, complete | workload-aware cost |
| Lending | checkout queue | reader requests, section authorizations | queue advertisement, authorization request, confirmation | valid checkout |
| Return | return queue | returns, section response | register return and confirm | valid reuse |
| Directory | service registry and last heartbeat | registration and discovery requests | register, discover, expire stale entries | communication support |

Environment is an additional control endpoint, not one of the six decision roles. Simulation controller adds/removes endpoints, emits demand/failure events and advances the clock. It can observe snapshots for metrics. It never allocates books or selects a task winner.

## Protocols

- Service discovery: register/heartbeat -> query-ref -> inform with matching agent addresses. Heartbeats refresh every 4 simulated hours and discovery excludes entries older than 12 hours. Direct messages are routed to known destination addresses. Section/librarian discovery depends on directory availability; there is no full directory or XMPP replication.
- Loan negotiation: CFP -> propose/refuse -> optional revised proposal -> accept/reject -> owning section rechecks ledger -> inform/failure. A high-demand five-day preference may be relaxed to seven days on counteroffer, but 14 days is a hard upper limit. Section cannot overrule reservation conflicts or reference-only restrictions. Reader retries until latest start. One counteroffer per negotiation conversation; multiple conversations can occur.
- Contract-Net-style coordination: section discovers librarians -> CFP -> bids/refusals -> lowest feasible cost -> accept/reject -> completion. Discovery and replies carry attempt IDs. On failure, the section cancels outstanding work and rediscovers staff with backoff capped at eight hours. Retrieval ends at the earlier of latest start or the reservation's last hour. Shelving has a 168-hour task window. Failed shelving leaves the copy unavailable. The fixed-policy baseline makes one attempt.
- Checkout: reader queries lending counters and chooses the smallest reported queue. The section checks reader, copy, readiness, physical status, latest start and the half-open reservation interval. A desk and section exchange correlated replies. The reader can query the owning section to reconcile a lost checkout confirmation. Return changes the copy to returned, then actual shelving completion makes it available. An overdue physical copy is withheld from new offers while the section awaits return.

## Clock and observation

The runtime acknowledges each endpoint's tick and settled mailboxes before the next simulated hour. Local messages use asynchronous mailboxes. SPADE exchanges use its XMPP client to send stanzas through the embedded server. A paused hour can contain several completed exchanges. A milestone identifies a real event within that hour.

The dashboard consumes observation-only snapshots and cursor-based events. Each run has a unique ID, and each event has an increasing ID. Attempted and routed describe sender progress. Received and handled come from the endpoint that processed the message. Decision records preserve local utility inputs, bids and reasons. JSONL retains the complete run while the dashboard uses a bounded history window.

## Local utility

Reader: 0.45 × duration satisfaction + 0.35 × waiting satisfaction + 0.20 × match. Hard constraints checked first. Waiting satisfaction normalizes against acceptable start window. Exact match=1, approved substitute=.65.

Section: 0.50 × match + 0.30 × duration relative to local preferred limit + 0.20 × early-start satisfaction. Max feasible duration 14 days normal, 5 days initially under exam demand; possible negotiated concession up to 7 days. The section's serialized mailbox protects its own reservations.

Librarian: lower cost is better: 0.50 × normalized task hours (6-hour scale) + 0.30 × base load + 0.20 × skill mismatch (0 or .5). Busy or overloaded agents refuse; no agent can accept multiple concurrent jobs in this prototype. Base load is synthetic background work, not measured human productivity.

All weights, timing and policies are proposed synthetic design choices, not prescribed by the lecturer.

## PEAS / environment

Example section agent: Performance: valid fulfilled reservations, use of copies and avoidance of conflict. Environment: local section, readers and staff. Actuators: send proposals, confirmations and task calls, commit local copy status. Sensors: messages, clock and environment demand events. Software sensors and actuators need not be physical hardware.

Environment is partially observable from each agent's local view, dynamic, sequential, discrete in simulated hours and message events, multi-agent, with stochastic scenario arrivals from seeded random choice and injected disruptions. Agent decision logic is deterministic given its inputs, not trained ML. No mobile code migration occurs. Concurrent behavior is not proof of parallel CPU execution.

## Emergence and evaluation

Fulfillment counts physical checkouts. Arrival-to-checkout wait includes intentional advance booking time. Service wait starts at the later of request creation and the requested start hour. Both means use fulfilled requests. Utilization divides physical loan copy-hours by lendable copy-hours. Recovery counts tasks completed after a retry. Recovery latency measures time from task creation to its completion. Workload spread is a current sample. Communication overhead includes discovery and heartbeats. The paired late-return run shows a delay on the scarce copy and an unchanged Maths checkout. See the measured results in [Verification](VERIFICATION.md).
