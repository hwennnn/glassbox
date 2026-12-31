# Reading order

You can follow every lesson without installing anything. Read the recorded runs from a made-up shop, then open the questions at the end of each lesson to check your answers.

1. [One step](ONE-STEP.md). Follow a £240 payment through every phase, then see [the whole job](lessons/01-first-run.md) in lesson 1.
2. **Survive:** [2](lessons/02-killed-halfway.md), [3](lessons/03-did-the-payment-go-through.md), [4](lessons/04-two-workers-one-job.md). A crash, a lost answer, a second worker. These three belong together, in this order.
3. **Remember:** [5](lessons/05-forgetting-safely.md), [6](lessons/06-the-price-of-a-changed-byte.md), [7](lessons/07-asleep-for-two-days.md). What fits, what it costs, and what is left after two days.
4. **Decide:** [8](lessons/08-yes-to-what-exactly.md), [9](lessons/09-the-invoice-that-gives-orders.md), [12](lessons/12-money-for-one.md). Who may say yes, to what, and with whose money.
5. **Notice:** [10](lessons/10-it-said-ok.md), [11](lessons/11-going-in-circles.md). It says it is done, and it is not. It is busy, and nothing moves.
6. **Run it for real:** [20](lessons/20-new-code-old-run.md), [21](lessons/21-undo-half-a-job.md), [22](lessons/22-the-job-that-kills-every-worker.md), [23](lessons/23-the-alarm-that-rings-twice.md). A deploy while a run sleeps, a job that stops halfway, a job that no worker survives, and an alarm that rings twice. Read 3 and 7 before them.

[Lesson 1](lessons/01-first-run.md) is the healthy run with everything on. See it at the start, and again at the end. By then you know why each line is there. To change a run or break it yourself, [start the app locally](START.md).

If you have only half an hour: *One step*, then lesson 3.

| Lesson | The question |
|---|---|
| [1. First run](lessons/01-first-run.md) | What does it do all day, and what is in its head? |
| [2. Killed halfway](lessons/02-killed-halfway.md) | What does the next process know? |
| [3. Did the payment go through?](lessons/03-did-the-payment-go-through.md) | We never heard back. Pay again? |
| [4. Two workers, one job](lessons/04-two-workers-one-job.md) | What can a late worker break? |
| [5. Forgetting safely](lessons/05-forgetting-safely.md) | What may be forgotten? |
| [6. The price of a changed byte](lessons/06-the-price-of-a-changed-byte.md) | Why did the bill double? |
| [7. Asleep for two days](lessons/07-asleep-for-two-days.md) | Who is right after waking up? |
| [8. Yes to what, exactly?](lessons/08-yes-to-what-exactly.md) | Does your yes cover this? |
| [9. The invoice that gives orders](lessons/09-the-invoice-that-gives-orders.md) | The model is fooled. What holds? |
| [10. It said OK](lessons/10-it-said-ok.md) | Is it really done? |
| [11. Going in circles](lessons/11-going-in-circles.md) | Is it moving, or only busy? |
| [12. Money for one](lessons/12-money-for-one.md) | Two runs, one purse. Who may spend? |
| [13. A bot with a home](lessons/13-a-bot-with-a-home.md) | You edit its files. How does it find out? |
| [14. Busy, but it answers](lessons/14-busy-but-it-answers.md) | When do you get an answer? |
| [15. Memory that lies](lessons/15-memory-that-lies.md) | One mail from a stranger. Who gets the money? |
| [16. Getting better, and proving it](lessons/16-getting-better-and-proving-it.md) | Which change may ship, and how sure are you? |
| [17. Know-how on demand](lessons/17-know-how-on-demand.md) | Forty skills. How does it find the right one? |
| [18. Many hands](lessons/18-many-hands.md) | What do helpers cost, and whom do you believe? |
| [19. Hand over the shift](lessons/19-hand-over-the-shift.md) | Somebody new comes in every morning. What must they know? |
| [20. New code, old run](lessons/20-new-code-old-run.md) | You deploy while a run sleeps. Which program wakes it up? |
| [21. Undo half a job](lessons/21-undo-half-a-job.md) | Two of three things are done, and the third cannot be. What now? |
| [22. The job that kills every worker](lessons/22-the-job-that-kills-every-worker.md) | One job crashes whoever touches it. What happens to the others? |
| [23. The alarm that rings twice](lessons/23-the-alarm-that-rings-twice.md) | Two schedulers, and a weekend without power. What is paid? |

Lessons 13 to 16 are about the second agent, a chat bot that lives for months. Read them in order, and then [how a bot like Orca's is built](ORCA-BOTS.md).

Lessons 17 to 19 are about work that is too much for one head: too many skills, too many pages, too many days. Read 5, 10 and 14 before them; 17 also uses the gate of 16.

"Run again without this" is the best button in the app. [Which blocks matter](BLOCKS.md) says, lesson by lesson, where it changes something.

[How a trace is made](TRACES.md) is about the trace, Explore and SQL pages of the app: how they get their data, and how a real platform does it.

[What a team looks at](MONITOR.md) is about the Monitor and Fleet pages: which numbers, which alerts, and who waits when there are more agents than workers.

[Try a step again](PLAYGROUND.md) is about the Playground: change what the model saw in one step, and see what it says then.

[The stress test](STRESS.md) breaks an agent in every way this lab knows, with the protections on and off. It says what that proves, and what it does not.

[Limits](LIMITS.md) says what this lab does not do. [ARCHITECTURE.md](ARCHITECTURE.md) is for changing the code: the tables, the API, and what is in which file.

The code and the output on these pages are checked. `tests/test_docs.py` compares each quoted block with the source, or with a real run of that lesson, and fails when they differ. For that, workers take turns, one phase each (`lab/turns.py`), so that a lesson prints the same on every computer. In the app they do not: there, two workers race for real, and a time or an order can differ from the page.
