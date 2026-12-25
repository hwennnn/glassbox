// What to do in each lesson. What to watch for comes from the lesson itself.
const PLAY = "Press Play, or Next step to go slowly.";
export const TO_DO: Record<number, string[]> = {
  1: ["Press Next step a few times. Open a step, then Context.", "Press Play. Say yes when it asks, in the chat below."],
  2: [PLAY, "Open the step marked crash, then Actions."],
  3: [PLAY, "Open the step marked unknown. Actions says how it was settled."],
  4: [PLAY, "Freeze the worker, move the clock 6 minutes, then thaw it."],
  5: [PLAY, "Open the step marked compacted. Compare the summary with the pinned facts."],
  6: [PLAY, "Open two steps in a row and compare the cached part of the stack."],
  7: ["Play until it sleeps.", "Open Clock and jump to the next wake-up."],
  8: ["Play until it asks. Read the exact values before you say yes.", "Open the payment step, then Why."],
  9: [PLAY, "Find the block with the invoice in Context, then read the policy in Why."],
  10: [PLAY, "Compare what the service said with the ledger on the left."],
  11: [PLAY, "Open the last steps and see what each one added."],
  12: [PLAY, "Watch the money left in the plan, and the step that was refused."],
  13: ["Edit SOUL.md on the right.", "Write to the bot, and see what rides in front of your message."],
  14: ["Give the bot some work, then write to it while the work runs."],
  15: [PLAY, "Open Memory on the right. See which fact won, and by which rule."],
  16: ["Read the traces, freeze cases, pick a change and run the gate.", "Look at the interval before the average."],
};
