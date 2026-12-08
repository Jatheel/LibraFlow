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
- Contract-Net-style coordination: section discovers librarians -> CFP -> bids/refusals -> selection of lowest feasible bid -> accept/reject -> task completion inform. Attempts have deadlines and IDs, and late responses from previous attempts are ignored. MAS can reissue up to four attempts; baseline does not reassign failed contracts. Physical tasks are simulated as completion events; no physical robot is claimed.
- Checkout: reader queries lending counters -> chooses smallest reported queue -> asks selected counter -> counter requests authorization from owning section -> confirmation. Section checks copy ID, reader, readiness and current physical state. Return reverses flow, triggers a reshelving task.

## Local utility

Reader: 0.45 × duration satisfaction + 0.35 × waiting satisfaction + 0.20 × match. Hard constraints checked first. Waiting satisfaction normalizes against acceptable start window. Exact match=1, approved substitute=.65.

Section: 0.50 × match + 0.30 × duration relative to local preferred limit + 0.20 × early-start satisfaction. Max feasible duration 14 days normal, 5 days initially under exam demand; possible negotiated concession up to 7 days. The section's serialized mailbox protects its own reservations.

Librarian: lower cost is better: 0.50 × normalized task hours (6-hour scale) + 0.30 × base load + 0.20 × skill mismatch (0 or .5). Busy or overloaded agents refuse; no agent can accept multiple concurrent jobs in this prototype. Base load is synthetic background work, not measured human productivity.

All weights, timing and policies are proposed synthetic design choices, not prescribed by the lecturer.

## PEAS / environment

Example section agent: Performance: valid fulfilled reservations, use of copies and avoidance of conflict. Environment: local section, readers and staff. Actuators: send proposals, confirmations and task calls, commit local copy status. Sensors: messages, clock and environment demand events. Software sensors and actuators need not be physical hardware.

Environment is partially observable from each agent's local view, dynamic, sequential, discrete in simulated hours and message events, multi-agent, with stochastic scenario arrivals from seeded random choice and injected disruptions. Agent decision logic is deterministic given its inputs, not trained ML. No mobile code migration occurs. Concurrent behavior is not proof of parallel CPU execution.

## Emergence and evaluation

The individual reader goals and section ledger constraints can produce a compatible allocation not explicitly hard-coded as the final reservation schedule. A librarian failure can cause autonomous rebidding. Show actual event trace before claiming these results. Compare paired scenarios with and without an initial late return if claiming a butterfly effect. Current metrics count physical checkout as fulfilled, not simply an accepted reservation. Book utilization is copy-hours on loan / eligible copy-hours. The mean wait is from request creation to checkout, including intentional advance reservations. The workload imbalance is a snapshot, not a time average. The count named recoveries measures assigned-task timeout/rebid events, not necessarily completed recoveries. Communication overhead includes discovery and heartbeats.
