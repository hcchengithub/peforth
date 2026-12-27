\ base.f - peforth v2.1.0 standard vocabulary
\ Inherited from peforth 2.0.0, aligned with Project K v2.1.0 kernel and task security model.

\ =====================================================================
\ 1. Stack Manipulation
\ =====================================================================

code pick
    n = vm.pop()
    if not isinstance(n, int) or isinstance(n, bool) or n < 0 or n >= len(vm.dstack):
        raise KernelError("pick index out of range")
    vm.push(vm.dstack[-n-1])
    end-code
    // ( ... xj ... j -- ... xj ... xj ) Copy the j-th item to top.
    last :: safe=True

code roll
    n = vm.pop()
    if not isinstance(n, int) or isinstance(n, bool) or n < 0 or n >= len(vm.dstack):
        raise KernelError("roll index out of range")
    vm.push(vm.dstack.pop(-n-1))
    end-code
    // ( ... xj ... j -- ... xj ) Move the j-th item to TOS.
    last :: safe=True

code dup
    if not vm.dstack:
        raise KernelError("stack underflow")
    vm.push(vm.dstack[-1])
    end-code
    // ( x -- x x ) Duplicate the top item on the data stack.
    last :: safe=True

code drop
    if not vm.dstack:
        raise KernelError("stack underflow")
    vm.pop()
    end-code
    // ( x -- ) Discard top item.
    last :: safe=True

code dropall
    vm.dstack.clear()
    end-code
    // ( ... -- ) Clear the entire data stack.
    last :: safe=True

code swap
    if len(vm.dstack) < 2:
        raise KernelError("swap needs two stack items")
    b, a = vm.pop(), vm.pop()
    vm.push(b, a)
    end-code
    // ( x1 x2 -- x2 x1 ) Exchange top two stack items.
    last :: safe=True

code over
    if len(vm.dstack) < 2:
        raise KernelError("over needs two stack items")
    vm.push(vm.dstack[-2])
    end-code
    // ( x1 x2 -- x1 x2 x1 ) Copy second item to top.
    last :: safe=True

code rot
    if len(vm.dstack) < 3:
        raise KernelError("rot needs three stack items")
    c, b, a = vm.pop(), vm.pop(), vm.pop()
    vm.push(b, c, a)
    end-code
    // ( x1 x2 x3 -- x2 x3 x1 ) Rotate top three items.
    last :: safe=True

: -rot // ( x1 x2 x3 -- x3 x1 x2 ) Rotate top three items in reverse.
    rot rot ;
    last :: safe=True

: nip // ( x1 x2 -- x2 ) Drop the second item.
    swap drop ;
    last :: safe=True

: 2dup // ( x1 x2 -- x1 x2 x1 x2 ) Duplicate top two items.
    over over ;
    last :: safe=True

: 2drop // ( x1 x2 -- ) Drop top two items.
    drop drop ;
    last :: safe=True

code depth
    vm.push(len(vm.dstack))
    end-code
    // ( -- n ) Return number of items on data stack.
    last :: safe=True

code slice
    n = vm.pop()
    if not isinstance(n, int) or isinstance(n, bool):
        raise KernelError("slice expects an integer")
    start = max(0, len(vm.dstack) + n) if n < 0 else 0
    end = len(vm.dstack) if n < 0 else min(n, len(vm.dstack))
    result = vm.dstack[start:end]
    del vm.dstack[start:end]
    vm.push(result)
    end-code
    // ( ... cells -n -- ... [cells] ) Move the last -n cells into a list.
    last :: safe=True

\ =====================================================================
\ 2. Return Stack and Temporary Stack (Task Private)
\ =====================================================================

code >r
    vm.rstack.append(vm.pop())
    end-code
    // ( x -- ) ( R: -- x ) Move item to return stack.
    last :: safe=True

code r>
    if not vm.rstack:
        raise KernelError("rstack underflow")
    vm.push(vm.rstack.pop())
    end-code
    // ( -- x ) ( R: x -- ) Move item from return stack.
    last :: safe=True

code r@
    if not vm.rstack:
        raise KernelError("rstack underflow")
    vm.push(vm.rstack[-1])
    end-code
    // ( -- x ) ( R: x -- x ) Copy top of return stack.
    last :: safe=True

code rdrop
    if not vm.rstack:
        raise KernelError("rstack underflow")
    vm.rstack.pop()
    end-code
    // ( -- ) ( R: x -- ) Drop top of return stack.
    last :: safe=True

code >t
    vm.tstack.append(vm.pop())
    end-code
    // ( x -- ) ( T: -- x ) Push onto temporary stack.
    last :: safe=True

code t@
    if not vm.tstack:
        raise KernelError("tstack underflow")
    vm.push(vm.tstack[-1])
    end-code
    // ( -- x ) ( T: x -- x ) Copy top of temporary stack.
    last :: safe=True

code t>
    if not vm.tstack:
        raise KernelError("tstack underflow")
    vm.push(vm.tstack.pop())
    end-code
    // ( -- x ) ( T: x -- ) Pop from temporary stack.
    last :: safe=True

\ =====================================================================
\ 3. Arithmetic and Logic
\ =====================================================================

code +
    b, a = vm.pop(), vm.pop()
    vm.push(a + b)
    end-code
    // ( n1 n2 -- n3 ) Add.
    last :: safe=True

code -
    b, a = vm.pop(), vm.pop()
    vm.push(a - b)
    end-code
    // ( n1 n2 -- n3 ) Subtract.
    last :: safe=True

code *
    b, a = vm.pop(), vm.pop()
    vm.push(a * b)
    end-code
    // ( n1 n2 -- n3 ) Multiply.
    last :: safe=True

code /
    b, a = vm.pop(), vm.pop()
    vm.push(a / b)
    end-code
    // ( n1 n2 -- n3 ) Divide.
    last :: safe=True

code mod
    b, a = vm.pop(), vm.pop()
    vm.push(a % b)
    end-code
    // ( n1 n2 -- rem ) Remainder.
    last :: safe=True

code 1+
    vm.push(vm.pop() + 1)
    end-code
    // ( n -- n+1 ) Increment by 1.
    last :: safe=True

code 1-
    vm.push(vm.pop() - 1)
    end-code
    // ( n -- n-1 ) Decrement by 1.
    last :: safe=True

code 2+
    vm.push(vm.pop() + 2)
    end-code
    // ( n -- n+2 ) Increment by 2.
    last :: safe=True

code 2-
    vm.push(vm.pop() - 2)
    end-code
    // ( n -- n-2 ) Decrement by 2.
    last :: safe=True

code abs
    vm.push(abs(vm.pop()))
    end-code
    // ( n -- |n| ) Absolute value.
    last :: safe=True

code negate
    vm.push(-vm.pop())
    end-code
    // ( n -- -n ) Negate.
    last :: safe=True

code max
    b, a = vm.pop(), vm.pop()
    vm.push(max(a, b))
    end-code
    // ( a b -- max ) Keep the larger value.
    last :: safe=True

code min
    b, a = vm.pop(), vm.pop()
    vm.push(min(a, b))
    end-code
    // ( a b -- min ) Keep the smaller value.
    last :: safe=True

code =
    b, a = vm.pop(), vm.pop()
    vm.push(a == b)
    end-code
    // ( x1 x2 -- flag ) Test equality.
    last :: safe=True

code <>
    b, a = vm.pop(), vm.pop()
    vm.push(a != b)
    end-code
    // ( x1 x2 -- flag ) Test inequality.
    last :: safe=True

code !=
    b, a = vm.pop(), vm.pop()
    vm.push(a != b)
    end-code
    // ( x1 x2 -- flag ) Test inequality.
    last :: safe=True

code ==
    b, a = vm.pop(), vm.pop()
    vm.push(bool(a) == bool(b))
    end-code
    // ( a b -- flag ) Compare truth values.
    last :: safe=True

code <
    b, a = vm.pop(), vm.pop()
    vm.push(a < b)
    end-code
    // ( n1 n2 -- flag ) Test less than.
    last :: safe=True

code >
    b, a = vm.pop(), vm.pop()
    vm.push(a > b)
    end-code
    // ( n1 n2 -- flag ) Test greater than.
    last :: safe=True

code <=
    b, a = vm.pop(), vm.pop()
    vm.push(a <= b)
    end-code
    // ( n1 n2 -- flag ) Test less than or equal.
    last :: safe=True

code >=
    b, a = vm.pop(), vm.pop()
    vm.push(a >= b)
    end-code
    // ( n1 n2 -- flag ) Test greater than or equal.
    last :: safe=True

code 0=
    vm.push(vm.pop() == 0)
    end-code
    // ( x -- flag ) Test zero.
    last :: safe=True

code 0<
    vm.push(vm.pop() < 0)
    end-code
    // ( n -- flag ) Test negative.
    last :: safe=True

code not
    vm.push(not vm.pop())
    end-code
    // ( x -- flag ) Logical NOT.
    last :: safe=True

code and
    b, a = vm.pop(), vm.pop()
    vm.push(bool(a and b))
    end-code
    // ( x1 x2 -- flag ) Logical AND.
    last :: safe=True

code or
    b, a = vm.pop(), vm.pop()
    vm.push(bool(a or b))
    end-code
    // ( x1 x2 -- flag ) Logical OR.
    last :: safe=True

code AND
    b, a = vm.pop(), vm.pop()
    vm.push(a & b)
    end-code
    // ( n1 n2 -- n3 ) Bitwise AND.
    last :: safe=True

code OR
    b, a = vm.pop(), vm.pop()
    vm.push(a | b)
    end-code
    // ( n1 n2 -- n3 ) Bitwise OR.
    last :: safe=True

code NOT
    vm.push(~vm.pop())
    end-code
    // ( n -- ~n ) Bitwise NOT.
    last :: safe=True

code XOR
    b, a = vm.pop(), vm.pop()
    vm.push(a ^ b)
    end-code
    // ( n1 n2 -- n3 ) Bitwise XOR.
    last :: safe=True

code <<
    b, a = vm.pop(), vm.pop()
    vm.push(a << b)
    end-code
    // ( value n -- value<<n ) Shift left n bits.
    last :: safe=True

code >>
    b, a = vm.pop(), vm.pop()
    vm.push(a >> b)
    end-code
    // ( value n -- value>>n ) Shift right n bits.
    last :: safe=True

code within
    high, low, val = vm.pop(), vm.pop(), vm.pop()
    vm.push(low <= val < high)
    end-code
    // ( x low high -- flag ) Test if low <= x < high.
    last :: safe=True

\ =====================================================================
\ 4. Literals, Constants, and Python Types
\ =====================================================================

code BL
    vm.push(" ")
    end-code
    // ( -- " " ) Push a space string.
    last :: safe=True

code CR
    vm.push("\n")
    end-code
    // ( -- "\n" ) Push a newline string.
    last :: safe=True

code none
    vm.push(None)
    end-code
    // ( -- None ) Push Python None.
    last :: safe=True

code ""
    vm.push("")
    end-code
    // ( -- "" ) Push an empty string.
    last :: safe=True

code inf
    vm.push(float("inf"))
    end-code
    // ( -- inf ) Push infinity.
    last :: safe=True

code -inf
    vm.push(float("-inf"))
    end-code
    // ( -- -inf ) Push negative infinity.
    last :: safe=True

code nan
    vm.push(float("nan"))
    end-code
    // ( -- nan ) Push NaN.
    last :: safe=True

code int
    vm.push(int(vm.pop()))
    end-code
    // ( x -- int ) Convert to integer.
    last :: safe=True

code float
    vm.push(float(vm.pop()))
    end-code
    // ( x -- float ) Convert to float.
    last :: safe=True

code bool
    vm.push(bool(vm.pop()))
    end-code
    // ( x -- bool ) Convert to boolean.
    last :: safe=True

code str
    vm.push(str(vm.pop()))
    end-code
    // ( x -- str ) Convert to string.
    last :: safe=True

code list
    vm.push(list(vm.pop()))
    end-code
    // ( x -- list ) Convert to list.
    last :: safe=True

code dict
    vm.push(dict(vm.pop()))
    end-code
    // ( x -- dict ) Convert to dictionary.
    last :: safe=True

code set
    vm.push(set(vm.pop()))
    end-code
    // ( x -- set ) Convert to set.
    last :: safe=True

code tuple
    vm.push(tuple(vm.pop()))
    end-code
    // ( x -- tuple ) Convert to tuple.
    last :: safe=True

code type
    vm.push(type(vm.pop()))
    end-code
    // ( x -- type ) Return Python type.
    last :: safe=True

code {}
    vm.push({})
    end-code
    // ( -- dict ) Push an empty dictionary.
    last :: safe=True

code []
    vm.push([])
    end-code
    // ( -- list ) Push an empty list.
    last :: safe=True

code count
    if not vm.dstack:
        raise KernelError("count needs a stack item")
    vm.push(len(vm.dstack[-1]))
    end-code
    // ( x -- x n ) Leave x and push its length.
    last :: safe=True

code trim
    val = vm.pop()
    if not isinstance(val, str):
        raise KernelError("trim expects a string")
    vm.push(val.strip())
    end-code
    // ( string -- string' ) Strip leading and trailing whitespace.
    last :: safe=True

\ =====================================================================
\ 5. Strings and Display
\ =====================================================================

code .
    print(vm.pop(), end="", flush=True)
    end-code
    // ( x -- ) Output top stack value without trailing newline.
    last :: safe=True

code .s
    print(vm.dstack)
    end-code immediate
    // ( -- ) Display data stack non-destructively.
    last :: safe=True

code cr
    print()
    end-code
    // ( -- ) Print a newline.
    last :: safe=True

code space
    print(" ", end="", flush=True)
    end-code
    // ( -- ) Print a single space.
    last :: safe=True

code words
    line = vm.input.read(until="\n") if "\n" in vm.input.remaining else vm.input.rest()
    patterns = [p.lower() for p in line.strip().split() if p.strip()]
    if not patterns:
        matched = list(vm.words.keys())
    else:
        matched = [name for name in vm.words.keys() if all(p in name.lower() for p in patterns)]
    if matched:
        print(" ".join(matched))
    end-code immediate
    last :: safe=True
    // ( [<patterns>] -- ) List words in dictionary filtered by pattern(s).
    /// If no patterns given, list all word names.
    /// If patterns given, list names containing all patterns (case-insensitive AND).

code see
    name = vm.input.read()
    if not name:
        raise KernelError("see expects a word name")
    word = vm.tick(name)
    if word is None:
        raise KernelError(f"Unknown word: {name}")

    # Stage 1: Documentation (if help or comment exists)
    has_doc = bool(getattr(word, "help", "") or getattr(word, "comment", ""))
    if has_doc:
        help_text = word.help.strip() if getattr(word, "help", "") else ""
        if help_text:
            print(f"{word.name} {help_text}")
        else:
            print(word.name)
        if getattr(word, "comment", ""):
            for line in word.comment.splitlines():
                print(f"    {line}")
        print()

    # Stage 2: Word Object Metadata Dict (including properties)
    cat = getattr(word, "category", "") or getattr(word, "type", "")
    if not cat or (cat == "host" and getattr(word, "source", "")):
        if isinstance(getattr(word, "action", None), tuple):
            cat = "colon"
        elif getattr(word, "source", ""):
            cat = "code"
        else:
            cat = cat or "host"

    meta = {
        "name": word.name,
        "category": cat,
        "immediate": bool(getattr(word, "immediate", False)),
        "action": getattr(word, "action", None),
        "body": getattr(word, "body", None),
        "help": "..." if getattr(word, "help", "") else "",
        "comment": "..." if getattr(word, "comment", "") else "",
        "source": "..." if getattr(word, "source", "") else "",
    }
    props = dict(getattr(word, "properties", {}) or {})
    for k, v in props.items():
        if k not in meta and not k.startswith("_"):
            meta[k] = v
    for k, v in getattr(word, "__dict__", {}).items():
        if k not in meta and k != "properties" and k != "type" and not k.startswith("_"):
            meta[k] = v

    MAX_DISPLAY_LEN = 1024

    def _trunc_inline(text, limit=MAX_DISPLAY_LEN, closing=""):
        if len(text) <= limit:
            return text
        suffix = f" ... (truncated){closing}"
        return text[:max(0, limit - len(suffix))] + suffix

    def _fmt_action_item(it):
        if isinstance(it, type(word)):
            return repr(it)
        if callable(it):
            label = getattr(it, "name", None) or getattr(it, "source", None)
            if label:
                return f"<callable {label!r}>"
            return f"<callable {getattr(it, '__name__', 'op')!r}>"
        return repr(it)

    meta_lines = ["{"]
    for k, v in meta.items():
        if k == "action" and isinstance(v, tuple):
            items = [_fmt_action_item(item) for item in v]
            val_repr = f"({', '.join(items)})" if len(items) != 1 else f"({items[0]},)"
            val_repr = _trunc_inline(val_repr, MAX_DISPLAY_LEN, closing=")")
        elif k == "action" and callable(v):
            val_repr = _trunc_inline(f"<callable {word.name!r}>", MAX_DISPLAY_LEN)
        else:
            val_repr = repr(v)
        meta_lines.append(f"    {k!r}: {val_repr},")
    if meta_lines[-1].endswith(","):
        meta_lines[-1] = meta_lines[-1][:-1]
    meta_lines.append("}")
    print("\n".join(meta_lines))
    print()

    # Stage 3: Definition / Source Code
    if getattr(word, "category", "") == "value":
        val = word.body[0] if hasattr(word, "body") and word.body else getattr(word, "value", None)
        print(f"{val!r} value {word.name}")
    elif getattr(word, "category", "") == "constant" or (hasattr(word, "body") and word.category == "constant"):
        val = word.body[0] if hasattr(word, "body") and word.body else getattr(word, "value", None)
        print(f"{val!r} constant {word.name}")
    elif getattr(word, "category", "") == "variable" or (hasattr(word, "body") and word.category == "variable"):
        print(f"variable {word.name} (body: {word.body!r})")
    elif getattr(word, "category", "") == "string-quote":
        print(f"char {word.body[0]!r} string-quote {word.name}")
    elif getattr(word, "category", "") == "print-string-quote":
        print(f"char {word.body[0]!r} print-string-quote {word.name}")
    elif getattr(word, "category", "") == "created" or (hasattr(word, "body") and word.body is not None and not isinstance(getattr(word, "action", None), tuple)):
        print(f"created {word.name} (body: {word.body!r})")
    elif getattr(word, "category", "") == "colon" or isinstance(getattr(word, "action", None), tuple):
        parts = []
        for item in word.action:
            if hasattr(item, "name") and item.name:
                parts.append("does>" if item.name == "(does>)" else str(item.name))
            elif hasattr(item, "source") and item.source:
                parts.append(str(item.source))
            elif hasattr(item, "value"):
                if hasattr(item.value, "name"):
                    parts.append(f"['] {item.value.name}")
                elif isinstance(item.value, str):
                    parts.append(f's" {item.value}"')
                else:
                    parts.append(repr(item.value))
            elif isinstance(item, int):
                parts.append(str(item))
            elif callable(item):
                src = getattr(item, "name", None) or getattr(item, "source", None)
                if not src:
                    import inspect
                    try:
                        src = inspect.getsource(item).strip()
                    except Exception:
                        src = getattr(item, "__name__", repr(item))
                parts.append(str(src))
            else:
                parts.append(repr(item))
        imm = " immediate" if word.immediate else ""
        prefix = f": {word.name} "
        ending = f" ;{imm}"
        body_limit = max(64, MAX_DISPLAY_LEN - len(prefix) - len(ending))
        body_str = _trunc_inline(" ".join(parts), body_limit)
        print(f"{prefix}{body_str}{ending}")
    elif getattr(word, "source", ""):
        header = f"code {word.name}"
        footer = "end-code" + (" immediate" if word.immediate else "")
        src = word.source.rstrip()
        src_limit = max(64, MAX_DISPLAY_LEN - len(header) - len(footer) - 2)
        if len(src) > src_limit:
            trunc_marker = "\n    ... (truncated)"
            src = src[:max(0, src_limit - len(trunc_marker))].rstrip() + trunc_marker
        print(f"{header}\n{src}\n{footer}")
    else:
        imm = " (immediate)" if word.immediate else ""
        act_repr = _trunc_inline(repr(word.action), MAX_DISPLAY_LEN)
        print(f"Host word {word.name}: {act_repr}{imm}")
    end-code immediate
    last :: safe=True
    // ( <name> -- ) Decompile and display the documentation, object metadata, and definition of word.
    /// Print the documentation header, word object metadata dictionary (including properties), and definition source.

code char
    tok = vm.input.read()
    if tok is None:
        raise KernelError("char expects a token")
    if vm.compiling:
        vm.literal(tok)
    else:
        vm.push(tok)
    end-code immediate
    // ( <token> -- string ) Read next token as string and push/compile it.
    last :: safe=True

code word
    delim = vm.pop()
    if not delim:
        val = vm.input.rest()
    elif delim == " " or delim == "\\s":
        val = vm.input.read()
    elif delim == chr(10) or delim == "\\n":
        val = vm.input.read(until=chr(10)) if chr(10) in vm.input.remaining else vm.input.rest()
    else:
        val = vm.input.read(until=delim)
    vm.push(val if val is not None else "")
    end-code
    // ( delim -- text ) Read text from input buffer up to delimiter.
    last :: safe=True

code tib.append
    txt = vm.pop()
    if not isinstance(txt, str):
        raise KernelError("tib.append expects string")
    vm.input.append(txt)
    end-code
    // ( text -- ) Append text to current input buffer.

\ =====================================================================
\ 6. Control Flow Engine and Structures
\ =====================================================================

code branch
    vm.frame.ip = vm.frame.colon_code[vm.frame.ip]
    end-code
    // ( -- ) Unconditional branch at runtime.
    last :: safe=True

code 0branch
    if not vm.pop():
        vm.frame.ip = vm.frame.colon_code[vm.frame.ip]
    else:
        vm.frame.ip += 1
    end-code
    // ( flag -- ) Conditional branch if flag is false at runtime.
    last :: safe=True

code doNext
    r = vm.rstack
    if not r:
        raise KernelError("rstack underflow in doNext")
    count = r[-1] - 1
    if count >= 0:
        r[-1] = count
        vm.frame.ip = vm.frame.colon_code[vm.frame.ip]
    else:
        r.pop()
        vm.frame.ip += 1
    end-code
    // ( -- ) Runtime loop counter step for 'next'.
    last :: safe=True

code here
    if not vm.compiling:
        raise KernelError("here only valid during compilation")
    vm.push(len(vm._builder.colon_code))
    end-code
    // ( -- addr ) Return the current compilation address in the definition body.
    last :: safe=True

code ,
    val = vm.pop()
    if vm.compiling:
        vm._builder.colon_code.append(val)
    else:
        target = vm.latest
        if target is None or not hasattr(target, "body") or target.body is None:
            raise KernelError("No created word body being populated")
        target.body.append(val)
    end-code
    // ( x -- ) Compile an operation into definition, or append to created word body.
    last :: safe=True

code !
    addr = vm.pop()
    val = vm.pop()
    if isinstance(addr, list):
        if not addr:
            addr.append(val)
        else:
            addr[0] = val
    elif isinstance(addr, int):
        if vm.compiling:
            vm._builder.colon_code[addr] = val
        else:
            raise KernelError("Integer address only valid during compilation")
    else:
        raise KernelError("! expects list or integer compilation address")
    end-code
    // ( val addr -- ) Store value into memory cell or compilation address.
    last :: safe=True

code @
    addr = vm.pop()
    if isinstance(addr, list):
        if not addr:
            raise KernelError("Fetch from empty body")
        vm.push(addr[0])
    elif isinstance(addr, int):
        if vm.compiling:
            vm.push(vm._builder.colon_code[addr])
        else:
            raise KernelError("Integer address only valid during compilation")
    else:
        raise KernelError("@ expects list or integer compilation address")
    end-code
    // ( addr -- val ) Fetch value from memory cell or compilation address.
    last :: safe=True

code [']
    tok = vm.input.read()
    if tok is None:
        raise KernelError("['] expects a word name")
    word = vm.tick(tok)
    if word is None:
        raise KernelError(f"['] unknown word: {tok}")
    vm.literal(word)
    end-code immediate
    // ( <name> -- ) Compile word reference as literal.
    last :: safe=True

code [compile]
    tok = vm.input.read()
    if tok is None:
        raise KernelError("[compile] expects a word name")
    word = vm.tick(tok)
    if word is None:
        raise KernelError(f"[compile] unknown word: {tok}")
    vm.comma(word)
    end-code immediate
    // ( <name> -- ) Compile an immediate word into current definition.
    last :: safe=True

code alias
    target = vm.pop()
    if not hasattr(target, "action") or not isinstance(getattr(target, "name", None), str):
        raise KernelError("alias expects a word on the stack.")
    alias_name = vm.input.read()
    if alias_name is None:
        raise KernelError("Expected a name after alias.")
    new_word = vm.define(alias_name, (target,), immediate=target.immediate,
                         source=f": {alias_name} {target.name} ;",
                         help=target.help, comment=target.comment, category="alias",
                         properties=dict(getattr(target, "properties", {})))
    setattr(new_word, "type", "alias")
    for k, v in getattr(target, "__dict__", {}).items():
        if not k.startswith("_") and k not in ("name", "action", "immediate", "category", "source", "help", "comment"):
            setattr(new_word, k, v)
    end-code immediate
    last :: safe=True
    // ( word <alias-name> -- ) Define an alias for an existing word.
    /// Usage: ' true alias True. The alias executes the original word.

' true alias True
' false alias False
' none alias None
' inf alias infinity
' -inf alias -infinity


: begin // ( -- addr ) Mark the start of an indefinite loop.
    here ; immediate
    last :: safe=True
    /// Push current compilation address (here) as backward branch destination.

: until // ( addr -- ) Conditional loop termination: repeat if flag is false.
    ['] 0branch , , ; immediate
    last :: safe=True
    /// Compile 0branch back to addr. Exit loop when flag is true.

: again // ( addr -- ) Unconditional loop repeat: loop forever.
    ['] branch , , ; immediate
    last :: safe=True
    /// Compile branch back to addr.

: if // ( flag -- ) Conditional forward branch: execute following code if flag is true.
    ['] 0branch , here 0 , ; immediate
    last :: safe=True
    /// Compile 0branch and reserve a forward patch address on the compilation stack.

: ahead // ( -- addr ) Unconditional forward branch.
    ['] branch , here 0 , ; immediate
    last :: safe=True
    /// Compile branch and reserve a forward patch address on the compilation stack.

: then // ( addr -- ) Resolve a forward branch target for if/else/ahead.
    here swap ! ; immediate
    last :: safe=True
    /// Patch target cell at addr to point to current compilation address (here).

: else // ( addr1 -- addr2 ) Alternate branch clause for if ... else ... then.
    [compile] ahead swap [compile] then ; immediate
    last :: safe=True
    /// Compile ahead branch past false block and resolve preceding if branch.

: ?dup // ( x -- x x | x ) Duplicate TOS if it is logically true.
    dup if dup then ;
    last :: safe=True
    /// Tests TOS using Python truthiness. If true, leaves two copies of x; if false, leaves x.

: while // ( addr1 -- addr2 addr1 ) Test loop condition in begin ... while ... repeat.
    [compile] if swap ; immediate
    last :: safe=True
    /// Compile if check; if false, exit past repeat.

: repeat // ( addr2 addr1 -- ) End a begin ... while ... repeat loop.
    [compile] again [compile] then ; immediate
    last :: safe=True
    /// Compile again back to addr1 and resolve the forward branch from while at addr2.

: aft // ( addr1 -- addr2 addr1 ) Jump past code on the first loop iteration.
    drop [compile] ahead [compile] begin swap ; immediate
    last :: safe=True
    /// Used in for ... aft ... then ... next loops to skip first iteration logic.

: for // ( count -- ) ( R: -- count ) Begin a for ... next counted loop.
    ['] >r , here ; immediate
    last :: safe=True
    /// Compile >r to put count on rstack and leave loop start address (here) on stack.

: next // ( addr -- ) End a for ... next counted loop.
    ['] doNext , , ; immediate
    last :: safe=True
    /// Compile doNext and target address back to the beginning of the for loop.

\ =====================================================================
\ 7. Defining Words: create, does>, constant, variable, value, to
\ =====================================================================

code create
    name = vm.input.read()
    if not name:
        raise KernelError("create expects a name")
    body = []
    def default_action(v, b=body):
        v.push(b)
    word = vm.define(name, default_action, category="created")
    word.body = body
    word_cls = type(word)
    if not isinstance(getattr(word_cls, "value", None), property):
        def _get_val(w):
            if hasattr(w, "body") and isinstance(w.body, list) and len(w.body) > 0:
                return w.body[0]
            return getattr(w, "_value", None)
        def _set_val(w, val):
            w._value = val
            if hasattr(w, "body") and isinstance(w.body, list) and len(w.body) > 0:
                w.body[0] = val
        word_cls.value = property(_get_val, _set_val)
    end-code
    // ( <name> -- ) Create a new word with an initialized data body.
    last :: safe=True

code (does>)
    child = vm.latest
    if child is None or not hasattr(child, "body"):
        raise KernelError("does> needs a created word")
    frame = vm.frame
    if frame is None or not isinstance(frame.colon_code, tuple):
        raise KernelError("does> runtime called outside colon definition")
    steps = frame.colon_code[frame.ip:]
    defining_word = getattr(frame, "word", None)
    if defining_word:
        child.category = defining_word.name
    def child_action(v, w=child, s=steps):
        v.push(w.body)
        yield from v.call(s)
    child.action = child_action
    frame.ip = len(frame.colon_code)
    end-code
    // ( -- ) Runtime helper for does>.

code does>
    vm.comma(vm.words["(does>)"])
    end-code immediate
    // ( -- ) Define runtime behavior for words built by the current defining word.
    last :: safe=True

: constant // ( val <name> -- ) Define a named constant with value val.
    create , does> @ ;
    last :: safe=True
    /// Defined via create ... does>. Executing the constant pushes val.

: variable // ( <name> -- ) Define a named variable initialized to 0.
    create 0 , does> ;
    last :: safe=True
    /// Executing pushes variable's body list. Use @ to fetch and ! to store.

: value // ( val <name> -- ) Define a named reassignable value initialized to val.
    create , does> @ ;
    last :: safe=True
    /// Defined via create ... does>. Executing pushes current value. Update via 'to'.

code to
    tok = vm.input.read()
    if tok is None:
        raise KernelError("to expects a value word name")
    word = vm.tick(tok)
    if word is None or getattr(word, "category", "") != "value" or not hasattr(word, "body") or not word.body:
        raise KernelError(f"to expects a value word, got {tok}")
    if vm.compiling:
        def op(v, target=word):
            target.body[0] = v.pop()
        op.name = f"to {word.name}"
        op._safe = True
        vm.comma(op)
    else:
        word.body[0] = vm.pop()
    end-code immediate
    last :: safe=True
    // ( val <name> -- ) Set value of a word created by value.
    /// If interpreting, update value immediately. If compiling, compile runtime assignment.

\ String Quote Delimiter Families

code (s)
    delim = vm.pop()
    remaining = vm.input.remaining
    chars = []
    idx = 0
    escape_map = {
        "n": "\n",
        "r": "\r",
        "t": "\t",
        "\\": "\\",
    }
    while idx < len(remaining):
        ch = remaining[idx]
        if ch == "\\" and idx + 1 < len(remaining):
            nxt = remaining[idx + 1]
            if nxt == delim:
                chars.append(delim)
                idx += 2
                continue
            elif nxt in escape_map:
                chars.append(escape_map[nxt])
                idx += 2
                continue
        if ch == delim:
            break
        chars.append(ch)
        idx += 1
    if idx >= len(remaining):
        raise KernelError(f"Missing boundary: {delim!r}")
    vm.input.consume(idx + 1)
    raw = "".join(chars)
    val = raw[1:] if raw.startswith(" ") else raw
    if vm.compiling:
        vm.literal(val)
    else:
        vm.push(val)
    end-code
    last :: safe=True
    // ( delim -- string ) Internal engine for parsing string delimited by delim.
    /// Parses input stream up to delim with backslash escape support (\n, \r, \t, \delim -> delim, \\ -> \).
    /// Unrecognized escapes (e.g. \x) remain verbatim. Strips one leading space, then pushes or compiles the literal.

code (string-quote-doc)
    w = vm.latest
    d = w.body[0] if getattr(w, "body", None) else '"'
    w.help = f"( <string>{d} -- string ) Parse string delimited by {d} (supports \\n, \\r, \\t, \\{d}, and \\\\ escaping)."
    w.comment = (
        f"Part of the s[\"'`|^/] string family. Delimiter is {d!r}.\n"
        f"Reads up to {d!r} with backslash escaping (\\n, \\r, \\t, \\{d}, and \\\\; unrecognized escapes kept verbatim).\n"
        f"Strips one leading space if present.\n"
        f"Friends: s\" s' s` s| s^ s/ and <text> ... </text>.\n"
        f"If your text contains {d!r}, use \\{d} or an alternative delimiter from Friends."
    )
    w.properties["safe"] = True
    w.safe = True
    end-code
    // ( -- ) Populate help, comment, and safe=True on the latest string-quote word.
    last :: safe=True

: string-quote // ( delim <name> -- ) Define an immediate string quote word for delim.
    create , [compile] immediate (string-quote-doc)
    does> ( -- string )
    @ (s) ;
    last :: safe=True
    /// Factor for the s["'`|^/] family via create ... does>.
    /// Automatically populates the child word's help, comment, and safe=True property.
    /// Child words support backslash escaping for \n, \r, \t, delim, and \\.

char " string-quote s"
char ' string-quote s'
char ` string-quote s`
char | string-quote s|
char ^ string-quote s^
char / string-quote s/



code (print-string)
    if vm.compiling:
        vm.comma(vm.tick("."))
    else:
        yield from vm.call(vm.tick("."))
    end-code
    last :: safe=True
    // ( string -- ) Print a string now or compile its output into the current definition.
    /// While compiling, append the "." word after the parsed string literal.

code (print-string-quote-doc)
    w = vm.latest
    d = w.body[0] if getattr(w, "body", None) else '"'
    w.help = f"( <string>{d} -- ) Parse and print text up to the next {d} (supports \\n, \\r, \\t, \\{d}, and \\\\ escaping)."
    w.comment = (
        f"Part of the .[\"'`|^/] print-string family. Delimiter is {d!r}.\n"
        f"Prints immediately while interpreting; inside a colon definition, compiles the text and prints it when called. Does not append a newline.\n"
        f"Supports backslash escaping (\\n, \\r, \\t, \\{d}, and \\\\; unrecognized escapes kept verbatim).\n"
        f"Friends: .\" .' .` .| .^ ./\n"
        f"If your text contains {d!r}, use \\{d} or an alternative delimiter from Friends."
    )
    w.properties["safe"] = True
    w.safe = True
    end-code
    // ( -- ) Populate help, comment, and safe=True on the latest print-string-quote word.
    last :: safe=True

: print-string-quote // ( delim <name> -- ) Define an immediate word that parses and prints a delimited string.
    create , [compile] immediate (print-string-quote-doc)
    does> @ (s) (print-string) ;
    last :: safe=True
    /// Factor for the .["'`|^/] family via create ... does>.
    /// Automatically populates the child word's help, comment, and safe=True property.
    /// In interpretation mode, prints immediately without a newline; while compiling, compiles the literal and "." call.

char " print-string-quote ."
char ' print-string-quote .'
char ` print-string-quote .`
char | print-string-quote .|
char ^ print-string-quote .^
char / print-string-quote ./






\ =====================================================================
\ 8. Compilation Control and Meta-Programming
\ =====================================================================

code [
    vm.host.setdefault('_base2_brackets', []).append(vm._builder)
    vm._builder = None
    end-code immediate
    // ( -- ) Enter interpretation state while compiling.
    last :: safe=True

code ]
    brackets = vm.host.get('_base2_brackets')
    if not brackets:
        raise KernelError("] without matching [")
    vm._builder = brackets.pop()
    end-code immediate
    // ( -- ) Resume compilation after [.
    last :: safe=True

code compiling
    vm.push(vm.compiling)
    end-code
    // ( -- flag ) Report whether compilation is active.
    last :: safe=True

code literal
    val = vm.pop()
    if vm.compiling:
        vm.literal(val)
    elif vm.host.get("_base2_brackets"):
        builder = vm._builder
        vm._builder = vm.host["_base2_brackets"][-1]
        try:
            vm.literal(val)
        finally:
            vm._builder = builder
    else:
        raise KernelError("literal requires an active definition")
    end-code immediate
    // ( x -- ) Compile literal into active definition.
    last :: safe=True

code compile
    tok = vm.input.read()
    if tok is None:
        raise KernelError("compile expects a word name")
    word = vm.tick(tok)
    if word is None:
        raise KernelError(f"compile: unknown word {tok}")
    vm.comma(word)
    end-code immediate
    // ( <name> -- ) Compile the named word into current definition.
    last :: safe=True

code compile-only
    if vm.latest is not None:
        vm.latest.compileonly = True
    end-code
    // ( -- ) Mark latest word as compile-only.
    last :: safe=True

code interpret-only
    if vm.latest is not None:
        vm.latest.interpretonly = True
    end-code
    // ( -- ) Mark latest word as interpret-only.
    last :: safe=True

code nop
    pass
    end-code
    // ( -- ) No operation.
    last :: safe=True

code perform
    target = vm.pop()
    yield from vm.call(target)
    end-code
    // ( word|callable -- ) Execute word or callable.

: execute // ( word|callable -- ) Execute word or callable.
    perform ;
    last :: safe=True

code stop
    vm.abort()
    end-code
    // ( -- ) Abort the current Forth task.

code ?stop
    if vm.pop():
        vm.abort()
    end-code
    // ( flag -- ) Abort current task when flag is true.

code forget
    name = vm.input.read()
    if name is None:
        raise KernelError("forget expects a name")
    if name not in vm.words:
        raise KernelError(f"forget: unknown word {name}")
    del vm.words[name]
    end-code immediate
    // ( <name> -- ) Remove word from dictionary.

\ =====================================================================
\ 9. Case Structure
\ =====================================================================

: case // ( -- 0 ) Begin a case ... of ... endof ... endcase structure.
    0 ; immediate
    last :: safe=True

: of // ( -- ) Compare selector with case value.
    ['] over , ['] = , [compile] if ['] drop , ; immediate
    last :: safe=True

: endof // ( -- ) Finish a case branch.
    [compile] else ; immediate
    last :: safe=True

: endcase // ( -- ) Resolve case branches and drop selector.
    ['] drop ,
    begin
        ?dup
    while
        [compile] then
    repeat ; immediate
    last :: safe=True

\ =====================================================================
\ 10. Python Interoperability
\ =====================================================================

code <py>
    import re
    curr = vm.input.remaining
    match = re.search(r"</py>|</pyV>", curr)
    if not match:
        raise KernelError("Expected </py> or </pyV>")
    code_str = curr[1:match.start()]
    vm.input.consume(match.start())
    vm.push(code_str)
    end-code immediate
    // ( <python> -- string ) Read Python code until </py> or </pyV>.
    last :: safe=True

code </py>
    source = vm.pop()
    import textwrap
    source = textwrap.dedent(source)
    if vm.compiling:
        def op(v):
            exec(source, {"vm": v, **v.host})
        op.source = source
        op.name = f"py: {source.strip()}"
        vm.comma(op)
    else:
        exec(source, {"vm": vm, **vm.host})
    end-code immediate
    // ( string -- ) Execute Python code block without pushing a result.

code </pyV>
    source = vm.pop().strip()
    wrapped = f"vm.push({source})"
    if vm.compiling:
        def op(v):
            exec(wrapped, {"vm": v, **v.host})
        op.source = source
        op.name = f"py> {source}"
        vm.comma(op)
    else:
        exec(wrapped, {"vm": vm, **vm.host})
    end-code immediate
    // ( string -- result ) Evaluate Python expression and push result onto stack.

: py: // ( <python_token> -- ) Execute next single-token Python code without return value.
    BL word [compile] </py>  ; immediate
    last :: safe=True
    /// Read one whitespace-free word of Python code and execute it in host environment.

: py> // ( <python_expr> -- result ) Evaluate next single-token Python expression.
    BL word [compile] </pyV> ; immediate
    last :: safe=True
    /// Read one whitespace-free word of Python expression, evaluate it, and push result onto stack.

: py:: // ( <python_line> -- ) Execute Python code up to newline without return value.
    CR word [compile] </py>  ; immediate
    last :: safe=True
    /// Read remainder of line as Python code (spaces allowed) and execute in host environment.

: py>> // ( <python_expr> -- result ) Evaluate Python expression up to newline.
    CR word [compile] </pyV> ; immediate
    last :: safe=True
    /// Read remainder of line as Python expression (spaces allowed) and push result onto stack.

code (::)
    stmt = vm.pop().strip()
    if not stmt:
        raise KernelError("Expected member or expression after ::")

    def _parse_val(raw):
        s = raw.strip()
        low = s.lower()
        if low == "true":
            return True
        if low == "false":
            return False
        try:
            return int(s)
        except ValueError:
            try:
                return float(s)
            except ValueError:
                return s

    if vm.compiling:
        def op(v, s=stmt):
            target = v.pop()
            if "=" in s and not s.startswith("(") and not s.startswith("["):
                key, val_str = s.split("=", 1)
                key = key.strip()
                val = _parse_val(val_str)
                try:
                    setattr(target, key, val)
                except Exception:
                    pass
                if hasattr(target, "properties") and isinstance(target.properties, dict):
                    target.properties[key] = val
            else:
                code_str = f"obj{s}" if s.startswith("[") or s.startswith("(") else f"obj.{s}"
                exec(code_str, {"vm": v, "obj": target, **v.host})
        op.source = stmt
        op.name = f":: {stmt}"
        vm.comma(op)
    else:
        target = vm.pop()
        if "=" in stmt and not stmt.startswith("(") and not stmt.startswith("["):
            key, val_str = stmt.split("=", 1)
            key = key.strip()
            val = _parse_val(val_str)
            try:
                setattr(target, key, val)
            except Exception:
                pass
            if hasattr(target, "properties") and isinstance(target.properties, dict):
                target.properties[key] = val
        else:
            code_str = f"obj{stmt}" if stmt.startswith("[") or stmt.startswith("(") else f"obj.{stmt}"
            exec(code_str, {"vm": vm, "obj": target, **vm.host})
    end-code
    // ( str -- ) Access member or call method on TOS without pushing result.

: :: // ( <member> -- ) Invoke member or statement on TOS without return value.
    BL word (::) ; immediate
    last :: safe=True

code (:>)
    stmt = vm.pop().strip()
    if not stmt:
        raise KernelError("Expected member or expression after :>")
    if stmt.startswith("[") or stmt.startswith("("):
        code_str = f"vm.push(vm.pop(){stmt})"
    else:
        code_str = f"vm.push(vm.pop().{stmt})"
    if vm.compiling:
        def op(v):
            exec(code_str, {"vm": v, **v.host})
        op.source = stmt
        op.name = f":> {stmt}"
        vm.comma(op)
    else:
        exec(code_str, {"vm": vm, **vm.host})
    end-code
    // ( str -- result ) Access member or call method on TOS and push result.

: :> // ( <member> -- result ) Access member on TOS and push result onto data stack.
    BL word (:>) ; immediate
    last :: safe=True
    /// Read next token as attribute or method call, evaluate on TOS, and push the result.

\ =====================================================================
\ 11. REPL Greeting Text
\ =====================================================================

code (greeting-banner)
    try:
        import sys
        from prompt_toolkit.formatted_text import FormattedText
        from prompt_toolkit.shortcuts import print_formatted_text
        from prompt_toolkit.styles import Style
        print_formatted_text(
            FormattedText([("class:greeting.title", "\np e f o r t h   v 2")]),
            style=Style.from_dict({"greeting.title": "bold #5fd7ff"}),
            file=sys.stdout,
        )
    except Exception:
        print("\np e f o r t h   v 2")

    runtime_loaded_modified = None
    runtime_disk_modified = None
    runtime_disk_file = None
    runtime_stale = False
    ver = "unknown"
    try:
        import ai
        ver = ai.get_version()
        freshness = ai.get_runtime_freshness(vm)
        loaded_info = freshness.get("loaded") or {}
        disk_info = freshness.get("disk") or {}
        runtime_loaded_modified = loaded_info.get("modified") or disk_info.get("modified")
        runtime_disk_modified = disk_info.get("modified")
        runtime_disk_file = disk_info.get("file")
        runtime_stale = bool(freshness.get("stale"))
    except Exception:
        pass

    if isinstance(runtime_loaded_modified, str) and runtime_loaded_modified:
        if runtime_stale and isinstance(runtime_disk_modified, str) and runtime_disk_modified:
            file_note = f" ({runtime_disk_file})" if runtime_disk_file else ""
            print(f"{ver} - Runtime loaded: {runtime_loaded_modified} [STALE: disk updated {runtime_disk_modified}{file_note} — restart required]")
        else:
            print(f"{ver} - Runtime modified: {runtime_loaded_modified}")
    else:
        print(f"{ver}")

    fallback_notice = vm.host.get("ai_fallback_notice")
    if fallback_notice:
        print(f"\n{fallback_notice}")

    ai_avail = vm.host.get("ai_available")
    if ai_avail is None:
        try:
            import ai
            ai_avail = ai.has_valid_api_key(vm)
        except Exception:
            ai_avail = False

    if not ai_avail:
        if vm.host.get("ai_provider_config_error"):
            print(f"\n{vm.host['ai_provider_config_error']}")
            print("Falling back to Forth mode (>).")
        else:
            req_env = vm.host.get("ai_required_key_env")
            if not req_env:
                try:
                    import ai
                    active_prof = ai.get_active_stateless_profile(vm)
                    req_env = active_prof.get("api_key_env", "OPENAI_API_KEY")
                except Exception:
                    req_env = "OPENAI_API_KEY"
            print(f"\n[Notice] {req_env} is not set; no configured provider has usable credentials, so AI features are unavailable.")
            print("Falling back to Forth mode (>). Configure the API key required by a provider in .env to enable chat mode.")
    end-code
    last :: safe=True
    // ( -- ) Display the REPL startup banner, version, and AI availability notice.
    /// AI discovery: internal helper used by greeting; reports loaded/runtime freshness and provider credential availability.

code (greeting-guide)
    mode = vm.host.get("repl_mode", "forth")
    if mode == "chat":
        print("Chat with AI directly. Type '/help' for instructions, '/forth' for Forth mode.")
    else:
        ai_avail = vm.host.get("ai_available")
        if ai_avail is None:
            try:
                import ai
                ai_avail = ai.has_valid_api_key(vm)
            except Exception:
                ai_avail = False
        if ai_avail:
            print("Type 'help' for instructions, 'ai: <prompt>' for AI, 'chat' for chat mode.")
        else:
            print("Type 'help' for instructions, 'bye' to exit.")
    end-code
    last :: safe=True
    // ( -- ) Display usage guidance for the active REPL mode.
    /// AI discovery: internal helper used by greeting; selects instructions based on repl_mode and AI credential availability.

: greeting // ( -- ) Display the complete REPL greeting and input hints.
    (greeting-banner)
    cr
    ." Talk with our GitHub repo using Copilot for help, code samples, and the whys behind peforth." cr
    (greeting-guide) cr
    ." [Enter] submits / [Ctrl+J] adds a line / [Esc] interrupt." cr
    cr ;
    last :: safe=True
    /// AI discovery: public startup greeting, composed from (greeting-banner) and (greeting-guide).
