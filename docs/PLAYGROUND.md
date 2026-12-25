# Try a step again

The agent did something odd in step 7. Was it the long mail, the missing fact, or the rules? You can guess, or you can take one thing away and ask again. The **Playground** does that for one step.

Open it with *Try this step with another prompt* in any step, or in the sidebar under *Prove it*.

## Change what it saw

On the left is the prompt of that step, block by block, with the size of each in tokens. You can do three things:

- **Switch a block off.** The model is asked as if it had never been there.
- **Edit its text.** Open the block and write.
- **Put a block back.** Under *It did not see* are the pieces that were left out, and why. A step that went wrong is often explained here.

*Ask again* sends this prompt to the model. On the right is the answer it gave then, and beside it the answer now, with the changes marked. Each has its tokens, its cost, and the share that came from the cache.

## Nothing happens

An answer of a model is only a wish: "pay this bill". In a run, the engine reads the wish, asks the rules, and calls the bank. Here nobody reads it but you. Nothing is paid or sent, and the run, its bill and its cache stay as they were. A test compares every row of every database before and after.

The cost is what this call would have cost in the place of the first one. With nothing changed, it is the same to the last token.

Your tries on a step are kept in a list. Click one to go back to it.

## Then for real

One answer says what the agent would do next. It does not say how the run would end. *Play it for real from here* makes a copy of the run at this step, with a bank and a mailbox of its own, and lets it go on with your changes. The two runs then stand side by side. You changed the prompt and not the shop: its rules and the checks at the end are the old ones. If you raise a limit in the prompt, the copy may pay more, and the check still says that a rule was broken.

## Three limits

1. **A block that you put back cannot go into the real run.** A copy can leave blocks out or change their words, and no more. It also finds a block by its name. If two have the same name and you changed only one, the button is off and says why.
2. **Some blocks cannot come back.** If the text of a dropped block cannot be found again, its switch stays off.
3. **One answer proves little with a real model.** The simulated model follows fixed rules and always answers the same. It does not read new words: write "never pay anybody", and if no rule looks for that, nothing changes. A real one does not, so ask it many times. It is offered only if you have set one up, it costs real money, and all such tries together stay under the spend cap.

The code is `lab/playground.py`. It builds the prompt with the same functions as the engine, and asks the model without the rest of the loop.
