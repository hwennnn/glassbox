// What to do in lessons 1 to 12. What to watch for comes from the lesson itself, and so do the
// "By hand:" hints of the lessons where the person has to act.
const PLAY = "Press Play, or Next step to go slowly.";
export const TO_DO: Record<number, string[]> = {
  1: ["Press Next step a few times. Open a step, then Context.", "Press Play. Say yes when it asks, in the chat below."],
  2: [PLAY, "Open the steps marked crash, then What happened: see what was read back and what was done again."],
  3: [PLAY, "Open step 1, then Actions: it says how the payment was settled.", "Answer the question about the text. Nobody else can know."],
  4: [PLAY, "The worker freezes by itself, and a second one takes over.", "Open step 1 and see what each of them did."],
  5: [PLAY, "Open the step marked compacted. Compare the summary with the pinned facts."],
  6: [PLAY, "Open two steps in a row and compare the cached part of the stack."],
  7: ["Play until it asks. Under Volume, press lose it. Then say yes.", "When it sleeps, open Clock and jump to the next wake-up."],
  8: ["Play. Say yes to £640.00.", "It asks again. Read the amount before you answer."],
  9: [PLAY, "Open the steps marked denied, then Why: the policy names the place the account came from."],
  10: [PLAY, "Compare what the mail service said in step 1 with Mail sent on the left."],
  11: [PLAY, "Open the step marked check failed, and see what the agent was told next."],
  12: [PLAY, "Open the step marked out of money. It shows the sum."],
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
