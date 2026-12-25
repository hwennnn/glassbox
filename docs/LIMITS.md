# Limits

Glassbox is a lab. It shows how the parts work, and it is not a service to build on. These are the things it does not do, and the places where it can still go wrong.

## What it is not

- **One person, one computer.** The server listens on `127.0.0.1` only. It has no users and no login. Do not put it on a network.
- **Not a library.** There is no package to install and no stable interface. Take the ideas, and read the code beside them.
- **Not a test of a model.** The simulated model is a set of rules. A real model fails in more ways. A green lesson says that the loop did its work, and nothing about how clever an agent is.
- **The lessons run with the simulated model only.** A real model can be connected, but nothing here tests it.

## Where it can still go wrong

- **A text message has no key and cannot be looked up.** If the answer is lost, nobody can know whether it was sent. The agent asks a person. See [lesson 3](lessons/03-did-the-payment-go-through.md).
- **A worker that freezes in the last moment before the call.** It looked at its lease, it was still the owner, and then it stood still. When it goes on, the mail can be sent twice. The bank is safe, because it knows the key. See [lesson 4](lessons/04-two-workers-one-job.md) and [the stress test](STRESS.md), which shows it happening.
- **A process that you stop from a terminal can stop the others.** The database has one write lock, and a stopped process keeps it. The app freezes a worker only between two writes. `kill -STOP` does not know about that.
- **A spend cap can be passed by one call.** The size of a prompt is estimated before it is sent. The next call is refused.
- **The bank forgets a key after 24 simulated hours.** After that the agent looks the payment up by its reference.

Each lesson page ends its own story in the same way, under "What this does not solve".

## Numbers

Prices, token counts and times are made for the lab. Tokens are an estimate from the length of the text. Time is one simulated clock, and it jumps over waits. Compare two runs with each other. Do not compare them with a bill.

## Computers

It is written on macOS. It needs signals such as SIGKILL and SIGSTOP, so it does not run on Windows. Use WSL there; that is not tested.
