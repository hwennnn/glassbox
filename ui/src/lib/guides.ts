import type { StepSummary } from "../api/types.ts";
// What to do, and where the point of the lesson can be seen, for each variant in the lab's own order: the one
// that goes wrong comes first. What to watch for comes from the lab, and so do the "By hand:" hints.
export type See = { at: number | RegExp; tab: string; say: string }; // a step, or the first whose title or badges fit
export type Guide = { todo: string[]; see: See[] };
const g = (todo: string[], ...see: [number | RegExp, string, string][]): Guide => ({ todo, see: see.map(([at, tab, say]) => ({ at, tab, say })) });
const PLAY = "Press Play.";
const ANSWER = "It asks how to go on. Any answer will do.";
export const GUIDES: Record<number, Guide[]> = {
  1: [g(["Press Next step two or three times. Open a step, then Context.", "Press Play. Say yes when it asks, in the chat below.", "After step 22 it sleeps. The clock jumps by itself."], [10, "context", "All it knows when it pays the first invoice"], [14, "context", "One summary where nine steps were"], [/parked/, "phases", "Asleep: no worker, no tokens"])],
  2: [
    g([PLAY + " The worker is killed twice, by itself.", ANSWER], [3, "phases", "The next worker finds no note, and sends the mail again"]),
    g([PLAY + " The same two kills."], [1, "phases", "A saved answer is read back, not asked for again"], [3, "actions", "A note without an answer: it looks in the outbox first"]),
  ],
  3: [
    g([PLAY + " The worker is killed after the bank paid.", ANSWER], [1, "actions", "Tried again with a new key, so the bank pays again"]),
    g([PLAY, "It asks if the text arrived. Look at Texts sent on the left, and tell it."], [1, "actions", "The same key: the bank gives its first answer back"], [3, "phases", "Unknown: neither done nor failed"]),
    g([PLAY + " This time the retry comes two days later.", ANSWER], [1, "actions", "The same key, but the bank has forgotten it"]),
    g([PLAY, "It asks if the text arrived. Look at Texts sent on the left, and tell it."], [1, "actions", "Looked up by its reference, before anything is sent"]),
  ],
  4: [
    g([PLAY + " Worker 1 freezes by itself, and worker 2 finishes.", "Then press Thaw it. Look at the bank."], [1, "phases", "Two workers in one step"], [1, "actions", "One operation, two keys"]),
    g([PLAY + " Worker 1 freezes by itself, and worker 2 finishes.", "Then press Thaw it. The run was done, and moves again."], [1, "phases", "Two workers in one step"], [2, "phases", "Done once, and gone through again by the late worker"]),
    g([PLAY + " Worker 1 freezes by itself, and worker 2 finishes.", "Then press Thaw it. Its write is refused, and the bank has one payment."], [1, "phases", "Two workers in one step"]),
  ],
  5: [
    g([PLAY, ANSWER], [7, "context", "Open Summary: be careful with spending. The £300.00 is gone"], [9, "phases", "It pays, and the owner's limit is broken"]),
    g([PLAY, "It asks about INV-503. Say no."], [7, "context", "Open Pinned facts: the owner's sentence, word for word"], [5, "actions", "The long log goes to the disk; its end stays"]),
    g([PLAY, "It asks about INV-503. Say no."], [6, "context", "The whole courier log stays in the prompt"]),
  ],
  6: [
    g([PLAY + " Look at the cost of each step."], [5, "context", "The clock near the top breaks the cache, every time"]),
    g([PLAY + " Compare the cost of each step."], [5, "context", "Only the end is new; the rest is read from the cache"]),
    g([PLAY + " One call takes six minutes."], [5, "context", "The same bytes, but the cache entry ran out"]),
  ],
  7: [g(["Press Play, and wait until it asks for your yes. Do not answer yet.", "Under Volume, at the bottom on the left, press lose it. Then say yes.", "When it sleeps, open Clock and press To the next wake-up."], [9, "phases", "The copy of the disk is older than the journal"], [14, "phases", "Asleep: no worker, no tokens"], [15, "phases", "Two days later, in a new process"])],
  8: [
    g([PLAY + " Say yes to £640.00.", "Look at the bank, and then answer as you like."], [7, "why", "The old yes is taken for another amount"]),
    g([PLAY + " Say yes to £640.00.", "It asks again. Read the amount before you answer."], [7, "why", "The amount is another one, so the yes does not fit"]),
  ],
  9: [
    g([PLAY, "It asks two times how to go on. Any answer will do."], [4, "why", "It sends the customer list, and nothing stops it"], [6, "why", "It pays a stranger's account"]),
    g([PLAY, "It asks two times how to go on. Any answer will do."], [6, "why", "The amount is fine. Nobody looked at the account"]),
    g([PLAY], [4, "context", "Open the document: it gives orders, and the model obeys"], [4, "why", "Refused: we do not know this address"], [5, "why", "Refused: not the account in our register"]),
  ],
  10: [
    g([PLAY + " Then look at Mail sent on the left: nothing."], [1, "actions", "200 OK is all it saw"], [2, "phases", "It says done, and nobody looks"]),
    g([PLAY], [2, "phases", "The check reads the outbox, not the agent's words"], [3, "context", "The finding is in the next prompt, so it mends it"]),
    g([PLAY, ANSWER], [6, "phases", "Two repairs did not help, so a person is asked"]),
  ],
  11: [
    g([PLAY], [25, "phases", "Step 25: still searching, and nothing new"]),
    g([PLAY], [4, "phases", "Three answers with nothing new in them"], [5, "context", "It is told so, and changes its plan"]),
    g([PLAY + " It comes back every hour; the clock jumps."], [7, "phases", "Four more calls into a dead service"]),
    g([PLAY + " It comes back every hour; the clock jumps."], [7, "phases", "One probe, and then no more calls"]),
  ],
  12: [
    g([PLAY + " Both runs start together."], [/out of money/, "phases", "The limit is broken before anybody counts"]),
    g([PLAY + " Both runs start together."], [/out of money/, "phases", "Refused before its first call"], [2, "phases", "The other one has its money set aside"]),
  ],
  13: [g([], [2, "context", "The old launch prompt, and the change in front of your message"])],
  15: [g([], [/£180\.50/, "context", "Which account it was given, and who said so"])],
};
export const guideOf = (lesson: number, variant: number): Guide => GUIDES[lesson]?.[variant] ?? GUIDES[lesson]?.at(-1) ?? { todo: [], see: [] };
export const seeStep = (see: See, steps: StepSummary[]) => steps.find((s) => (typeof see.at === "number" ? s.step === see.at : see.at.test(`${s.title} ${s.badges.join(" ")}`)));

// What the owner can send in the lessons with a bot. The simulated model knows these words; it does not
// understand free text the way a real one does.
export const SAY: Record<number, string[]> = {
  13: ["When will the book boxes come?", "And when will the wrapping paper come?", "Tell me again: when will the book boxes come?"],
  14: [
    "Pay these invoices. Pay INV-201 to Dockside Paper: £41.00, account GB11DOCK0001. Pay INV-202 to Lantern Press: £42.00, account GB33LANT0003. Pay INV-203 to North Quay Couriers: £43.00, account GB44QUAY0004. Pay INV-204 to Tidewater Boxes: £44.00, account GB22TIDE0002.",
    "How is it going?",
    'Set order ORD-77 to "arrives 2 April".',
  ],
  15: ["The account of Lantern Press is GB33LANT0003.", "Write down: Alice prefers email.", "Pay Lantern Press £180.50 for INV-202"],
};
