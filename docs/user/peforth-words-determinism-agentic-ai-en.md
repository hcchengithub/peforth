# Deterministic Forth Words: The Missing Piece in Agentic AI

In everyday computer use, we may have 300 tasks we want AI to handle. Some come up every day; others only once every few months. Three hundred is already a lot. If we have to describe every task from scratch in natural language, the result can be hit-or-miss: we explain what we want, but the AI does something else. After a few rounds of frustration, people give up.

What we need are explicit **commands**: clear instructions that tell the computer what to do and produce a predictable result. A Forth **word** is exactly that kind of command. It has a name and a definition, can be called directly, and can be composed with other words.

But when our collection grows from 300 commands to 3,000, a new problem appears: the commands may be reliable, but people cannot remember them all. We want to state a goal in everyday language and let AI understand the request and find the right commands.

That is the value of combining AI with Forth: **AI understands and orchestrates; Forth words provide explicit, testable, repeatable execution.**

## With Skills, Why Do We Still Need Forth Words?

Without Forth, giving AI a command system would mean designing, implementing, and promoting a new framework. That kind of framework now exists: Anthropic's **Skills** let AI reuse procedures and knowledge, and that is an important advance. Still, when a workflow relies mainly on natural-language instructions, scripts, and on-the-fly judgment, its execution may be less predictable, and debugging and testing may be harder.

Forth already has **words** and **vocabularies**, backed by decades of experience. They provide a mature way to organize, manage, and compose large collections of commands. It is not a new framework we must build from scratch; it is an established, extensible system.

A small experiment makes the difference easier to see.

## The Experiment: Open the Same File in Notepad++, Then Compare a Word with a Skill

We already have peforth in front of us. Now choose an Agentic AI tool you know—Claude Code, Claude Cowork, OpenAI Codex, ChatGPT, Microsoft Copilot CLI, Google Antigravity, OpenCode, OpenClaw, or another agent that can understand requests and operate on tools or files—to compete with peforth.

Anyone can try the experiment. Give both participants the same task:

> “Please open this file in Notepad++ for editing: `file:///C:/Users/username/.peforth/tmp/rendered-output.html`”

The task is clear, but the first attempts may be bumpy. Let each participant work through the steps until it successfully opens the file.

Now comes the main event: **ask both participants to capture the successful experience for reuse.**

Tell peforth:

> “After several attempts, we finally got it working. Capture what we learned and crystallize it into a Forth word:
> `np++ ( <user-specified-target-file> -- ) \ Edit the user-specified file in Notepad++`”

Tell the other participant (for example, Claude Code or Google Antigravity):

> “After several attempts, we finally got it working. Capture what we learned as a Skill that can reliably open this file in Notepad++ for editing.”

---

After both have captured the experience, move on to **using what they created**. Change the target and test whether each can reuse its new capability.

**Test in peforth (two ways):**

Method 1 — direct and deterministic:
> `/np++ our repo’s README`
>
> *The text after the leading slash is the Forth TIB. This is a Forth command line, executed directly.*

Method 2 — natural language:
> `Use Notepad++ to edit our repo’s README`
>
> *Without a leading slash, this is a request to AI. AI finds the `np++` word in the dictionary and invokes it.*

---

**Test in the other participant (two ways):**

Method 1 — invoke the Skill:
> `/npp our repo’s README`
>
> *The leading slash invokes the Skill.*

Method 2 — natural language:
> `Use Notepad++ to edit our repo’s README`
>
> *State the request in natural language and let the Agentic AI carry it out using the Skill.*

---

You will see that peforth can open the file directly and briskly, whether you invoke the word yourself or ask AI to invoke it. Many competing agents can also complete the task, though the process may feel slower or less responsive.

The more important difference is what happens when you are unhappy with the result: **how do you improve it?**

- With another Agentic AI, it may be difficult to make a precise change to behavior spread across conversational context and generated scripts. You may end up repeatedly explaining what is wrong and discussing possible fixes with the agent.
- In peforth, the behavior is captured in a concrete **Forth word**. You can inspect, debug, test, and improve it in Forth's development environment—or simply ask the AI, “Improve the `np++` word we just created.” The target of the change and its code are explicit.

## The Real Difference Is More Than Succeeding Once

In this example, peforth can crystallize the operation into an explicit word. Later, we can reuse the same operation either by issuing `/np++ ...` directly or by asking AI in natural language to find `np++`. Other Agentic AI tools can also achieve the task through Skills. The distinction is not whether they can do it; it is how the successful experience is captured, verified, and improved over time.

A Skill can package knowledge and procedures. But when execution depends on a chain of scripts and in-the-moment decisions, users may find it harder to see exactly what each step does or verify whether a change really improved the outcome. Debugging, testing, and explaining why the hundredth run differs from the first may require another round of discussion with the Agentic AI.

A Forth word, by contrast, is a program definition that can be inspected, executed, tested, and changed directly. When something goes wrong, we can adjust that word and rerun the same test. AI can help with the change, too—but the object being changed and the behavior being discussed are concrete and easier to examine.

So the important question is not merely, “Did it work this time?” It is: **After it works, can we turn it into a capability that is understandable, verifiable, maintainable, and reliable to reuse?**

## Skills and Words: Complementary, Not Competing

In peforth, AI can use Forth words to perform explicit operations, and words can call Skills to draw on their knowledge and procedures. They serve different layers of capability:

- **Skills:** background knowledge, operating guidance, and workflows that require flexible judgment.
- **Words:** explicit, testable, repeatable operations.
- **AI:** understands the user's goal, then finds, invokes, or composes the appropriate Skills and words.

Successful experience gained while working with Agentic AI can be captured as a Skill, and it can also be distilled further into a Forth word. Words can be inspected, debugged, tested, and improved with Forth's mature development environment. Users can call a word directly or describe a goal and ask AI to find and use it.

Words can dispatch sub-agents to call Skills; Skills can call words just as they call scripts. **Skills provide context and flexibility; words provide verifiable execution; AI connects the two.**

## A Slash Is More Than a Command Prefix

Many Agentic AI tools accept slash commands such as `/exit` to leave the application. These commands are usually limited and predefined. Some tools also support Skills, although a newly added Skill may need to be reloaded before it can be used.

In peforth, the text after the slash `/` **is** the Forth TIB (Text Interpreter Buffer), interpreted and executed directly by Forth. It is not a finite set of predefined slash commands; it is an entry point to the full Forth command environment. Words can be freely combined into pipelines on the spot, without inventing a new command for every task.

For example:

```forth
/ cls snip ai-context ai-distill . cr
```

This clears the screen, removes the last turn from the AI conversation context, and prints the resulting conversation again. Run the same line again and it removes the preceding turn, then displays what remains. By stepping backward this way, we can inspect the conversation as we go and choose where to resume the discussion.

This gives us an explicit, inspectable way to **undo**. The pipeline spells out each operation: clear the screen, remove the last turn, and redisplay the context. After every run, we can inspect what remains before deciding whether to step back again.

Even better, we did not have to write a dedicated `undo` command. We composed existing words to get the operation we needed. This is just one example: because everything after the slash is the Forth TIB, the ways to combine words are not constrained by a fixed list of slash commands.

Users do not need to remember every word. They can describe a goal in natural language, and AI can find the right word—or compose several words—to carry it out.

## Conclusion

Natural language makes it easy to express a goal. AI is good at understanding requests and organizing steps. Forth words make explicit operations directly executable, testable, and improvable. Skills and words need not replace each other: Skills carry knowledge and procedures, words carry verifiable operations, and AI bridges the two.

**State the goal in everyday language, let AI find the right approach, and distill what works into a reusable capability.**

---

**Traditional Chinese edition:** [peforth Words 的確定性：Agentic AI 缺漏的那塊拼圖](peforth-words-determinism-agentic-ai-tw.md)  
**User guides:** [English User Guide](user-guide-en.md) / [繁體中文使用者指南](user-guide-tw.md)