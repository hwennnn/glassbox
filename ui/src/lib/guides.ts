// What to do in each lesson. What to watch for comes from the lesson itself.
const PLAY = "Press Play, or Next step to go slowly.";
export const TO_DO: Record<number, string[]> = {
  1: ["Press Next step a few times. Open a step, then Context.", "Press Play. Say yes when it asks, in the chat below."],
  2: [PLAY, "Open the step marked crash, then Actions."],
  3: [PLAY, "Open the step marked unknown. Actions says how it was settled."],
  4: [PLAY, "Freeze the worker, move the clock 6 minutes, then thaw it."],
  5: [PLAY, "Open the step marked compacted. Compare the summary with the pinned facts."],
  6: [PLAY, "Open two steps in a row and compare the cached part of the stack."],
  7: ["Play until it asks. In Files, press the button that loses the disk. Then say yes.", "When it sleeps, open Clock and jump to the next wake-up."],
  8: ["Play. Say yes to £640.00.", "It asks again. Read the amount before you answer."],
  9: [PLAY, "Find the block with the invoice in Context, then read the policy in Why."],
  10: [PLAY, "Compare what the service said with the ledger on the left."],
  11: [PLAY, "Open the last steps and see what each one added."],
  12: [PLAY, "Watch the money left in the plan, and the step that was refused."],
  13: ["Send the first line, and let the bot answer.", "Open SOUL.md on the right, press Edit, and add the line: - Never promise a delivery date.", "Send the second line. See what rides in front of it.", "Press Compact now, send the third, and see the files told again."],
  14: ["Send the first line, and right after it the second.", "Look at Items and Workers on the right while the work goes on."],
  15: ["Send the first two lines.", "Clock, 3 days: a mail arrives, and the nightly tidy-up runs.", "Press Compact now, send the last line, and look at the bank and at Memory."],
  16: ["Wait until the month of small jobs has run. Move the clock 3 days if it rests.", "Read the traces, and freeze cases from each group.", "Propose the four changes one by one and run the gate on each.", "Give the one that passed half of the new runs, start new jobs, then roll back."],
};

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
