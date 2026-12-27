code immediate
    vm.latest.immediate = True
    end-code immediate

code \
    curr = vm.input.remaining
    pos = curr.find("\n")
    if pos < 0:
        vm.input.consume(len(curr))
    else:
        vm.input.consume(pos + 1)
    end-code immediate

\ init.f - Minimal bootstrap vocabulary for peforth
\ peforth 2.1.0

\ =====================================================================
\ 1. Early Documentation and Property Words
\ =====================================================================

code (
    vm.input.read(until=")")
    end-code immediate

code //
    s = vm.input.read(until="\n") if "\n" in vm.input.remaining else vm.input.rest()
    if vm.latest is not None:
        vm.latest.help = s.strip()
    end-code immediate

code ///
    s = vm.input.read(until="\n") if "\n" in vm.input.remaining else vm.input.rest()
    if vm.latest is not None:
        vm.latest.comment = (getattr(vm.latest, "comment", "") or "") + s.strip() + "\n"
    end-code immediate

code (last)
    name = vm.input.read()
    if name is not None:
        vm.latest = vm.words.get(name)
    end-code

code last
    vm.push(vm.latest)
    end-code

code ::
    token = vm.input.read()
    if "=" not in token:
        raise KernelError(f"Expected key=value, got {token}")
    key, val_str = token.split("=", 1)
    target = vm.pop()
    if val_str.lower() == "true":
        val = True
    elif val_str.lower() == "false":
        val = False
    else:
        try:
            val = int(val_str)
        except ValueError:
            try:
                val = float(val_str)
            except ValueError:
                val = val_str
    if isinstance(target, dict):
        target[key] = val
    else:
        try:
            setattr(target, key, val)
        except Exception:
            pass
        if hasattr(target, "properties") and isinstance(target.properties, dict):
            target.properties[key] = val
    end-code

\ Retroactively document and configure early words

(last) code
    // ( <name> -- ) Begin a Python host code definition.
    /// Read word name and Python body up to matching end-code keyword.

(last) end-code
    // ( -- ) Terminate a Python host code definition.
    /// Delimiter ending a host code block and compiling it into dictionary.

(last) immediate
    // ( -- ) Mark the latest definition as immediate.
    /// Toggle word.immediate to True so it executes during compilation.

(last) \
    // ( <comment> -- ) Skip line comment to newline.
    /// Ignore all characters up to the next newline.
    last :: safe=True

(last) (
    // ( <comment> ) Skip parenthetical comment.
    /// Ignore all characters up to matching right parenthesis.
    last :: safe=True

(last) //
    // ( <text> -- ) Set one-line help string for the latest word.
    /// Read remainder of the line and assign to word.help.
    last :: safe=True

(last) ///
    // ( <text> -- ) Append detailed comment line for the latest word.
    /// Read remainder of the line and append to word.comment.
    last :: safe=True

(last) (last)
    // ( <name> -- ) Select a word as latest definition.
    /// Set vm.latest to the named word so help or comments can be attached.

(last) last
    // ( -- word ) Push the latest defined word onto the data stack.
    /// Provide reference to the word just defined so properties can be configured.
    last :: safe=True

(last) ::
    // ( word <key=value> -- ) Set property on the target word.
    /// Parse key=value and store in word.properties.
    last :: safe=True

\ =====================================================================
\ 2. Colon Definition Words
\ =====================================================================

code :
    vm.begin(vm.input.read())
    end-code
    // ( <name> -- ) Begin a colon definition.
    /// Read next token as word name and start compiling a new colon definition.

code ;
    vm.finish()
    end-code immediate
    // ( -- ) Terminate a colon definition.
    /// Finish compiling current colon definition and publish it to dictionary.

\ =====================================================================
\ 3. Constants & Input Helper Needed by ai.f
\ =====================================================================

code true
    vm.push(True)
    end-code
    // ( -- True ) Push boolean True.
    /// Constant for boolean True.
    last :: safe=True

code false
    vm.push(False)
    end-code
    // ( -- False ) Push boolean False.
    /// Constant for boolean False.
    last :: safe=True

code rest
    vm.push(vm.input.rest().strip())
    end-code
    // ( -- text ) Consume and return remainder of current input buffer.
    /// Return trimmed text remaining in the active TIB.
    last :: safe=True

\ =====================================================================
\ 4. Task Control & Lifecycle
\ =====================================================================

code pause
    yield vm.pause()
    end-code
    // ( -- ) Cooperatively suspend the current task.
    /// Yield pause signal returning control to host.

code resume
    tasks = vm.host.setdefault('paused_tasks', [])
    if not tasks:
        raise KernelError('No paused task')
    task = tasks.pop()
    try:
        task.resume()
    finally:
        if task.status == 'paused':
            tasks.append(task)
        else:
            if task is vm.host.get('pending_ai_task'):
                vm.host['pending_ai_task'] = None
                vm.host.pop('pending_ai_pause', None)
            trusted = vm.host.get('trusted_ai_tasks')
            if trusted and task in trusted:
                trusted.remove(task)
    end-code immediate
    // ( -- ) Resume the most recently paused task.
    /// Pop last paused task and resume its continuation.

code abort
    vm.abort()
    end-code
    // ( -- ) Abort active task.
    /// Discard unfinished colon definition and abort task.

code (bye)
    vm.host['exit_requested'] = True
    end-code
    // ( -- ) Set host exit requested flag.
    /// Request host REPL loop to exit.

: bye // ( -- ) Exit Forth REPL back to Python host.
    (bye) abort ; immediate
    /// Signal exit and abort current task.

\ =====================================================================
\ 5. File Loading
\ =====================================================================

code include
    import os
    rem = vm.input.remaining
    lstripped = rem.lstrip()
    if lstripped.startswith('"') or lstripped.startswith("'"):
        delim = lstripped[0]
        end_idx = lstripped.find(delim, 1)
        if end_idx != -1:
            filename = lstripped[1:end_idx]
            vm.input.consume(len(rem) - len(lstripped) + end_idx + 1)
        else:
            filename = vm.input.read()
    else:
        filename = vm.input.read()

    if not os.path.isabs(filename):
        here = vm.host.get("__file__dir__", ".")
        candidate = os.path.join(here, filename)
        if os.path.exists(candidate):
            filename = candidate
    filename = os.path.abspath(filename)

    here_dir = os.path.normcase(os.path.abspath(vm.host.get("__file__dir__", ".")))
    norm_fn = os.path.normcase(filename)
    try:
        if os.path.commonpath([norm_fn, here_dir]) == here_dir:
            file_tag = os.path.basename(filename)
        else:
            file_tag = filename.replace("\\", "/")
    except ValueError:
        file_tag = filename.replace("\\", "/")

    known_before = set(vm.words.values())
    with open(filename, "r", encoding="utf-8") as f:
        content = f.read()
    yield from vm.evaluate(content)
    for w in vm.words.values():
        if w not in known_before and "file" not in getattr(w, "properties", {}):
            w.properties["file"] = file_tag
    end-code
    // ( <filename> -- ) Load and evaluate a Forth file.
    /// Read file content and evaluate it in current task.

\ =====================================================================
\ 6. Tick Word
\ =====================================================================

code '
    name = vm.input.read()
    word = vm.tick(name)
    if word is None:
        raise KernelError(f"Unknown word: {name}")
    if vm.compiling:
        vm.literal(word)
    else:
        vm.push(word)
    end-code immediate
    last :: safe=True
    // ( <name> -- word ) Look up word and push its reference.
    /// Push word object onto stack or compile as literal.

\ =====================================================================
\ 7. Help Word
\ =====================================================================

code help
    line = vm.input.read(until="\n") if "\n" in vm.input.remaining else vm.input.rest()
    pattern = line.strip()

    if not pattern:
        print("""\n        === peforth: You describe what you want. AI writes the Forth. ===

    Try asking the AI:

      Do I need to know Forth to use peforth?
      Check the GPU status on this computer.

    peforth lets you work with AI directly and turn tasks you repeat into reusable
    words. You do not need to learn Forth first: describe what you want to do, and
    ask the AI to create, explain, or improve a tool for you.

    For example, in Forth mode, define a word once and then call it by name:

      : greet s" Hello!" . ;
      greet

    Why make a task into a word?

      - Precise: define the steps and behavior explicitly.
      - Fast: call the tool by name instead of repeating the instructions.
      - Compact: one short name can stand for a reusable procedure.
      - Composable: combine small tools to build larger workflows.
      - Yours to improve: inspect, edit, and extend your own tools.

    You can ask the AI in plain language, for example:

      Help me create a word that organizes today's log files.

    Words and AI skills are useful in different ways:

      - A word is an executable tool in peforth. It is well suited to clear,
        stable, repeatable operations—and can make them precise, fast, and compact.
      - A skill gives an AI agent guidance. It can explain when and how to use
        tools, provide background and examples, and help with tasks that require
        flexible, context-dependent judgment.

    In short: skills guide the AI; words carry out well-defined operations.
    They work well together: a skill can guide the AI, which then uses words to
    perform reliable, repeatable tasks.

    Get started (in chat mode):

      /help              Show this help
      /help <pattern>    Show help matching a word name, help text, or comment
      /see <word>        Inspect a word's documentation and definition
      /words <pattern>   Search for words
      /model [<spec>]    Switch or view AI model/provider (e.g. Gemini, Groq, o3-mini)
      /forth             Switch to Forth mode (> prompt; type 'chat' to return)
      /bye               Exit peforth

    You can get started without knowing Forth. When needed, ask the AI to explain
    the code or provide a definition you can use directly.
""")
    else:
        if pattern == "*":
            matched_words = list(vm.words.values())
        else:
            target = pattern.casefold()
            exact = [w for name, w in vm.words.items() if name.casefold() == target]
            if exact:
                matched_words = exact
            else:
                patterns = [p.casefold() for p in pattern.split() if p.strip()]
                matched_words = [
                    w for name, w in vm.words.items()
                    if all(
                        p in name.casefold()
                        or p in (getattr(w, "help", "") or "").casefold()
                        or p in (getattr(w, "comment", "") or "").casefold()
                        for p in patterns
                    )
                ]

        if not matched_words:
            print(f"No word matching {pattern!r}.")
        else:
            entries = []
            for word in matched_words:
                w_help = getattr(word, "help", "")
                header = f"{word.name} {w_help}" if w_help else word.name
                comment = getattr(word, "comment", "") or ""
                if comment:
                    indented = "\n".join("    " + c_line for c_line in comment.splitlines())
                    entries.append(header + "\n" + indented)
                else:
                    entries.append(header)
            if entries:
                print("\n\n".join(entries))
    end-code immediate
    last :: safe=True
    // ( [<pattern>] -- ) Display tutorial guide, all words ('*'), or matching word help.
    /// Displays the getting-started guide when no pattern is supplied.
    /// `help *` lists help and comments for all words in the dictionary.
    /// `help <word>` searches word names, help, and comments.

\ =====================================================================
\ 8. Load Master peforth
\ =====================================================================

code bootstrap
    import os
    from pathlib import Path
    import ai
    runtime_dir = ai._user_runtime_config_dir()
    if not ((runtime_dir / ".env").is_file() and (runtime_dir / "config.yaml").is_file() and (runtime_dir / "providers.yaml").is_file()):
        source_dir = Path(os.environ.get("PEFORTH_PORTABLE_DIR") or vm.host.get("__file__dir__") or Path.cwd()).resolve()
        ai.initialize_portable_runtime(source_dir, runtime_dir)
    end-code
    last :: safe=True
    // ( -- ) Ensure required user-profile settings exist in the canonical runtime.
    /// Fast check: verifies essential runtime files exist, copying templates from the source/portable bundle if missing.

\ <py> and </py> are defined later in base.f, loaded by the peforth.f include below.
\ Keep this early bootstrap tagging pass as a host code word; using <py> here would fail before base.f loads.

code (tag-init-words)
    for w in vm.words.values():
        if "file" not in getattr(w, "properties", {}):
            w.properties["file"] = "init.f"
    end-code
(tag-init-words)

bootstrap
    include peforth.f
