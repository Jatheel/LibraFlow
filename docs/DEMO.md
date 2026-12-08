# Viva demonstration

Start the browser dashboard with `python main.py --transport local`. The dashboard opens on **Borrow a book**. The browser flow is a simplified demonstration; the other tabs expose the multi-agent simulation and its evidence.

## Borrowing flow

1. Select a title and preferred borrowing period. Expand **Loan preferences** to set the minimum acceptable duration and latest checkout.
2. Select **Check availability**. The section agents search their own copy ledgers and return the earliest feasible offer they know.
3. Choose **Borrow now**, accept a shorter loan, reserve an expected future date, search related titles, or cancel. An offer that changes before confirmation is presented again for approval.
4. For a future reservation, select **Continue to checkout** when ready. After checkout, select **Continue to simulated return** to run through the return process.
5. Expand **Agent responses** to inspect the actual messages for the request. Select **View message space** to filter the broader trace, or open **Agent inspector** to review each agent's local state and decision reason.

## MAS views

- **Live simulation:** Select **Load demo requests**, then **Run**. Use **+1 hour** or the speed control to advance the simulation. The environment controls can change demand, disconnect agents, add staff, delay returns, or request extensions; they do not choose resource allocations.
- **Message space:** Filter actual messages by sender, content, performative, or thread. Expand a row to inspect its payload.
- **Agent inspector:** Show an agent's local knowledge, tasks, and decision reasons. The inspector is observational; decisions remain with the agents.
- **Evaluation:** Run paired baseline experiments and discuss the measured results. Results depend on the seed and asynchronous scheduling; the baseline is deliberately simple and does not establish that MAS outperforms all centralized methods.

For a short viva, demonstrate one book request first, then show its agent messages and the owning section's copy state in **Live simulation**. Use the other tabs to explain local decision-making and the measured comparison. The browser dashboard defaults to SPADE/XMPP; use the explicitly labelled local transport if the embedded XMPP setup is unavailable, and do not claim an optional runtime was tested unless it was.
