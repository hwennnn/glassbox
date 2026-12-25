# What a team looks at

A trace answers "what did this run do?". Somebody who looks after many runs asks other questions first: does one of them need me, is it getting worse, and who waits for whom? The **Monitor** and **Fleet** pages answer those.

## Runs that need you

The first list on the Monitor page. A run is in it for one of these reasons:

- It **waits for you**: a question is open, and nobody has answered. It holds no worker, so it costs nothing but time.
- It **goes in circles**: it works, its heartbeat is perfect, and nothing new comes back.
- It **stands still**: it is paused and its worker is dead. A paused run gets no new worker until you press Go on.
- It is **out of money**, until you have seen its alert.

A fleet that has jobs and no worker left stands above them all.

All other runs are one click below. The sidebar shows the count on every page.

## Two clocks

The agents live by a simulated clock. It jumps over three days of sleep in a second. Your wall has another one. The two do not agree about "the last hour", so the page always says which one it means, and you can change it.

Long quiet stretches are cut out of the axis, as on the Explore page. Without that, a minute of work beside three days of sleep would be a line.

## Four charts, four questions

| Question | A bar is |
|---|---|
| Is it getting more expensive? | what one step cost, on average |
| Does the cache still help? | the share of the tokens that came from the cache |
| When did things go wrong? | all steps, and in red those that went wrong |
| Is it getting slower? | the middle one of all steps, and the time that 95 of 100 stayed under |

The sentence under each title compares the older half of the steps with the newer half. Less than a tenth of a difference is "about the same".

Why cost **per step**, and not the sum? A sum also grows because there is more work. A step that costs more is a prompt that grew or a cache that broke, and that you can repair.

Why not the average time? One step that waited an hour hides behind a thousand fast ones, or makes them all look slow. The middle and the 95 are both times that a real step took.

A click on a bar opens Explore with the steps of that bar. The page and Explore use the same conditions, so the number and the list are always the same. `tests/monitor/test_monitor.py` checks it for every bar, by both clocks.

## Which protections stepped in

A guard that never did anything is either not needed or not connected. The list counts the steps where one really did something, told from the events it left (`lab/monitor/stepped.py`).

## What counts as a step

A step that two workers had is one step. Explore has a row for each worker, so it can have more rows than steps, and it says so. The tile *Went wrong* also says how many steps another worker took over.

A run that needs somebody stands on top. That is an open question, a run that goes in circles, one that ran out of money until you have seen it, a fleet with jobs and no worker, or a run that is paused with a dead worker: a paused run gets no new worker until you press Go on.

## Alerts

A rule is a sentence with a number that you can change.

| Rule | At first | Over when |
|---|---|---|
| A run costs more than | $0.05 | its run has ended, and you have seen it |
| A bill is paid more than once | always on | its run has ended, and you have seen it |
| A run stops because its money is used up | no number | you have seen it |
| Jobs wait with no worker left for | 3 real seconds | you add a worker, or stop the fleet |
| No progress for some steps in a row | 3 | something new came, or the run ended |
| A question waits longer than | 2 real minutes | it is answered |
| Too many steps of a run went wrong | 30 percent | its run has ended, and you have seen it |
| A worker does not beat for | 10 real seconds | it beats again, or it is gone |
| The context is too full, twice in a row | 90 percent | its run has ended, and you have seen it |

Three things to notice:

1. **An alert has three states.** Fired: nobody has looked. Seen: somebody knows. Over: it has passed. Only the first kind is new. A list that mixes them is soon read by nobody.
2. **Some things pass, and some are facts.** A silent worker may beat again, and then the alert goes by itself. A bill stays a bill.
3. **Each one says what to do.** An alert without that only wakes people up.

The rules look once a second at the event log, in a thread of the server (`lab/monitor/alerts.py`). They write to their own tables only, so a wrong rule can annoy you but cannot disturb a run. Runs that did nothing for an hour of real time are history, and ring no bell. The error rule waits for five steps: one of two is not yet "half of them".

## A fleet: more agents than workers

Usually each run gets a process at once. On the Fleet page there are only a few places for workers, and 5 to 30 agents want one. Each job pays four small invoices. The lanes are real processes in real time.

**Kill a worker.** The process gets a real SIGKILL, and its place is gone. Nobody tells the job. Its lease runs out, and then it is at the front of the line, and the next free worker takes it. The dashed line is that wait. No invoice is paid twice, because the journal and the keys of [lesson 2](lessons/02-killed-halfway.md) and [lesson 3](lessons/03-did-the-payment-go-through.md) hold here too.

**One is greedy.** It puts many jobs in line before the others come. First come, first served looks fair, and it is not: all the others wait for one. Switch on *One job of an agent at a time*, and an agent that has a job at work is passed over. The table at the end compares your last fleets, so you see the wait with the limit and without it.

The limit has a price. When only the greedy agent has jobs left, it still gets one worker, and the others stand idle. A real system would lend it the free ones and take them back when somebody comes.

A place is not one long process. It takes one job after another, and each job gets a fresh process, as everywhere in this lab. At most eight places, because each is a process on your computer. The code is `lab/monitor/fleet.py`, and the supervisor asks it one question before it starts a worker: may this run start now?

## What is not here

One computer, one file, no mail or pager. A real team would send the alert to somebody on duty, group ten alerts with one cause, and keep the numbers for a year in a store made for that. [How a trace is made](TRACES.md) says more about such stores.
