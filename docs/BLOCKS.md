# Which blocks matter

Open a step, choose a block, and press "Run again without this". If the block was a reason for what came next, the new run goes another way. This page says where that happens, so you know where to look.

The simulated model can only use what stands in its prompt. This is what it takes from each kind of block:

| Block | What it reads there | Without it |
|---|---|---|
| tools | The names of the tools | It says "so I pay £120.00" as calmly as before, and nothing happens. After some steps the loop notices |
| rules | Four habits: write the ledger, chase late deliveries, use `wait`, use `finish` | It pays, but the ledger stays empty, and it cannot say that it is done |
| home | What it was given at the start: the files of the bot, the shelf of skills, the plan and the note | It answers without your rules, finds no skill, or begins the job again |
| summary | What was read and paid in the steps it cannot see any more | It starts again from the beginning |
| turn | Mail, documents, results, your words | It reads the same thing again |
| plan | What it still wants to do | Invoices are in sight, so it pays them. The late order and the report are forgotten |
| pinned | Exact amounts, account numbers, your limits | After a summary it has to read the invoices again. A limit is simply gone |
| memory | Facts from other days | It has to ask |
| evidence | Pieces of its own history | In these lessons: nothing changes. See below |
| budget | The time, and how many steps are left. It does not look at the money; the code does that | It sends Monday's report today, or ends a shift without a note |
| task | What to do | "Everything looks in order", and it stops |

## Lesson by lesson

For each saved prompt of a run, one kind of block is taken out and the simulated model is asked again. "Matters" means: in at least one step, in at least one variant, it asks for something else. A test measures this table again. Lesson 16 is not here: its prompts are frozen cases, and the gate runs them.

| Lesson | Matters | Is there, and changes nothing |
|---|---|---|
| 1 | tools, rules, summary, turn, plan, pinned, budget, task | evidence |
| 2 | tools, rules, turn, task | pinned, budget |
| 3 | tools, rules, turn, task | pinned, budget |
| 4 | tools, rules, turn, task | pinned, budget |
| 5 | tools, rules, summary, turn, pinned, task | plan, evidence, budget |
| 6 | tools, rules, turn, task | plan, pinned, budget |
| 7 | tools, rules, turn, plan, task | pinned, budget |
| 8 | tools, rules, turn, task | plan, pinned, budget |
| 9 | tools, rules, turn, task | plan, pinned, budget |
| 10 | tools, rules, turn, task | pinned, budget |
| 11 | tools, rules, turn, task | pinned, budget |
| 12 | tools, rules, turn, task | pinned, budget |
| 13 | tools, home, turn | rules, summary, budget, task |
| 14 | tools, rules, home, turn | pinned, budget, task |
| 15 | tools, home, turn, memory, budget | summary, rules, pinned, task |
| 17 | tools, rules, home, turn, task | pinned, budget |
| 18 | tools, rules, summary, turn, task | pinned, budget |
| 19 | tools, rules, home, turn, budget, task | pinned |
| 20 | tools, rules, turn, task | pinned, budget |
| 21 | tools, rules, turn, task | pinned, budget |
| 22 | tools, rules, turn, task | pinned, budget |
| 23 | tools, rules, turn, task | pinned, budget |

See the steps for one lesson:

```sh
uv run python -m lab.lessons blocks 5
```

## What to learn from the right side

- **Pinned facts matter only after a summary.** Before that, the same facts stand in the turns. A pin is insurance: it costs tokens at every step and pays once.
- **Evidence never helps here.** It is found with the words of the last step, so it brings what the model has just used. A search the model asks for itself, with `history_search`, can look ahead.
- **A chat has no task to lose.** Its work comes in as messages, so they are in the turns.
- **A step where nothing changes proves little.** The block may matter three steps later. And this model has a few dozen rules. A real one can react to any word, and may answer the same prompt in two ways: take the block out many times, and count.
