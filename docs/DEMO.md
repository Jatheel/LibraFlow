# Viva demonstration

Start `python main.py --transport local` or `.\.venv\Scripts\python.exe main.py --transport spade`. Confirm the transport, seed and run ID on screen. Each preset opens a fresh paused run. The clock advances only on Play, Step hour or Next milestone. Agents can complete multiple exchanges within the paused hour.

| Preset | What to show |
|---|---|
| Normal loan | Select Physical checkout as the next milestone. Show the actual checkout hour and the reserved interval. Play through return and shelving, then check the physical copy state. |
| Negotiation | Select Reader counteroffer and press Next milestone. The observed AI001 conversation offers 5 days, counters for 9, and settles at 7. Select the reader or Computing to explain preferences, local demand and utility. The reservation and physical checkout are separate events. |
| Scarce copy | Inspect the AI001 reservation ledger after the second request arrives. Explain how the owning section preserves non-overlap or leaves a request unmet. |
| Staff failure | Select Task award and press Next milestone. Compare librarian bids, disconnect the assigned worker, then add a replacement. Select Task retry or expiry and Task completion to show the subsequent attempt. |
| Exam rush | Follow the initial offer, then compare high-demand proposals after the environment injects the rush. |
| Late return / On-time control | Run both presets with the same seed and horizon. Compare the second AI001 checkout and the independent Maths checkout. The measured pair is in Verification. |

On the live screen, Space toggles play and pause. Right Arrow steps one simulated hour when focus is outside controls. Use Message space for performative, role, protocol, thread and status filters. Use Conversation evidence for the selected timeline CSV, and Evaluation for live or baseline CSV exports. Advanced controls provide manual requests, demand, failure, replacement, return delays and extensions.

For a 4-6 minute viva, start with Normal loan, spend most of the time on Negotiation and Staff failure, then explain the paired result and the section-owned ledger. Play or step manually if a milestone times out. For transport issues, use the explicitly labelled Local mode and inspect the saved JSONL trace separately.
