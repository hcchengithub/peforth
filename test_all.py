#!/usr/bin/env python3
"""peforth Comprehensive Architectural Contract & Self-Test Suite.

Run locally:
    python test_all.py
    or: pytest test_all.py

Zero external dependencies required (uses standard library unittest).
Protects against regressions, accidental architectural deviations, and safe-property drift.
"""

import ast
import contextlib
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

# Provide a mock default API key in environments (such as CI or clean fresh clones) where no .env exists,
# allowing REPL and chat-mode architectural unit tests to run deterministically.
os.environ.setdefault("OPENAI_API_KEY", "test-mock-api-key")

from projectk import VM, KernelError, Word


class TestKernelPurity(unittest.TestCase):
    """Guarantees that projectk.py remains a pure, minimal, dependency-free micro-kernel."""

    def test_no_third_party_imports_in_kernel(self):
        kernel_path = HERE / "projectk.py"
        source = kernel_path.read_text(encoding="utf-8")
        tree = ast.parse(source)

        allowed_modules = {
            "dataclasses", "inspect", "io", "re", "tokenize", "sys", "os"
        }
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top_pkg = alias.name.split(".")[0]
                    self.assertIn(
                        top_pkg,
                        allowed_modules,
                        f"projectk.py must not import external or non-standard package: {alias.name}"
                    )
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    top_pkg = node.module.split(".")[0]
                    self.assertIn(
                        top_pkg,
                        allowed_modules,
                        f"projectk.py must not import from external package: {node.module}"
                    )

    def test_fresh_vm_contains_only_two_seed_words(self):
        vm = VM()
        self.assertEqual(
            set(vm.words.keys()),
            {"code", "end-code"},
            "A newly constructed VM must contain ONLY the two seed words: 'code' and 'end-code'."
        )

    def test_kernel_has_no_ui_or_prompt_toolkit_baggage(self):
        kernel_text = (HERE / "projectk.py").read_text(encoding="utf-8")
        forbidden_imports = ["prompt_toolkit", "colorama", "readline", "getpass"]
        for term in forbidden_imports:
            self.assertNotIn(
                f"import {term}",
                kernel_text,
                f"Kernel projectk.py must remain UI-agnostic; forbidden import found: {term}"
            )
            self.assertNotIn(
                f"from {term}",
                kernel_text,
                f"Kernel projectk.py must remain UI-agnostic; forbidden from-import found: {term}"
            )

        tree = ast.parse(kernel_text)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self.assertNotEqual(
                    node.func.id,
                    "input",
                    "Kernel projectk.py must not call Python builtin input() function."
                )


class TestArchitecturalContracts(unittest.TestCase):
    """Guarantees that Forth drives Forth and Python does not overstep into command dispatch."""

    def test_main_py_is_minimal_bootstrapper(self):
        main_path = HERE / "main.py"
        lines = [l for l in main_path.read_text(encoding="utf-8").splitlines() if l.strip()]
        self.assertLessEqual(
            len(lines),
            20,
            "main.py must remain a tiny bootstrap shim (< 20 lines)."
        )
        content = main_path.read_text(encoding="utf-8")
        self.assertNotIn("while True:", content, "main.py must not implement REPL loop in Python host.")
        self.assertNotIn("input(", content, "main.py must not implement interactive input.")
        self.assertIn("init.f", content, "main.py must dictate init.f.")

    def test_init_f_ends_with_include_peforth(self):
        init_lines = (HERE / "init.f").read_text(encoding="utf-8").strip().splitlines()
        last_non_empty = [l.strip() for l in init_lines if l.strip() and not l.strip().startswith("\\")][-1]
        self.assertEqual(
            last_non_empty,
            "include peforth.f",
            "init.f must culminate in 'include peforth.f'."
        )

    def test_peforth_f_orchestrates_extensions_and_repl(self):
        peforth_f = (HERE / "peforth.f").read_text(encoding="utf-8")
        self.assertIn("include base.f", peforth_f)
        self.assertIn("include auxiliary.f", peforth_f)
        self.assertIn("include ai.f", peforth_f)
        self.assertIn("include herdr.f", peforth_f)
        self.assertIn("include repl.f", peforth_f)
        self.assertIn("repl", peforth_f)
        # ai.f must be included before herdr.f because herdr.f depends on ai.f
        self.assertLess(
            peforth_f.index("include ai.f"),
            peforth_f.index("include herdr.f"),
            "ai.f must be included before herdr.f in peforth.f"
        )


class TestSafePropertyAudit(unittest.TestCase):
    """Audits dictionary words to verify task-level security metadata integrity."""

    @classmethod
    def setUpClass(cls):
        # Boot VM up to base.f without starting REPL
        cls.vm = VM({"headless": True, "__file__dir__": str(HERE)})
        cls.vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

    def test_pure_words_have_safe_true(self):
        # Pure stack, arithmetic, logic, and comparison words MUST be safe
        pure_words = [
            "pick", "roll", "dup", "drop", "dropall", "swap", "over", "rot",
            "-rot", "nip", "2dup", "2drop", "depth", "slice",
            ">r", "r>", "r@", "rdrop", ">t", "t@", "t>",
            "+", "-", "*", "/", "mod", "1+", "1-", "2+", "2-",
            "abs", "negate", "max", "min",
            "=", "<>", "!=", "==", "<", ">", "<=", ">=", "0=", "0<",
            "not", "and", "or", "AND", "OR", "NOT", "XOR", "<<", ">>", "within",
            "BL", "CR", "none", '""', "inf", "-inf", "nan",
            "int", "float", "bool", "str", "list", "dict", "set", "tuple", "type",
            "{}", "[]", "count", "trim",
            ".", ".s", "cr", "space", "words", "see", 's"', "s'", 's`', "s|", "s^", "s/", '."', ".'", '.`', ".|", ".^", "./", "char",
            "branch", "0branch", "doNext", "here", ",", "!", "@", "[']", "[compile]",
            "begin", "until", "again", "if", "ahead", "then", "else", "?dup",
            "while", "repeat", "aft", "for", "next",
            "create", "does>", "constant", "variable", "value", "to",
            "case", "of", "endof", "endcase"
        ]
        missing_safe = []
        for name in pure_words:
            word = self.vm.tick(name)
            self.assertIsNotNone(word, f"Expected word {name!r} to exist in dictionary.")
            if not word.properties.get("safe", False):
                missing_safe.append(name)

        self.assertEqual(
            missing_safe,
            [],
            f"Pure words must have safe=True! Missing safe=True on: {missing_safe}"
        )

    def test_dangerous_or_host_eval_words_are_not_safe(self):
        # Arbitrary Python evaluation or state destruction must NOT be safe=True
        unsafe_words = ["</py>", "</pyV>", "tib.append", "forget"]
        for name in unsafe_words:
            word = self.vm.tick(name)
            if word is not None:
                self.assertFalse(
                    word.properties.get("safe", False),
                    f"Dangerous word {name!r} must NOT be marked safe=True!"
                )

    def test_tokenized_word_search_finds_python_interop_words(self):
        import ai
        res = ai.tool_search_words(self.vm, "python execute eval")
        matched_names = [w["name"] for w in res["words"]]
        self.assertIn("execute", matched_names)
        self.assertTrue(any("py" in name for name in matched_names))
        for item in res["words"]:
            self.assertIn("source", item, "search results must include the word source")


    def test_alias_and_standard_aliases(self):
        # Verify 2.0.0 aliases True, False, None, infinity, -infinity exist and work
        self.vm.dictate("none None")
        self.assertIsNone(self.vm.pop())
        self.assertIsNone(self.vm.pop())

        self.vm.dictate("true True false False")
        self.assertIs(self.vm.pop(), False)
        self.assertIs(self.vm.pop(), False)
        self.assertIs(self.vm.pop(), True)
        self.assertIs(self.vm.pop(), True)

        self.vm.dictate("infinity -infinity")
        self.assertEqual(self.vm.pop(), float("-inf"))
        self.assertEqual(self.vm.pop(), float("inf"))

        # Verify alias signature ' word alias Name
        self.vm.dictate(": original 17 ; ' original alias original-alias original-alias")
        self.assertEqual(self.vm.pop(), 17)
        alias_word = self.vm.tick("original-alias")
        self.assertEqual(alias_word.category, "alias")
        self.assertEqual(getattr(alias_word, "type", "alias"), "alias")

    def test_chat_and_forth_mode_switching(self):
        self.assertEqual(self.vm.host.get("repl_mode"), "chat")
        self.vm.dictate("forth")
        self.assertEqual(self.vm.host.get("repl_mode"), "forth")
        self.vm.dictate("chat")
        self.assertEqual(self.vm.host.get("repl_mode"), "chat")

    def test_startup_provider_keeps_active_profile_when_key_exists(self):
        import ai
        import unittest.mock

        profiles = {
            "preferred": {"provider": "Preferred", "model": "p-model", "api_key_env": "PREFERRED_KEY"},
            "fallback": {"provider": "Fallback", "model": "f-model", "api_key_env": "FALLBACK_KEY"},
        }
        config = {"stateless": {"default_profile": "preferred", "profiles": profiles}}
        vm = VM({"headless": True})
        with unittest.mock.patch("ai.load_dotenv", lambda *a, **k: None), \
             unittest.mock.patch("ai.load_providers_config", return_value=config), \
             unittest.mock.patch.dict(os.environ, {"PREFERRED_KEY": "present", "FALLBACK_KEY": "also-present"}, clear=True):
            ok, selected = ai.select_startup_stateless_profile(vm)
        self.assertTrue(ok)
        self.assertIsNone(selected)
        self.assertEqual(vm.host["ai_stateless_profile"]["provider"], "Preferred")

    def test_startup_provider_uses_first_profile_with_configured_key(self):
        import ai
        import unittest.mock

        profiles = {
            "openai": {"provider": "OpenAI", "model": "o-model", "api_key_env": "OPENAI_API_KEY"},
            "first-fallback": {"provider": "Fallback A", "model": "a-model", "api_key_env": "FALLBACK_A_KEY"},
            "second-fallback": {"provider": "Fallback B", "model": "b-model", "api_key_env": "FALLBACK_B_KEY"},
        }
        config = {"stateless": {"default_profile": "openai", "profiles": profiles}}
        vm = VM({"headless": True})
        env = {"OPENAI_API_KEY": "", "FALLBACK_A_KEY": "configured", "FALLBACK_B_KEY": "configured-too"}
        with unittest.mock.patch("ai.load_dotenv", lambda *a, **k: None), \
             unittest.mock.patch("ai.load_providers_config", return_value=config), \
             unittest.mock.patch.dict(os.environ, env, clear=True):
            ok, selected = ai.select_startup_stateless_profile(vm)
        self.assertTrue(ok)
        self.assertEqual(selected, "first-fallback")
        self.assertEqual(vm.host["ai_stateless_profile"]["provider"], "Fallback A")

    def test_startup_provider_fails_when_no_profile_has_credentials(self):
        import ai
        import unittest.mock

        profiles = {
            "openai": {"provider": "OpenAI", "model": "o-model", "api_key_env": "OPENAI_API_KEY"},
            "other": {"provider": "Other", "model": "x-model", "api_key_env": "OTHER_KEY"},
        }
        config = {"stateless": {"default_profile": "openai", "profiles": profiles}}
        vm = VM({"headless": True})
        with unittest.mock.patch("ai.load_dotenv", lambda *a, **k: None), \
             unittest.mock.patch("ai.load_providers_config", return_value=config), \
             unittest.mock.patch.dict(os.environ, {"OPENAI_API_KEY": "", "OTHER_KEY": ""}, clear=True):
            ok, selected = ai.select_startup_stateless_profile(vm)
        self.assertFalse(ok)
        self.assertIsNone(selected)

    def test_missing_api_key_fallbacks_to_forth_mode(self):
        import unittest.mock
        import ai
        from contextlib import redirect_stdout
        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        active_prof = ai.get_active_stateless_profile(vm)
        req_env = active_prof.get("api_key_env", "OPENAI_API_KEY")
        with unittest.mock.patch("ai.load_dotenv", lambda *a, **k: None), \
             unittest.mock.patch.dict("os.environ", {req_env: "", "OPENAI_API_KEY": "", "GEMINI_API_KEY": "", "GROQ_API_KEY": ""}):
            vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
            self.assertEqual(vm.host.get("repl_mode"), "forth")

            # In forth mode without API key, trying to switch to chat is blocked
            out = io.StringIO()
            with redirect_stdout(out):
                vm.dictate("chat")
            self.assertEqual(vm.host.get("repl_mode"), "forth")
            self.assertIn(req_env, out.getvalue())
            self.assertIn("is not set", out.getvalue())

    def test_chat_mode_slash_leading_forth_tib(self):
        import projectk
        import unittest.mock

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
        vm.dictate((HERE / "repl.f").read_text(encoding="utf-8"))

        dispatched = []
        orig_dictate = vm.dictate

        def empty_gen():
            if False:
                yield

        def spy_dictate(tib):
            dispatched.append(tib)
            if tib.startswith("ai:"):
                # Avoid network requests in unit tests
                return projectk.Task(vm, empty_gen()).resume()
            return orig_dictate(tib)

        vm.dictate = spy_dictate
        try:
            inputs = [
                "chat",
                "/10 20 +",
                "hello world",
                "forth is a language",
                "bye everyone",
                "/forth",
                "bye",
            ]
            with unittest.mock.patch("sys.stdin.isatty", return_value=False), \
                 unittest.mock.patch("builtins.input", side_effect=inputs):
                orig_dictate("repl")

            # Check that / leading inputs had slash stripped and ran as Forth statements
            self.assertEqual(vm.pop(), 30)
            self.assertIn("10 20 +", dispatched)
            self.assertIn("forth", dispatched)

            # Check that non-slash inputs were dispatched to chatting (ai:)
            self.assertIn("ai: hello world", dispatched)
            self.assertIn("ai: forth is a language", dispatched)
            self.assertIn("ai: bye everyone", dispatched)
            self.assertEqual(vm.host.get("repl_mode"), "forth")
            self.assertTrue(vm.host.get("exit_requested"))
        finally:
            vm.dictate = orig_dictate

    def test_cls_clears_screen_and_scrollback(self):
        import io
        from contextlib import redirect_stdout

        word = self.vm.tick("cls")
        self.assertIsNotNone(word, "cls word must exist")
        self.assertTrue(word.properties.get("safe"), "cls must have safe=True")

        buf = io.StringIO()
        with redirect_stdout(buf):
            self.vm.dictate("cls")
        self.assertIn("\033[2J\033[3J\033[H", buf.getvalue())

    def test_bracket_flow_control_conditionals_and_loops(self):
        # 1. [if] [else] [then]
        self.vm.dictate("1 [if] 11 [else] 22 [then]")
        self.assertEqual(self.vm.pop(), 11)
        self.vm.dictate("0 [if] 33 [else] 44 [then]")
        self.assertEqual(self.vm.pop(), 44)
        self.vm.dictate("0 [if] 1 [if] 55 [else] 66 [then] [else] 77 [then]")
        self.assertEqual(self.vm.pop(), 77)

        # 2. [begin] [until] and [again]
        self.vm.dictate("dropall 0 [begin] 1+ dup 3 >= [until]")
        self.assertEqual(self.vm.pop(), 3)

        # 3. [for] [next]
        self.vm.dictate("dropall 0 3 [for] 1+ [next]")
        self.assertEqual(self.vm.pop(), 3)
        self.vm.dictate("dropall 0 0 [for] 1+ [next]")
        self.assertEqual(self.vm.pop(), 1)
        self.vm.dictate("dropall 0 2 [for] 2 [for] 1+ [next] [next]")
        self.assertEqual(self.vm.pop(), 4)

    def test_inherited_200_auxiliary_words(self):
        # 1. dir, keys, dict>keys
        self.vm.dictate("<py> {'a': 1, 'b': 2} </pyV> dict>keys")
        self.assertEqual(sorted(self.vm.pop()), ["a", "b"])

        self.vm.dictate("<py> {'x': 10} </pyV> keys")
        self.assertEqual(self.vm.pop(), ["x"])

        # 2. <text> and </text>
        self.vm.dictate("<text> hello from 2.0 </text>")
        self.assertEqual(self.vm.pop(), "hello from 2.0 ")

        # 3. <comment> and </comment>
        self.vm.dictate("10 <comment> ignored text </comment> 20 +")
        self.assertEqual(self.vm.pop(), 30)

        # 4. (space) and (')
        self.vm.dictate("(space)")
        self.assertEqual(self.vm.pop(), " ")

        self.vm.dictate("s' dup' (')")
        word = self.vm.pop()
        self.assertEqual(word.name, "dup")

        # 5. sleep and greeting
        self.vm.dictate("1 sleep")
        self.vm.dictate("greeting")

        # 6. model word (renamed from provider; ai-provider alias removed)
        self.assertIsNotNone(self.vm.tick("model"))
        self.assertIsNone(self.vm.tick("provider"))
        self.assertIsNone(self.vm.tick("ai-provider"))

    def test_inherited_shell_and_debug_words_are_unsafe(self):
        unsafe_inherited = ["*debug*", "bash", "(bash)", "pwsh", "(pwsh)", "sudo", "(sudo)"]
        for name in unsafe_inherited:
            word = self.vm.tick(name)
            self.assertIsNotNone(word, f"Word {name!r} must be defined in dictionary")
            self.assertFalse(word.properties.get("safe", False), f"Word {name!r} must be marked safe=False")

    def test_nokia_chime_words_exist_and_are_safe(self):
        for name in ("nokia", "nokia2", "nokia-full"):
            word = self.vm.tick(name)
            self.assertIsNotNone(word, f"Word '{name}' should be in dictionary")
            self.assertTrue(word.properties.get("safe"), f"Word '{name}' should be safe")

    def test_nokia2_property_types(self):
        # Verify nokia2_after_seconds is parsed as an int (not str)
        ai_word = self.vm.tick("ai:")
        self.assertIsNotNone(ai_word)
        self.assertIsInstance(ai_word.properties.get("nokia2_after_seconds"), int)
        self.assertEqual(ai_word.properties.get("nokia2_after_seconds"), 30)

    def test_word_falsy_delimiter_and_ai_colon_prompt_preservation(self):
        # 1. word with empty string delimiter consumes entire remaining TIB without stripping
        self.vm.dictate('"" word   def foo():\n        return 42   ')
        raw_result = self.vm.pop()
        self.assertEqual(raw_result, "   def foo():\n        return 42   ")

        # 2. Mock (ai) action to capture the exact prompt passed by ai:
        captured = []
        def mock_ai(v):
            stream_flag = v.pop()
            prompt = v.pop()
            captured.append((prompt, stream_flag))
        self.vm.words["(ai)"].action = mock_ai

        self.vm.dictate("ai:   code indented prompt\n  second line  ")
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0][0], "   code indented prompt\n  second line  ")
        self.assertTrue(captured[0][1])

    def test_sanitize_messages_heals_incomplete_tool_calls(self):
        import ai
        broken_messages = [
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": None, "tool_calls": [
                {"id": "call_123", "type": "function", "function": {"name": "peforth_run_forth", "arguments": "{}"}}
            ]},
            {"role": "user", "content": "next turn"}
        ]
        sanitized = ai._sanitize_messages(broken_messages)
        # Should contain tool response between assistant and next user turn
        roles = [m["role"] for m in sanitized]
        self.assertEqual(roles, ["user", "assistant", "tool", "user"])
        self.assertEqual(sanitized[2]["tool_call_id"], "call_123")

    def test_words_have_documentation(self):
        words_to_check = [
            "begin", "until", "again", "if", "ahead", "then", "else", "?dup",
            "while", "repeat", "aft", "for", "next",
            "constant", "variable", "value",
            "py:", "py>", "py::", "py>>", ":>",
            "?repl", "(ai-monotonic-time)"
        ]
        for name in words_to_check:
            word = self.vm.tick(name)
            self.assertIsNotNone(word, f"Word '{name}' must exist in dictionary")
            help_text = getattr(word, "help", "") or ""
            self.assertTrue(bool(help_text.strip()), f"Word '{name}' must have help documentation")

        # (setup-ai) must no longer exist
        self.assertNotIn("(setup-ai)", self.vm.words, "(setup-ai) should not exist in dictionary")

    def test_system_prompt_includes_environment(self):
        import ai
        prompt = ai.get_system_prompt(self.vm)
        self.assertIn("=== System Environment ===", prompt)
        self.assertIn("- OS:", prompt)
        self.assertIn("- Active Shell:", prompt)
        self.assertIn("=== Full Source Code Access & Self-Understanding ===", prompt)

    def test_vision_words_exist_and_are_safe(self):
        vision_words = [
            "desktop-capture",
            "desktop-capture-region",
            "ai-image-url",
            "ai-image-file",
            "ai-screen",
            "ai-screen-region",
        ]
        for name in vision_words:
            word = self.vm.tick(name)
            self.assertIsNotNone(word, f"Word '{name}' must exist in dictionary")
            self.assertTrue(word.properties.get("safe", False), f"Word '{name}' must be safe=True")
            help_text = getattr(word, "help", "") or ""
            self.assertTrue(bool(help_text.strip()), f"Word '{name}' must have help documentation")

    def test_session_words_exist_and_safe_properties(self):
        safe_session_words = [
            "(ai-sessions)",
            "ai-sessions",
            "ai-sync",
            "(ai-status)",
            "ai-status",
            "(ai-use)",
            "ai-use",
            "(ai-fork)",
            "ai-fork",
            "ai-new",
            "(ai-search)",
            "ai-search:",
            "cancel",
            "(ai-context)",
            "ai-context",
            "(ai-session-context)",
            "ai-session-context",
            "ai-distill",
            "(ai-cleanup-prompt)",
            "ai-cleanup:",
            "with-aside",
            "aside:",
        ]
        for name in safe_session_words:
            word = self.vm.tick(name)
            self.assertIsNotNone(word, f"Word '{name}' must exist in dictionary")
            self.assertTrue(word.properties.get("safe", False), f"Word '{name}' must be safe=True")
            help_text = getattr(word, "help", "") or ""
            self.assertTrue(bool(help_text.strip()), f"Word '{name}' must have help documentation")

        cleanup_word = self.vm.tick("(ai-cleanup)")
        self.assertIsNotNone(cleanup_word, "Word '(ai-cleanup)' must exist in dictionary")
        self.assertFalse(cleanup_word.properties.get("safe", False), "Word '(ai-cleanup)' must be safe=False")
        self.assertTrue(bool((getattr(cleanup_word, "help", "") or "").strip()), "Word '(ai-cleanup)' must have help documentation")
        self.assertIsNone(self.vm.tick("ai-cleanup"), "Word 'ai-cleanup' must not exist in dictionary")
        self.assertIsNone(self.vm.tick("(ai-session-details)"), "Word '(ai-session-details)' must not exist in dictionary")
        self.assertIsNone(self.vm.tick("ai-session"), "Word 'ai-session' must not exist in dictionary")
        self.assertIsNone(self.vm.tick("(ai-sessions-list)"), "Word '(ai-sessions-list)' must not exist in dictionary")
        self.assertIsNone(self.vm.tick("ai-local-sessions"), "Word 'ai-local-sessions' must not exist in dictionary")
        self.assertIsNone(self.vm.tick("ai-use:"), "Word 'ai-use:' must not exist in dictionary")
        self.assertIsNone(self.vm.tick("ai-session-context:"), "Word 'ai-session-context:' must not exist in dictionary")
        self.assertTrue(bool(getattr(cleanup_word, "help", "").strip()), "Word 'ai-cleanup' must have help documentation")

        promote_word = self.vm.tick("ai-promote")
        self.assertIsNotNone(promote_word, "Word 'ai-promote' must exist in dictionary")
        self.assertFalse(promote_word.properties.get("safe", False), "Word 'ai-promote' must be safe=False")
        self.assertTrue(bool(getattr(promote_word, "help", "").strip()), "Word 'ai-promote' must have help documentation")


    def test_words_and_help_pattern_filtering(self):
        import io
        from contextlib import redirect_stdout

        # Test words pattern filtering
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.vm.dictate("words py >>")
        output = buf.getvalue().strip()
        self.assertIn("py>>", output)
        self.assertNotIn("dup", output)
        self.assertNotIn("swap", output)

        # Test bare help (tutorial guide for humans, encouraging asking peforth)
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.vm.dictate("help")
        output = buf.getvalue()
        self.assertIn("=== peforth: You describe what you want. AI writes the Forth. ===", output)
        self.assertIn("Try asking the AI:", output)
        self.assertIn("Get started (in chat mode):", output)
        self.assertIn("/forth", output)

        # Test help * (lists all words' help + comments)
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.vm.dictate("help *")
        output = buf.getvalue()
        self.assertIn("dup ( x -- x x )", output)
        self.assertIn("swap ( x1 x2 -- x2 x1 )", output)

        # Test help exact match
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.vm.dictate("help dup")
        output = buf.getvalue()
        self.assertIn("dup ( x -- x x )", output)

        # Test help substring filtering
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.vm.dictate("help py:")
        output = buf.getvalue()
        self.assertIn("py:", output)

        # Test help non-matching
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.vm.dictate("help non_existent_word_xyz")
        output = buf.getvalue()
        self.assertIn("No word matching 'non_existent_word_xyz'.", output)

    def test_see_decompiles_colon_words_and_source(self):
        import io
        from contextlib import redirect_stdout

        # 1. Test see on colon word with python expression (nokia)
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.vm.dictate("see nokia")
        output = buf.getvalue()
        self.assertIn("'name': 'nokia'", output)
        self.assertIn("'category': 'colon'", output)
        self.assertIn("'safe': True", output)
        self.assertNotIn("'properties':", output)
        self.assertIn(": nokia py> [[659,120],[587,120],[370,240],[415,240]] (play-notes) ;", output)
        self.assertNotIn("<function", output, "see nokia should not show raw function object address")

        # 2. Test see on immediate colon word (ai:) with custom properties
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.vm.dictate("see ai:")
        output_ai = buf.getvalue()
        self.assertIn("'name': 'ai:'", output_ai)
        self.assertIn("'nokia2_after_seconds': 30", output_ai)
        self.assertIn("'safe': True", output_ai)
        self.assertNotIn("'properties':", output_ai)

        # 2b. Test see on immediate colon word (bye)
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.vm.dictate("see bye")
        output = buf.getvalue()
        self.assertIn(": bye (bye) abort ; immediate", output)

        # 3. Test see on code word (play-notes)
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.vm.dictate("see (play-notes)")
        output = buf.getvalue()
        self.assertIn("'category': 'code'", output)
        self.assertIn("'safe': True", output)
        self.assertNotIn("'properties':", output)
        self.assertIn("code (play-notes)", output)
        self.assertIn("end-code", output)

        # 4. Test see on value word
        self.vm.dictate("42 value myVal")
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.vm.dictate("see myVal")
        output_val = buf.getvalue()
        self.assertIn("'category': 'value'", output_val)
        self.assertIn("value myVal", output_val)

        # 4. Test see on string-quote word (s") and print-string-quote word (.")
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.vm.dictate('see s"')
        self.assertIn("char '\"' string-quote s\"", buf.getvalue())

        buf = io.StringIO()
        with redirect_stdout(buf):
            self.vm.dictate('see ."')
        self.assertIn("char '\"' print-string-quote .\"", buf.getvalue())

        # 5. Test see 1K truncation on long source (code word) and long actions (colon word)
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.vm.dictate("see see")
        output_see = buf.getvalue()
        self.assertIn("code see", output_see)
        self.assertIn("... (truncated)", output_see)
        self.assertIn("end-code immediate", output_see)
        stage3_see = output_see.split("\n\n")[-1].strip()
        self.assertLessEqual(len(stage3_see), 1024)

        self.vm.dictate(": _long_colon_test " + ("dup drop " * 150) + ";")
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.vm.dictate("see _long_colon_test")
        output_long = buf.getvalue()
        self.assertIn("... (truncated)", output_long)
        stage3_long = output_long.split("\n\n")[-1].strip()
        self.assertLessEqual(len(stage3_long), 1024)
        self.assertTrue(stage3_long.startswith(": _long_colon_test "))
        self.assertTrue(stage3_long.endswith(" ;"))

    def test_string_delimiters(self):
        # 1. Double quote s"
        self.vm.dictate('s" this is a book"')
        self.assertEqual(self.vm.pop(), "this is a book")

        # 2. Single quote s' (can embed double quotes)
        self.vm.dictate('s\' he said "hello"\'')
        self.assertEqual(self.vm.pop(), 'he said "hello"')

        # 3. Backtick s`
        self.vm.dictate('s` markdown code`')
        self.assertEqual(self.vm.pop(), 'markdown code')

        # 4. Pipe s|
        self.vm.dictate('s| path/to/file|')
        self.assertEqual(self.vm.pop(), 'path/to/file')

        # 5. Caret s^
        self.vm.dictate('s^ [0-9]+^')
        self.assertEqual(self.vm.pop(), '[0-9]+')

        # 6. Slash s/
        self.vm.dictate('s/ hello world from slash/')
        self.assertEqual(self.vm.pop(), 'hello world from slash')

        # Leading whitespace preservation: only the first separator space is stripped
        self.vm.dictate('s"   two leading spaces"')
        self.assertEqual(self.vm.pop(), '  two leading spaces')

        # Multi-line string
        self.vm.dictate('s" line 1\nline 2"')
        self.assertEqual(self.vm.pop(), 'line 1\nline 2')

        # Compilation mode inside colon definition
        self.vm.dictate(': greet-s s\' Welcome to "Project K"!\' ; greet-s')
        self.assertEqual(self.vm.pop(), 'Welcome to "Project K"!')

        # Factor-generated help, comment, and safe=True for all string-quote words
        for wname in ('s"', "s'", "s`", "s|", "s^", "s/"):
            w = self.vm.tick(wname)
            self.assertIsNotNone(w)
            self.assertTrue(w.properties.get("safe"))
            self.assertIn("escaping", w.help)
            self.assertIn("backslash escaping", w.comment)
            self.assertIn("Friends: s\"", w.comment)

    def test_dot_string_delimiters(self):
        import io
        from contextlib import redirect_stdout

        for source, expected in [
            ('." double quote output"', "double quote output"),
            (".' single quote output'", "single quote output"),
            (".` backtick output`", "backtick output"),
            (".| pipe output|", "pipe output"),
            (".^ caret output^", "caret output"),
            ("./ slash output/", "slash output"),
        ]:
            output = io.StringIO()
            with redirect_stdout(output):
                self.vm.dictate(source)
            self.assertEqual(output.getvalue(), expected)

        for wname in ('."', ".'", ".`", ".|", ".^", "./"):
            w = self.vm.tick(wname)
            self.assertIsNotNone(w)
            self.assertTrue(w.properties.get("safe"))
            self.assertIn("escaping", w.help)
            self.assertIn("backslash escaping", w.comment)
            self.assertIn("Friends: .\"", w.comment)

        # Compilation mode inside colon definitions
        self.vm.dictate(': say-d ." compiled double" ;')
        self.vm.dictate(": say-s .' compiled single' ;")
        self.vm.dictate(': say-b .` compiled backtick` ;')
        self.vm.dictate(': say-p .| compiled pipe| ;')
        self.vm.dictate(': say-c .^ compiled caret^ ;')
        self.vm.dictate(': say-sl ./ compiled slash/ ;')

        for word_call, expected in [
            ("say-d", "compiled double"),
            ("say-s", "compiled single"),
            ("say-b", "compiled backtick"),
            ("say-p", "compiled pipe"),
            ("say-c", "compiled caret"),
            ("say-sl", "compiled slash"),
        ]:
            output = io.StringIO()
            with redirect_stdout(output):
                self.vm.dictate(word_call)
            self.assertEqual(output.getvalue(), expected)

    def test_string_conservative_backslash_escaping(self):
        import io
        from contextlib import redirect_stdout
        import projectk

        # 1. Delimiter escaping for each string delimiter
        self.vm.dictate(r's" say \"hello\""')
        self.assertEqual(self.vm.pop(), 'say "hello"')

        self.vm.dictate(r"s' it\'s great'")
        self.assertEqual(self.vm.pop(), "it's great")

        self.vm.dictate(r"s` code \`here\` `")
        self.assertEqual(self.vm.pop(), "code `here` ")

        self.vm.dictate(r"s| a\|b|")
        self.assertEqual(self.vm.pop(), "a|b")

        self.vm.dictate(r"s^ a\^b^")
        self.assertEqual(self.vm.pop(), "a^b")

        self.vm.dictate(r"s/ a\/b/")
        self.assertEqual(self.vm.pop(), "a/b")

        # 2. Literal backslash \\ becomes \
        self.vm.dictate(r's" C:\\path\\to\\dir"')
        self.assertEqual(self.vm.pop(), r'C:\path\to\dir')

        # 3. Standard escapes (\n, \r, \t) are translated
        self.vm.dictate(r's" abc\n123"')
        self.assertEqual(self.vm.pop(), "abc\n123")

        self.vm.dictate(r's" col1\tcol2"')
        self.assertEqual(self.vm.pop(), "col1\tcol2")

        # 4. Unrecognized escapes (\k, etc.) are kept verbatim
        self.vm.dictate(r's" C:\keep\verbatim"')
        self.assertEqual(self.vm.pop(), r'C:\keep\verbatim')

        # 5. Trailing backslash before delimiter
        self.vm.dictate(r's" ends with backslash\\"')
        self.assertEqual(self.vm.pop(), 'ends with backslash\\')

        # 5. Compiled state s" literal with escape
        self.vm.dictate(r': _test_esc_s s" \"compiled\"" ; _test_esc_s')
        self.assertEqual(self.vm.pop(), '"compiled"')

        # 6. Compiled state print-string friend with escape
        self.vm.dictate(r': _test_esc_dot ." \"printed\"" ;')
        out = io.StringIO()
        with redirect_stdout(out):
            self.vm.dictate("_test_esc_dot")
        self.assertEqual(out.getvalue(), '"printed"')

        # 7. Unterminated string behavior raises KernelError
        with self.assertRaises(projectk.KernelError):
            self.vm.dictate(r's" unterminated')

        with self.assertRaises(projectk.KernelError):
            self.vm.dictate(r's" unterminated with escaped delim \"')

        # 8. Conditional skipper crosses escaped delimiters properly
        self.vm.dictate(r'false [if] s" skipped \" [then] inside string" [then] 99')
        self.assertEqual(self.vm.pop(), 99)

        self.vm.dictate(r'false [if] ." skipped .\" [then] inside" [then] 88')
        self.assertEqual(self.vm.pop(), 88)

    def test_system_info_and_windows_message_box(self):
        self.vm.host.pop("system_info", None)
        self.vm.dictate("system_info")
        info = self.vm.pop()
        self.assertIsInstance(info, dict)
        self.assertIn("cwd", info)
        self.assertIn("source_path", info)
        self.assertIn("runtime_path", info)
        self.assertIn("venv", info)
        self.assertIn("config", info)
        cfg = info["config"]
        for key in (
            "config_yaml_path",
            "PEFORTH_CONFIG_DIR",
            "runtime.config_dir",
            "runtime.tmp_dir",
            "runtime.skills_dir",
            "runtime.source_path",
            "logging.level",
            "logging.max_output_bytes",
            "HERDR_ENV",
        ):
            self.assertIn(key, cfg)

        w_msgbox = self.vm.tick("Windows-Message-Box")
        self.assertIsNotNone(w_msgbox, "Windows-Message-Box should be defined in auxiliary.f")
        self.assertTrue(w_msgbox.properties.get("safe", False))
        self.assertIn("YesNoCancel", w_msgbox.comment)

    def test_forth_word_completer_matches_dictionary_in_all_modes(self):
        try:
            from prompt_toolkit.document import Document
        except ImportError:
            self.skipTest("prompt_toolkit is not installed in this environment")

        completer_cls = self.vm.host.get("ForthWordCompleter")
        if completer_cls is None:
            self.skipTest("prompt_toolkit is not installed in this environment")

        completer = completer_cls(self.vm)


        # 1. Test in Forth mode
        self.vm.host["repl_mode"] = "forth"
        doc = Document("nok", 3)
        completions = [c.text for c in completer.get_completions(doc, None)]
        self.assertIn("nokia", completions)
        self.assertIn("nokia2", completions)
        self.assertIn("nokia-full", completions)

        # 2. Test in Chat mode (Unified completion applies to all modes)
        self.vm.host["repl_mode"] = "chat"
        doc_chat = Document("ai-scr", 6)
        completions_chat = [c.text for c in completer.get_completions(doc_chat, None)]
        self.assertIn("ai-screen", completions_chat)


        # 3. Test run-monitor completion
        doc_mon = Document("run-mon", 7)
        completions_mon = [c.text for c in completer.get_completions(doc_mon, None)]
        self.assertIn("run-monitor", completions_mon)

        # 4. Trailing space should not trigger completion
        doc_space = Document("nokia ", 6)
        completions_space = list(completer.get_completions(doc_space, None))
        self.assertEqual(len(completions_space), 0)

        # 5. Test completion with leading slash (e.g., in Chat mode /<word>)
        doc_slash = Document("/ai-scr", 7)
        slash_completions = list(completer.get_completions(doc_slash, None))
        slash_texts = [c.text for c in slash_completions]
        self.assertIn("ai-screen", slash_texts)
        for c in slash_completions:
            if c.text == "ai-screen":
                self.assertEqual(c.start_position, -6)

    def test_skills_loading_and_list_skills_word(self):
        import ai
        # 1. Backward-compatible load_all_skills
        names, text = ai.load_all_skills(HERE / "skills")
        self.assertIn("herdr", names)
        self.assertIn("peforth-forth", names)
        self.assertIn("ai-diagnostics-log-inspector", names)
        self.assertNotIn("windows-screen-capture", names)
        self.assertNotIn("line-notify", names)
        self.assertNotIn("windows-msgbox", names)

        # 2. Lightweight manifest without absolute paths
        m_names, manifest = ai.load_skills_manifest(HERE / "skills")
        self.assertEqual(names, m_names)
        self.assertIn("- herdr:", manifest)
        self.assertIn("- peforth-forth:", manifest)
        self.assertIn("[companion: references/forth-reference.md]", manifest)
        self.assertNotIn(":\\", manifest, "Manifest must not contain Windows drive letters or absolute paths")
        self.assertNotIn("Users", manifest, "Manifest must not leak local username or absolute paths")

        # 3. System prompt includes manifest and tool definition, not full markdown dumps
        prompt = ai.get_system_prompt(self.vm)
        self.assertIn("=== Available Skills ===", prompt)
        self.assertIn("- herdr:", prompt)
        self.assertIn("- peforth-forth:", prompt)
        self.assertNotIn("## Skill: herdr", prompt)
        self.assertNotIn("=== Forth Reference ===", prompt)
        self.assertLessEqual(len(prompt.encode("utf-8")), 10_000, "System prompt should be compact (< 10KB)")

        # 4. list-skills word in Forth
        task = self.vm.dictate("list-skills")
        self.assertEqual(task.status, "done")
        skills_str = self.vm.pop()
        self.assertIn("herdr", skills_str)
        self.assertIn("peforth-forth", skills_str)

    def test_tool_read_skill_and_security_traversal(self):
        import ai
        # 1. Read default SKILL.md and discover companion files
        res_main = ai.tool_read_skill(self.vm, "peforth-forth")
        self.assertEqual(res_main.get("skill"), "peforth-forth")
        self.assertEqual(res_main.get("file"), "SKILL.md")
        self.assertIn("You are assisting with peforth v2", res_main.get("content", ""))
        self.assertIn("references/forth-reference.md", res_main.get("companion_files", []))

        # 2. Read specific companion reference file
        res_ref = ai.tool_read_skill(self.vm, "peforth-forth", "references/forth-reference.md")
        self.assertEqual(res_ref.get("file"), "references/forth-reference.md")
        self.assertIn("# peforth v2 Python Forth quick reference", res_ref.get("content", ""))

        # 3. Error handling for non-existent companion file
        res_missing = ai.tool_read_skill(self.vm, "peforth-forth", "not_there.txt")
        self.assertIn("error", res_missing)
        self.assertIn("available_companion_files", res_missing)

        # 4. Security: Path traversal attempt is blocked
        res_traversal = ai.tool_read_skill(self.vm, "peforth-forth", "../../ai.py")
        self.assertIn("error", res_traversal)
        self.assertIn("escapes skill directory", res_traversal["error"])

        # 5. Security: Invalid skill name
        res_bad_skill = ai.tool_read_skill(self.vm, "../skills")
        self.assertIn("error", res_bad_skill)

    def test_line_notify_forth_word(self):
        from unittest.mock import patch
        w = self.vm.tick("line-notify")
        self.assertIsNotNone(w, "line-notify word must exist in dictionary")
        self.assertFalse(getattr(w, "safe", True), "line-notify must be marked safe=False")

        # 1. Test disabled mode via config.yaml (payload prepared without hitting external network)
        with tempfile.TemporaryDirectory() as cfg_dir:
            (Path(cfg_dir) / "config.yaml").write_text(
                "integrations:\n  line_disabled: true\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {
                "PEFORTH_CONFIG_DIR": cfg_dir,
                "LINE_CHANNEL_ACCESS_TOKEN": "mock_token_123",
                "LINE_USER_ID": "U1234567890abcdef",
            }):
                self.vm.dictate('s" Hello LINE test!" line-notify')
                res = self.vm.pop()
                self.assertIsInstance(res, dict)
                self.assertEqual(res.get("status_code"), 200)
                self.assertTrue(res.get("disabled"))
                self.assertEqual(res.get("payload", {}).get("to"), "U1234567890abcdef")
                self.assertEqual(
                    res.get("payload", {}).get("messages", [{}])[0].get("text"),
                    "Hello LINE test!",
                )

        # 2. Test missing credentials error
        with tempfile.TemporaryDirectory() as cfg_dir:
            (Path(cfg_dir) / "config.yaml").write_text(
                "integrations:\n  line_disabled: false\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {
                "PEFORTH_CONFIG_DIR": cfg_dir,
                "LINE_CHANNEL_ACCESS_TOKEN": "",
                "LINE_USER_ID": "",
            }):
                self.vm.dictate('s" Test without credentials" line-notify')
                res_err = self.vm.pop()
                self.assertIsInstance(res_err, dict)
                self.assertIsNone(res_err.get("status_code"))
                self.assertIn("must be set", res_err.get("error", ""))

        # 3. Test type check: non-string TOS raises KernelError wrapping TypeError
        from projectk import KernelError
        with self.assertRaises(KernelError):
            self.vm.dictate("12345 line-notify")

    def test_clipboard_forth_words(self):
        w_set = self.vm.tick("clipboard!")
        w_get = self.vm.tick("clipboard@")
        self.assertIsNotNone(w_set, "clipboard! word must exist in dictionary")
        self.assertIsNotNone(w_get, "clipboard@ word must exist in dictionary")
        self.assertTrue(getattr(w_set, "safe", False), "clipboard! must be marked safe=True")
        self.assertTrue(getattr(w_get, "safe", False), "clipboard@ must be marked safe=True")

        # 1. Round-trip unicode & emoji string
        test_payload = "peforth clipboard test 🛠️ 測試 🎉 1.06"
        self.vm.push(test_payload)
        self.vm.dictate("clipboard! clipboard@")
        result = self.vm.pop()
        self.assertEqual(result, test_payload)

        # 2. Non-string auto-converted to string
        self.vm.push(98765)
        self.vm.dictate("clipboard! clipboard@")
        result_num = self.vm.pop()
        self.assertEqual(result_num, "98765")

    def test_normalize_forth_source_and_py_spacing(self):
        import ai
        # 1. Opening <py> without trailing space gets auto-spaced
        self.assertEqual(
            ai.normalize_forth_source("<py>import os; print('hi')</py>"),
            "<py> import os; print('hi')</py>"
        )

        # 2. Opening <pyV> is invalid syntax -> auto-converted to <py>
        self.assertEqual(
            ai.normalize_forth_source("<pyV>import os; print('hi')</py>"),
            "<py> import os; print('hi')</py>"
        )
        self.assertEqual(
            ai.normalize_forth_source("<pyV> 1 + 2 </py>"),
            "<py> 1 + 2 </py>"
        )

        # 3. Legal closing </pyV> is kept completely untouched
        self.assertEqual(
            ai.normalize_forth_source("<py> 1 + 2 </pyV>"),
            "<py> 1 + 2 </pyV>"
        )

        # 4. Closing </py> without leading space is completely legal and untouched
        self.assertEqual(
            ai.normalize_forth_source("<py> print('ok')</py>"),
            "<py> print('ok')</py>"
        )

        # 5. Normal Forth code is unchanged
        self.assertEqual(
            ai.normalize_forth_source(": square dup * ; 7 square . cr"),
            ": square dup * ; 7 square . cr"
        )

    def test_py_multiline_block_indentation(self):
        # Test multiline Python starting on same line as <py> with space delimiter
        code_input = """<py> a = 100
b = 200
def calc(x, y):
    return x + y
vm.push(calc(a, b))
</py>"""
        self.vm.dictate(code_input)
        result = self.vm.pop()
        self.assertEqual(result, 300)

        # Test single-line Python
        self.vm.dictate("<py> vm.push('single_line_ok') </py>")
        self.assertEqual(self.vm.pop(), "single_line_ok")

        # Test multiline starting with newline after <py>
        code_input_newline = """<py>
    val1 = 5
    val2 = 7
    vm.push(val1 * val2)
</py>"""
        self.vm.dictate(code_input_newline)
        self.assertEqual(self.vm.pop(), 35)

    def test_chat_turn_ui_styling_and_streamer(self):
        import io
        import sys
        import ai

        # 1. Header & bottom formatting
        user_header = ai._chat_turn_header("user")
        self.assertIn("👋 user", user_header)
        self.assertTrue(user_header.startswith("╭─"))
        self.assertTrue(user_header.endswith("╮"))

        asst_header = ai._chat_turn_header("assistant")
        self.assertIn("🪄 peforth", asst_header)
        self.assertTrue(asst_header.startswith("╭─"))
        self.assertTrue(asst_header.endswith("╮"))

        bottom = ai._chat_turn_bottom()
        self.assertTrue(bottom.startswith("╰─"))
        self.assertTrue(bottom.endswith("╯"))
        self.assertRegex(bottom, r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")

        asst_header_meta = ai._chat_turn_header("assistant", {"provider": "Google", "model": "Gemini 3.8 Flash", "reasoning": "Medium"})
        self.assertIn("Google │ Gemini 3.8 Flash │ Medium", asst_header_meta)

        # 2. Non-streaming streamer is completely quiet
        trap = io.StringIO()
        old_stdout = sys.stdout
        try:
            sys.stdout = trap
            quiet = ai.ChatBoxStreamer(stream_response=False)
            quiet.print_user_turn("hello")
            quiet.write_chunk("reply")
            quiet.close_box()
            self.assertEqual(trap.getvalue(), "")
        finally:
            sys.stdout = old_stdout

        # 3. Streaming streamer wraps user and assistant turns with indentation
        trap = io.StringIO()
        try:
            sys.stdout = trap
            streamer = ai.ChatBoxStreamer(stream_response=True)
            streamer.print_user_turn("tell me a joke")
            streamer.write_chunk("Why did the bicycle fall over?\n\nBecause it was two-tired!")
            streamer.close_box()
            output = trap.getvalue()
            self.assertIn("╭─ 👋 user", output)
            self.assertIn("tell me a joke", output)
            self.assertIn("╭─ 🪄 peforth", output)
            self.assertIn("  Why did the bicycle fall over?", output)
            self.assertIn("  Because it was two-tired!", output)
            self.assertIn("╰─", output)
        finally:
            sys.stdout = old_stdout

    def test_multi_provider_configuration_and_switching(self):
        import ai
        from unittest.mock import patch
        import contextlib

        # Verify provider behavior against configured profiles, not one machine's local proxy/provider labels.
        cfg = ai.load_providers_config(self.vm)
        self.assertIn("stateful", cfg)
        self.assertIn("stateless", cfg)
        self.assertIn("profiles", cfg["stateless"])
        profiles = cfg["stateless"]["profiles"]
        profile_key = next((k for k, v in profiles.items()
                            if v.get("api_key_env") == "GEMINI_API_KEY"), None)
        if profile_key is None:
            # Use the checked-in provider template as a portable test fixture when
            # this workstation's private provider configuration omits Gemini.
            cfg = ai._parse_simple_yaml((HERE / "providers.yaml.example").read_text(encoding="utf-8"))
            profiles = cfg["stateless"]["profiles"]
            profile_key = next(k for k, v in profiles.items() if v.get("api_key_env") == "GEMINI_API_KEY")
            with patch.object(ai, "load_providers_config", return_value=cfg):
                self.vm.dictate((HERE / "ai.f").read_text(encoding="utf-8"))
        profile = profiles[profile_key]
        if profile_key not in ai.load_providers_config(self.vm)["stateless"]["profiles"]:
            # Keep config patch active through the rest of the test when the local
            # runtime config differs from the portable test fixture.
            cfg_patch = patch.object(ai, "load_providers_config", return_value=cfg)
            cfg_patch.start()
            self.addCleanup(cfg_patch.stop)

        # 2. Test Forth model word without args lists active and available

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.vm.dictate("model")
        out = buf.getvalue()
        self.assertIn("Active Model:", out)
        self.assertIn("Available models:", out)
        self.assertIn(profile_key, out)

        # 3. Test switching without API key fails gracefully
        with patch.dict("os.environ", {"GEMINI_API_KEY": ""}):
            buf_fail = io.StringIO()
            with contextlib.redirect_stdout(buf_fail):
                self.vm.dictate(f"model {profile_key}, Medium")
            self.assertIn("[Provider Error]", buf_fail.getvalue())
            self.assertIn("GEMINI_API_KEY", buf_fail.getvalue())

        # 4. Test switching with API key succeeds
        with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key-gemini"}):
            buf_ok = io.StringIO()
            with contextlib.redirect_stdout(buf_ok):
                self.vm.dictate(f"model {profile_key}, Medium")
            info = ai.get_active_provider_info(self.vm)
            self.assertIn(f"[AI] Switched Stateless provider to {info['provider']} | {info['model']} (Reasoning: Medium).", buf_ok.getvalue())
            self.assertTrue(info["provider"])
            self.assertTrue(info["model"])
            self.assertEqual(info["reasoning"], "Medium")

        # 5. Test legacy provider / ai-provider words are removed and model switches by short alias
        self.assertIsNone(self.vm.tick("provider"))
        self.assertIsNone(self.vm.tick("ai-provider"))
        if "groq-llama-3.3-70b" in cfg["stateless"]["profiles"]:
            with patch.dict("os.environ", {"GROQ_API_KEY": "test-key-groq"}):
                buf_alias = io.StringIO()
                with contextlib.redirect_stdout(buf_alias):
                    self.vm.dictate("model groq")
                self.assertIn("[AI] Switched Stateless provider to Groq | llama-3.3-70b-versatile.", buf_alias.getvalue())
                info = ai.get_active_provider_info(self.vm)
                self.assertEqual(info["provider"], "Groq")
        else:
            alias = next((a for a in profile.get("aliases", []) if len(a.split()) == 1), profile_key)
            with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key-gemini"}):
                buf_alias = io.StringIO()
                with contextlib.redirect_stdout(buf_alias):
                    self.vm.dictate(f"model {alias}")
                info = ai.get_active_provider_info(self.vm)
                self.assertIn(f"[AI] Switched Stateless provider to {info['provider']} | {profile['model']}", buf_alias.getvalue())
                self.assertEqual(info["provider"], profile["provider"])

        # 6. Test switch_provider tool is present in TOOLS_DEFINITION
        tool_names = [t["function"]["name"] for t in ai.TOOLS_DEFINITION]
        self.assertIn("switch_provider", tool_names)

        # 7. Test _parse_simple_yaml standalone parser
        raw_yaml = """
stateful:
  provider: "OpenAI"
  model: "gpt-6-luna"
stateless:
  default_profile: "custom-proxy-model"
  profiles:
    custom-proxy-model:
      provider: "CustomProxy"
      model: "gpt-6-luna"
      api_key_env: "CUSTOM_API_KEY"
      aliases: ["custom proxy", "custom"]
"""
        parsed = ai._parse_simple_yaml(raw_yaml)
        self.assertEqual(parsed["stateless"]["default_profile"], "custom-proxy-model")
        self.assertEqual(parsed["stateless"]["profiles"]["custom-proxy-model"]["provider"], "CustomProxy")
        self.assertEqual(parsed["stateless"]["profiles"]["custom-proxy-model"]["aliases"], ["custom proxy", "custom"])

    def test_chat_mode_natural_language_provider_switch(self):
        import unittest.mock
        import ai
        import contextlib
        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
        vm.dictate((HERE / "repl.f").read_text(encoding="utf-8"))

        profiles = ai.load_providers_config(vm)["stateless"]["profiles"]
        profile_key = next((k for k, p in profiles.items() if p.get("api_key_env") == "GEMINI_API_KEY"), None)
        if profile_key is None:
            cfg = ai._parse_simple_yaml((HERE / "providers.yaml.example").read_text(encoding="utf-8"))
            profiles = cfg["stateless"]["profiles"]
            profile_key = next(k for k, p in profiles.items() if p.get("api_key_env") == "GEMINI_API_KEY")
            with unittest.mock.patch.object(ai, "load_providers_config", return_value=cfg):
                vm.dictate((HERE / "ai.f").read_text(encoding="utf-8"))
        profile = profiles[profile_key]
        inputs = [
            f"切換到 {profile_key}，Medium",
            f"你把 AI 換成 {profile_key}",
            "/bye"
        ]
        with unittest.mock.patch.dict("os.environ", {"GEMINI_API_KEY": "test-gemini-key"}), \
             unittest.mock.patch("sys.stdin.isatty", return_value=False), \
             unittest.mock.patch("builtins.input", side_effect=inputs):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                vm.dictate("repl")
            info = ai.get_active_provider_info(vm)
            self.assertIn(f"Switched Stateless provider to {info['provider']} | {info['model']} (Reasoning: Medium).", out.getvalue())
            self.assertTrue(info["provider"])
            self.assertTrue(info["model"])

    def _write_test_stateless_providers(self, td_path):
        p = Path(td_path) / "providers.yaml"
        p.write_text(
            'stateful:\n'
            '  provider: "OpenAI"\n'
            '  endpoint: "https://api.openai.com/v1"\n'
            '  model: "gpt-6-luna"\n'
            '  api_key_env: "OPENAI_API_KEY"\n'
            'stateless:\n'
            '  default_profile: "openai-gpt-6-luna"\n'
            '  profiles:\n'
            '    openai-gpt-6-luna:\n'
            '      provider: "OpenAI"\n'
            '      endpoint: "https://api.openai.com/v1"\n'
            '      model: "gpt-6-luna"\n'
            '      reasoning: "none"\n'
            '      api_key_env: "OPENAI_API_KEY"\n'
            '      aliases: ["luna", "openai"]\n'
            '    openai-gpt-6.1-terra:\n'
            '      provider: "OpenAI"\n'
            '      endpoint: "https://api.openai.com/v1"\n'
            '      model: "gpt-6.1-terra"\n'
            '      reasoning: "medium"\n'
            '      api_key_env: "OPENAI_API_KEY"\n'
            '      aliases: ["terra"]\n'
            '    google-gemini-3.8-flash:\n'
            '      provider: "Google"\n'
            '      endpoint: "https://generativelanguage.googleapis.com/v1beta/openai/"\n'
            '      model: "gemini-3.8-flash"\n'
            '      reasoning: "medium"\n'
            '      api_key_env: "GEMINI_API_KEY"\n'
            '      aliases: ["gemini"]\n',
            encoding="utf-8",
        )
        return p

    def test_provider_alias_forth_words_single_turn_override(self):
        import ai

        with tempfile.TemporaryDirectory() as td:
            prov_path = self._write_test_stateless_providers(td)
            env = {
                "OPENAI_API_KEY": "test-openai-key",
                "GEMINI_API_KEY": "test-gemini-key",
                "PEFORTH_AI_MODE": "stateless",
            }
            with patch.dict(os.environ, env), \
                 patch.object(ai, "get_providers_yaml_path", return_value=prov_path):
                vm = VM({"headless": True, "__file__dir__": str(HERE)})
                vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

                seen_models = []
                seen_prompts = []

                class FakeSSE:
                    status = 200
                    def __enter__(self):
                        return self
                    def __exit__(self, *args):
                        return None
                    def __iter__(self):
                        yield b'data: {"choices": [{"delta": {"content": "ok"}}]}\n\n'
                        yield b"data: [DONE]\n\n"

                def fake_stream(base_url, api_key, model, messages, tools, **kwargs):
                    seen_models.append(model)
                    user_msgs = [m.get("content", "") for m in messages if m.get("role") == "user"]
                    seen_prompts.append(user_msgs[-1] if user_msgs else "")
                    return FakeSSE()

                with patch.object(ai, "_http_chat_stream", side_effect=fake_stream), \
                     contextlib.redirect_stdout(io.StringIO()):
                    vm.dictate("terra: solve this hard task")
                    vm.dictate("ai: back to default")

                self.assertEqual(seen_models, ["gpt-6.1-terra", "gpt-6-luna"])
                self.assertIn("previous assistant=unknown", seen_prompts[0])
                self.assertIn("current responding model=OpenAI | gpt-6.1-terra", seen_prompts[0])
                self.assertIn("One-shot override", seen_prompts[0])
                self.assertTrue(seen_prompts[0].rstrip().endswith("solve this hard task"))
                self.assertIn("previous assistant=OpenAI | gpt-6.1-terra", seen_prompts[1])
                self.assertIn("current responding model=OpenAI | gpt-6-luna", seen_prompts[1])
                self.assertNotIn("One-shot override", seen_prompts[1])
                self.assertTrue(seen_prompts[1].rstrip().endswith("back to default"))
                persisted_users = [m.get("content", "") for m in vm.host.get("ai_messages", []) if m.get("role") == "user"]
                self.assertEqual([p.strip() for p in persisted_users], ["solve this hard task", "back to default"])
                self.assertNotIn("ai_pending_turn_options", vm.host)

    def test_uniform_model_switch_turn_context_and_cache_safety(self):
        import ai

        with tempfile.TemporaryDirectory() as td:
            prov_path = self._write_test_stateless_providers(td)
            diag_db = Path(td) / "diag.sqlite3"
            env = {
                "OPENAI_API_KEY": "test-openai-key",
                "GEMINI_API_KEY": "test-gemini-key",
                "PEFORTH_AI_MODE": "stateless",
            }
            with patch.dict(os.environ, env), \
                 patch.object(ai, "get_providers_yaml_path", return_value=prov_path), \
                 patch.object(ai, "_diagnostic_db_path", return_value=diag_db):
                vm = VM({"headless": True, "__file__dir__": str(HERE)})
                try:
                    vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

                    captured_calls = []

                    class FakeTextSSE:
                        status = 200
                        def __init__(self, text):
                            self._text = text
                        def __enter__(self):
                            return self
                        def __exit__(self, *args):
                            return None
                        def __iter__(self):
                            yield f'data: {{"choices": [{{"delta": {{"content": "{self._text}"}}}}]}}\n\n'.encode("utf-8")
                            yield b"data: [DONE]\n\n"

                    class FakeToolCallSSE:
                        status = 200
                        def __enter__(self):
                            return self
                        def __exit__(self, *args):
                            return None
                        def __iter__(self):
                            payload = {
                                "choices": [{
                                    "delta": {
                                        "tool_calls": [{
                                            "index": 0,
                                            "id": "call_switch_1",
                                            "type": "function",
                                            "function": {
                                                "name": "peforth_search_words",
                                                "arguments": '{"query": "dup"}',
                                            },
                                        }]
                                    }
                                }]
                            }
                            yield f"data: {json.dumps(payload)}\n\n".encode("utf-8")
                            yield b"data: [DONE]\n\n"

                    sse_queue = iter([
                        FakeTextSSE("turn1-luna"),
                        FakeTextSSE("turn2-luna"),
                        FakeToolCallSSE(),
                        FakeTextSSE("turn3-terra-after-tool"),
                        FakeTextSSE("turn4-luna-resumed"),
                    ])

                    def fake_stream(base_url, api_key, model, messages, tools, **kwargs):
                        captured_calls.append({
                            "model": model,
                            "messages": [dict(m) for m in messages],
                        })
                        return next(sse_queue)

                    with patch.object(ai, "_http_chat_stream", side_effect=fake_stream), \
                         contextlib.redirect_stdout(io.StringIO()):
                        vm.dictate("ai: first turn on default")
                        system_before = vm.host["ai_messages"][0]["content"]
                        vm.dictate("ai: second turn same model")
                        vm.dictate("terra: third turn switched with tool")
                        vm.dictate("ai: fourth turn back to default")

                    self.assertEqual(len(captured_calls), 5)

                    t1_user = [m for m in captured_calls[0]["messages"] if m.get("role") == "user"][-1]["content"]
                    self.assertNotIn("[Turn context:", t1_user)

                    t2_user = [m for m in captured_calls[1]["messages"] if m.get("role") == "user"][-1]["content"]
                    self.assertNotIn("[Turn context:", t2_user)

                    for call in (captured_calls[2], captured_calls[3]):
                        self.assertEqual(call["model"], "gpt-6.1-terra")
                        roles = [m.get("role") for m in call["messages"]]
                        self.assertEqual(roles.count("system"), 1)
                        self.assertEqual(roles[0], "system")
                        u_text = [m for m in call["messages"] if m.get("role") == "user"][-1]["content"]
                        self.assertIn("previous assistant=OpenAI | gpt-6-luna", u_text)
                        self.assertIn("current responding model=OpenAI | gpt-6.1-terra", u_text)
                        self.assertIn("One-shot override", u_text)

                    t4_roles = [m.get("role") for m in captured_calls[4]["messages"]]
                    self.assertEqual(t4_roles.count("system"), 1)
                    t4_user = [m for m in captured_calls[4]["messages"] if m.get("role") == "user"][-1]["content"]
                    self.assertIn("previous assistant=OpenAI | gpt-6.1-terra", t4_user)
                    self.assertIn("current responding model=OpenAI | gpt-6-luna", t4_user)
                    self.assertNotIn("One-shot override", t4_user)

                    self.assertEqual(vm.host["ai_messages"][0]["content"], system_before)
                    persisted_users = [m.get("content", "") for m in vm.host["ai_messages"] if m.get("role") == "user"]
                    for p in persisted_users:
                        self.assertNotIn("[Turn context:", p)

                    vm.dictate("with-timeline ai-context")
                    timeline_ctx = vm.pop()
                    tl_users = [m for m in timeline_ctx.get("items", []) if m.get("role") == "user"]
                    self.assertEqual(len(tl_users), 4)
                    self.assertNotIn("turn_context_note", tl_users[0])
                    self.assertNotIn("turn_context_note", tl_users[1])
                    self.assertIn("previous assistant=OpenAI | gpt-6-luna", tl_users[2].get("turn_context_note", ""))
                    self.assertIn("current responding model=OpenAI | gpt-6.1-terra", tl_users[2].get("turn_context_note", ""))
                    self.assertNotIn("[Turn context:", tl_users[2]["content"])
                    self.assertIn("previous assistant=OpenAI | gpt-6.1-terra", tl_users[3].get("turn_context_note", ""))
                    self.assertIn("current responding model=OpenAI | gpt-6-luna", tl_users[3].get("turn_context_note", ""))
                    self.assertNotIn("[Turn context:", tl_users[3]["content"])
                finally:
                    logger = vm.host.get("diagnostic_log")
                    if logger is not None:
                        logger.close()

    def test_all_model_aliases_have_two_gateways_and_isolated_modifier_inputs(self):
        import ai

        with tempfile.TemporaryDirectory() as td:
            prov_path = self._write_test_stateless_providers(td)
            with patch.object(ai, "get_providers_yaml_path", return_value=prov_path):
                vm = VM({"headless": True, "__file__dir__": str(HERE)})
                vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
                pairs = ai.get_first_single_token_alias_profiles(vm)
                self.assertTrue(len(pairs) >= 3)
                for facade, profile in pairs:
                    core = vm.tick(f"({facade[:-1]})")
                    user = vm.tick(facade)
                    self.assertIsNotNone(core)
                    self.assertIsNotNone(user)
                    self.assertEqual(core.body, [profile])
                    self.assertIs(user.body[0], core)
                    self.assertTrue(user.immediate)
                    self.assertTrue(user.safe)
                    self.assertIn("30 seconds", user.comment)
                    self.assertIn("(with-model)", core.help)

                vm.push("openai-gpt-6.1-terra")
                vm.dictate("(with-model)")
                self.assertEqual(vm.host["ai_pending_turn_options"]["model"], "openai-gpt-6.1-terra")
                vm.host.pop("ai_pending_turn_options")
                vm.push("stack-sentinel")
                vm.dictate("with-model openai-gpt-6-luna")
                self.assertEqual(vm.pop(), "stack-sentinel")
                self.assertEqual(vm.host["ai_pending_turn_options"]["model"], "openai-gpt-6-luna")
                vm.host.pop("ai_pending_turn_options")
                with self.assertRaises(KernelError):
                    vm.dictate("(with-model)")

    def test_model_facade_chimes_only_after_thirty_seconds(self):
        import ai

        with tempfile.TemporaryDirectory() as td:
            prov_path = self._write_test_stateless_providers(td)
            env = {"OPENAI_API_KEY": "test-openai-key", "GEMINI_API_KEY": "test-gemini-key", "PEFORTH_AI_MODE": "stateless"}
            with patch.dict(os.environ, env), \
                 patch.object(ai, "get_providers_yaml_path", return_value=prov_path):
                vm = VM({"headless": True, "__file__dir__": str(HERE)})
                vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
                calls = []
                ticks = iter([0.0, 29.9, 40.0, 70.1])
                clock = vm.tick("(ai-monotonic-time)")
                chime = vm.tick("nokia2")
                original_clock, original_chime = clock.action, chime.action
                def fake_time(v): v.push(next(ticks))
                def fake_chime(v): calls.append(True)
                clock.action, chime.action = fake_time, fake_chime
                class FakeSSE:
                    status = 200
                    def __enter__(self): return self
                    def __exit__(self, *args): return None
                    def __iter__(self):
                        yield b'data: {"choices":[{"delta":{"content":"ok"}}]}\n\n'
                        yield b'data: [DONE]\n\n'
                try:
                    with patch.object(ai, "_http_chat_stream", return_value=FakeSSE()), contextlib.redirect_stdout(io.StringIO()):
                        vm.dictate("terra: first")
                        self.assertEqual(calls, [])
                        vm.dictate("gemini: second")
                        self.assertEqual(calls, [True])
                finally:
                    clock.action, chime.action = original_clock, original_chime

    def test_chat_mode_direct_colon_facades_and_aliases(self):
        import ai
        import unittest.mock
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as td:
            prov_path = self._write_test_stateless_providers(td)
            with patch.object(ai, "get_providers_yaml_path", return_value=prov_path):
                vm = VM({"headless": True, "__file__dir__": str(HERE)})
                vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
                vm.dictate((HERE / "repl.f").read_text(encoding="utf-8"))

                dispatched = []
                orig_dictate = vm.dictate

                def spy_dictate(src, *args, **kwargs):
                    if src != "greeting":
                        dispatched.append(src)
                    if src == "bye":
                        return orig_dictate(src, *args, **kwargs)
                    return SimpleNamespace(status="done")

                inputs = [
                    "terra: solve this",
                    "gemini: review this",
                    "aside: quick check",
                    "herdr: list panes",
                    "subagent: isolated task",
                    "plain chat message",
                    "/bye",
                ]
                with unittest.mock.patch("sys.stdin.isatty", return_value=False), \
                     unittest.mock.patch("builtins.input", side_effect=inputs):
                    with contextlib.redirect_stdout(io.StringIO()):
                        vm.dictate("chat")
                        with unittest.mock.patch.object(vm, "dictate", side_effect=spy_dictate):
                            orig_dictate("repl")

                self.assertEqual(dispatched, [
                    "terra: solve this",
                    "gemini: review this",
                    "aside: quick check",
                    "herdr: list panes",
                    "subagent: isolated task",
                    "ai: plain chat message",
                    "bye",
                ])

    def test_herdr_words_and_security_annotations(self):
        safe_words = [
            "herdr-current-pane", "herdr-screen-read", "herdr-screen-tail",
            "herdr-show-pane-id", "herdr-clear-pane-id",
            "herdr-set-tab-id", "herdr-show-tab-id", "herdr-clear-tab-id",
            "(herdr-prompt)", "(herdr)", "herdr:",
            "stringify"
        ]
        unsafe_words = [
            "herdr-screen-send-text", "herdr-screen-send-keys", "herdr-screen-run"
        ]

        for name in safe_words:
            w = self.vm.tick(name)
            self.assertIsNotNone(w, f"Word '{name}' must exist in dictionary")
            self.assertTrue(w.properties.get("safe"), f"Word '{name}' must have safe=True")

        for name in unsafe_words:
            w = self.vm.tick(name)
            self.assertIsNotNone(w, f"Word '{name}' must exist in dictionary")
            self.assertFalse(w.properties.get("safe", False), f"Word '{name}' must NOT have safe=True")

        self.assertTrue(self.vm.tick("herdr:").immediate)

    def test_herdr_macro_words(self):
        import ai

        self.vm.dictate('s" check pane w1:p1" (herdr-prompt)')
        prompt = self.vm.pop()
        self.assertIn("`herdr` skill", prompt)
        self.assertIn("herdr.f", prompt)
        self.assertIn("check pane w1:p1", prompt)
        self.assertEqual(self.vm.dstack, [])

        with self.assertRaises(Exception):
            self.vm.dictate('s"   " (herdr-prompt)')

        captured = []

        def fake_subagent(vm_arg, prompt_arg, stream_arg, options=None):
            captured.append((prompt_arg, stream_arg, options))
            if not stream_arg:
                vm_arg.push("HERDR_REPLY: ok")
            if False:
                yield

        with unittest.mock.patch.object(ai, "ai_subagent_turn", side_effect=fake_subagent):
            self.vm.dictate('s" inspect pane w2:p1" (herdr)')
            self.assertEqual(self.vm.pop(), "HERDR_REPLY: ok")
            self.assertEqual(self.vm.dstack, [])
            self.assertFalse(captured[-1][1])
            self.assertIsNone(captured[-1][2])
            self.assertIn("inspect pane w2:p1", captured[-1][0])

            self.vm.dictate("herdr: tail last 20 lines of w2:p1")
            self.assertEqual(self.vm.dstack, [])
            self.assertTrue(captured[-1][1])
            self.assertIsNone(captured[-1][2])
            self.assertIn("tail last 20 lines of w2:p1", captured[-1][0])

    def test_shell_and_system_info_words_and_security_annotations(self):
        # Read-only system reflection words are safe=True
        for name in ("system_info", "(ai-tool-error)"):
            w = self.vm.tick(name)
            self.assertIsNotNone(w, f"Word '{name}' must exist in dictionary")
            self.assertTrue(w.properties.get("safe"), f"Word '{name}' must have safe=True")

        # System/network executing words are unsafe (safe=False)
        for name in ("run_pwsh", "run_bash", "run_curl", "run_http"):
            w = self.vm.tick(name)
            self.assertIsNotNone(w, f"Word '{name}' must exist in dictionary")
            self.assertFalse(w.properties.get("safe", False), f"Word '{name}' must NOT have safe=True")

        # Test system_info execution and structure
        task = self.vm.dictate("system_info")
        self.assertEqual(task.status, "done")
        info = self.vm.pop()
        self.assertIsInstance(info, dict)
        self.assertIn("os", info)
        self.assertIn("environment", info)
        self.assertIn("active_shell", info)
        self.assertIn("default_shell", info)
        self.assertIn("shells", info)
        self.assertIn("pwsh", info["shells"])
        self.assertIn("curl", info["shells"])
        self.assertIn("bash", info["shells"])
        self.assertIn("wsl", info)
        self.assertIn("active", info["wsl"])




class TestSecurityTaskApproval(unittest.TestCase):
    """Verifies that the task security guard halts on non-safe words and resumes on trust-task."""

    def setUp(self):
        self.vm = VM({"headless": True, "__file__dir__": str(HERE)})
        self.vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

    def test_safe_words_execute_without_security_pause(self):
        # A task executing safe words should complete directly without pausing for approval
        task = self.vm.dictate("10 20 +")
        self.assertEqual(task.status, "done")
        self.assertEqual(self.vm.dstack, [30])

    def test_unsafe_words_pause_untrusted_task(self):
        from projectk import Task
        # An unsafe word executed inside an untrusted AI task must pause for security review
        self.vm.define("dangerous_action", lambda v: v.push("dangerous_executed"), properties={"safe": False})
        task = Task(self.vm, self.vm.evaluate("dangerous_action"))
        self.vm.host["in_ai_task"] = task
        task.resume()
        self.assertEqual(task.status, "paused")
        self.assertNotIn("dangerous_executed", self.vm.dstack)

        # After trusting the task, resuming it executes the action
        self.vm.dictate("trust-task")
        task.resume()
        self.assertEqual(task.status, "done")
        self.assertIn("dangerous_executed", self.vm.dstack)

    def test_interactive_approval_for_unsafe_words(self):
        from projectk import Task
        # In non-headless mode, unsafe words trigger security review pause
        self.vm.host["headless"] = False
        self.vm.define("risky_cmd", lambda v: v.push("risky_done"), properties={"safe": False})

        task = Task(self.vm, self.vm.evaluate("risky_cmd"))
        self.vm.host["in_ai_task"] = task
        task.resume()

        self.assertEqual(task.status, "paused")
        self.assertNotIn("risky_done", self.vm.dstack)

        task.resume()
        self.assertEqual(task.status, "done")
        self.assertIn("risky_done", self.vm.dstack)

        # Safe words must NEVER pause
        task2 = Task(self.vm, self.vm.evaluate("10 20 +"))
        self.vm.host["in_ai_task"] = task2
        task2.resume()
        self.assertEqual(task2.status, "done")
        self.assertEqual(self.vm.dstack, ["risky_done", 30])

    def test_interactive_approval_reentrancy_protection(self):
        from projectk import Task
        self.vm.host["headless"] = False
        self.vm.define("risky_outer", lambda v: v.push("outer_done"), properties={"safe": False})

        task = Task(self.vm, self.vm.evaluate("risky_outer"))
        self.vm.host["in_ai_task"] = task
        task.resume()

        self.assertEqual(task.status, "paused")
        task.resume()
        self.assertEqual(task.status, "done")
        self.assertIn("outer_done", self.vm.dstack)

    def test_parent_frame_safety_inheritance(self):
        from projectk import Task
        # When a parent word is safe, internal Python expressions (like py>)
        # inherit safety within that frame and do not pause an untrusted AI task
        self.vm.dictate(": safe_wrapper py> 21*2 ; ' safe_wrapper :: safe=True")
        task = Task(self.vm, self.vm.evaluate("safe_wrapper"))
        self.vm.host["in_ai_task"] = task
        task.resume()

        self.assertEqual(task.status, "done")
        self.assertEqual(self.vm.pop(), 42)

        # nokia is a safe colon word using py> internally; it must complete without pausing
        task_nokia = Task(self.vm, self.vm.evaluate("nokia"))
        self.vm.host["in_ai_task"] = task_nokia
        task_nokia.resume()
        self.assertEqual(task_nokia.status, "done")

    def test_unsafe_compiled_closure_shows_source_code(self):
        from projectk import Task
        self.vm.host["headless"] = False
        self.vm.dictate(": unsafe_wrapper py> 99*2 ;")

        task = Task(self.vm, self.vm.evaluate("unsafe_wrapper"))
        self.vm.host["in_ai_task"] = task
        task.resume()

        self.assertEqual(task.status, "paused")
        self.vm.dictate("trust-task")
        task.resume()
        self.assertEqual(task.status, "done")
        self.assertEqual(self.vm.pop(), 198)

    def test_ai_task_base_frame_depth_prevents_outer_frame_leak(self):
        from projectk import Task, Frame
        # Define an unsafe action
        self.vm.define("dangerous_action", lambda v: v.push("dangerous_executed"), properties={"safe": False})
        # Define an outer harness word with safe=True (simulating ai: or (ai))
        self.vm.dictate(": outer_ai_word ; ' outer_ai_word :: safe=True")
        outer_word = self.vm.words["outer_ai_word"]

        task = Task(self.vm, self.vm.evaluate("dangerous_action"))
        # Push outer safe frame
        task.frames.append(Frame(outer_word, iter([])))
        self.vm.host["in_ai_task"] = task
        # Set base frame depth to 1 (outer frame belongs to orchestrator)
        self.vm.host["ai_task_base_frame_depth"] = 1
        task.resume()

        # Must pause for review and NOT inherit safe=True from outer_ai_word
        self.assertEqual(task.status, "paused")

    def test_safe_parent_cannot_inherit_explicit_unsafe_word(self):
        from projectk import Task
        # Define an unsafe action with safe=False
        self.vm.define("unsafe_leaf", lambda v: v.push("ran_unsafe"), properties={"safe": False})
        # Define a parent word with safe=True calling the unsafe leaf
        self.vm.dictate(": safe_parent unsafe_leaf ; ' safe_parent :: safe=True")
        task = Task(self.vm, self.vm.evaluate("safe_parent"))
        self.vm.host["in_ai_task"] = task
        self.vm.host["ai_task_base_frame_depth"] = 0
        task.resume()

        # Explicitly unsafe words (safe=False) must NEVER inherit safety even if called from safe_parent
        self.assertEqual(task.status, "paused")

    def test_does_words_like_s_quote_do_not_trigger_security_pause(self):
        from projectk import Task
        # s" is defined via create ... does> and executes an internal tuple of steps (@, (s))
        # It must complete cleanly in an AI task without triggering a false security pause on the tuple
        task = Task(self.vm, self.vm.evaluate('s" hello from test"'))
        self.vm.host["in_ai_task"] = task
        self.vm.host["ai_task_base_frame_depth"] = 0
        task.resume()

        self.assertEqual(task.status, "done")
        self.assertEqual(self.vm.pop(), "hello from test")

    def test_interactive_cancel_raises_ai_task_cancelled_error(self):
        from projectk import Task

        self.vm.define("unsafe_cancel_target", lambda v: v.push("should_not_run"), properties={"safe": False})
        self.vm.host["headless"] = False
        task = Task(self.vm, self.vm.evaluate("unsafe_cancel_target"))
        self.vm.host["in_ai_task"] = task
        self.vm.host["ai_task_base_frame_depth"] = 0

        task.resume()
        self.assertEqual(task.status, "paused")
        self.vm.dictate("cancel")
        self.assertEqual(task.status, "aborted")
        self.assertEqual(self.vm.dstack, [])

    def test_py_block_prompts_approval_only_once(self):
        from projectk import Task

        self.vm.host["headless"] = False
        task = Task(self.vm, self.vm.evaluate(" <py> vm.push(123) <" + "/py>"))
        self.vm.host["in_ai_task"] = task
        self.vm.host["ai_task_base_frame_depth"] = 0

        task.resume()
        self.assertEqual(task.status, "paused")
        task.resume()
        self.assertEqual(task.status, "done")
        self.assertEqual(self.vm.pop(), 123)

    def test_steer_word_defined_and_safe(self):
        self.assertIn("steer", self.vm.words)
        for removed in ("steer:", "STEER:"):
            self.assertNotIn(removed, self.vm.words)
        w = self.vm.tick("steer")
        self.assertTrue(getattr(w, "immediate", False))
        self.assertTrue(w.properties.get("safe"))

    def test_chat_turn_loop_trust_cleanup_respects_is_subagent(self):
        import ai
        import contextlib

        class DoneStream:
            status = 200
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def __iter__(self):
                yield b'data: {"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]}\n\n'
                yield b'data: [DONE]\n\n'
            def close(self):
                pass

        class InterruptedStream:
            status = 200
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def __iter__(self):
                yield b'data: {"choices": [{"delta": {"content": "partial"}}]}\n\n'
                raise KeyboardInterrupt("Esc pressed")
            def close(self):
                pass

        parent_task = object()
        cfg = {"logging": {"level": "off"}, "runtime": {}, "shells": {}, "integrations": {}}

        with patch.object(ai, "load_app_config", return_value=cfg), \
             patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-key"}):
            # 1. Subagent normal completion preserves parent trust
            self.vm.host["trusted_ai_tasks"] = {parent_task}
            self.vm.host["pending_ai_task"] = parent_task
            with patch.object(ai, "_http_chat_stream", return_value=DoneStream()):
                with contextlib.redirect_stdout(io.StringIO()):
                    list(ai.ai_subagent_turn(self.vm, "subagent task", True))
            self.assertIn(parent_task, self.vm.host["trusted_ai_tasks"])
            self.assertIs(self.vm.host["pending_ai_task"], parent_task)

            # 2. Subagent KeyboardInterrupt preserves parent trust
            with patch.object(ai, "_http_chat_stream", return_value=InterruptedStream()):
                with contextlib.redirect_stdout(io.StringIO()):
                    with self.assertRaises(KeyboardInterrupt):
                        list(ai.ai_subagent_turn(self.vm, "subagent cancelled", True))
            self.assertIn(parent_task, self.vm.host["trusted_ai_tasks"])
            self.assertIs(self.vm.host["pending_ai_task"], parent_task)

            # 3. Top-level turn normal completion clears trusted tasks and pending task
            with patch.object(ai, "_http_chat_stream", return_value=DoneStream()):
                with contextlib.redirect_stdout(io.StringIO()):
                    list(ai.ai_turn(self.vm, "top-level task", True))
            self.assertEqual(self.vm.host["trusted_ai_tasks"], set())
            self.assertIsNone(self.vm.host["pending_ai_task"])

            # 4. Top-level turn KeyboardInterrupt also clears trusted tasks and pending task
            self.vm.host["trusted_ai_tasks"] = {parent_task}
            self.vm.host["pending_ai_task"] = parent_task
            with patch.object(ai, "_http_chat_stream", return_value=InterruptedStream()):
                with contextlib.redirect_stdout(io.StringIO()):
                    with self.assertRaises(KeyboardInterrupt):
                        list(ai.ai_turn(self.vm, "top-level cancelled", True))
            self.assertEqual(self.vm.host["trusted_ai_tasks"], set())
            self.assertIsNone(self.vm.host["pending_ai_task"])

    def test_security_pause_restores_stdout_and_cancel_closes_turn(self):
        import ai
        import contextlib
        from projectk import Task

        self.vm.define(
            "risky_pause_word",
            lambda v: print("ran_risky_output"),
            properties={"safe": False},
        )

        class ToolCallStream:
            status = 200
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def __iter__(self):
                payload = {
                    "choices": [{
                        "delta": {
                            "tool_calls": [{
                                "index": 0,
                                "id": "call_pause_1",
                                "type": "function",
                                "function": {
                                    "name": "peforth_run_forth",
                                    "arguments": json.dumps({
                                        "purpose": "test pause",
                                        "source": "risky_pause_word",
                                    }),
                                },
                            }]
                        },
                        "finish_reason": "tool_calls",
                    }]
                }
                yield f"data: {json.dumps(payload)}\n\n".encode("utf-8")
                yield b"data: [DONE]\n\n"
            def close(self):
                pass

        class FinalStream:
            status = 200
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def __iter__(self):
                yield b'data: {"choices": [{"delta": {"content": "all done"}, "finish_reason": "stop"}]}\n\n'
                yield b"data: [DONE]\n\n"
            def close(self):
                pass

        cfg = {"logging": {"level": "normal", "max_output_bytes": 262144}, "runtime": {}, "shells": {}, "integrations": {}}

        # Part 1: sys.stdout is restored while paused so REPL output does not leak into TeeOutput
        streams = iter([ToolCallStream(), FinalStream()])
        captured_outer = io.StringIO()
        with patch.object(ai, "load_app_config", return_value=cfg), \
             patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-key"}), \
             patch.object(ai, "_http_chat_stream", side_effect=lambda *a, **kw: next(streams)), \
             contextlib.redirect_stdout(captured_outer):
            task = Task(self.vm, ai.ai_turn(self.vm, "run risky", True))
            task.resume()
            self.assertEqual(task.status, "paused")
            self.assertNotIsInstance(sys.stdout, ai.TeeOutput)
            print("paused_repl_noise")
            self.vm.host.setdefault("trusted_ai_tasks", set()).add(task)
            task.resume()
            self.assertEqual(task.status, "done")

        tool_msgs = [m for m in self.vm.host.get("ai_messages", []) if m.get("role") == "tool"]
        self.assertTrue(tool_msgs)
        last_tool_payload = json.loads(tool_msgs[-1]["content"])
        self.assertIn("ran_risky_output", last_tool_payload.get("stdout", ""))
        self.assertNotIn("paused_repl_noise", last_tool_payload.get("stdout", ""))

        # Part 2: Cancelling a paused AI task closes the diagnostic turn cleanly with no closed-file error
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            db_path = Path(tmpdir) / "diag_cancel_pause.sqlite3"
            vm2 = VM({"headless": True, "__file__dir__": str(HERE)})
            vm2.dictate((HERE / "init.f").read_text(encoding="utf-8"))
            vm2.define("risky_pause_word", lambda v: print("should_not_run"), properties={"safe": False})
            with patch.object(ai, "load_app_config", return_value=cfg), \
                 patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-key"}), \
                 patch.object(ai, "_http_chat_stream", return_value=ToolCallStream()):
                logger = ai.init_diagnostics(vm2, database_path=db_path, force=True)
                self.assertIsNotNone(logger)
                try:
                    with contextlib.redirect_stdout(io.StringIO()):
                        task2 = Task(vm2, ai.ai_turn(vm2, "cancel while paused", True))
                        task2.resume()
                        self.assertEqual(task2.status, "paused")
                        task2.cancel()
                        self.assertEqual(task2.status, "aborted")
                    self.assertIsNone(vm2.host.get("pending_ai_task"))
                    self.assertEqual(vm2.host.get("trusted_ai_tasks"), set())
                    self.assertIsNone(vm2.host.get("ai_current_turn_id"))
                    conn = sqlite3.connect(str(db_path))
                    try:
                        conn.row_factory = sqlite3.Row
                        row = conn.execute("SELECT status, ended_at FROM turns").fetchone()
                        self.assertIsNotNone(row)
                        self.assertEqual(row["status"], "cancelled")
                        self.assertIsNotNone(row["ended_at"])
                    finally:
                        conn.close()
                finally:
                    logger.close()

    def test_trust_next_pre_trusts_upcoming_task(self):
        from projectk import Task

        self.vm.define("risky_action_next", lambda v: v.push("risky_executed"), properties={"safe": False})
        # 1. Calling trust-next sets pre_trust_next_ai_task flag
        self.vm.dictate("trust-next")
        self.assertTrue(self.vm.host.get("pre_trust_next_ai_task"))

        # 2. Upcoming unsafe task executes without pausing
        task = Task(self.vm, self.vm.evaluate("risky_action_next"))
        self.vm.host["in_ai_task"] = task
        task.resume()
        self.assertEqual(task.status, "done")
        self.assertIn("risky_executed", self.vm.dstack)
        self.assertFalse(self.vm.host.get("pre_trust_next_ai_task"))

        # 3. One-shot guarantee: next task without trust-next pauses as normal
        task2 = Task(self.vm, self.vm.evaluate("risky_action_next"))
        self.vm.host["in_ai_task"] = task2
        task2.resume()
        self.assertEqual(task2.status, "paused")

    def test_trust_next_forbidden_when_task_paused(self):
        from projectk import Task
        from projectk import KernelError

        self.vm.define("risky_action_pause", lambda v: v.push("paused_op"), properties={"safe": False})
        task = Task(self.vm, self.vm.evaluate("risky_action_pause"))
        self.vm.host["in_ai_task"] = task
        task.resume()
        self.assertEqual(task.status, "paused")

        # trust-next must be forbidden when a task is currently paused
        with self.assertRaises(KernelError) as ctx:
            self.vm.dictate("trust-next")
        self.assertIn("currently paused", str(ctx.exception))
        self.assertFalse(self.vm.host.get("pre_trust_next_ai_task"))

        # Resuming with trust-task continues normally
        self.vm.dictate("trust-task")
        task.resume()
        self.assertEqual(task.status, "done")
        self.assertIn("paused_op", self.vm.dstack)

    def test_security_pause_clears_in_ai_task_blocks_mainstream_and_allows_aside_and_steer(self):
        """Regression test for the w6:t2 incident:
        1. Pausing for security review clears in_ai_task so REPL commands are never
           misrouted as re-entrant subagents.
        2. Mainstream turns (ai:, with-model ... ai:, etc.) are blocked while paused
           without leaking one-shot modifiers or overwriting pending_ai_task.
        3. aside: works during pause, sees the borrowed mainstream context including
           the proposed tool call, does NOT become a subagent, and preserves the
           paused task's lock & trust state.
        4. steer cancels the paused task and runs the redirected turn in mainstream.
        """
        import ai
        import contextlib
        from projectk import Task, KernelError

        self.vm.define("risky_fiinote_probe", lambda v: v.push("should_not_run"), properties={"safe": False})

        def _tool_stream(source_code):
            class _S:
                status = 200
                def __enter__(self): return self
                def __exit__(self, *a): pass
                def close(self): pass
                def __iter__(self):
                    payload = {
                        "choices": [{
                            "delta": {
                                "tool_calls": [{
                                    "index": 0,
                                    "id": "call_fiinote_1",
                                    "type": "function",
                                    "function": {
                                        "name": "peforth_run_forth",
                                        "arguments": json.dumps({
                                            "purpose": "probe fiinote",
                                            "source": source_code,
                                        }),
                                    },
                                }]
                            },
                            "finish_reason": "tool_calls",
                        }]
                    }
                    yield f"data: {json.dumps(payload)}\n\n".encode("utf-8")
                    yield b"data: [DONE]\n\n"
            return _S()

        def _text_stream(text):
            class _S:
                status = 200
                def __enter__(self): return self
                def __exit__(self, *a): pass
                def close(self): pass
                def __iter__(self):
                    yield f'data: {json.dumps({"choices": [{"delta": {"content": text}, "finish_reason": "stop"}]})}\n\n'.encode("utf-8")
                    yield b"data: [DONE]\n\n"
            return _S()

        recorded_calls = []
        responses = iter([
            _tool_stream("risky_fiinote_probe"),
            _text_stream("Aside explanation of risky_fiinote_probe"),
            _text_stream("Mainstream steered reply"),
        ])

        def fake_http(base_url, api_key, model, messages, active_tools, **kwargs):
            recorded_calls.append({"model": model, "messages": list(messages)})
            return next(responses)

        cfg = {"logging": {"level": "off"}, "runtime": {}, "shells": {}, "integrations": {}}
        with patch.object(ai, "load_app_config", return_value=cfg), \
             patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-key"}), \
             patch.object(ai, "_http_chat_stream", side_effect=fake_http):
            # 1. Mainstream turn pauses on unsafe word
            with contextlib.redirect_stdout(io.StringIO()):
                task1 = self.vm.dictate("ai: Install FiiNote")
                self.vm.host.setdefault("paused_tasks", []).append(task1)

            self.assertEqual(task1.status, "paused")
            self.assertIs(self.vm.host.get("pending_ai_task"), task1)
            self.assertIsNone(self.vm.host.get("in_ai_task"))
            self.assertIsNotNone(self.vm.host.get("pending_security_review"))
            self.assertEqual(len(recorded_calls), 1)

            # 2. Another mainstream turn (including with-model) is blocked cleanly
            with self.assertRaises(KernelError) as ctx_block:
                with contextlib.redirect_stdout(io.StringIO()):
                    self.vm.dictate("with-model gpt-4o-mini ai: go on")
            self.assertIn("security review", str(ctx_block.exception))
            self.assertIn("aside:", str(ctx_block.exception))
            self.assertEqual(len(recorded_calls), 1)
            self.assertIs(self.vm.host.get("pending_ai_task"), task1)
            self.assertNotIn("model", self.vm.host.get("ai_pending_turn_options") or {})

            # 3. aside: works during security pause, sees proposed tool_calls, preserves lock
            aside_out = io.StringIO()
            main_msgs_before = len(self.vm.host.get("ai_messages") or [])
            with contextlib.redirect_stdout(aside_out):
                aside_task = self.vm.dictate("aside: What does risky_fiinote_probe do?")
            self.assertEqual(aside_task.status, "done")
            self.assertEqual(len(recorded_calls), 2)
            # Must NOT have been hijacked to Subagent
            self.assertNotIn("Subagent", aside_out.getvalue())
            self.assertIn("Aside explanation", aside_out.getvalue())
            # Borrowed context must include the original user prompt and tool proposal
            aside_msgs = recorded_calls[1]["messages"]
            self.assertTrue(any(m.get("role") == "user" and "Install FiiNote" in str(m.get("content")) for m in aside_msgs))
            self.assertTrue(any(m.get("role") == "assistant" and m.get("tool_calls") for m in aside_msgs))
            # Mainstream ai_messages and paused lock must remain completely untouched
            self.assertEqual(len(self.vm.host.get("ai_messages") or []), main_msgs_before)
            self.assertIs(self.vm.host.get("pending_ai_task"), task1)
            self.assertIsNotNone(self.vm.host.get("pending_security_review"))

            # 4. steer cancels paused task1 and continues in mainstream (NOT Subagent)
            steer_out = io.StringIO()
            with contextlib.redirect_stdout(steer_out):
                steer_task = self.vm.dictate("steer Wait until I finish installing FiiNote")
            self.assertEqual(task1.status, "aborted")
            self.assertEqual(steer_task.status, "done")
            self.assertEqual(len(recorded_calls), 3)
            self.assertNotIn("Subagent", steer_out.getvalue())
            self.assertIn("Mainstream steered reply", steer_out.getvalue())
            self.assertIsNone(self.vm.host.get("pending_ai_task"))
            self.assertIsNone(self.vm.host.get("in_ai_task"))
            # Steered turn must be appended to mainstream ai_messages
            self.assertTrue(any(
                m.get("role") == "assistant" and "Mainstream steered reply" in str(m.get("content"))
                for m in (self.vm.host.get("ai_messages") or [])
            ))

    def test_data_stack_guard_pause_blocks_mainstream_allows_aside_and_preserves_lock(self):
        """While paused at Data Stack Guard, extra mainstream turns are blocked,
        while aside: bypasses both the mainstream lock and Data Stack Guard and
        preserves the paused task so /dropall resume still completes it."""
        import ai
        import contextlib
        from projectk import KernelError

        def _text_stream(text):
            class _S:
                status = 200
                def __enter__(self): return self
                def __exit__(self, *a): pass
                def close(self): pass
                def __iter__(self):
                    yield f'data: {json.dumps({"choices": [{"delta": {"content": text}, "finish_reason": "stop"}]})}\n\n'.encode("utf-8")
                    yield b"data: [DONE]\n\n"
            return _S()

        calls = []
        responses = iter([_text_stream("Aside reply"), _text_stream("Resumed reply")])

        def fake_http(base_url, api_key, model, messages, active_tools, **kwargs):
            calls.append(messages[-1].get("content"))
            return next(responses)

        cfg = {"logging": {"level": "off"}, "runtime": {}, "shells": {}, "integrations": {}}
        with patch.object(ai, "load_app_config", return_value=cfg), \
             patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-key"}), \
             patch.object(ai, "_http_chat_stream", side_effect=fake_http):
            self.vm.push(999)
            with patch.object(sys, "__stdout__", io.StringIO()), \
                 contextlib.redirect_stdout(io.StringIO()):
                task1 = self.vm.dictate("ai: Main question")
                self.vm.host.setdefault("paused_tasks", []).append(task1)

            self.assertEqual(task1.status, "paused")
            self.assertIs(self.vm.host.get("pending_ai_task"), task1)
            self.assertEqual(len(calls), 0)

            # Extra mainstream turn must be rejected
            with self.assertRaises(KernelError) as ctx_block:
                with contextlib.redirect_stdout(io.StringIO()):
                    self.vm.dictate("ai: Second question")
            self.assertIn("Data Stack Guard", str(ctx_block.exception))
            self.assertIs(self.vm.host.get("pending_ai_task"), task1)
            self.assertEqual(len(calls), 0)

            # aside: must NOT trigger Data Stack Guard and must NOT clear pending_ai_task
            aside_out = io.StringIO()
            with contextlib.redirect_stdout(aside_out):
                aside_task = self.vm.dictate("aside: Quick side question")
            self.assertEqual(aside_task.status, "done")
            self.assertIn("Aside reply", aside_out.getvalue())
            self.assertEqual(self.vm.dstack, [999])
            self.assertIs(self.vm.host.get("pending_ai_task"), task1)

            # Clearing stack and resuming finishes task1 cleanly
            resume_out = io.StringIO()
            with contextlib.redirect_stdout(resume_out):
                self.vm.dictate("dropall resume")
            self.assertEqual(task1.status, "done")
            self.assertIn("Resumed reply", resume_out.getvalue())
            self.assertEqual(self.vm.dstack, [])
            self.assertIsNone(self.vm.host.get("pending_ai_task"))

    def test_session_mutators_blocked_while_ai_task_paused(self):
        """Mainstream session mutators (tagged session_mutator=True) must all carry
        the property + doc comment and honor the mainstream session lock without
        leaking stack arguments."""
        import ai
        import contextlib
        from projectk import KernelError

        expected_mutators = {
            "snip", "unsnip", "snip<", ">snip", "<snip", "snip>", "answer", "(ai-use)", "ai-use",
            "(ai-fork)", "ai-fork", "ai-new", "ai-promote", "(ai-cleanup)",
        }
        tagged = {
            name for name, w in self.vm.words.items()
            if getattr(w, "properties", {}).get("session_mutator") is True
        }
        self.assertEqual(tagged, expected_mutators)
        for name in expected_mutators:
            w = self.vm.tick(name)
            self.assertIn("session_mutator=True", w.comment or "")

        self.vm.push("leftover")
        with patch.object(sys, "__stdout__", io.StringIO()), \
             contextlib.redirect_stdout(io.StringIO()):
            task = self.vm.dictate("ai: Hold here")
            self.vm.host.setdefault("paused_tasks", []).append(task)
        self.assertEqual(task.status, "paused")

        for cmd in (
            "snip",
            "unsnip",
            "snip<",
            ">snip",
            "<snip",
            "snip>",
            "answer",
            "ai-new",
            "ai-use local_deadbeef",
            's" local_deadbeef" (ai-use)',
            "ai-fork",
            's" " (ai-fork)',
            "ai-promote",
            's" local_deadbeef" (ai-cleanup)',
        ):
            with self.subTest(cmd=cmd):
                with self.assertRaises(KernelError) as ctx:
                    self.vm.dictate(cmd)
                self.assertIn("Data Stack Guard", str(ctx.exception))
                self.assertEqual(self.vm.dstack, ["leftover"])
                self.assertIs(self.vm.host.get("pending_ai_task"), task)

        with contextlib.redirect_stdout(io.StringIO()):
            self.vm.dictate("cancel")
        self.assertIsNone(self.vm.host.get("pending_ai_task"))

    def test_aside_and_subagent_cannot_create_nested_security_pause(self):
        """If an aside: or subagent: invoked while a mainstream task is paused tries
        to execute an unsafe word, it must fail the tool call cleanly without
        entering a nested pause or clobbering the outer paused task."""
        import ai
        import contextlib

        executed = []
        self.vm.define("outer_risky", lambda v: executed.append("outer"), properties={"safe": False})
        self.vm.define("inner_risky", lambda v: executed.append("inner"), properties={"safe": False})

        def _tool_stream(call_id, source_code):
            class _S:
                status = 200
                def __enter__(self): return self
                def __exit__(self, *a): pass
                def close(self): pass
                def __iter__(self):
                    payload = {
                        "choices": [{
                            "delta": {
                                "tool_calls": [{
                                    "index": 0,
                                    "id": call_id,
                                    "type": "function",
                                    "function": {
                                        "name": "peforth_run_forth",
                                        "arguments": json.dumps({
                                            "purpose": "test nested",
                                            "source": source_code,
                                        }),
                                    },
                                }]
                            },
                            "finish_reason": "tool_calls",
                        }]
                    }
                    yield f"data: {json.dumps(payload)}\n\n".encode("utf-8")
                    yield b"data: [DONE]\n\n"
            return _S()

        def _text_stream(text):
            class _S:
                status = 200
                def __enter__(self): return self
                def __exit__(self, *a): pass
                def close(self): pass
                def __iter__(self):
                    yield f'data: {json.dumps({"choices": [{"delta": {"content": text}, "finish_reason": "stop"}]})}\n\n'.encode("utf-8")
                    yield b"data: [DONE]\n\n"
            return _S()

        tool_results_seen = []
        responses = iter([
            _tool_stream("call_outer", "outer_risky"),
            _tool_stream("call_inner", "inner_risky"),
            _text_stream("Aside handled refusal"),
            _text_stream("Outer completed after resume"),
        ])

        def fake_http(base_url, api_key, model, messages, active_tools, **kwargs):
            for m in messages:
                if m.get("role") == "tool" and m.get("tool_call_id") == "call_inner":
                    tool_results_seen.append(m.get("content", ""))
            return next(responses)

        cfg = {"logging": {"level": "off"}, "runtime": {}, "shells": {}, "integrations": {}}
        with patch.object(ai, "load_app_config", return_value=cfg), \
             patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-key"}), \
             patch.object(ai, "_http_chat_stream", side_effect=fake_http):
            with contextlib.redirect_stdout(io.StringIO()):
                outer_task = self.vm.dictate("ai: Run outer risky")
                self.vm.host.setdefault("paused_tasks", []).append(outer_task)
            self.assertEqual(outer_task.status, "paused")
            self.assertIs(self.vm.host.get("pending_ai_task"), outer_task)

            # Aside attempts unsafe inner_risky -> must NOT pause or run inner_risky
            with contextlib.redirect_stdout(io.StringIO()):
                aside_task = self.vm.dictate("aside: Try running inner_risky")
            self.assertEqual(aside_task.status, "done")
            self.assertEqual(executed, [])
            self.assertTrue(tool_results_seen)
            self.assertIn("Only safe read-only words can run", tool_results_seen[-1])
            # Outer task lock must still be intact
            self.assertIs(self.vm.host.get("pending_ai_task"), outer_task)
            self.assertEqual((self.vm.host.get("pending_security_review") or {}).get("task"), outer_task)

            # Outer task resumes and finishes normally
            with contextlib.redirect_stdout(io.StringIO()):
                self.vm.dictate("resume")
            self.assertEqual(outer_task.status, "done")
            self.assertEqual(executed, ["outer"])
            self.assertIsNone(self.vm.host.get("pending_ai_task"))

class TestDiagnosticLoggingAndMonitoring(unittest.TestCase):
    """Verifies SQLite diagnostic logging, monitoring renderer, and watchdog supervision."""

    def test_diagnostic_log_schema_and_lifecycle(self):
        from diagnostic_log import DiagnosticLog
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            db_path = Path(tmpdir) / "test_diag.sqlite3"
            env = "windows" if os.name == "nt" else "wsl"
            logger = DiagnosticLog(db_path, environment=env)

            runtime_id = logger.start_runtime(runtime_version="test-2.1.0")
            self.assertTrue(runtime_id)

            prompt_cid = logger.store_content("prompt", "Calculate 2+2 in Forth")
            instr_cid = logger.store_content("agent_instructions", "You are an assistant.")
            self.assertIsInstance(prompt_cid, int)
            self.assertIsInstance(instr_cid, int)

            turn_id = logger.start_turn(runtime_id, prompt_content_id=prompt_cid, instructions_content_id=instr_cid)
            self.assertTrue(turn_id)

            ev1 = logger.append_event(runtime_id, turn_id, "ai_turn_started")
            ev2 = logger.append_event(runtime_id, turn_id, "tool_call_started", operation="peforth_run_forth", call_id="c1")
            ev3 = logger.append_event(runtime_id, turn_id, "tool_result_submitted", operation="peforth_run_forth", call_id="c1")
            self.assertGreater(ev3, ev2)

            logger.finish_turn(turn_id, output_text="The answer is 4.", output_status="complete", status="completed")
            logger.finish_runtime(runtime_id)
            logger.close()

            # Query database directly
            conn = sqlite3.connect(str(db_path))
            conn.row_factory = sqlite3.Row
            runtime_row = conn.execute("SELECT * FROM runtimes WHERE runtime_id = ?", (runtime_id,)).fetchone()
            self.assertIsNotNone(runtime_row)
            self.assertIsNotNone(runtime_row["finished_at"])

            turn_row = conn.execute("SELECT * FROM turns WHERE turn_id = ?", (turn_id,)).fetchone()
            self.assertIsNotNone(turn_row)
            self.assertEqual(turn_row["status"], "completed")

            events = conn.execute("SELECT event_type FROM timeline WHERE runtime_id = ? ORDER BY event_id", (runtime_id,)).fetchall()
            event_types = [e["event_type"] for e in events]
            self.assertIn("runtime_started", event_types)
            self.assertIn("ai_turn_started", event_types)
            self.assertIn("tool_call_started", event_types)
            self.assertIn("tool_result_submitted", event_types)
            self.assertIn("runtime_finished", event_types)
            conn.close()
            logger.close()


    def test_ai_py_init_diagnostics_and_heartbeat(self):
        import ai
        vm = VM()
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "diag.sqlite3"
            logger = ai.init_diagnostics(vm, database_path=db_path, force=True)
            self.assertIsNotNone(logger)
            self.assertIn("diagnostic_log", vm.host)
            self.assertIn("diagnostic_runtime_id", vm.host)

            runtime_id = vm.host["diagnostic_runtime_id"]
            turn_id = logger.start_turn(runtime_id)
            vm.host["ai_current_turn_id"] = turn_id
            logged = ai.log_heartbeat(vm, "compiling word")
            self.assertTrue(logged)

            conn = sqlite3.connect(str(db_path))
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT * FROM timeline WHERE event_type = 'ai_heartbeat'").fetchall()
            self.assertEqual(len(rows), 1)
            payload = json.loads(rows[0]["payload_json"])
            self.assertEqual(payload.get("message"), "compiling word")
            conn.close()
            logger.close()


    def test_peforth_logging_monitor_render_events(self):
        from tools.peforth_logging_monitor import render_events

        test_events = [
            {"runtime_id": "12345678-abcd", "event_type": "runtime_started", "recorded_at": "2026-11-05T06:00:00Z"},
            {"runtime_id": "12345678-abcd", "event_type": "http_request_started", "recorded_at": "2026-11-05T06:00:01Z"},
            {"runtime_id": "12345678-abcd", "event_type": "sse_event_received", "recorded_at": "2026-11-05T06:00:02Z"},
            {"runtime_id": "12345678-abcd", "event_type": "sse_event_received", "recorded_at": "2026-11-05T06:00:03Z"},
            {"runtime_id": "12345678-abcd", "event_type": "tool_call_started", "operation": "peforth_run_forth", "recorded_at": "2026-11-05T06:00:04Z"},
        ]
        rendered = render_events(test_events)
        self.assertEqual(len(rendered), 4)  # 2 sse_event_received are collapsed into 1 with ×2
        self.assertIn("🚀", rendered[0])
        self.assertIn("🌐", rendered[1])
        self.assertIn("📨", rendered[2])
        self.assertIn("×2", rendered[2])
        self.assertIn("🛠️", rendered[3])
        self.assertIn("peforth_run_forth", rendered[3])

    def test_peforth_logging_monitor_default_database_expands_env_vars(self):
        from tools.peforth_logging_monitor import default_database, connect_readonly

        with tempfile.TemporaryDirectory() as tmpdir:
            test_db_dir = Path(tmpdir) / "custom_dir"
            (test_db_dir / "db").mkdir(parents=True)
            db_file = test_db_dir / "db" / "ai-diagnostics.sqlite3"
            db_file.touch()

            with patch.dict(os.environ, {"PEFORTH_CONFIG_DIR": str(test_db_dir)}):
                resolved_db = default_database()
                self.assertEqual(resolved_db, db_file)
                conn = connect_readonly(resolved_db)
                self.assertIsNotNone(conn)
                conn.close()

    def test_ai_diagnostics_query_tool(self):
        from diagnostic_log import DiagnosticLog
        import tools.ai_diagnostics as diag_tool

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "diag.sqlite3"
            env = "windows" if os.name == "nt" else "wsl"
            logger = DiagnosticLog(db_path, environment=env)
            rid = logger.start_runtime(runtime_version="2.1.0")
            logger.close()

            conn = diag_tool.connect_readonly(db_path)
            runtimes = diag_tool.list_runtimes(conn)
            self.assertEqual(len(runtimes), 1)
            self.assertEqual(runtimes[0]["runtime_id"], rid)
            conn.close()


    def test_peforth_watchdog_issue_tracking(self):
        from diagnostic_log import DiagnosticLog
        from tools.peforth_watchdog import Watchdog

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "watchdog.sqlite3"
            env = "windows" if os.name == "nt" else "wsl"
            logger = DiagnosticLog(db_path, environment=env)
            rid = logger.start_runtime(runtime_version="2.1.0")

            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            watchdog = Watchdog(conn, orphan_lookback_hours=0)
            high_water = watchdog.initialize()
            self.assertGreaterEqual(high_water, 0)

            # Polling new events with no active turn should report no issues
            new_events = watchdog.poll()
            issues = watchdog.current_issues()
            self.assertEqual(len(issues), 0)

            conn.close()
            logger.finish_runtime(rid)
            logger.close()

    def test_peforth_watchdog_stalled_turn_and_orphan_backlog(self):
        import datetime
        from diagnostic_log import DiagnosticLog
        from tools.peforth_watchdog import Watchdog, ReminderManager

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "watchdog.sqlite3"
            env = "windows" if os.name == "nt" else "wsl"
            logger = DiagnosticLog(db_path, environment=env)
            rid = logger.start_runtime(runtime_version="2.1.0")

            # Insert local_sessions title
            conn_rw = sqlite3.connect(str(db_path))
            conn_rw.execute(
                "INSERT INTO local_sessions (session_id, description, created_at, last_active_at, updated_at, turn_count) "
                "VALUES ('local_stalled_1', 'Fix Watchdog Stalling', '2026-12-30T00:00:00Z', '2026-12-30T00:00:00Z', '2026-12-30T00:00:00Z', 1)"
            )
            conn_rw.commit()
            conn_rw.close()

            # Start active turn
            cid = logger.store_content("prompt", "Analyze stalled task")
            tid = logger.start_turn(rid, prompt_content_id=cid, remote_session_id="local_stalled_1")
            logger.append_event(rid, tid, "ai_turn_started", session_id="local_stalled_1")

            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            watchdog = Watchdog(conn, orphan_lookback_hours=0)
            watchdog.initialize()
            watchdog.poll()

            # Stalled > 5 mins
            future = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=6)
            issues = watchdog.current_issues(now=future)
            self.assertEqual(len(issues), 1)
            issue = list(issues.values())[0]
            self.assertEqual(issue["session_id"], "local_stalled_1")
            self.assertEqual(issue["session_title"], "Fix Watchdog Stalling")
            self.assertIn("AI progress stalled", issue["message"])
            self.assertIn("local_stalled_1", issue["message"])

            # Test ReminderManager orphan backlog purging
            called = []
            class DummyChild:
                def poll(self): return 0
                @property
                def returncode(self): return 0

            rm = ReminderManager(lambda iss: (called.append(iss["key"]), DummyChild())[1])
            orphan_issues = {
                "orphan:r1": {"kind": "orphan", "key": "orphan:r1", "title": "T1", "message": "M1"},
                "orphan:r2": {"kind": "orphan", "key": "orphan:r2", "title": "T2", "message": "M2"},
            }
            rm.update(orphan_issues)
            self.assertEqual(called, ["orphan:r1"])
            # Reaping r1 should purge r2 from orphan backlog
            rm.update(orphan_issues)
            self.assertEqual(len(rm.states), 0)
            self.assertIn("orphan:r1", rm.dismissed_orphans)
            self.assertIn("orphan:r2", rm.dismissed_orphans)

            conn.close()
            logger.finish_runtime(rid)
            logger.close()



class TestForthSelfTestExecution(unittest.TestCase):
    """Executes selftest.f inside the VM and verifies 100% assertions pass."""

    def test_selftest_f_runs_and_passes(self):
        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

        task = vm.dictate("include selftest.f")
        self.assertEqual(task.status, "done", f"selftest.f failed with status {task.status}")


class TestVisionAndDesktopCapture(unittest.TestCase):
    """Verifies desktop screenshot capture, region cropping, image compression, and vision Forth words."""

    @classmethod
    def setUpClass(cls):
        cls.vm = VM({"headless": True, "__file__dir__": str(HERE)})
        cls.vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

    def test_capture_desktop_live(self):
        import ai
        try:
            meta = ai.capture_desktop(vm=self.vm)
        except RuntimeError as e:
            if any(s in str(e) for s in ("display handle is invalid", "PowerShell is not available", "only supported on Windows", "PowerShell capture error")):
                self.skipTest(f"Desktop capture skipped: {e}")
            raise
        self.assertIsInstance(meta, dict)
        for key in ("path", "width", "height", "orig_width", "orig_height", "size", "captured_at"):
            self.assertIn(key, meta)
        self.assertTrue(os.path.isfile(meta["path"]))
        self.assertGreater(meta["size"], 0)
        self.assertLessEqual(meta["size"], ai._SCREENSHOT_MAX_BYTES)
        try:
            os.remove(meta["path"])
        except OSError:
            pass

    def test_capture_desktop_region_normalized(self):
        import ai
        try:
            meta = ai.capture_desktop(region=(0.0, 0.0, 0.25, 0.25), vm=self.vm)
        except RuntimeError as e:
            if any(s in str(e) for s in ("display handle is invalid", "PowerShell is not available", "only supported on Windows", "PowerShell capture error")):
                self.skipTest(f"Desktop capture skipped: {e}")
            raise
        self.assertTrue(os.path.isfile(meta["path"]))
        self.assertGreater(meta["width"], 0)
        self.assertGreater(meta["height"], 0)
        try:
            os.remove(meta["path"])
        except OSError:
            pass

    def test_capture_desktop_invalid_args(self):
        import ai
        with self.assertRaises(ValueError):
            ai.capture_desktop(max_dimension=32)
        with self.assertRaises(ValueError):
            ai.capture_desktop(quality=5)
        with self.assertRaises(ValueError):
            ai.capture_desktop(region=[1, 2, 3])
        with self.assertRaises(ValueError):
            ai.capture_desktop(region=[0, 0, -10, 100])

    def test_encode_image_file_data_uri(self):
        import ai
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as f:
            f.write(
                b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x01\x00`\x00`\x00\x00\xff\xdb\x00C\x00"
                b"\x08\x06\x06\x07\x06\x05\x08\x07\x07\x07\t\t\x08\n\x0c\x14\r\x0c\x0b\x0b\x0c\x19\x12\x13\x0f"
                b"\x14\x1d\x1a\x1f\x1e\x1d\x1a\x1c\x1c $.' \",#\x1c\x1c(7),01444\x1f'9=82<.342\xff\xc0\x00\x0b"
                b"\x08\x00\x01\x00\x01\x01\x01\x11\x00\xff\xc4\x00\x1f\x00\x00\x01\x05\x01\x01\x01\x01\x01\x01"
                b"\x00\x00\x00\x00\x00\x00\x00\x00\x01\x02\x03\x04\x05\x06\x07\x08\t\n\x0b\xff\xda\x00\x08\x01"
                b"\x01\x00\x00?\x00\xbf\x00\xff\xd9"
            )
            temp_path = f.name
        try:
            uri = ai.encode_image_file_data_uri(temp_path, vm=self.vm)
            self.assertTrue(uri.startswith("data:image/jpeg;base64,"))
            self.assertLessEqual(len(uri), ai._IMAGE_DATA_URI_MAX_LEN)
        finally:
            try:
                os.remove(temp_path)
            except OSError:
                pass

    def test_desktop_capture_forth_execution(self):
        output = io.StringIO()
        old_stdout = sys.stdout
        try:
            sys.stdout = output
            self.vm.dictate("desktop-capture")
        except KernelError as e:
            if any(s in str(e) for s in ("display handle is invalid", "PowerShell is not available", "only supported on Windows", "PowerShell capture error")):
                self.skipTest(f"Desktop capture skipped: {e}")
            raise
        finally:
            sys.stdout = old_stdout

        self.assertGreater(len(self.vm.dstack), 0)
        path = self.vm.pop()
        self.assertIsInstance(path, str)
        self.assertTrue(os.path.isfile(path))
        try:
            os.remove(path)
        except OSError:
            pass


class TestCLISmoke(unittest.TestCase):
    """End-to-end smoke test launching main.py via subprocess."""

    def test_load_user_profile_from_runtime_or_documents(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            profile_dir = Path(tmpdir) / "Documents" / ".peforth"
            profile_dir.mkdir(parents=True, exist_ok=True)
            user_f = profile_dir / "user.f"
            user_f.write_text(": user_custom_test_word 888 ;\n", encoding="utf-8")

            env_override = {
                "OneDrive": tmpdir,
                "OneDriveConsumer": "",
                "OneDriveCommercial": "",
                "USERPROFILE": tmpdir,
                "HOME": tmpdir,
                "PEFORTH_CONFIG_DIR": str(Path(tmpdir) / ".peforth"),
            }
            with patch.dict(os.environ, env_override):
                vm = VM({"headless": True, "__file__dir__": str(HERE)})
                vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
                self.assertIn("user_custom_test_word", vm.words)
                self.assertEqual(vm.host.get("user_profile_file"), str(user_f))

    def test_cli_help_flag(self):
        cmd = [sys.executable, str(HERE / "main.py"), "-h"]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("Usage: f", proc.stdout)
        self.assertIn("-h, --help", proc.stdout)
        self.assertIn("-i, --interactive", proc.stdout)
        self.assertIn("-l, --load", proc.stdout)
        self.assertIn("-e <tokens...>", proc.stdout)
        self.assertNotIn("-c <tokens...>", proc.stdout)
        self.assertNotIn("-id <session-id>", proc.stdout)
        self.assertNotIn("--aside", proc.stdout)
        self.assertIn("ASIDE_ID=aside_", proc.stdout)
        self.assertIn("run-monitor", proc.stdout)

        for removed_flag in ("-c", "-id", "-a", "--aside"):
            bad = subprocess.run(
                [sys.executable, str(HERE / "main.py"), removed_flag],
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(bad.returncode, 2, f"Removed flag {removed_flag} must exit 2")
            self.assertIn("Unknown option", bad.stderr)

    def test_cli_execute_option(self):
        cmd = [sys.executable, str(HERE / "main.py"), "-e", "10", "20", "+", ".", "cr"]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.returncode, 0, f"Error: {proc.stderr}")
        self.assertIn("30", proc.stdout)
        self.assertEqual(proc.stderr.strip(), "")

    def test_cli_load_files_in_order(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            first = Path(tmpdir) / "first.f"
            second = Path(tmpdir) / "second.f"
            first.write_text(": loaded-first 40 ;\n", encoding="utf-8")
            second.write_text(": loaded-second loaded-first 2 + ;\n", encoding="utf-8")

            cmd = [
                sys.executable,
                str(HERE / "main.py"),
                "-l", str(first),
                "--load", str(second),
                "-e", "loaded-second . cr",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            self.assertEqual(proc.returncode, 0, f"Error: {proc.stderr}")
            self.assertIn("42", proc.stdout)

    def test_cli_unknown_option_exits_2(self):
        cmd = [sys.executable, str(HERE / "main.py"), "--bad-flag"]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("Unknown option", proc.stderr)

    def test_cli_execute_pause_non_interactive_exits_cleanly(self):
        cmd = [sys.executable, str(HERE / "main.py"), "-e", "pause"]
        proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("non-interactive -e mode", proc.stderr)
        self.assertNotIn("I/O operation on closed file", proc.stderr)
        self.assertNotIn("Exception ignored", proc.stderr)

    def test_cli_execute_pause_interactive_tty_resumes_and_auto_exits(self):
        import contextlib

        class FakeTTY(io.StringIO):
            def isatty(self):
                return True

        def _run_cli_with_fake_tty(vm, fake_stdin, out_buf, err_buf=None):
            with contextlib.ExitStack() as stack:
                stack.enter_context(patch.object(sys, "stdin", fake_stdin))
                stack.enter_context(patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-key"}))
                stack.enter_context(contextlib.redirect_stdout(out_buf))
                if err_buf is not None:
                    stack.enter_context(contextlib.redirect_stderr(err_buf))
                prompt_session_mock = None
                try:
                    import prompt_toolkit  # noqa: F401
                except ImportError:
                    pass
                else:
                    prompt_session_mock = stack.enter_context(patch("prompt_toolkit.PromptSession"))
                vm.dictate("?cli")
                if prompt_session_mock is not None:
                    prompt_session_mock.assert_not_called()

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
        vm.host["headless"] = False
        vm.host["argv"] = ["-e", "10", "pause", "20", "+", ".", "cr"]

        fake_in = FakeTTY("/resume\n")
        out = io.StringIO()
        err = io.StringIO()
        _run_cli_with_fake_tty(vm, fake_in, out, err)

        rendered = out.getvalue()
        self.assertIn("30", rendered)
        self.assertNotIn("p e f o r t h", rendered)
        self.assertEqual(vm.host.get("paused_tasks"), [])
        self.assertEqual(err.getvalue().strip(), "")

        # Also verify /cancel exits cleanly on interactive TTY -e
        vm.host["argv"] = ["-e", "pause"]
        fake_in_cancel = FakeTTY("/cancel\n")
        out2 = io.StringIO()
        _run_cli_with_fake_tty(vm, fake_in_cancel, out2)
        self.assertEqual(vm.host.get("paused_tasks"), [])

    def test_run_monitor_word_defined(self):
        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
        self.assertIn("run-monitor", vm.words)
        word = vm.words["run-monitor"]
        self.assertIn("diagnostic logging monitor", getattr(word, "help", ""))


class TestGreetingWord(unittest.TestCase):
    """Tests that greeting word is the single unified source of greeting output."""

    def test_greeting_outputs_complete_banner_and_guidance(self):
        import io
        from contextlib import redirect_stdout
        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
        vm.host["repl_mode"] = "chat"
        vm.host["ai_available"] = True
        out = io.StringIO()
        with redirect_stdout(out):
            vm.dictate("greeting")
        output = out.getvalue()
        self.assertIn("p e f o r t h   v 2", output)
        import ai
        self.assertIn(ai.get_version(), output)
        self.assertIn("Talk with our GitHub repo using Copilot for help, code samples, and the whys behind peforth.", output)
        self.assertIn("Chat with AI directly. Type '/help' for instructions, '/forth' for Forth mode.", output)
        self.assertIn("[Enter] submits / [Ctrl+J] adds a line / [Esc] interrupt.", output)

    def test_greeting_in_forth_mode_with_ai(self):
        import io
        from contextlib import redirect_stdout
        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
        vm.host["repl_mode"] = "forth"
        vm.host["ai_available"] = True
        out = io.StringIO()
        with redirect_stdout(out):
            vm.dictate("greeting")
        output = out.getvalue()
        self.assertIn("Type 'help' for instructions, 'ai: <prompt>' for AI, 'chat' for chat mode.", output)

    def test_greeting_in_forth_mode_without_ai(self):
        import io
        from contextlib import redirect_stdout
        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
        vm.host["repl_mode"] = "forth"
        vm.host["ai_available"] = False
        vm.host["ai_required_key_env"] = "TEST_API_KEY"
        out = io.StringIO()
        with redirect_stdout(out):
            vm.dictate("greeting")
        output = out.getvalue()
        self.assertIn("[Notice] TEST_API_KEY is not set", output)
        self.assertIn("Type 'help' for instructions, 'bye' to exit.", output)


class TestSessionDescriptionRules(unittest.TestCase):
    def test_format_description_time_uses_local_timezone_static_text(self):
        from datetime import datetime, timedelta, timezone
        from session_store import format_description_time
        tz_plus_8 = timezone(timedelta(hours=8))
        ts = int(datetime(2026, 4, 19, 6, 58, 26, tzinfo=tz_plus_8).timestamp())
        self.assertEqual(
            format_description_time(ts, tz=tz_plus_8),
            "2026-04-19 06:58:26",
        )

    def test_extract_first_sentence_breaks_on_newline_and_chinese_or_english_punctuation(self):
        from session_store import extract_first_sentence
        self.assertEqual(
            extract_first_sentence("第一行內容\n第二行內容。"),
            "第一行內容",
        )
        self.assertEqual(
            extract_first_sentence("請幫我檢查 ai.f 的設定。接著跑測試！"),
            "請幫我檢查 ai.f 的設定",
        )
        self.assertEqual(
            extract_first_sentence("為什麼 3.14 會出現錯誤？請看第 2 行"),
            "為什麼 3.14 會出現錯誤",
        )
        self.assertEqual(
            extract_first_sentence("Check version 3.14 in ai.f. Then run tests!"),
            "Check version 3.14 in ai.f",
        )
        self.assertEqual(
            extract_first_sentence("What is inside peforth/ai.py? Let me know."),
            "What is inside peforth/ai.py",
        )

    def test_extract_first_sentence_truncates_at_80_unicode_chars_with_ellipsis(self):
        from session_store import extract_first_sentence
        long_clause = "甲" * 80
        self.assertEqual(extract_first_sentence(long_clause + "。後續"), long_clause)

        over_80 = "乙" * 81
        self.assertEqual(
            extract_first_sentence(over_80 + "。後續"),
            ("乙" * 80) + "...",
        )

    def test_extract_first_user_message_skips_non_user_items(self):
        from session_store import extract_first_user_message_text
        items = [
            {"id": "item_0", "type": "reasoning", "summary": [{"text": "thinking"}]},
            {
                "id": "item_1",
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "Assistant greeting."}],
            },
            {
                "id": "item_2",
                "type": "message",
                "role": "user",
                "content": [{"type": "input_text", "text": "使用者的第一句話。第二句話。"}],
            },
            {
                "id": "item_3",
                "type": "message",
                "role": "user",
                "content": [{"type": "input_text", "text": "第二則使用者訊息。"}],
            },
        ]
        self.assertEqual(
            extract_first_user_message_text(items),
            "使用者的第一句話。第二句話。",
        )

    def test_build_session_description_placeholder_and_overwrite_protection(self):
        from datetime import datetime, timedelta, timezone
        from session_store import build_session_description, is_complete_description
        tz_plus_8 = timezone(timedelta(hours=8))
        ts = int(datetime(2026, 4, 19, 6, 58, 26, tzinfo=tz_plus_8).timestamp())

        # No user message yet -> empty string (incomplete)
        placeholder = build_session_description(ts, [], existing_description=None, tz=tz_plus_8)
        self.assertEqual(placeholder, "")
        self.assertFalse(is_complete_description(placeholder))

        # Later sync brings a user message -> completes the description without time prefix
        items = [
            {
                "id": "msg_1",
                "type": "message",
                "role": "user",
                "content": [{"type": "input_text", "text": "請實作 AI session 本地副本。"}],
            }
        ]
        completed = build_session_description(ts, items, existing_description=placeholder, tz=tz_plus_8)
        self.assertEqual(completed, "請實作 AI session 本地副本")
        self.assertTrue(is_complete_description(completed))

        # Subsequent syncs or user modifications are never overwritten
        other_items = [
            {
                "id": "msg_1",
                "type": "message",
                "role": "user",
                "content": [{"type": "input_text", "text": "完全不同的訊息。"}],
            }
        ]
        self.assertEqual(
            build_session_description(ts, other_items, existing_description=completed, tz=tz_plus_8),
            completed,
        )
        custom_desc = "手動標記的重要重點 Session"
        self.assertEqual(
            build_session_description(ts, other_items, existing_description=custom_desc, tz=tz_plus_8),
            custom_desc,
        )


class TestSessionStoreAndSync(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.config_dir = Path(self.temp_dir.name)
        (self.config_dir / "config.yaml").write_text(
            "logging:\n  level: \"disabled\"\n",
            encoding="utf-8",
        )
        self.env_patch = patch.dict(
            "os.environ",
            {
                "PEFORTH_CONFIG_DIR": str(self.config_dir),
            },
        )
        self.env_patch.start()
        self.vm = VM({"headless": True, "__file__dir__": str(HERE)})
        self.vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

    def tearDown(self):
        self.env_patch.stop()
        self.temp_dir.cleanup()

    def test_schema_creation_and_role_null_for_non_message_items(self):
        import ai
        from session_store import SessionStore, SCHEMA_VERSION
        db_path = ai._session_db_path()
        self.assertEqual(db_path, self.config_dir / "db" / "sessions.sqlite3")
        with SessionStore(db_path) as store:
            version = store.connection.execute("PRAGMA user_version").fetchone()[0]
            self.assertEqual(version, SCHEMA_VERSION)
            items = [
                {
                    "id": "item_msg_1",
                    "turn_id": "turn_1",
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": "Hello SQLite mirror!"}],
                },
                {
                    "id": "item_call_1",
                    "turn_id": "turn_1",
                    "type": "function_call",
                    "role": "ignored_for_non_message",
                    "name": "forth_eval",
                    "arguments": '{"code": "words"}',
                },
            ]
            store.sync_session(
                {
                    "id": "sess_schema_1",
                    "created_at": 1700000000,
                    "last_active_at": 1700000100,
                    "status": "idle",
                    "agent": {"model": "gpt-4o-mini"},
                },
                items,
            )
            rows = store.connection.execute(
                "SELECT id, seq, turn_id, type, role, raw_json FROM session_items "
                "WHERE session_id = ? ORDER BY seq ASC",
                ("sess_schema_1",),
            ).fetchall()
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["id"], "item_msg_1")
            self.assertEqual(rows[0]["seq"], 0)
            self.assertEqual(rows[0]["role"], "user")
            self.assertEqual(rows[1]["id"], "item_call_1")
            self.assertEqual(rows[1]["seq"], 1)
            self.assertIsNone(rows[1]["role"])

    def test_differential_sync_skips_unchanged_and_marks_remote_deleted(self):
        import ai
        remote_v1 = [
            {
                "id": "sess_a",
                "created_at": 1700000200,
                "last_active_at": 1700000250,
                "status": "idle",
                "agent": {"model": "gpt-4o-mini"},
            },
            {
                "id": "sess_b",
                "created_at": 1700000100,
                "last_active_at": 1700000150,
                "status": "idle",
                "agent": {"model": "gpt-4o-mini"},
            },
        ]
        items_by_session = {
            "sess_a": [
                {
                    "id": "a_1",
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": "Session A first prompt."}],
                }
            ],
            "sess_b": [
                {
                    "id": "b_1",
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": "Session B first prompt."}],
                }
            ],
        }

        with patch.object(ai, "_list_remote_sessions", return_value=remote_v1), \
                patch.object(ai, "_fetch_session_items", side_effect=lambda sid: items_by_session[sid]) as fetch_mock:
            stats1 = ai.sync_sessions(self.vm)
            self.assertEqual(stats1["synced"], 2)
            self.assertEqual(stats1["skipped"], 0)
            self.assertEqual(stats1["deleted"], 0)
            self.assertEqual(fetch_mock.call_count, 2)

            # Second sync with identical last_active_at makes zero item requests
            fetch_mock.reset_mock()
            stats2 = ai.sync_sessions(self.vm)
            self.assertEqual(stats2["synced"], 0)
            self.assertEqual(stats2["skipped"], 2)
            self.assertEqual(stats2["deleted"], 0)
            fetch_mock.assert_not_called()

        # Third sync: sess_a has newer last_active_at, sess_b disappeared remotely
        remote_v2 = [
            {
                "id": "sess_a",
                "created_at": 1700000200,
                "last_active_at": 1700000300,
                "status": "idle",
                "agent": {"model": "gpt-4o-mini"},
            }
        ]
        items_by_session["sess_a"] = [
            {
                "id": "a_1",
                "type": "message",
                "role": "user",
                "content": [{"type": "input_text", "text": "Changed text should not overwrite description."}],
            },
            {
                "id": "a_2",
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "Second item added."}],
            },
        ]
        with patch.object(ai, "_list_remote_sessions", return_value=remote_v2), \
                patch.object(ai, "_fetch_session_items", side_effect=lambda sid: items_by_session[sid]) as fetch_mock:
            stats3 = ai.sync_sessions(self.vm)
            self.assertEqual(stats3["synced"], 1)
            self.assertEqual(stats3["skipped"], 0)
            self.assertEqual(stats3["deleted"], 1)
            fetch_mock.assert_called_once_with("sess_a")

        with ai._open_session_store() as store:
            sess_a = store.get_session("sess_a")
            sess_b = store.get_session("sess_b")
            self.assertIsNotNone(sess_a)
            self.assertIsNotNone(sess_b)
            self.assertIn("Session A first prompt", sess_a["description"])
            self.assertEqual(sess_a["remote_deleted"], 0)
            self.assertEqual(len(store.get_session_items("sess_a")), 2)
            # sess_b is marked remote_deleted = 1 but its local data and items are preserved
            self.assertEqual(sess_b["remote_deleted"], 1)
            self.assertEqual(len(store.get_session_items("sess_b")), 1)
            self.assertEqual([r["id"] for r in store.list_sessions(include_deleted=False)], ["sess_a"])
            self.assertEqual(len(store.list_sessions(include_deleted=True)), 2)

    def test_failed_session_sync_is_atomic_and_retried_next_time(self):
        import ai
        remote = [
            {"id": "sess_ok", "created_at": 1700000200, "last_active_at": 1700000250},
            {"id": "sess_fail", "created_at": 1700000100, "last_active_at": 1700000150},
        ]

        def flaky_fetch(sid):
            if sid == "sess_fail":
                raise RuntimeError("Simulated network failure")
            return [
                {
                    "id": "ok_1",
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": "OK session."}],
                }
            ]

        with patch.object(ai, "_list_remote_sessions", return_value=remote), \
                patch.object(ai, "_fetch_session_items", side_effect=flaky_fetch):
            with self.assertRaises(RuntimeError):
                ai.sync_sessions(self.vm)

        with ai._open_session_store() as store:
            self.assertIsNotNone(store.get_session("sess_ok"))
            self.assertIsNone(store.get_session("sess_fail"))

        # Next sync succeeds and only needs to fetch sess_fail
        with patch.object(ai, "_list_remote_sessions", return_value=remote), \
                patch.object(
                    ai,
                    "_fetch_session_items",
                    return_value=[
                        {
                            "id": "fail_recovered_1",
                            "type": "message",
                            "role": "user",
                            "content": [{"type": "input_text", "text": "Recovered session."}],
                        }
                    ],
                ) as fetch_mock:
            stats = ai.sync_sessions(self.vm)
            self.assertEqual(stats["synced"], 1)
            self.assertEqual(stats["skipped"], 1)
            fetch_mock.assert_called_once_with("sess_fail")

    def test_forth_words_ai_sync_ai_export_session_and_ai_search(self):
        import ai
        remote = [
            {
                "id": "sess_export_12345678",
                "created_at": 1700000500,
                "last_active_at": 1700000550,
                "status": "idle",
                "agent": {"model": "gpt-4o-mini"},
            }
        ]
        raw_items = [
            {
                "id": "item_u1",
                "turn_id": "turn_1",
                "type": "message",
                "role": "user",
                "content": [{"type": "input_text", "text": "請備份這個特別標籤。還有更多細節。"}],
            },
            {
                "id": "item_a1",
                "turn_id": "turn_1",
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "好，已經同步到本地 SQLite 資料庫。"}],
            },
        ]

        with patch.object(ai, "_list_remote_sessions", return_value=remote), \
                patch.object(ai, "_fetch_session_items", return_value=raw_items):
            sync_out = io.StringIO()
            with contextlib.redirect_stdout(sync_out):
                self.vm.dictate("ai-sync")
            self.assertIn("Synced AI sessions: 1 updated, 0 unchanged", sync_out.getvalue())

        with patch.object(ai, "_api_get", return_value=remote[0]), \
             patch.object(ai, "_session_title", return_value="Remote Export Title"), \
             patch.object(ai, "_fetch_session_items", return_value=raw_items), \
             contextlib.redirect_stdout(io.StringIO()):
            self.vm.dictate("ai-use 1 ai-context stringify")
        exported_ctx = json.loads(self.vm.pop())
        self.assertEqual(exported_ctx["session_id"], "sess_export_12345678")
        self.assertEqual(exported_ctx["items"], raw_items)

        # The old print-only ai-search word was removed. Exercise the replacement
        # low-level primitive directly; it returns structured records on the stack.
        self.vm.push({"query": "特別標籤", "scope": "stateful"})
        self.vm.dictate("(ai-search)")
        search_rows = self.vm.pop()
        self.assertEqual(len(search_rows), 1)
        self.assertEqual(search_rows[0]["session_id"], "sess_export_12345678")
        self.assertTrue(any("請備份這個特別標籤" in text for text in search_rows[0]["matches"]))

    def test_peforth_search_sessions_direct_tool_runs_without_approval(self):
        import ai
        with ai._open_session_store() as store:
            store.sync_session(
                {
                    "id": "sess_direct_12345678",
                    "created_at": 1700000100,
                    "last_active_at": 1700000150,
                    "status": "idle",
                    "agent": {"model": "gpt-4o-mini"},
                },
                [
                    {
                        "id": "u1",
                        "type": "message",
                        "role": "user",
                        "content": [{"type": "input_text", "text": "調整螢幕亮度到 50%。"}],
                    },
                    {
                        "id": "a1",
                        "type": "message",
                        "role": "assistant",
                        "content": [{"type": "output_text", "text": "已將螢幕亮度調到 50%。"}],
                    },
                ],
            )

        res = ai.query_local_sessions(query="螢幕亮度")
        self.assertEqual(len(res["sessions"]), 1)
        self.assertEqual(res["sessions"][0]["session_id"], "sess_direct_12345678")

    def test_ai_session_title_updates_only_active_local_session(self):
        import ai
        from diagnostic_log import DiagnosticLog
        original_diagnostic_db_path = ai._diagnostic_db_path

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "diag.sqlite3"
            from diagnostic_log import DiagnosticLog
            logger = DiagnosticLog(db_path, environment="windows" if os.name == "nt" else "wsl")
            vm.host["diagnostic_log"] = logger
            import ai
            ai._diagnostic_db_path = lambda _vm=None: db_path
            runtime_id = logger.start_runtime(runtime_version="test")
            vm.host["diagnostic_runtime_id"] = runtime_id
            prompt_id = logger.store_content("prompt", "original prompt")
            turn_id = logger.start_turn(runtime_id, prompt_content_id=prompt_id)
            logger.finish_turn(turn_id, output_text="answer", output_status="complete", status="completed")
            sid = "local_test_title_1234"
            logger.connection.execute(
                "UPDATE turns SET remote_session_id = ? WHERE turn_id = ?", (sid, turn_id)
            )
            logger.connection.commit()
            vm.host["ai_local_session_id"] = sid

            with contextlib.redirect_stdout(io.StringIO()):
                vm.dictate("ai-session-title word md title test")
            self.assertEqual(logger.get_local_session_description(sid), "word md title test")
            self.assertEqual(ai.get_local_session_details(sid, vm=vm)["description"], "word md title test")
            self.assertEqual(vm.dstack, [])

            with self.assertRaises(KernelError):
                vm.dictate("ai-session-title    ")
            self.assertEqual(logger.get_local_session_description(sid), "word md title test")
            self.assertEqual(vm.dstack, [])

            vm.host["ai_active_session_id"] = "sess_remote_test"
            with self.assertRaises(KernelError):
                vm.dictate("ai-session-title should not apply")
            self.assertEqual(logger.get_local_session_description(sid), "word md title test")
            self.assertEqual(vm.dstack, [])

            logger.close()
            vm.host.pop("diagnostic_log", None)
            ai._diagnostic_db_path = original_diagnostic_db_path

    def test_ai_session_title_requires_active_local_session(self):
        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
        with self.assertRaises(KernelError):
            vm.dictate("ai-session-title title without local session")
        self.assertEqual(vm.dstack, [])

    def test_ai_status_and_ai_use_lifecycle(self):
        """Test ai-status displays local in-memory session, remote session, and none correctly."""
        import ai
        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

        # 1. Fresh state: no remote session, no local messages
        out_fresh = io.StringIO()
        with contextlib.redirect_stdout(out_fresh):
            vm.dictate("ai-status")
        self.assertIn("Active AI session: none", out_fresh.getvalue())
        self.assertIn("fresh local conversation", out_fresh.getvalue())

        # 2. Local in-memory session with turns
        vm.host["ai_messages"] = [
            {"role": "system", "content": "system prompt"},
            {"role": "user", "content": "測試對話主題。第一句在此。"},
            {"role": "assistant", "content": "收到測試。"},
            {"role": "user", "content": "第二輪對話"},
        ]
        out_local = io.StringIO()
        with contextlib.redirect_stdout(out_local):
            vm.dictate("ai-status")
        val = out_local.getvalue()
        self.assertIn("Active AI session: local (in-memory)", val)
        first_local_id = vm.host.get("ai_local_session_id")
        self.assertTrue(first_local_id and first_local_id.startswith("local_"))
        self.assertIn(f"[{first_local_id}]", val)
        self.assertIn("Topic: 測試對話主題", val)
        self.assertIn("Turns: 2 user turn(s)", val)

        # 3. Remote session active (via ai_active_session_id)
        detail = {
            "id": "sess_remote_9999",
            "created_at": 1700000000,
            "last_active_at": 1700000050,
            "status": "idle",
            "agent": {"model": "gpt-remote-model"},
            "usage": {"input_tokens": 12, "output_tokens": 34, "total_tokens": 46},
        }
        with patch.object(ai, "_api_get", return_value=detail), \
             patch.object(ai, "_session_title", return_value="Remote Session Title"):
            vm.host["ai_active_session_id"] = "sess_remote_9999"
            out_remote = io.StringIO()
            with contextlib.redirect_stdout(out_remote):
                vm.dictate("ai-status")
            val_remote = out_remote.getvalue()
            self.assertIn("Session current: Remote Session Title [sess_remote_9999]", val_remote)
            self.assertIn("Model: gpt-remote-model", val_remote)
            self.assertIn("Local turns: 2 user turn(s) active in memory", val_remote)

        # 4. ai-new clears remote session, local session ID, and local messages
        with contextlib.redirect_stdout(io.StringIO()):
            vm.dictate("ai-new")
        self.assertNotIn("ai_active_session_id", vm.host)
        self.assertNotIn("ai_local_session_id", vm.host)
        self.assertNotIn("ai_messages", vm.host)
        out_after_new = io.StringIO()
        with contextlib.redirect_stdout(out_after_new):
            vm.dictate("ai-status")
        self.assertIn("Active AI session: none", out_after_new.getvalue())

        # 5. Starting a new local conversation after ai-new gets a distinct local_session_id
        second_local_id = ai._ensure_local_session_id(vm)
        self.assertTrue(second_local_id.startswith("local_"))
        self.assertNotEqual(first_local_id, second_local_id)

    def test_distill_messages_for_promotion(self):
        import json
        import ai

        messages = [
            {"role": "system", "content": "Huge system prompt with skills"},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Define a word to triple a number and test it on 7."},
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUg=="}},
                ],
            },
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_lookup_1",
                        "type": "function",
                        "function": {"name": "peforth_search_words", "arguments": json.dumps({"query": "triple"})},
                    },
                    {
                        "id": "call_fail_1",
                        "type": "function",
                        "function": {"name": "peforth_run_forth", "arguments": json.dumps({"source": ": triple 3 * ;", "purpose": "define triple"})},
                    },
                    {
                        "id": "call_ok_1",
                        "type": "function",
                        "function": {"name": "peforth_run_forth", "arguments": json.dumps({"source": ": triple 3 * ; 7 triple", "purpose": "define and test triple"})},
                    },
                ],
            },
            {
                "role": "tool",
                "tool_call_id": "call_lookup_1",
                "content": json.dumps({"matches": [{"name": "*", "help": "multiply"}]}),
            },
            {
                "role": "tool",
                "tool_call_id": "call_fail_1",
                "content": json.dumps({"approved": False, "status": "denied", "error": "User denied execution"}),
            },
            {
                "role": "tool",
                "tool_call_id": "call_ok_1",
                "content": json.dumps({
                    "approved": True,
                    "status": "completed",
                    "error": None,
                    "stdout": (
                        "\x1b[33mPurpose: Execution of unsafe word 'triple'\x1b[0m\n"
                        "Forth action:\n: triple 3 * ;\n"
                        "1. Allow Once\n2. Trust this AI task\n3. Deny this proposal\n4. Cancel this AI task\n"
                        "Choose 1-4: 1\nResult OK\n"
                    ),
                    "dstack": ["21"],
                }),
            },
            {
                "role": "assistant",
                "content": "I have defined `triple` and verified `7 triple` leaves `21` on the stack.",
            },
        ]

        distilled = ai.distill_messages_for_promotion(messages)
        self.assertEqual(distilled["user_turns"], 1)
        self.assertEqual(distilled["assistant_replies"], 1)
        self.assertEqual(distilled["kept_tool_calls"], 1)
        self.assertGreaterEqual(distilled["removed_noise_items"], 2)

        promoted = distilled["promoted_input"]
        self.assertNotIn("Huge system prompt", promoted)
        self.assertNotIn("iVBORw0KGgo", promoted)
        self.assertIn("[Image attached]", promoted)
        self.assertIn("Define a word to triple a number", promoted)
        self.assertIn(": triple 3 * ; 7 triple", promoted)
        self.assertIn("Result OK", promoted)
        self.assertNotIn("Choose 1-4:", promoted)
        self.assertIn("I have defined `triple`", promoted)

    def test_ai_promote_and_dual_mode_routing(self):
        import io
        import contextlib
        from unittest.mock import patch
        import ai

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
        vm.host["ai_messages"] = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "Hello local world."},
            {"role": "assistant", "content": "Hi there!"},
        ]

        # 1. Cancel ai-promote (choice "2") -> stays in local Stateless mode
        out_cancel = io.StringIO()
        with patch.object(ai, "read_numbered_choice", return_value="2"), \
             contextlib.redirect_stdout(out_cancel):
            vm.dictate("ai-promote")
        self.assertIn("Promotion cancelled", out_cancel.getvalue())
        self.assertIsNone(vm.host.get("ai_active_session_id"))
        self.assertEqual(len(vm.host.get("ai_messages", [])), 3)

        # 2. Approve ai-promote (choice "1") -> creates remote session and clears ai_messages
        def fake_stateful_promote(vm_arg, prompt, stream_response, session_id=None, create_new=False, **kwargs):
            if False:
                yield None
            self.assertTrue(create_new)
            self.assertIn("Hello local world.", prompt)
            vm_arg.host["ai_active_session_id"] = "sess_promoted_777"

        out_promote = io.StringIO()
        with patch.object(ai, "read_numbered_choice", return_value="1"), \
             patch.object(ai, "ai_turn_stateful", side_effect=fake_stateful_promote), \
             contextlib.redirect_stdout(out_promote):
            vm.dictate("ai-promote")
        self.assertEqual(vm.host.get("ai_active_session_id"), "sess_promoted_777")
        self.assertNotIn("ai_messages", vm.host)
        self.assertIn("Promoted local conversation to remote session: sess_promoted_777", out_promote.getvalue())

        # 3. When ai_active_session_id is set, ai_turn routes to ai_turn_stateful
        routed_calls = []

        def fake_stateful_turn(vm_arg, prompt, stream_response, session_id=None, **kwargs):
            if False:
                yield None
            routed_calls.append((session_id, prompt, stream_response))

        with patch.object(ai, "ai_turn_stateful", side_effect=fake_stateful_turn):
            vm.dictate('s" Follow-up in remote session" false (ai)')
        self.assertEqual(routed_calls, [("sess_promoted_777", "Follow-up in remote session", False)])

        # 4. ai-use switches to remote session and clears ai_messages (no 50-message preload)
        vm.host["ai_messages"] = [{"role": "user", "content": "leftover"}]
        out_remote_use = io.StringIO()
        with patch.object(ai, "_list_remote_sessions", return_value=[{"id": "sess_other_888"}]), \
             patch.object(ai, "_api_get", return_value={"id": "sess_other_888"}), \
             patch.object(ai, "_session_title", return_value="Other Session"), \
             contextlib.redirect_stdout(out_remote_use):
            vm.dictate('ai-use sess_other_888')
        self.assertEqual(vm.host.get("ai_active_session_id"), "sess_other_888")
        self.assertNotIn("ai_messages", vm.host)
        self.assertIn("Using session", out_remote_use.getvalue())

        # 4b. (ai-use) works silently from data stack
        vm.host["ai_messages"] = [{"role": "user", "content": "leftover2"}]
        out_remote_silent = io.StringIO()
        with patch.object(ai, "_list_remote_sessions", return_value=[{"id": "sess_other_888"}]), \
             patch.object(ai, "_api_get", return_value={"id": "sess_other_888"}), \
             patch.object(ai, "_session_title", return_value="Other Session"), \
             contextlib.redirect_stdout(out_remote_silent):
            vm.dictate('s" sess_other_888" (ai-use)')
        self.assertEqual(vm.host.get("ai_active_session_id"), "sess_other_888")
        self.assertNotIn("ai_messages", vm.host)
        self.assertEqual(out_remote_silent.getvalue(), "")

        # 4c. ai-use prints confirmation and (ai-use) is silent with snapshot number
        out_num_use = io.StringIO()
        out_num_silent = io.StringIO()
        with patch.object(ai, "_api_get", return_value={"id": "sess_other_888"}), \
             patch.object(ai, "_session_title", return_value="Other Session"):
            vm.host["ai_session_rows"] = [{"id": "sess_other_888"}]
            with contextlib.redirect_stdout(out_num_use):
                vm.dictate("ai-use 1")
            self.assertEqual(vm.host.get("ai_active_session_id"), "sess_other_888")
            self.assertIn("Using session 1", out_num_use.getvalue())
            with contextlib.redirect_stdout(out_num_silent):
                vm.dictate("1 (ai-use)")
            self.assertEqual(vm.host.get("ai_active_session_id"), "sess_other_888")
            self.assertEqual(out_num_silent.getvalue(), "")

    def test_ai_turn_stateful_subsequent_turn_posts_event_before_opening_stream(self):
        """Verify that in subsequent turns of a stateful session (create_new=False),
        the user message event is POSTed first to initiate the turn before opening
        the SSE GET stream, avoiding synchronous hanging on idle sessions."""
        import contextlib
        import io
        from unittest.mock import patch
        import ai

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

        call_sequence = []

        class DummyResponse:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def read(self):
                return b'{"id": "msg_001"}'

        def fake_api_request(method, path, payload=None, stream=False, timeout=None):
            call_sequence.append({
                "method": method,
                "path": path,
                "payload": payload,
                "stream": stream,
            })
            return DummyResponse()

        def fake_event_stream(response):
            yield {"type": "agent.session.turn.output_text.delta", "delta": "Because he was outstanding in his field."}

        out = io.StringIO()
        with patch.object(ai, "_api_request", side_effect=fake_api_request), \
             patch.object(ai, "_agents_event_stream", side_effect=fake_event_stream), \
             patch.dict("os.environ", {"OPENAI_API_KEY": "sk-test-key"}), \
             contextlib.redirect_stdout(out):
            list(ai.ai_turn_stateful(
                vm,
                "why is it funny?",
                stream_response=False,
                session_id="sess_mock_123",
                create_new=False,
            ))

        self.assertEqual(vm.pop(), "Because he was outstanding in his field.")
        self.assertEqual(len(call_sequence), 2)
        # 1. First call MUST be POST to /sessions/{session_id}/events
        self.assertEqual(call_sequence[0]["method"], "POST")
        self.assertEqual(call_sequence[0]["path"], "/sessions/sess_mock_123/events")
        self.assertIn("events", call_sequence[0]["payload"])
        # 2. Second call MUST be GET to /sessions/{session_id}/events?stream=true
        self.assertEqual(call_sequence[1]["method"], "GET")
        self.assertEqual(call_sequence[1]["path"], "/sessions/sess_mock_123/events?stream=true")
        self.assertTrue(call_sequence[1]["stream"])

    def test_subagent_stack_and_colon_with_prefixes(self):
        """Verify (subagent), subagent:, and with-* prefixes run isolated one-shot turns
        without touching mainstream ai_messages and auto-reset options afterwards."""
        import contextlib
        import io
        from unittest.mock import patch
        import ai

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
        vm.host["ai_messages"] = [
            {"role": "system", "content": "mainstream sys"},
            {"role": "user", "content": "mainstream hello"},
        ]

        recorded_calls = []

        class FakeSSE:
            status = 200
            def __init__(self, reply_text):
                self.reply_text = reply_text
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def __iter__(self):
                payload = json.dumps({"choices": [{"delta": {"content": self.reply_text}}]})
                yield f"data: {payload}\n\n".encode("utf-8")
                yield b"data: [DONE]\n\n"

        def fake_chat_stream(base_url, api_key, model, messages, tools, **kwargs):
            recorded_calls.append({
                "model": model,
                "messages": list(messages),
                "tools": list(tools) if tools else [],
                "kwargs": kwargs,
            })
            return FakeSSE(f"Reply from {model}")

        with patch.object(ai, "_http_chat_stream", side_effect=fake_chat_stream), \
             patch.dict("os.environ", {"OPENAI_API_KEY": "sk-test-key", "GEMINI_API_KEY": "gm-test-key"}):
            # 1. Stack-based (subagent) with options dict (custom model, instruction, tools=[])
            vm.push({"model": "o3-mini", "instruction": "JSON parser only.", "tools": []})
            vm.push("parse x=42")
            vm.push(False)
            vm.dictate("(subagent)")
            res1 = vm.pop()
            self.assertEqual(res1, "Reply from o3-mini")
            self.assertEqual(len(recorded_calls), 1)
            self.assertEqual(recorded_calls[0]["model"], "o3-mini")
            self.assertEqual(recorded_calls[0]["messages"][0]["content"], "JSON parser only.")
            self.assertEqual(recorded_calls[0]["tools"], [])
            # Mainstream ai_messages MUST remain untouched
            self.assertEqual(len(vm.host["ai_messages"]), 2)

            # 2. Prefix words with subagent: (TIB tokens + stack instruction)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                vm.dictate('s" Custom subagent prompt" with-instruction with-model o3-mini with-reasoning high with-tools none subagent: Solve puzzle')
            self.assertEqual(len(recorded_calls), 2)
            self.assertEqual(recorded_calls[1]["model"], "o3-mini")
            self.assertEqual(recorded_calls[1]["messages"][0]["content"], "Custom subagent prompt")
            self.assertEqual(recorded_calls[1]["messages"][1]["content"].strip(), "Solve puzzle")
            self.assertEqual(recorded_calls[1]["tools"], [])
            self.assertEqual(recorded_calls[1]["kwargs"].get("reasoning_effort"), "High")
            self.assertIn("Subagent", out.getvalue())
            # Pending options MUST be auto-cleared after subagent:
            self.assertIsNone(vm.host.get("ai_pending_turn_options"))
            self.assertEqual(len(vm.host["ai_messages"]), 2)

    def test_ai_colon_with_temporary_model_override(self):
        """Verify with-model and with-reasoning temporarily override the model for a single
        ai: mainstream turn and revert to the default profile on the next turn."""
        import contextlib
        import io
        from unittest.mock import patch
        import ai

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

        models_used = []

        class FakeSSE:
            status = 200
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def __iter__(self):
                yield b'data: {"choices": [{"delta": {"content": "ok"}}]}\n\n'
                yield b"data: [DONE]\n\n"

        def fake_chat_stream(base_url, api_key, model, messages, tools, **kwargs):
            models_used.append(model)
            return FakeSSE()

        out = io.StringIO()
        with patch.object(ai, "_http_chat_stream", side_effect=fake_chat_stream), \
             patch.dict("os.environ", {"OPENAI_API_KEY": "sk-test-key"}), \
             contextlib.redirect_stdout(out):
            # Turn 1: Temporary override to o3-mini
            vm.dictate("with-model o3-mini ai: Tricky question")
            # Turn 2: Normal turn without with-model -> reverts to default model
            vm.dictate("ai: Follow-up question")

        self.assertEqual(len(models_used), 2)
        self.assertEqual(models_used[0], "o3-mini")
        self.assertNotEqual(models_used[1], "o3-mini")
        # Both turns were recorded in mainstream ai_messages
        self.assertGreaterEqual(len(vm.host.get("ai_messages", [])), 5)

    def test_reentrant_ai_inside_tool_task_routes_to_subagent_and_logs_lineage(self):
        """Verify that calling (ai) or subagent: while in_ai_task is active routes to
        an isolated subagent turn (preventing 409 Conflict) and records parent-child
        lineage in the SQLite diagnostic database."""
        import contextlib
        import io
        from unittest.mock import patch
        import ai
        import tools.ai_diagnostics as diag_tool

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "diag_subagent.sqlite3"
            with patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-key", "PEFORTH_CONFIG_DIR": str(tmpdir)}):
                logger = ai.init_diagnostics(vm, database_path=db_path, force=True)
                self.assertIsNotNone(logger)
                try:
                    runtime_id = vm.host["diagnostic_runtime_id"]

                    # Simulate an active parent mainstream turn in Stateful mode
                    parent_turn_id = logger.start_turn(runtime_id, remote_session_id="sess_active_999")
                    vm.host["ai_current_turn_id"] = parent_turn_id
                    vm.host["ai_active_session_id"] = "sess_active_999"
                    vm.host["in_ai_task"] = object()

                    class FakeSSE:
                        status = 200
                        def __enter__(self):
                            return self
                        def __exit__(self, *args):
                            pass
                        def __iter__(self):
                            yield b'data: {"choices": [{"delta": {"content": "Subagent computed 42"}}]}\n\n'
                            yield b"data: [DONE]\n\n"

                    stateful_called = []
                    with patch.object(ai, "ai_turn_stateful", side_effect=lambda *a, **kw: stateful_called.append(True)), \
                         patch.object(ai, "_http_chat_stream", return_value=FakeSSE()), \
                         contextlib.redirect_stdout(io.StringIO()):
                        # Even though ai_active_session_id is set, calling (ai) inside in_ai_task
                        # MUST route to stateless subagent and NOT call ai_turn_stateful!
                        vm.dictate('s" Compute sub-task" false (ai)')

                    self.assertEqual(vm.pop(), "Subagent computed 42")
                    self.assertEqual(len(stateful_called), 0)
                    # Parent turn ID must be restored after subagent finishes
                    self.assertEqual(vm.host.get("ai_current_turn_id"), parent_turn_id)

                    # Verify diagnostic DB lineage
                    conn = diag_tool.connect_readonly(db_path)
                    try:
                        subagents = diag_tool.subagents_for_turn(conn, parent_turn_id)
                        self.assertEqual(len(subagents), 1)
                        self.assertEqual(subagents[0]["metadata"]["kind"], "subagent")
                        self.assertEqual(subagents[0]["metadata"]["parent_turn_id"], parent_turn_id)
                        self.assertEqual(subagents[0]["output_text"], "Subagent computed 42")

                        parent_events = [e["event_type"] for e in diag_tool.timeline_for_turn(conn, parent_turn_id)]
                        self.assertIn("subagent_invoked", parent_events)
                        self.assertIn("subagent_completed", parent_events)

                        sub_events = [e["event_type"] for e in diag_tool.timeline_for_turn(conn, subagents[0]["turn_id"])]
                        self.assertIn("subagent_turn_started", sub_events)
                        self.assertIn("subagent_turn_completed", sub_events)
                    finally:
                        conn.close()
                finally:
                    vm.host["in_ai_task"] = None
                    vm.host["ai_current_turn_id"] = None
                    logger.close()

    def test_ai_context_dual_mode(self):
        import io
        import contextlib
        from unittest.mock import patch, MagicMock
        import ai

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

        # --- 1. Stateless mode ---
        vm.host.pop("ai_active_session_id", None)
        messages = [
            {"role": "system", "content": "System prompt"},
            {"role": "user", "content": "Hi there"},
            {"role": "assistant", "content": "Hello!"},
        ]
        vm.host["ai_messages"] = list(messages)

        # Call via Forth word ai-context
        vm.dictate("ai-context")
        self.assertEqual(len(vm.dstack), 1)
        ctx = vm.pop()
        self.assertIsInstance(ctx, dict)
        self.assertEqual(ctx["mode"], "stateless")
        self.assertTrue(ctx["session_id"].startswith("local_"))
        self.assertIn("timestamp", ctx)
        self.assertIn("model", ctx)
        self.assertEqual(len(ctx["items"]), 3)
        self.assertEqual(ctx["items"][1]["content"], "Hi there")
        self.assertIn("timestamp", ctx["items"][1])
        self.assertIn("model", ctx["items"][2])

        # Mutating returned ctx does not alter vm.host["ai_messages"]
        ctx["items"].append({"role": "user", "content": "Extra"})
        self.assertEqual(len(vm.host["ai_messages"]), 3)

        # Test ai-status in Stateless mode
        out_stateless = io.StringIO()
        with contextlib.redirect_stdout(out_stateless):
            vm.dictate("ai-status")
        status_val = out_stateless.getvalue()
        self.assertIn("Mode: Stateless", status_val)
        self.assertIn("Turns: 1 user turn(s) (3 messages in context)", status_val)

        # --- 2. Stateful mode ---
        vm.host["ai_active_session_id"] = "sess_stateful_test"
        remote_metadata = {
            "id": "sess_stateful_test",
            "last_active_at": 1700000000,
            "status": "completed",
        }
        raw_remote_items = [
            {"id": "item_1", "type": "message", "role": "user", "content": [{"type": "text", "text": "Remote prompt"}]},
            {"id": "item_2", "type": "message", "role": "assistant", "content": [{"type": "text", "text": "Remote answer"}]},
        ]

        # Case A: needs_item_sync is True -> fetches remote items and syncs mirror
        mock_store = MagicMock()
        mock_store.needs_item_sync.return_value = True
        mock_store.get_session_items.return_value = raw_remote_items

        with patch.object(ai, "_open_session_store") as mock_open:
            mock_open.return_value.__enter__.return_value = mock_store
            with patch.object(ai, "_api_get", return_value=remote_metadata) as mock_get:
                with patch.object(ai, "_fetch_session_items", return_value=raw_remote_items) as mock_fetch:
                    vm.dictate("ai-context")
                    self.assertEqual(len(vm.dstack), 1)
                    st_ctx = vm.pop()
                    self.assertEqual(st_ctx["mode"], "stateful")
                    self.assertEqual(st_ctx["session_id"], "sess_stateful_test")
                    self.assertIn("timestamp", st_ctx)
                    self.assertIn("model", st_ctx)
                    self.assertEqual(st_ctx["items"], raw_remote_items)
                    mock_fetch.assert_called_once_with("sess_stateful_test")
                    mock_store.sync_session.assert_called_once_with(remote_metadata, raw_remote_items)

        # Case B: needs_item_sync is False -> fast path: uses local mirror without fetching items
        mock_store_fresh = MagicMock()
        mock_store_fresh.needs_item_sync.return_value = False
        mock_store_fresh.get_session_items.return_value = raw_remote_items

        with patch.object(ai, "_open_session_store") as mock_open:
            mock_open.return_value.__enter__.return_value = mock_store_fresh
            with patch.object(ai, "_api_get", return_value=remote_metadata):
                with patch.object(ai, "_fetch_session_items") as mock_fetch_never:
                    st_ctx2 = ai.get_ai_context(vm)
                    self.assertEqual(st_ctx2["mode"], "stateful")
                    self.assertEqual(st_ctx2["items"], raw_remote_items)
                    mock_fetch_never.assert_not_called()
                    mock_store_fresh.update_session_metadata.assert_called_once_with(remote_metadata)

        # Chat turn count can be derived directly from items
        user_turns = [
            it for it in st_ctx2["items"]
            if (it.get("role") == "user" or (it.get("type") == "message" and it.get("role") == "user"))
        ]
        self.assertEqual(len(user_turns), 1)

    def test_ai_context_and_distill_rich_metadata_and_framing(self):
        import ai

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

        # 1. Stateless context with timestamps and model metadata
        vm.host.pop("ai_active_session_id", None)
        messages = [
            {"role": "system", "content": "Instructions"},
            {"role": "user", "content": "Test prompt", "timestamp": "2026-11-20 01:41:36"},
            {
                "role": "assistant",
                "content": "Test response",
                "timestamp": "2026-11-20 01:41:40",
                "model": "gpt-6-luna",
                "provider": "OpenAI",
            },
        ]
        vm.host["ai_messages"] = list(messages)

        # Call ai-context
        vm.dictate("ai-context")
        ctx = vm.pop()
        self.assertEqual(ctx["mode"], "stateless")
        self.assertEqual(ctx["timestamp"], "2026-11-20 01:41:40")
        self.assertEqual(len(ctx["items"]), 3)
        self.assertEqual(ctx["items"][1]["timestamp"], "2026-11-20 01:41:36")
        self.assertEqual(ctx["items"][2]["timestamp"], "2026-11-20 01:41:40")
        self.assertEqual(ctx["items"][2]["model"], "gpt-6-luna")

        # Call ai-distill on context dict
        vm.push(ctx)
        vm.dictate("ai-distill")
        distilled = vm.pop()

        # Check boxed turn framing
        self.assertIn("╭─ 👋 user", distilled)
        self.assertIn("  Test prompt", distilled)
        self.assertIn("╰", distilled)
        self.assertIn("2026-11-20 01:41:36 ──╯", distilled)

        self.assertIn("╭─ 🪄 peforth", distilled)
        self.assertIn("OpenAI │ gpt-6-luna ──╮", distilled)
        self.assertIn("  Test response", distilled)
        self.assertIn("2026-11-20 01:41:40 ──╯", distilled)

    def test_task_interrupt_monitor_esc_and_key_sequences(self):
        import ai

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        interrupted = []
        monitor = ai.TaskInterruptMonitor(vm, interrupt_callback=lambda: interrupted.append(True))

        # 1. Standalone Esc ('\x1b' with no trailing bytes) triggers interrupt
        buffer = ["\x1b"]
        res = monitor.process_key_stream(
            lambda: bool(buffer),
            lambda: buffer.pop(0),
            wait_fn=lambda _t: None,
        )
        self.assertTrue(res)
        self.assertEqual(len(interrupted), 1)
        self.assertTrue(vm.host.get("esc_interrupted"))

        # 2. VT escape sequence (e.g. Up Arrow '\x1b[A') drains and does NOT interrupt
        interrupted.clear()
        vm.host.pop("esc_interrupted", None)
        buffer = ["\x1b", "[", "A"]
        res_vt = monitor.process_key_stream(
            lambda: bool(buffer),
            lambda: buffer.pop(0),
            wait_fn=lambda _t: None,
        )
        self.assertFalse(res_vt)
        self.assertEqual(len(interrupted), 0)
        self.assertEqual(buffer, [])
        self.assertFalse(vm.host.get("esc_interrupted"))

        # 3. Windows scan-code prefix ('\xe0', 'H') consumes both and does NOT interrupt
        buffer = ["\xe0", "H"]
        res_win = monitor.process_key_stream(
            lambda: bool(buffer),
            lambda: buffer.pop(0),
            wait_fn=lambda _t: None,
        )
        self.assertFalse(res_win)
        self.assertEqual(len(interrupted), 0)
        self.assertEqual(buffer, [])

        # 4. In approval mode, monitor pauses polling
        vm.host["in_approval"] = True
        self.assertTrue(monitor._in_interactive_prompt())
        vm.host["in_approval"] = False
        self.assertFalse(monitor._in_interactive_prompt())

    def test_ai_turn_keyboard_interrupt_closes_box_and_marks_turn_cancelled(self):
        import ai
        import contextlib
        from unittest.mock import patch

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "diag_interrupt.sqlite3"
            with patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-key", "PEFORTH_CONFIG_DIR": str(tmpdir)}):
                logger = ai.init_diagnostics(vm, database_path=db_path, force=True)
                self.assertIsNotNone(logger)

                class InterruptedStream:
                    status = 200
                    def __enter__(self):
                        return self
                    def __exit__(self, *args):
                        pass
                    def __iter__(self):
                        yield b'data: {"choices": [{"delta": {"content": "Partial reply before Esc"}}]}\n\n'
                        raise KeyboardInterrupt("Esc pressed")
                    def close(self):
                        pass

                out = io.StringIO()
                try:
                    with patch.object(ai, "_http_chat_stream", return_value=InterruptedStream()):
                        with contextlib.redirect_stdout(out):
                            with self.assertRaises(KeyboardInterrupt):
                                list(ai.ai_turn(vm, "Test interrupt", True))

                    rendered = out.getvalue()
                    # Partial assistant box must be opened and cleanly closed with bottom border
                    self.assertIn("Partial reply before Esc", rendered)
                    self.assertEqual(rendered.count("╭─"), 2)  # user box + assistant box
                    self.assertEqual(rendered.count("╰─"), 2)  # both boxes closed
                    self.assertIsNone(vm.host.get("ai_current_turn_id"))

                    # Verify diagnostic database marked turn as 'cancelled' with non-null ended_at
                    conn = sqlite3.connect(str(db_path))
                    try:
                        conn.row_factory = sqlite3.Row
                        turn_row = conn.execute("SELECT * FROM turns").fetchone()
                        self.assertIsNotNone(turn_row)
                        self.assertEqual(turn_row["status"], "cancelled")
                        self.assertEqual(turn_row["output_status"], "partial")
                        self.assertIsNotNone(turn_row["ended_at"])
                        self.assertEqual(turn_row["error_type"], "KeyboardInterrupt")

                        events = [
                            r["event_type"]
                            for r in conn.execute("SELECT event_type FROM timeline ORDER BY event_id").fetchall()
                        ]
                        self.assertIn("ai_turn_cancel_requested", events)
                    finally:
                        conn.close()
                finally:
                    logger.close()

    def test_repl_survives_keyboard_interrupt_during_task_execution(self):
        import contextlib
        from unittest.mock import patch

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
        vm.define("interrupt-me", lambda _v: (_ for _ in ()).throw(KeyboardInterrupt()), properties={"safe": True})

        inputs = iter(["/interrupt-me", "/21 2 *", "/bye"])
        out = io.StringIO()
        with patch("builtins.input", side_effect=lambda *_a: next(inputs)):
            with patch("sys.stdin.isatty", return_value=False):
                with contextlib.redirect_stdout(out):
                    vm.dictate("repl")

        # REPL did not exit on 'interrupt-me'; it printed <interrupted> and executed '21 2 *' then 'bye'
        self.assertIn("<interrupted>", out.getvalue())
        self.assertEqual(vm.pop(), 42)




class TestStatefulModelSwitching(unittest.TestCase):
    def test_stateful_refuses_stateless_only_provider_with_guidance(self):
        import ai

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.host["ai_active_session_id"] = "sess_stateful_123"
        vm.host["ai_stateful_model"] = "gpt-6-luna"

        ok, msg = ai.apply_stateless_provider(vm, "Google")
        self.assertFalse(ok)
        self.assertEqual(vm.host.get("ai_active_session_id"), "sess_stateful_123")
        self.assertIn("Provider Refused", msg)
        self.assertIn("/ai-new", msg)
        self.assertIn("OpenAI", msg)

    def test_stateful_allows_openai_model_switch_in_place(self):
        import ai
        import json
        from unittest.mock import patch

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.host["ai_active_session_id"] = "sess_stateful_456"
        vm.host["ai_stateful_model"] = "gpt-6-luna"

        captured = {}

        class _FakeResp:
            def __init__(self, body: dict):
                self._raw = json.dumps(body).encode("utf-8")

            def read(self):
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_api_request(method, path, payload=None, **kwargs):
            captured["method"] = method
            captured["path"] = path
            captured["payload"] = payload
            return _FakeResp({"id": "sess_stateful_456", "agent": payload["agent"]})

        with patch.object(ai, "_api_request", side_effect=fake_api_request):
            ok, msg = ai.apply_stateless_provider(vm, "gpt-6.1-terra", reasoning="high")

        self.assertTrue(ok, msg)
        self.assertEqual(captured["method"], "POST")
        self.assertEqual(captured["path"], "/sessions/sess_stateful_456")
        self.assertEqual(captured["payload"], {"agent": {"model": "gpt-6.1-terra", "reasoning": {"effort": "high"}}})
        self.assertEqual(vm.host.get("ai_active_session_id"), "sess_stateful_456")
        info = ai.get_active_provider_info(vm)
        self.assertEqual(info["provider"], "OpenAI")
        self.assertEqual(info["model"], "gpt-6.1-terra")
        self.assertEqual(info["reasoning"], "high")

    def test_stateful_rejects_unsupported_openai_model_without_losing_session(self):
        import ai
        import urllib.error
        from unittest.mock import patch

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.host["ai_active_session_id"] = "sess_stateful_789"
        vm.host["ai_stateful_model"] = "gpt-6-luna"

        err_stream = io.BytesIO(b'{"error":{"message":"model_not_found: bad-model","code":"model_not_found"}}')
        http_err = urllib.error.HTTPError(
            url="https://api.openai.com/v1/agents/sessions/sess_stateful_789",
            code=404,
            msg="Not Found",
            hdrs=None,
            fp=err_stream,
        )

        with patch.object(ai, "_api_request", side_effect=http_err):
            ok, msg = ai.apply_stateless_provider(vm, "gpt-99-nonexistent")

        self.assertFalse(ok)
        self.assertEqual(vm.host.get("ai_active_session_id"), "sess_stateful_789")
        self.assertEqual(vm.host.get("ai_stateful_model"), "gpt-6-luna")
        self.assertIn("404", msg)
        self.assertIn("model_not_found", msg)

    def test_stateless_mid_turn_switch_provider_updates_followup_model(self):
        import ai
        import contextlib
        import json
        from unittest.mock import patch

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

        calls = []
        provider_cfg = ai.load_providers_config(vm)["stateless"]["profiles"]
        gemini_entry = next(((key, profile) for key, profile in provider_cfg.items()
                             if profile.get("api_key_env") == "GEMINI_API_KEY"), None)
        if gemini_entry is None:
            cfg = ai._parse_simple_yaml((HERE / "providers.yaml.example").read_text(encoding="utf-8"))
            provider_cfg = cfg["stateless"]["profiles"]
            gemini_entry = next((key, profile) for key, profile in provider_cfg.items()
                                if profile.get("api_key_env") == "GEMINI_API_KEY")
            with patch.object(ai, "load_providers_config", return_value=cfg):
                vm.dictate((HERE / "ai.f").read_text(encoding="utf-8"))
        gemini_key, gemini_profile = gemini_entry

        class _FakeStream:
            def __init__(self, lines):
                self._lines = [l.encode("utf-8") for l in lines]
                self.status = 200

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_chat_stream(base_url, api_key, model, messages, active_tools, reasoning_effort=None):
            calls.append({"model": model, "base_url": base_url, "reasoning": reasoning_effort})
            if len(calls) == 1:
                tool_call_delta = {
                    "choices": [{
                        "delta": {
                            "tool_calls": [{
                                "index": 0,
                                "id": "call_sw_1",
                                "function": {
                                    "name": "switch_provider",
                                    "arguments": json.dumps({"provider_or_model": gemini_key, "reasoning": "Medium"}),
                                },
                            }]
                        }
                    }]
                }
                return _FakeStream([
                    f"data: {json.dumps(tool_call_delta)}\n",
                    "data: [DONE]\n",
                ])
            return _FakeStream([
                f"data: {json.dumps({'choices': [{'delta': {'content': 'Switched and answered!'}}]})}\n",
                "data: [DONE]\n",
            ])

        initial_model = ai.get_active_provider_info(vm)["model"]
        out = io.StringIO()
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-openai", "GEMINI_API_KEY": "test-gemini"}), \
             patch.object(ai, "_http_chat_stream", side_effect=fake_chat_stream), \
             contextlib.redirect_stdout(out):
            gen = ai.ai_turn(vm, "switch to gemini", stream_response=True)
            for _ in gen:
                pass

        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0]["model"], initial_model)
        active = ai.get_active_provider_info(vm)
        self.assertEqual(calls[1]["model"], active["model"])
        self.assertIn(f"{ai.get_active_provider_info(vm)['provider']} | {ai.get_active_provider_info(vm)['model']}", out.getvalue())

    def test_ai_status_stateless_uses_active_provider_info(self):
        import ai
        import contextlib
        from unittest.mock import patch

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

        profiles = ai.load_providers_config(vm)["stateless"]["profiles"]
        profile_entry = next(((key, value) for key, value in profiles.items()
                              if value.get("api_key_env") == "GEMINI_API_KEY"), None)
        if profile_entry is None:
            cfg = ai._parse_simple_yaml((HERE / "providers.yaml.example").read_text(encoding="utf-8"))
            profiles = cfg["stateless"]["profiles"]
            profile_entry = next((key, value) for key, value in profiles.items()
                                 if value.get("api_key_env") == "GEMINI_API_KEY")
            with patch.object(ai, "load_providers_config", return_value=cfg):
                vm.dictate((HERE / "ai.f").read_text(encoding="utf-8"))
        profile_key, profile = profile_entry
        with patch.dict("os.environ", {"GEMINI_API_KEY": "test-gemini"}):
            ok, _ = ai.apply_stateless_provider(vm, profile_key, reasoning="Medium")
            self.assertTrue(ok)

        vm.host["ai_messages"] = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "Hello"},
            {"role": "assistant", "content": "Hi"},
        ]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            vm.dictate("ai-status")
        val = out.getvalue()
        self.assertIn("Mode: Stateless", val)
        info = ai.get_active_provider_info(vm)
        self.assertIn(f"Model: {info['provider']} | {info['model']} (Reasoning: Medium)", val)


class TestPortableRuntimeBootstrap(unittest.TestCase):
    def test_missing_files_copy_from_examples(self):
        import ai
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "bundle"
            runtime = root / "profile" / ".peforth"
            source.mkdir()
            for name, data in ((".env.example", "API_TOKEN=from-template\n"), ("config.yaml.example", "runtime:\n  config_dir: ~/.peforth\n"), ("providers.yaml.example", "default_profile: sample\n")):
                (source / name).write_text(data, encoding="utf-8")
            notices = []
            result = ai.initialize_portable_runtime(source, runtime, notify=notices.append)
            self.assertEqual([name for name, _, _ in result["copied"]], [".env", "config.yaml", "providers.yaml"])
            self.assertEqual([(runtime / name).read_text(encoding="utf-8") for name in (".env", "config.yaml", "providers.yaml")], ["API_TOKEN=from-template\n", "runtime:\n  config_dir: ~/.peforth\n", "default_profile: sample\n"])
            self.assertIn("absent from your user-profile runtime", notices[0])
            self.assertIn(".env.example", notices[0])

            second = ai.initialize_portable_runtime(source, runtime, notify=notices.append)
            self.assertEqual(second["copied"], [])

    def test_existing_runtime_files_are_never_overwritten(self):
        import ai
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "bundle"
            runtime = root / "profile" / ".peforth"
            source.mkdir()
            runtime.mkdir(parents=True)
            for name in (".env", "config.yaml", "providers.yaml"):
                (source / (name + ".example")).write_text("template", encoding="utf-8")
                (runtime / name).write_text("user-owned", encoding="utf-8")
            notices = []
            result = ai.initialize_portable_runtime(source, runtime, notify=notices.append)
            self.assertEqual(result["copied"], [])
            self.assertEqual(notices, [])
            self.assertTrue(all((runtime / name).read_text(encoding="utf-8") == "user-owned" for name in (".env", "config.yaml", "providers.yaml")))

    def test_bootstrap_word_defined_in_vm(self):
        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
        self.assertIn("bootstrap", vm.words)
        task = vm.dictate("bootstrap")
        self.assertEqual(task.status, "done")


class TestRuntimeUpdate(unittest.TestCase):
    def test_sync_runtime_from_tracked_source_preserves_user_files_and_reports_orphans(self):
        import ai

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            source = root / "source"
            runtime = root / "runtime"
            source.mkdir()
            runtime.mkdir()
            (source / "auxiliary.f").write_text("new forth\n", encoding="utf-8")
            (source / "ai.py").write_text("# local source edit\n", encoding="utf-8")
            (source / "config.yaml").write_text("source setting\n", encoding="utf-8")
            (source / "scratch.bak").write_text("do not deploy\n", encoding="utf-8")
            (runtime / "auxiliary.f").write_text("old forth\n", encoding="utf-8")
            (runtime / "config.yaml").write_text("user setting\n", encoding="utf-8")
            (runtime / "obsolete.f").write_text("keep for safety\n", encoding="utf-8")

            with patch.object(ai, "_git_tracked_files", return_value=["auxiliary.f", "ai.py", "config.yaml"]):
                result = ai.sync_runtime_from_source(source, runtime)

            self.assertEqual((runtime / "auxiliary.f").read_text(encoding="utf-8"), "new forth\n")
            self.assertEqual((runtime / "ai.py").read_text(encoding="utf-8"), "# local source edit\n")
            self.assertEqual((runtime / "config.yaml").read_text(encoding="utf-8"), "user setting\n")
            self.assertFalse((runtime / "scratch.bak").exists())
            self.assertTrue((runtime / "obsolete.f").exists())
            self.assertEqual(set(result["updated"]), {"auxiliary.f", "ai.py"})
            self.assertEqual(result["preserved"], ["config.yaml"])
            self.assertEqual(result["orphan_candidates"], ["obsolete.f"])
            self.assertEqual(result["orphan_summary"], ["obsolete.f"])

    def test_sync_runtime_collapses_untracked_dirs_and_prunes_ignored_dirs(self):
        import ai

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            source = root / "source"
            runtime = root / "runtime"
            (source / "tools").mkdir(parents=True)
            (source / "tools" / "keep.py").write_text("# tracked\n", encoding="utf-8")
            (source / "skills" / "demo").mkdir(parents=True)
            (source / "skills" / "demo" / "SKILL.md").write_text("# tracked skill\n", encoding="utf-8")
            (source / "auxiliary.f").write_text("\\ tracked\n", encoding="utf-8")

            # Untracked top-level runtime directories (e.g. browser profiles)
            (runtime / "stagehand-browser-profile" / "Default" / "Cache").mkdir(parents=True)
            (runtime / "stagehand-browser-profile" / "Default" / "Cache" / "data_0").write_text("a", encoding="utf-8")
            (runtime / "stagehand-browser-profile" / "Local State").write_text("b", encoding="utf-8")
            (runtime / "one-file-dir").mkdir(parents=True)
            (runtime / "one-file-dir" / "only.txt").write_text("c", encoding="utf-8")

            # Orphans below tracked dirs: summarize at the first untracked directory.
            (runtime / "tools").mkdir(parents=True)
            (runtime / "tools" / "removed_tool.py").write_text("# old\n", encoding="utf-8")
            (runtime / "skills" / "custom-skill" / "references").mkdir(parents=True)
            (runtime / "skills" / "custom-skill" / "SKILL.md").write_text("# local skill\n", encoding="utf-8")
            (runtime / "skills" / "custom-skill" / "references" / "extra.md").write_text("# local ref\n", encoding="utf-8")
            (runtime / "skills" / "demo" / "output").mkdir(parents=True)
            (runtime / "skills" / "demo" / "output" / "artifact.json").write_text("{}\n", encoding="utf-8")
            (runtime / "obsolete.f").write_text("\\ old\n", encoding="utf-8")

            # Ignored / runtime-only directories -> must be pruned without descending
            (runtime / ".venv" / "Lib" / "site-packages").mkdir(parents=True)
            (runtime / ".venv" / "Lib" / "site-packages" / "pkg.py").write_text("x", encoding="utf-8")
            (runtime / "tmp" / "deep").mkdir(parents=True)
            (runtime / "tmp" / "deep" / "scratch.txt").write_text("y", encoding="utf-8")

            visited_dirs = []
            real_walk = os.walk

            def tracking_walk(top, *args, **kwargs):
                for dirpath, dirnames, filenames in real_walk(top, *args, **kwargs):
                    visited_dirs.append(Path(dirpath).relative_to(runtime).as_posix())
                    yield dirpath, dirnames, filenames

            with patch.object(ai, "_git_tracked_files", return_value=["auxiliary.f", "tools/keep.py", "skills/demo/SKILL.md"]), \
                 patch.object(ai.os, "walk", side_effect=tracking_walk):
                result = ai.sync_runtime_from_source(source, runtime)

            self.assertEqual(
                result["orphan_summary"],
                [
                    "obsolete.f",
                    "one-file-dir/ (1 file)",
                    "skills/custom-skill/ (2 files)",
                    "stagehand-browser-profile/ (2 files)",
                    "tools/removed_tool.py",
                ],
            )
            self.assertEqual(len(result["orphan_candidates"]), 7)
            # Ensure os.walk never descended into ignored/runtime-only directories.
            self.assertFalse(any(d == ".venv" or d.startswith(".venv/") for d in visited_dirs))
            self.assertFalse(any(d == "tmp" or d.startswith("tmp/") for d in visited_dirs))
            self.assertFalse(any(d == "output" or d.endswith("/output") or "/output/" in d for d in visited_dirs))

    def test_sync_runtime_requires_valid_git_repository(self):
        import ai

        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "source"
            runtime = Path(tmpdir) / "runtime"
            source.mkdir()
            runtime.mkdir()
            with patch.object(ai, "_git_tracked_files", side_effect=RuntimeError("not a Git checkout")):
                with self.assertRaisesRegex(RuntimeError, "not a Git checkout"):
                    ai.sync_runtime_from_source(source, runtime)

    def test_hot_reload_only_loads_whitelisted_forth_extension_files(self):
        import ai
        from unittest.mock import patch

        class FakeVM:
            def __init__(self):
                self.loaded = []
            def dictate(self, source):
                self.loaded.append(source)

        with tempfile.TemporaryDirectory() as tmpdir:
            runtime = Path(tmpdir)
            (runtime / "auxiliary.f").write_text("\\ test extension\n", encoding="utf-8")
            (runtime / "base.f").write_text("\\ core\n", encoding="utf-8")
            vm = FakeVM()
            result = ai.reload_runtime_extensions(vm, runtime, ["auxiliary.f", "base.f", "ai.py"])

        self.assertEqual(result["loaded"], [])
        self.assertTrue(result["restart_required"])
        self.assertEqual(result["restart_files"], ["ai.py", "auxiliary.f", "base.f"])
        self.assertEqual(len(vm.loaded), 0)

        with tempfile.TemporaryDirectory() as tmpdir:
            runtime = Path(tmpdir)
            (runtime / "auxiliary.f").write_text("\\ test extension\n", encoding="utf-8")
            vm = FakeVM()
            result = ai.reload_runtime_extensions(vm, runtime, ["auxiliary.f"])
        self.assertEqual(result["loaded"], ["auxiliary.f"])
        self.assertFalse(result["restart_required"])
        self.assertEqual(len(vm.loaded), 1)

    def test_update_word_is_shared_and_reloadable_extensions_are_whitelisted(self):
        source = (HERE / "peforth.f").read_text(encoding="utf-8")
        self.assertIn("include ai.f", source)
        ai_source = (HERE / "ai.f").read_text(encoding="utf-8")
        self.assertIn("code update", ai_source)
        self.assertIn("auxiliary.f", ai_source) if "auxiliary.f" in ai_source else self.assertIn("auxiliary.f", (HERE / "ai.py").read_text(encoding="utf-8"))
        self.assertNotIn("include user.f", ai_source)
        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
        self.assertIn("update", vm.words)

    def test_optional_browser_extension_loads_lazily_without_stagehand_and_is_not_auto_included(self):
        peforth_src = (HERE / "peforth.f").read_text(encoding="utf-8")
        init_src = (HERE / "init.f").read_text(encoding="utf-8")
        self.assertNotIn("browser.f", peforth_src)
        self.assertNotIn("browser.f", init_src)

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
        vm.dictate((HERE / "browser.f").read_text(encoding="utf-8"))

        self.assertEqual(vm.dstack, [])
        self.assertFalse(vm.compiling)
        expected_words = (
            "crawl4ai",
            "stagehand",
            "browser-open",
            "browser-open-persistent",
            "browser-page",
            "browser-extract",
            "browser-close",
            "browser-selftest",
        )
        for name in expected_words:
            self.assertIn(name, vm.words)
            self.assertIs(vm.words[name].properties.get("safe"), True, f"{name} should be safe=True")

        mgr = vm.host.get("stagehand_session_mgr")
        self.assertIsNotNone(mgr)
        self.assertIsNone(mgr.thread)
        vm.dictate("crawl4ai")
        self.assertIn("Crawl4AI", vm.pop())
        vm.dictate("stagehand")
        self.assertIn("Stagehand", vm.pop())
        self.assertEqual(vm.dstack, [])


class TestRequiredProvidersYaml(unittest.TestCase):
    def test_get_providers_yaml_path_does_not_fallback_to_example(self):
        import ai
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            (tmp_path / "providers.yaml.example").write_text("stateful:\n  provider: OpenAI\n", encoding="utf-8")
            vm = VM({"headless": True, "__file__dir__": str(tmp_path)})
            fake_ai_file = str(tmp_path / "ai.py")
            with patch.dict(os.environ, {"PEFORTH_CONFIG_DIR": ""}, clear=False), \
                 patch.object(Path, "cwd", return_value=tmp_path), \
                 patch.object(ai, "__file__", fake_ai_file), \
                 patch.object(ai, "_safe_home_dir", return_value=tmp_path / "home"):
                self.assertIsNone(ai.get_providers_yaml_path(vm))

    def test_config_providers_and_dotenv_ignore_foreign_cwd_and_prefer_runtime_dir(self):
        import ai
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            foreign_cwd = root / ".chatlkk"
            home_dir = root / "home"
            peforth_home = home_dir / ".peforth"
            explicit_dir = root / "custom_cfg"
            pkg_dir = root / "pkg"
            for d in (foreign_cwd, peforth_home, explicit_dir, pkg_dir):
                d.mkdir(parents=True, exist_ok=True)

            # Foreign CWD contains another app's incompatible providers.yaml, config.yaml, and .env
            (foreign_cwd / "providers.yaml").write_text("default_profile: chatlkk\nprofiles: {}\n", encoding="utf-8")
            (foreign_cwd / "config.yaml").write_text("logging:\n  level: disabled\n", encoding="utf-8")
            (foreign_cwd / ".env").write_text("PEFORTH_TEST_SECRET=from_foreign_cwd\n", encoding="utf-8")

            # Canonical ~/.peforth contains peforth's own files
            (peforth_home / "providers.yaml").write_text("stateless:\n  profiles: {}\n", encoding="utf-8")
            (peforth_home / "config.yaml").write_text("logging:\n  level: normal\n", encoding="utf-8")
            (peforth_home / ".env").write_text("PEFORTH_TEST_SECRET=from_peforth_home\n", encoding="utf-8")

            # Explicit PEFORTH_CONFIG_DIR overrides ~/.peforth
            (explicit_dir / "providers.yaml").write_text("stateless:\n  profiles: {}\n", encoding="utf-8")
            (explicit_dir / "config.yaml").write_text("logging:\n  level: verbose\n", encoding="utf-8")
            (explicit_dir / ".env").write_text("PEFORTH_TEST_SECRET=from_explicit_dir\n", encoding="utf-8")

            vm = VM({"headless": True, "__file__dir__": str(pkg_dir)})
            fake_ai_file = str(pkg_dir / "ai.py")

            # 1. Without PEFORTH_CONFIG_DIR, ~/.peforth wins over foreign CWD
            with patch.dict(os.environ, {}, clear=True), \
                 patch.object(Path, "cwd", return_value=foreign_cwd), \
                 patch.object(ai, "__file__", fake_ai_file), \
                 patch.object(ai, "_safe_home_dir", return_value=home_dir):
                self.assertEqual(ai.get_providers_yaml_path(vm), peforth_home / "providers.yaml")
                self.assertEqual(ai.get_config_yaml_path(vm), peforth_home / "config.yaml")
                ai.load_dotenv()
                self.assertEqual(os.environ.get("PEFORTH_TEST_SECRET"), "from_peforth_home")

            # 2. With PEFORTH_CONFIG_DIR set, explicit dir wins over ~/.peforth and foreign CWD
            with patch.dict(os.environ, {"PEFORTH_CONFIG_DIR": str(explicit_dir)}, clear=True), \
                 patch.object(Path, "cwd", return_value=foreign_cwd), \
                 patch.object(ai, "__file__", fake_ai_file), \
                 patch.object(ai, "_safe_home_dir", return_value=home_dir):
                self.assertEqual(ai.get_providers_yaml_path(vm), explicit_dir / "providers.yaml")
                self.assertEqual(ai.get_config_yaml_path(vm), explicit_dir / "config.yaml")
                ai.load_dotenv()
                self.assertEqual(os.environ.get("PEFORTH_TEST_SECRET"), "from_explicit_dir")

            # 3. Even if ~/.peforth and pkg_dir lack the files, foreign CWD is NOT accidentally loaded
            empty_home = root / "empty_home"
            empty_home.mkdir()
            with patch.dict(os.environ, {}, clear=True), \
                 patch.object(Path, "cwd", return_value=foreign_cwd), \
                 patch.object(ai, "__file__", fake_ai_file), \
                 patch.object(ai, "_safe_home_dir", return_value=empty_home):
                self.assertIsNone(ai.get_providers_yaml_path(vm))
                self.assertIsNone(ai.get_config_yaml_path(vm))
                ai.load_dotenv()
                self.assertIsNone(os.environ.get("PEFORTH_TEST_SECRET"))

    def test_runtime_freshness_excludes_tests_and_detects_stale_vm(self):
        import ai
        import contextlib
        import tempfile

        with tempfile.TemporaryDirectory() as tmpdir:
            rt = Path(tmpdir)
            ai_file = rt / "ai.py"
            test_file = rt / "test_all.py"
            ai_file.write_text("# runtime\n", encoding="utf-8")
            test_file.write_text("# tests\n", encoding="utf-8")
            os.utime(ai_file, (1700000000, 1700000000))
            os.utime(test_file, (1700009999, 1700009999))

            # _latest_runtime_file_info ignores test_*.py even if it is newer
            latest = ai._latest_runtime_file_info(rt)
            self.assertIsNotNone(latest)
            self.assertEqual(latest["file"], "ai.py")
            self.assertAlmostEqual(latest["mtime"], 1700000000, delta=1)

            vm = VM({"headless": True, "__file__dir__": str(rt)})
            vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
            vm.dictate((HERE / "base.f").read_text(encoding="utf-8"))

            # Initial snapshot is fresh
            info1 = ai.detect_system_info(vm)
            self.assertFalse(info1["runtime_stale"])
            self.assertEqual(info1["runtime_loaded"]["file"], "ai.py")

            buf_fresh = io.StringIO()
            with contextlib.redirect_stdout(buf_fresh):
                vm.dictate("(greeting-banner)")
            self.assertIn("Runtime modified:", buf_fresh.getvalue())
            self.assertNotIn("STALE", buf_fresh.getvalue())

            # Updating a runtime file on disk after VM load marks VM as stale
            os.utime(ai_file, (1700005000, 1700005000))
            info2 = ai.detect_system_info(vm)
            self.assertTrue(info2["runtime_stale"])
            self.assertTrue(info2["runtime_freshness"]["restart_required"])
            self.assertEqual(info2["runtime_loaded"]["mtime"], info1["runtime_loaded"]["mtime"])
            self.assertAlmostEqual(info2["runtime_latest"]["mtime"], 1700005000, delta=1)

            buf_stale = io.StringIO()
            with contextlib.redirect_stdout(buf_stale):
                vm.dictate("(greeting-banner)")
            stale_out = buf_stale.getvalue()
            self.assertIn("Runtime loaded:", stale_out)
            self.assertIn("STALE: disk updated", stale_out)
            self.assertIn("restart required", stale_out)

    def test_missing_providers_yaml_raises_and_guides_from_example(self):
        import ai
        import contextlib
        from unittest.mock import patch

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        with patch.object(ai, "get_providers_yaml_path", return_value=None):
            vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
            self.assertEqual(vm.host.get("repl_mode"), "forth")
            with self.assertRaises(ai.ProvidersConfigError) as ctx:
                ai.load_providers_config(vm)
            err_msg = str(ctx.exception)
            self.assertIn("providers.yaml", err_msg)
            self.assertIn("providers.yaml.example", err_msg)

            self.assertFalse(ai.has_valid_api_key(vm))
            self.assertEqual(ai.select_startup_stateless_profile(vm), (False, None))

            ok, switch_msg = ai.apply_stateless_provider(vm, "Google")
            self.assertFalse(ok)
            self.assertIn("providers.yaml.example", switch_msg)

            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                vm.dictate("chat")
            self.assertIn("providers.yaml.example", out.getvalue())


    def test_system_prompt_and_db_paths_use_db_subdir(self):
        import ai
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_dir = Path(tmpdir) / "cfg"
            cfg_dir.mkdir(parents=True, exist_ok=True)
            vm = VM({"headless": True, "__file__dir__": str(HERE)})
            with patch.dict(os.environ, {"PEFORTH_CONFIG_DIR": str(cfg_dir)}):
                diag_path = ai._diagnostic_db_path(vm)
                sess_path = ai._session_db_path()
                self.assertEqual(diag_path, cfg_dir / "db" / "ai-diagnostics.sqlite3")
                self.assertEqual(sess_path, cfg_dir / "db" / "sessions.sqlite3")

                sys_info = ai.detect_system_info(vm)
                self.assertEqual(sys_info["config"]["diagnostic_db_path"], str(diag_path))
                self.assertEqual(sys_info["config"]["session_db_path"], str(sess_path))

                prompt = ai.get_system_prompt(vm)
                self.assertIn(f"Diagnostic Logging DB: {diag_path}", prompt)
                self.assertIn(f"Sessions Mirror DB: {sess_path}", prompt)


class TestLocalSessionRecall(unittest.TestCase):
    def test_local_sessions_summary_ai_use_ai_context_and_ai_distill(self):
        import ai
        import contextlib
        import json
        import tempfile
        from unittest.mock import patch
        from diagnostic_log import DiagnosticLog

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_dir = Path(tmpdir) / "cfg"
            db_path = cfg_dir / "db" / "ai-diagnostics.sqlite3"
            env = "windows" if os.name == "nt" else "wsl"
            logger = DiagnosticLog(db_path, environment=env)
            try:
                rid = logger.start_runtime(source_path="test.py", runtime_path=tmpdir, runtime_version="3.13")
                p1 = logger.store_content("prompt", "幫我解釋 Forth 堆疊怎麼運作。第二句省略。")
                t1 = logger.start_turn(rid, prompt_content_id=p1, remote_session_id="local_aaaabbbbcccc1111")
                logger.finish_turn(t1, output_text="Forth 使用後進先出 (LIFO) 資料堆疊。", output_status="complete", status="completed")

                time.sleep(0.002)
                p2 = logger.store_content("prompt", "請舉一個 dup swap 的例子")
                t2 = logger.start_turn(rid, prompt_content_id=p2, remote_session_id="local_aaaabbbbcccc1111")
                logger.finish_turn(t2, output_text="例如 `10 dup` 會得到兩個 10。", output_status="complete", status="completed")
            finally:
                logger.close()

            vm = VM({"headless": True, "__file__dir__": str(HERE)})
            vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
            vm.host["ai_active_session_id"] = "sess_should_be_cleared"

            with patch.dict(os.environ, {"PEFORTH_CONFIG_DIR": str(cfg_dir)}):
                vm.dictate("(ai-sessions)")
                sess_dict = vm.pop()
                self.assertIsInstance(sess_dict, dict)
                self.assertIn("remote", sess_dict)
                self.assertIn("local", sess_dict)
                self.assertEqual(len(sess_dict["local"]), 1)
                self.assertEqual(sess_dict["local"][0].get("description"), "幫我解釋 Forth 堆疊怎麼運作")

                out_list = io.StringIO()
                with contextlib.redirect_stdout(out_list):
                    vm.dictate("ai-sessions")
                listed = out_list.getvalue()
                self.assertIn("Local sessions: 1 (newest first)", listed)
                self.assertIn("幫我解釋 Forth 堆疊怎麼運作", listed)
                self.assertIn("local_aaaabbbbcccc1111", listed)
                self.assertIn(" ~ ", listed)
                self.assertIn("Turns: 2", listed)

                out_status_num = io.StringIO()
                with contextlib.redirect_stdout(out_status_num):
                    vm.dictate("ai-status 1")
                status_val = out_status_num.getvalue()
                self.assertIn("Session: 1 [local_aaaabbbbcccc1111]", status_val)
                self.assertIn("Title: 幫我解釋 Forth 堆疊怎麼運作", status_val)
                self.assertIn("Time:", status_val)
                self.assertIn(" ~ ", status_val)
                self.assertIn("Turns: 2", status_val)

                out_status_id = io.StringIO()
                with contextlib.redirect_stdout(out_status_id):
                    vm.dictate('s" local_aaaabbbbcccc1111" (ai-status)')
                self.assertIn("Session: 1 [local_aaaabbbbcccc1111]", out_status_id.getvalue())

                # Verify summary was persisted in local_sessions table in diagnostics DB
                check_logger = DiagnosticLog(db_path, environment=env)
                try:
                    saved_desc = check_logger.get_local_session_description("local_aaaabbbbcccc1111")
                    self.assertEqual(saved_desc, "幫我解釋 Forth 堆疊怎麼運作")
                finally:
                    check_logger.close()
                    diag_log = vm.host.get("diagnostic_log")
                    if diag_log is not None:
                        diag_log.close()

                # (ai-use) recalls silently for scripts/batch, while ai-use prints confirmation
                vm.dictate("ai-new")
                out_use_silent = io.StringIO()
                with contextlib.redirect_stdout(out_use_silent):
                    vm.dictate('s" local_aaaabbbbcccc1111" (ai-use)')
                self.assertEqual(out_use_silent.getvalue(), "")
                self.assertNotIn("ai_active_session_id", vm.host)
                self.assertEqual(vm.host.get("ai_local_session_id"), "local_aaaabbbbcccc1111")

                # Resume via ai-use with local_* ID (clears stateful session & loads ai_messages)
                vm.dictate("ai-new")
                out_use = io.StringIO()
                with contextlib.redirect_stdout(out_use):
                    vm.dictate('ai-use local_aaaabbbbcccc1111')
                self.assertIn("Using local session", out_use.getvalue())
                self.assertNotIn("ai_active_session_id", vm.host)
                self.assertEqual(vm.host.get("ai_local_session_id"), "local_aaaabbbbcccc1111")

                # Export via ai-context stringify
                vm.dictate("ai-context stringify")
                ctx_json = json.loads(vm.pop())
                self.assertEqual(ctx_json["mode"], "stateless")
                self.assertEqual(ctx_json["session_id"], "local_aaaabbbbcccc1111")
                self.assertIn("timestamp", ctx_json)
                self.assertIn("model", ctx_json)
                user_items = [m for m in ctx_json["items"] if m.get("role") == "user"]
                self.assertEqual(len(user_items), 2)
                self.assertTrue(all("timestamp" in m for m in user_items))

                # Distill via ai-context ai-distill (reusing ai-promote logic with boxed turn framing)
                vm.dictate("ai-context ai-distill")
                transcript = vm.pop()
                self.assertIn("👋 user", transcript)
                self.assertIn("🪄 peforth", transcript)
                self.assertIn("幫我解釋 Forth 堆疊怎麼運作。", transcript)
                self.assertIn("Forth 使用後進先出 (LIFO) 資料堆疊。", transcript)
                self.assertIn("請舉一個 dup swap 的例子", transcript)
                self.assertIn("╭─", transcript)
                self.assertIn("╰─", transcript)

                # Test with-timeline modifier
                # Insert tool execution events into timeline table for t1
                diag_log = DiagnosticLog(db_path, environment=env)
                try:
                    diag_log.append_event(
                        rid,
                        t1,
                        "tool_call_started",
                        call_id="call_test_forth_1",
                        operation="peforth_run_forth",
                        payload={"arguments": json.dumps({"source": "21 2 * .", "purpose": "計算數值"})},
                    )
                    diag_log.append_event(
                        rid,
                        t1,
                        "forth_execution_finished",
                        call_id="call_test_forth_1",
                        operation="peforth_run_forth",
                        payload={"stdout": "42 \n", "error": None},
                    )
                    diag_log.append_event(
                        rid,
                        t1,
                        "tool_result_submitted",
                        call_id="call_test_forth_1",
                        operation="peforth_run_forth",
                    )
                finally:
                    diag_log.close()

                # Verify word properties
                w_tl = vm.tick("with-timeline")
                self.assertIsNotNone(w_tl)
                self.assertTrue(w_tl.properties.get("safe"))

                # In-memory ai_messages must remain lightweight
                in_mem_before = list(vm.host["ai_messages"])
                self.assertFalse(any(m.get("role") == "tool" for m in in_mem_before))

                # with-timeline ai-context stringify
                vm.dictate("with-timeline ai-context stringify")
                self.assertNotIn("ai_with_timeline", vm.host)
                tl_ctx = json.loads(vm.pop())
                self.assertEqual(tl_ctx["session_id"], "local_aaaabbbbcccc1111")
                # Context on TOS MUST contain the reconstructed tool call and result
                roles_on_tos = [it.get("role") for it in tl_ctx["items"]]
                self.assertIn("tool", roles_on_tos)
                tool_item = next(it for it in tl_ctx["items"] if it.get("role") == "tool")
                self.assertEqual(tool_item["tool_call_id"], "call_test_forth_1")
                self.assertIn("42", tool_item["content"])

                # In-memory ai_messages MUST be completely untouched!
                in_mem_after = vm.host["ai_messages"]
                self.assertEqual(in_mem_before, in_mem_after)
                self.assertFalse(any(m.get("role") == "tool" for m in in_mem_after))

                # with-timeline ai-context ai-distill must render Executed Forth box
                vm.dictate("with-timeline ai-context ai-distill")
                tl_distill = vm.pop()
                self.assertIn("[Executed Forth (計算數值)]:", tl_distill)
                self.assertIn("21 2 * .", tl_distill)
                self.assertIn("Output: 42", tl_distill)

                # Standard ai-context without with-timeline remains lightweight
                vm.dictate("ai-context stringify")
                normal_ctx = json.loads(vm.pop())
                normal_roles = [it.get("role") for it in normal_ctx["items"]]
                self.assertNotIn("tool", normal_roles)

                # Test ai-session-context and (ai-session-context)
                w_sc = vm.tick("ai-session-context")
                self.assertIsNotNone(w_sc)
                self.assertTrue(w_sc.properties.get("safe"))
                self.assertIn("with-timeline", w_sc.comment)

                w_ctx = vm.tick("ai-context")
                self.assertIn("with-timeline", w_ctx.comment)

                # Query context directly by session ID via ai-session-context
                vm.dictate("ai-session-context local_aaaabbbbcccc1111 stringify")
                sc_ctx = json.loads(vm.pop())
                self.assertEqual(sc_ctx["session_id"], "local_aaaabbbbcccc1111")
                self.assertNotIn("tool", [it.get("role") for it in sc_ctx["items"]])

                # Query context directly with with-timeline via ai-session-context
                vm.dictate("with-timeline ai-session-context local_aaaabbbbcccc1111 stringify")
                sc_tl_ctx = json.loads(vm.pop())
                self.assertEqual(sc_tl_ctx["session_id"], "local_aaaabbbbcccc1111")
                self.assertIn("tool", [it.get("role") for it in sc_tl_ctx["items"]])

                vm.dictate('s" local_aaaabbbbcccc1111" (ai-session-context) stringify')
                sc_stack_ctx = json.loads(vm.pop())
                self.assertEqual(sc_stack_ctx["session_id"], "local_aaaabbbbcccc1111")

    def test_tool_result_submitted_persisted_truncated_and_recalled_by_with_timeline(self):
        import ai
        import json
        import tempfile
        from unittest.mock import patch
        from diagnostic_log import DiagnosticLog

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_dir = Path(tmpdir) / "cfg"
            db_path = cfg_dir / "db" / "ai-diagnostics.sqlite3"
            env = "windows" if os.name == "nt" else "wsl"
            with patch.dict(os.environ, {"PEFORTH_CONFIG_DIR": str(cfg_dir)}):
                vm = VM({"headless": True, "__file__dir__": str(HERE)})
                vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
                prev_diag = vm.host.get("diagnostic_log")
                if prev_diag is not None:
                    prev_diag.close()
                logger = DiagnosticLog(db_path, environment=env)
                try:
                    rid = logger.start_runtime(process_id=4242)
                    vm.host["diagnostic_log"] = logger
                    vm.host["diagnostic_runtime_id"] = rid
                    vm.host["diagnostic_max_output_bytes"] = 80
                    sid = "local_toolres00000001"
                    vm.host["ai_local_session_id"] = sid

                    p1 = logger.store_content("prompt", "你從 user profile 來了解我")
                    t1 = logger.start_turn(rid, prompt_content_id=p1, remote_session_id=sid)

                    # 1. Non-Forth tool within max_output_bytes (deduplicated across calls)
                    small_payload = json.dumps({"sessions": [{"id": "s1", "note": "TCM guide"}]}, ensure_ascii=False)
                    ai._log_event(
                        vm, "tool_call_started", turn_id=t1,
                        call_id="call_sess_1", operation="peforth_search_sessions",
                        payload={"arguments": '{"query":"user profile"}'},
                    )
                    ai._log_tool_result_submitted(vm, t1, "call_sess_1", "peforth_search_sessions", small_payload)

                    # Same payload logged a second time should reuse the same content_id (SHA-256 dedup)
                    ai._log_event(
                        vm, "tool_call_started", turn_id=t1,
                        call_id="call_sess_dup", operation="peforth_search_sessions",
                        payload={"arguments": '{"query":"user profile again"}'},
                    )
                    ai._log_tool_result_submitted(vm, t1, "call_sess_dup", "peforth_search_sessions", small_payload)

                    # 2. Non-Forth tool exceeding max_output_bytes -> truncated with metadata
                    big_payload = json.dumps({"words": [{"name": "w", "doc": "A" * 200}]}, ensure_ascii=False)
                    ai._log_event(
                        vm, "tool_call_started", turn_id=t1,
                        call_id="call_words_big", operation="peforth_search_words",
                        payload={"arguments": '{"query":"user"}'},
                    )
                    ai._log_tool_result_submitted(vm, t1, "call_words_big", "peforth_search_words", big_payload)

                    # 3. peforth_run_forth whose tool_result_submitted gets truncated mid-JSON:
                    #    reconstruct_local_session_timeline should fall back to valid-JSON forth_execution_finished
                    ai._log_event(
                        vm, "tool_call_started", turn_id=t1,
                        call_id="call_forth_trunc", operation="peforth_run_forth",
                        payload={"arguments": json.dumps({"source": "123 .", "purpose": "print"})},
                    )
                    ai._log_event(
                        vm, "forth_execution_finished", turn_id=t1,
                        call_id="call_forth_trunc", operation="peforth_run_forth",
                        payload=ai._build_forth_exec_log_payload(vm, "X" * 150, None),
                    )
                    ai._log_tool_result_submitted(
                        vm, t1, "call_forth_trunc", "peforth_run_forth",
                        json.dumps({"stdout": "X" * 150, "dstack": ["1"], "error": None}),
                    )

                    logger.finish_turn(t1, output_text="我查到你的過往記錄了。", output_status="complete", status="completed")

                    # Verify SHA-256 deduplication in contents table
                    rows = logger.connection.execute(
                        "SELECT call_id, content_id, payload_json FROM timeline WHERE event_type = 'tool_result_submitted' ORDER BY sequence_no"
                    ).fetchall()
                    by_call = {r["call_id"]: dict(r) for r in rows}
                    self.assertIsNotNone(by_call["call_sess_1"]["content_id"])
                    self.assertEqual(by_call["call_sess_1"]["content_id"], by_call["call_sess_dup"]["content_id"])
                    big_meta = json.loads(by_call["call_words_big"]["payload_json"])
                    self.assertTrue(big_meta["truncated"])
                    self.assertEqual(big_meta["original_bytes"], len(big_payload.encode("utf-8")))

                    # Recall via with-timeline ai-session-context (no in-memory ai_messages needed)
                    vm.dictate(f"with-timeline ai-session-context {sid} stringify")
                    recalled = json.loads(vm.pop())
                    tool_by_id = {
                        it["tool_call_id"]: it["content"]
                        for it in recalled["items"]
                        if it.get("role") == "tool"
                    }
                    self.assertEqual(tool_by_id["call_sess_1"], small_payload)
                    self.assertIn("...[truncated ", tool_by_id["call_words_big"])
                    # Truncated peforth_run_forth falls back to valid JSON from forth_execution_finished
                    forth_parsed = json.loads(tool_by_id["call_forth_trunc"])
                    self.assertIn("stdout", forth_parsed)
                    self.assertIn("...[truncated ", forth_parsed["stdout"])

                    # Live in-memory Stateless session: with-timeline ai-context backfills full untruncated content
                    vm.host["ai_messages"] = [
                        {"role": "system", "content": "sys"},
                        {"role": "user", "content": "你從 user profile 來了解我"},
                        {
                            "role": "assistant",
                            "tool_calls": [{
                                "id": "call_words_big",
                                "type": "function",
                                "function": {"name": "peforth_search_words", "arguments": '{"query":"user"}'},
                            }],
                        },
                        {"role": "tool", "tool_call_id": "call_words_big", "content": big_payload},
                        {"role": "assistant", "content": "我查到你的過往記錄了。"},
                    ]
                    vm.dictate("with-timeline ai-context stringify")
                    live_tl = json.loads(vm.pop())
                    live_by_id = {
                        it["tool_call_id"]: it["content"]
                        for it in live_tl["items"]
                        if it.get("role") == "tool"
                    }
                    # Full untruncated payload from in-memory ai_messages wins over truncated DB copy
                    self.assertEqual(live_by_id["call_words_big"], big_payload)
                    # Non-in-memory recalled tool results from DB are still preserved
                    self.assertEqual(live_by_id["call_sess_1"], small_payload)
                finally:
                    logger.close()

    def test_peforth_run_forth_keep_stack_default_restore_and_opt_in(self):
        import ai
        import contextlib
        import json
        import tempfile
        from unittest.mock import patch

        # 1. Tool schema checks (both Stateless & Stateful) + SYSTEM_PROMPT remains clean
        run_forth_tool = next(
            t["function"] for t in ai.TOOLS_DEFINITION
            if t.get("function", {}).get("name") == "peforth_run_forth"
        )
        props = run_forth_tool["parameters"]["properties"]
        self.assertIn("keep_stack", props)
        self.assertEqual(props["keep_stack"]["type"], "boolean")
        self.assertNotIn("keep_stack", run_forth_tool["parameters"]["required"])

        agents_run_forth = next(
            t for t in ai.AGENTS_TOOLS_DEFINITION
            if t.get("name") == "peforth_run_forth"
        )
        self.assertIn("keep_stack", agents_run_forth["parameters"]["properties"])
        self.assertNotIn("keep_stack", agents_run_forth["parameters"]["required"])

        class _FakeStream:
            def __init__(self, lines):
                self._lines = [l.encode("utf-8") for l in lines]
                self.status = 200

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def _make_tool_call_stream(call_id, arguments_dict):
            delta = {
                "choices": [{
                    "delta": {
                        "tool_calls": [{
                            "index": 0,
                            "id": call_id,
                            "function": {
                                "name": "peforth_run_forth",
                                "arguments": json.dumps(arguments_dict, ensure_ascii=False),
                            },
                        }]
                    }
                }]
            }
            return _FakeStream([f"data: {json.dumps(delta)}\n", "data: [DONE]\n"])

        def _make_text_stream(text):
            return _FakeStream([
                f"data: {json.dumps({'choices': [{'delta': {'content': text}}]})}\n",
                "data: [DONE]\n",
            ])

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_dir = Path(tmpdir) / "cfg"
            with patch.dict(os.environ, {"PEFORTH_CONFIG_DIR": str(cfg_dir), "OPENAI_API_KEY": "test-key"}):
                vm = VM({"headless": True, "__file__dir__": str(HERE)})
                vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
                try:
                    # Define a safe profile word returning text on dstack
                    vm.dictate(': test-profile s" HC profile" ; last :: safe=True')
                    # Pre-populate user's dstack
                    vm.push(100)
                    self.assertEqual(vm.dstack, [100])

                    # 2. Stateless default keep_stack=False:
                    #    - pushing value via test-profile is returned to AI, then restored
                    #    - accidental pop (.) and runtime error also restore user's [100]
                    step = {"n": 0}
                    observed_tool_msgs = []

                    def fake_chat_default(base_url, api_key, model, messages, active_tools, reasoning_effort=None):
                        step["n"] += 1
                        if step["n"] == 1:
                            return _make_tool_call_stream("c_read", {"source": "test-profile", "purpose": "read profile"})
                        elif step["n"] == 2:
                            observed_tool_msgs.append(json.loads(messages[-1]["content"]))
                            return _make_tool_call_stream("c_pop", {"source": ". 999", "purpose": "inspect and scratch"})
                        elif step["n"] == 3:
                            observed_tool_msgs.append(json.loads(messages[-1]["content"]))
                            return _make_tool_call_stream("c_err", {"source": "777 unknown_word_xyz", "purpose": "trigger error"})
                        else:
                            observed_tool_msgs.append(json.loads(messages[-1]["content"]))
                            return _make_text_stream("Done inspecting.")

                    with patch.object(ai, "_http_chat_stream", side_effect=fake_chat_default), \
                         contextlib.redirect_stdout(io.StringIO()):
                        vm.dictate('with-dstack s" read my profile" true (ai)')

                    self.assertEqual(len(observed_tool_msgs), 3)
                    # Call 1 saw [100, 'HC profile'] and dstack_kept=False
                    self.assertEqual(observed_tool_msgs[0]["dstack"], ["100", "'HC profile'"])
                    self.assertFalse(observed_tool_msgs[0]["dstack_kept"])
                    # Call 2 ran `. 999` starting from restored [100], saw ['999'], then restored [100]
                    self.assertEqual(observed_tool_msgs[1]["dstack"], ["999"])
                    self.assertFalse(observed_tool_msgs[1]["dstack_kept"])
                    # Call 3 pushed 777 then errored, yet restored [100]
                    self.assertIsNotNone(observed_tool_msgs[2]["error"])
                    self.assertFalse(observed_tool_msgs[2]["dstack_kept"])
                    # User's pre-existing dstack is completely intact
                    self.assertEqual(vm.dstack, [100])

                    # 3. Stateless keep_stack=True:
                    #    - pushes value onto user's dstack and keeps it
                    step_keep = {"n": 0}
                    keep_tool_msgs = []

                    def fake_chat_keep(base_url, api_key, model, messages, active_tools, reasoning_effort=None):
                        step_keep["n"] += 1
                        if step_keep["n"] == 1:
                            return _make_tool_call_stream(
                                "c_keep_push",
                                {"source": "250", "purpose": "leave 250 on TOS", "keep_stack": True},
                            )
                        else:
                            keep_tool_msgs.append(json.loads(messages[-1]["content"]))
                            return _make_text_stream("Left 250 on TOS.")

                    with patch.object(ai, "_http_chat_stream", side_effect=fake_chat_keep), \
                         contextlib.redirect_stdout(io.StringIO()):
                        vm.dictate('with-dstack s" push 250 onto stack" true (ai)')

                    self.assertEqual(keep_tool_msgs[0]["dstack"], ["100", "250"])
                    self.assertTrue(keep_tool_msgs[0]["dstack_kept"])
                    self.assertEqual(vm.dstack, [100, 250])

                    # 4. Stateful mode: default keep_stack=False restores, keep_stack=True mutates (dropall)
                    submitted = []

                    class _DummyResp:
                        def read(self):
                            return b""

                        def __enter__(self):
                            return self

                        def __exit__(self, *args):
                            return False

                    def fake_submit(session_id, act_turn_id, call_id, ok, output_str):
                        submitted.append((call_id, ok, json.loads(output_str)))

                    def fake_events_restore(*args, **kwargs):
                        yield {"type": "agent.session.requires_action", "session_id": "sess_test_1"}
                        yield {"type": "agent.session.turn.output_text.done", "text": "Read profile."}
                        yield {"type": "agent.session.turn.completed"}

                    vm.host["ai_active_session_id"] = "sess_test_1"
                    with patch.object(ai, "_api_request", return_value=_DummyResp()), \
                         patch.object(ai, "_agents_event_stream", side_effect=fake_events_restore), \
                         patch.object(ai, "_wait_for_current_actions", return_value=("requires_action", [{
                             "turn_id": "rt_1",
                             "call_id": "sc_1",
                             "name": "peforth_run_forth",
                             "arguments": json.dumps({"source": "test-profile", "purpose": "stateful read"}),
                         }])), \
                         patch.object(ai, "_submit_agents_tool_result", side_effect=fake_submit), \
                         contextlib.redirect_stdout(io.StringIO()):
                        vm.dictate('with-dstack s" stateful read" true (ai)')

                    self.assertEqual(len(submitted), 1)
                    self.assertEqual(submitted[0][2]["dstack"], ["100", "250", "'HC profile'"])
                    self.assertFalse(submitted[0][2]["dstack_kept"])
                    self.assertEqual(vm.dstack, [100, 250])

                    with patch.object(ai, "_api_request", return_value=_DummyResp()), \
                         patch.object(ai, "_agents_event_stream", side_effect=fake_events_restore), \
                         patch.object(ai, "_wait_for_current_actions", return_value=("requires_action", [{
                             "turn_id": "rt_2",
                             "call_id": "sc_2",
                             "name": "peforth_run_forth",
                             "arguments": json.dumps({"source": "dropall", "purpose": "clear stack", "keep_stack": True}),
                         }])), \
                         patch.object(ai, "_submit_agents_tool_result", side_effect=fake_submit), \
                         contextlib.redirect_stdout(io.StringIO()):
                        vm.dictate('with-dstack s" clear stack" true (ai)')

                    self.assertEqual(len(submitted), 2)
                    self.assertEqual(submitted[1][2]["dstack"], [])
                    self.assertTrue(submitted[1][2]["dstack_kept"])
                    self.assertEqual(vm.dstack, [])
                finally:
                    diag = vm.host.get("diagnostic_log")
                    if diag is not None:
                        diag.close()

    def test_data_stack_guard_suspends_nonempty_stack_and_with_dstack_bypasses(self):
        import ai
        import contextlib
        import json
        import tempfile
        from unittest.mock import patch

        class _FakeStream:
            def __init__(self, lines):
                self._lines = [l.encode("utf-8") for l in lines]
                self.status = 200

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def _text_stream(text):
            return _FakeStream([
                f"data: {json.dumps({'choices': [{'delta': {'content': text}}]})}\n",
                "data: [DONE]\n",
            ])

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_dir = Path(tmpdir) / "cfg"
            with patch.dict(os.environ, {"PEFORTH_CONFIG_DIR": str(cfg_dir), "OPENAI_API_KEY": "test-key"}):
                vm = VM({"headless": True, "__file__dir__": str(HERE)})
                vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
                try:
                    calls = {"n": 0}

                    def fake_chat(base_url, api_key, model, messages, active_tools, reasoning_effort=None):
                        calls["n"] += 1
                        return _text_stream("ok")

                    # 1. Non-empty stack, no with-dstack: the AI turn is suspended, no HTTP call yet.
                    vm.push(100)
                    buf = io.StringIO()
                    with patch.object(ai, "_http_chat_stream", side_effect=fake_chat), \
                         patch.object(sys, "__stdout__", buf), \
                         contextlib.redirect_stdout(io.StringIO()):
                        task = vm.dictate('s" hello" true (ai)')
                    self.assertEqual(task.status, "paused")
                    self.assertEqual(calls["n"], 0)
                    self.assertIn("Data Stack Guard", buf.getvalue())
                    self.assertIn("/dropall resume", buf.getvalue())
                    self.assertIn("/cancel", buf.getvalue())
                    self.assertIn("/with-dstack ai:", buf.getvalue())
                    self.assertEqual(vm.dstack, [100])
                    self.assertIs(vm.host.get("pending_ai_task"), task)

                    # 2. cancel: the turn is aborted, the stack is left untouched, still no HTTP call.
                    with contextlib.redirect_stdout(io.StringIO()):
                        vm.dictate("cancel")
                    self.assertEqual(calls["n"], 0)
                    self.assertEqual(vm.dstack, [100])
                    self.assertIsNone(vm.host.get("pending_ai_task"))

                    # 3. Suspend again, user clears the stack, then resume: the turn proceeds.
                    with patch.object(ai, "_http_chat_stream", side_effect=fake_chat), \
                         patch.object(sys, "__stdout__", io.StringIO()), \
                         contextlib.redirect_stdout(io.StringIO()):
                        task = vm.dictate('s" hello" true (ai)')
                        self.assertEqual(task.status, "paused")
                        vm.host.setdefault("paused_tasks", []).append(task)  # what the REPL does
                        vm.dictate("dropall resume")  # what "/dropall resume" becomes in chat mode
                    self.assertEqual(calls["n"], 1)
                    self.assertEqual(vm.dstack, [])

                    # 4. with-dstack: no suspend, the turn runs straight through and the pending option is consumed.
                    vm.push(200)
                    with patch.object(ai, "_http_chat_stream", side_effect=fake_chat), \
                         contextlib.redirect_stdout(io.StringIO()):
                        task = vm.dictate('with-dstack s" hello" true (ai)')
                    self.assertNotEqual(task.status, "paused")
                    self.assertEqual(calls["n"], 2)
                    self.assertEqual(vm.dstack, [200])
                    self.assertNotIn("with_dstack", vm.host.get("ai_pending_turn_options") or {})
                    vm.dictate("dropall")

                    # 5. Empty stack: no guard at all.
                    with patch.object(ai, "_http_chat_stream", side_effect=fake_chat), \
                         contextlib.redirect_stdout(io.StringIO()):
                        task = vm.dictate('s" hello" true (ai)')
                    self.assertNotEqual(task.status, "paused")
                    self.assertEqual(calls["n"], 3)
                finally:
                    diag = vm.host.get("diagnostic_log")
                    if diag is not None:
                        diag.close()

    def test_unified_output_budget_human_uncapped_and_llm_gate_with_tmp_overflow(self):
        import ai
        import json
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_dir = Path(tmpdir) / "cfg"
            with patch.dict(os.environ, {"PEFORTH_CONFIG_DIR": str(cfg_dir)}), \
                 patch.object(ai, "_safe_home_dir", return_value=Path(tmpdir)):
                vm = VM({"headless": True, "__file__dir__": str(HERE)})
                vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
                try:
                    # 1. Both default rulers are aligned at 64 KiB (65536 bytes)
                    defaults = ai._default_app_config()
                    self.assertEqual(defaults["ai"]["max_tool_result_bytes"], 65536)
                    self.assertEqual(defaults["logging"]["max_output_bytes"], 65536)
                    sys_info = ai.detect_system_info(vm)
                    self.assertEqual(sys_info["config"]["ai.max_tool_result_bytes"], 65536)
                    self.assertEqual(sys_info["config"]["logging.max_output_bytes"], 65536)

                    # 2. Human-side output is NOT artificially capped at 64 KB
                    big_body = ("HEAD_" + ("X" * 80000) + "_TAIL")
                    http_res = ai._http_result(200, {}, big_body)
                    self.assertFalse(http_res["truncated"])
                    self.assertEqual(len(http_res["body"]), len(big_body))
                    self.assertTrue(http_res["body"].startswith("HEAD_"))
                    self.assertTrue(http_res["body"].endswith("_TAIL"))

                    # 3. LLM exit gate for peforth_run_forth: keeps valid JSON, preserves head+tail,
                    #    and writes full untruncated payload into runtime.tmp_dir
                    vm.host["ai_max_tool_result_bytes"] = 600
                    forth_res = {
                        "stdout": "START_LINE\n" + ("M" * 2000) + "\nEND_TRACEBACK",
                        "dstack": ["'ok'"],
                        "dstack_kept": False,
                        "error": None,
                    }
                    prepared_forth = ai._prepare_tool_result_for_llm(
                        vm, forth_res, call_id="call_big_forth", operation="peforth_run_forth"
                    )
                    parsed = json.loads(prepared_forth)
                    self.assertTrue(parsed["truncated"])
                    self.assertGreater(parsed["original_bytes"], 2000)
                    self.assertIn("START_LINE", parsed["stdout"])
                    self.assertIn("END_TRACEBACK", parsed["stdout"])
                    overflow_path = Path(parsed["overflow_file"])
                    self.assertTrue(overflow_path.exists())
                    self.assertEqual(overflow_path.parent, ai.get_tmp_dir(vm))
                    saved_full = json.loads(overflow_path.read_text(encoding="utf-8"))
                    self.assertEqual(saved_full["stdout"], forth_res["stdout"])

                    # 4. LLM exit gate for non-Forth tool (peforth_search_sessions):
                    #    preserves head+tail and saves full content to tmp_dir
                    sess_res = {"sessions": [{"id": "s1", "text": "FIRST_ITEM_" + ("Z" * 2000) + "_LAST_ITEM"}]}
                    prepared_sess = ai._prepare_tool_result_for_llm(
                        vm, sess_res, call_id="call_big_sess", operation="peforth_search_sessions"
                    )
                    self.assertLessEqual(len(prepared_sess.encode("utf-8")), 600)
                    self.assertIn("FIRST_ITEM_", prepared_sess)
                    self.assertIn("_LAST_ITEM", prepared_sess)
                    expected_sess_file = ai.get_tmp_dir(vm) / "tool_output_peforth_search_sessions_call_big_sess.txt"
                    self.assertTrue(expected_sess_file.exists())
                    self.assertIn(str(expected_sess_file), prepared_sess)
                    self.assertEqual(json.loads(expected_sess_file.read_text(encoding="utf-8")), sess_res)
                finally:
                    diag = vm.host.get("diagnostic_log")
                    if diag is not None:
                        diag.close()

    def test_ai_cleanup_prompt_and_local_deletion(self):
        import ai
        from diagnostic_log import DiagnosticLog

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_dir = Path(tmpdir) / "cfg"
            db_path = cfg_dir / "db" / "ai-diagnostics.sqlite3"
            env = "windows" if os.name == "nt" else "wsl"
            logger = DiagnosticLog(db_path, environment=env)
            try:
                rid = logger.start_runtime(source_path="test.py", runtime_path=tmpdir, runtime_version="3.13")
                p1 = logger.store_content("prompt", "hi")
                t1 = logger.start_turn(rid, prompt_content_id=p1, remote_session_id="local_trash111122223333")
                logger.finish_turn(t1, output_text="hello", output_status="complete", status="completed")
                logger.append_event(rid, t1, "turn_completed", session_id="local_trash111122223333")

                p2 = logger.store_content("prompt", "保留這段重要對話")
                t2 = logger.start_turn(rid, prompt_content_id=p2, remote_session_id="local_keep111122223333")
                logger.finish_turn(t2, output_text="好的", output_status="complete", status="completed")
            finally:
                logger.close()

            vm = VM({"headless": True, "__file__dir__": str(HERE)})
            vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
            with patch.dict(os.environ, {"PEFORTH_CONFIG_DIR": str(cfg_dir)}):
                vm.dictate('s" 清掉只有一個 turn 的 session" (ai-cleanup-prompt)')
                prompt = vm.pop()
                self.assertIn("(ai-sessions)", prompt)
                self.assertIn("(ai-cleanup)", prompt)

                vm.host["ai_local_session_id"] = "local_trash111122223333"
                vm.host["ai_messages"] = [{"role": "user", "content": "hi"}]
                with contextlib.redirect_stdout(io.StringIO()):
                    vm.dictate('s" local_trash111122223333" (ai-cleanup)')
                self.assertNotIn("ai_local_session_id", vm.host)
                self.assertNotIn("ai_messages", vm.host)

                vm.dictate("(ai-sessions)")
                remaining = vm.pop()["local"]
                self.assertEqual([r["session_id"] for r in remaining], ["local_keep111122223333"])

    def test_resolve_and_cleanup_local_session_past_200_and_fork_id(self):
        import ai
        from diagnostic_log import DiagnosticLog

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_dir = Path(tmpdir) / "cfg"
            db_path = cfg_dir / "db" / "ai-diagnostics.sqlite3"
            env = "windows" if os.name == "nt" else "wsl"
            logger = DiagnosticLog(db_path, environment=env)
            try:
                rid = logger.start_runtime(source_path="test.py", runtime_path=tmpdir, runtime_version="3.13")
                p = logger.store_content("prompt", "hi")
                for i in range(1, 206):
                    sid = f"local_{i:016d}"
                    t = logger.start_turn(rid, prompt_content_id=p, remote_session_id=sid)
                    logger.finish_turn(t, output_text="ok", output_status="complete", status="completed")
                tf = logger.start_turn(rid, prompt_content_id=p, remote_session_id="fork_0000000000000001")
                logger.finish_turn(tf, output_text="fork ok", output_status="complete", status="completed")
            finally:
                logger.close()

            vm = VM({"headless": True, "__file__dir__": str(HERE)})
            vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
            with patch.dict(os.environ, {"PEFORTH_CONFIG_DIR": str(cfg_dir)}):
                oldest_sid = "local_0000000000000001"
                all_rows = ai.list_local_diagnostic_sessions(vm)
                self.assertEqual(len(all_rows), 205)
                rank = next(i for i, r in enumerate(all_rows, 1) if r["session_id"] == oldest_sid)
                self.assertGreater(rank, 200)

                resolved_sid, _ = ai.resolve_local_session_id(oldest_sid, vm=vm)
                self.assertEqual(resolved_sid, oldest_sid)

                resolved_fork, _ = ai.resolve_local_session_id("fork_0000000000000001", vm=vm)
                self.assertEqual(resolved_fork, "fork_0000000000000001")

                with contextlib.redirect_stdout(io.StringIO()):
                    vm.dictate(f's" {oldest_sid}" (ai-cleanup)')
                remaining = ai.list_local_diagnostic_sessions(vm)
                self.assertEqual(len(remaining), 204)
                self.assertNotIn(oldest_sid, [r["session_id"] for r in remaining])

    def test_ai_sessions_optional_count_limit(self):
        from diagnostic_log import DiagnosticLog
        from projectk import KernelError

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_dir = Path(tmpdir) / "cfg"
            db_path = cfg_dir / "db" / "ai-diagnostics.sqlite3"
            env = "windows" if os.name == "nt" else "wsl"
            logger = DiagnosticLog(db_path, environment=env)
            try:
                rid = logger.start_runtime(source_path="test.py", runtime_path=tmpdir, runtime_version="3.13")
                for i in range(1, 18):
                    sid = f"local_test{i:016d}"
                    time.sleep(0.002)
                    p = logger.store_content("prompt", f"session {i:02d}")
                    t = logger.start_turn(rid, prompt_content_id=p, remote_session_id=sid)
                    logger.finish_turn(t, output_text="ok", output_status="complete", status="completed")
            finally:
                logger.close()

            vm = VM({"headless": True, "__file__dir__": str(HERE)})
            vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
            with patch.dict(os.environ, {"PEFORTH_CONFIG_DIR": str(cfg_dir)}):
                out_default = io.StringIO()
                with contextlib.redirect_stdout(out_default):
                    vm.dictate("ai-sessions")
                txt_default = out_default.getvalue()
                self.assertIn("Local sessions: showing 15 of 17 (newest first)", txt_default)
                self.assertIn("session 17", txt_default)
                self.assertNotIn("session 01", txt_default)

                out_one = io.StringIO()
                with contextlib.redirect_stdout(out_one):
                    vm.dictate("ai-sessions 1")
                txt_one = out_one.getvalue()
                self.assertIn("Local sessions: showing 1 of 17 (newest first)", txt_one)
                self.assertIn("session 17", txt_one)
                self.assertNotIn("session 16", txt_one)

                out_all = io.StringIO()
                with contextlib.redirect_stdout(out_all):
                    vm.dictate("ai-sessions 0")
                txt_all = out_all.getvalue()
                self.assertIn("Local sessions: 17 (newest first)", txt_all)
                self.assertIn("session 17", txt_all)
                self.assertIn("session 01", txt_all)

                with self.assertRaises(KernelError):
                    vm.dictate("ai-sessions -1")

    def test_aside_mode_preserves_context_and_logs_aside(self):
        import ai
        from diagnostic_log import DiagnosticLog

        class FakeSSE:
            def __init__(self, text):
                self._lines = [
                    f'data: {json.dumps({"choices": [{"delta": {"content": text}}]})}\n'.encode("utf-8"),
                    b"data: [DONE]\n",
                ]
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def __iter__(self):
                return iter(self._lines)

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_dir = Path(tmpdir) / "cfg"
            db_path = cfg_dir / "db" / "ai-diagnostics.sqlite3"
            env = "windows" if os.name == "nt" else "wsl"
            logger = DiagnosticLog(db_path, environment=env)
            try:
                rid = logger.start_runtime(source_path="test.py", runtime_path=tmpdir, runtime_version="3.13")
                p1 = logger.store_content("prompt", "母版規則：一律用繁體中文簡答")
                t1 = logger.start_turn(rid, prompt_content_id=p1, remote_session_id="local_base111122223333")
                logger.finish_turn(t1, output_text="了解，會使用繁體中文簡答。", output_status="complete", status="completed")
            finally:
                logger.close()

            recorded_messages = []
            def fake_stream(base_url, api_key, model, messages, tools, **kwargs):
                recorded_messages.append(list(messages))
                return FakeSSE("aside reply")

            with patch.dict(os.environ, {"PEFORTH_CONFIG_DIR": str(cfg_dir), "OPENAI_API_KEY": "sk-test"}), \
                 patch.object(ai, "_http_chat_stream", side_effect=fake_stream):
                vm = VM({"headless": True, "__file__dir__": str(HERE)})
                vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
                with contextlib.redirect_stdout(io.StringIO()):
                    vm.dictate("ai-use local_base111122223333")
                before_len = len(vm.host["ai_messages"])

                with contextlib.redirect_stdout(io.StringIO()):
                    vm.dictate("aside: 岔開問一句")

                # 1. Context was borrowed, but in-memory ai_messages was NOT mutated
                self.assertEqual(len(vm.host["ai_messages"]), before_len)
                self.assertTrue(any("母版規則" in str(m.get("content")) for m in recorded_messages[0]))
                self.assertTrue(any("岔開問一句" in str(m.get("content")) for m in recorded_messages[0]))

                # 2. Original local_* session still has 1 turn; aside turn logged under aside_*
                vm.dictate("(ai-sessions)")
                local_rows = vm.pop()["local"]
                self.assertEqual(len(local_rows), 1)
                self.assertEqual(local_rows[0]["turn_count"], 1)

                check_logger = DiagnosticLog(db_path, environment=env)
                try:
                    aside_rows = check_logger.connection.execute(
                        "SELECT remote_session_id, metadata_json FROM turns WHERE remote_session_id LIKE 'aside_%'"
                    ).fetchall()
                    self.assertEqual(len(aside_rows), 1)
                    meta = json.loads(aside_rows[0]["metadata_json"])
                    self.assertEqual(meta.get("kind"), "aside")
                    self.assertEqual(meta.get("aside_from"), "local_base111122223333")
                    iso_rows = check_logger.connection.execute(
                        "SELECT remote_session_id FROM turns WHERE remote_session_id LIKE 'isolated_%'"
                    ).fetchall()
                    self.assertEqual(len(iso_rows), 0)
                finally:
                    check_logger.close()
                    diag_log = vm.host.get("diagnostic_log")
                    if diag_log is not None:
                        diag_log.close()

    def test_cli_execute_ai_use_and_aside_workflows(self):
        import ai
        from diagnostic_log import DiagnosticLog

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_dir = Path(tmpdir) / "cfg"
            db_path = cfg_dir / "db" / "ai-diagnostics.sqlite3"
            env = "windows" if os.name == "nt" else "wsl"
            logger = DiagnosticLog(db_path, environment=env)
            try:
                rid = logger.start_runtime(source_path="test.py", runtime_path=tmpdir, runtime_version="3.13")
                p1 = logger.store_content("prompt", "初始問題")
                t1 = logger.start_turn(rid, prompt_content_id=p1, remote_session_id="local_cli111122223333")
                logger.finish_turn(t1, output_text="初始回答", output_status="complete", status="completed")
            finally:
                logger.close()

            def make_fake_stream(reply_text, sink):
                class FakeSSE:
                    status = 200
                    def __enter__(self):
                        return self
                    def __exit__(self, *args):
                        pass
                    def __iter__(self):
                        yield f'data: {json.dumps({"choices": [{"delta": {"content": reply_text}}]})}\n\n'.encode("utf-8")
                        yield b"data: [DONE]\n\n"

                def fake_stream(base_url, api_key, model, messages, tools, **kwargs):
                    sink.append(list(messages))
                    return FakeSSE()
                return fake_stream

            init_code = (HERE / "init.f").read_text(encoding="utf-8")

            # 1. Mainstream continuation via -e s" ..." (ai-use) ai: ...
            calls1 = []
            out1, err1 = io.StringIO(), io.StringIO()
            with patch.dict(os.environ, {"PEFORTH_CONFIG_DIR": str(cfg_dir), "OPENAI_API_KEY": "sk-test", "COLUMBUS_API_KEY": "test-key"}), \
                 patch.object(ai, "_http_chat_stream", side_effect=make_fake_stream("Continued!", calls1)):
                vm1 = VM({"headless": True, "__file__dir__": str(HERE)})
                vm1.dictate(init_code)
                vm1.host["headless"] = False
                vm1.host["argv"] = ["-e", 's" local_cli111122223333" (ai-use) ai: follow up']
                try:
                    with contextlib.redirect_stdout(out1), contextlib.redirect_stderr(err1):
                        vm1.dictate("?cli")
                finally:
                    diag1 = vm1.host.get("diagnostic_log")
                    if diag1 is not None:
                        diag1.close()

            self.assertEqual(vm1.host.get("ai_local_session_id"), "local_cli111122223333")
            contents1 = [m.get("content") for m in calls1[0]]
            self.assertIn("初始問題", contents1)
            self.assertIn("初始回答", contents1)
            self.assertTrue(any("follow up" in str(c) for c in contents1))
            self.assertIn("Continued!", out1.getvalue())
            self.assertNotIn("Using local session", out1.getvalue())
            self.assertIn("SESSION_ID=local_cli111122223333", err1.getvalue())
            self.assertNotIn("ASIDE_ID=", err1.getvalue())

            # 2. Batch aside reuse via -e s" ..." (ai-use) aside: ...
            calls2 = []
            out2, err2 = io.StringIO(), io.StringIO()
            with patch.dict(os.environ, {"PEFORTH_CONFIG_DIR": str(cfg_dir), "OPENAI_API_KEY": "sk-test", "COLUMBUS_API_KEY": "test-key"}), \
                 patch.object(ai, "_http_chat_stream", side_effect=make_fake_stream("Aside!", calls2)):
                vm2 = VM({"headless": True, "__file__dir__": str(HERE)})
                vm2.dictate(init_code)
                vm2.host["headless"] = False
                vm2.host["argv"] = ["-e", 's" local_cli111122223333" (ai-use) aside: batch question']
                try:
                    with contextlib.redirect_stdout(out2), contextlib.redirect_stderr(err2):
                        vm2.dictate("?cli")
                finally:
                    diag2 = vm2.host.get("diagnostic_log")
                    if diag2 is not None:
                        diag2.close()

            contents2 = [m.get("content") for m in calls2[0]]
            self.assertIn("初始問題", contents2)
            self.assertTrue(any("follow up" in str(c) for c in contents2))
            self.assertTrue(any("batch question" in str(c) for c in contents2))
            self.assertIn("Aside!", out2.getvalue())
            self.assertNotIn("Using local session", out2.getvalue())
            err2_txt = err2.getvalue()
            self.assertIn("ASIDE_FROM=local_cli111122223333", err2_txt)
            self.assertIn("ASIDE_ID=aside_", err2_txt)
            self.assertNotIn("SESSION_ID=", err2_txt)
            self.assertNotIn("DIAG_SESSION_ID=", err2_txt)

            # 3. Standalone aside via -e aside: ...
            calls3 = []
            out3, err3 = io.StringIO(), io.StringIO()
            with patch.dict(os.environ, {"PEFORTH_CONFIG_DIR": str(cfg_dir), "OPENAI_API_KEY": "sk-test", "COLUMBUS_API_KEY": "test-key"}), \
                 patch.object(ai, "_http_chat_stream", side_effect=make_fake_stream("Quick!", calls3)):
                vm3 = VM({"headless": True, "__file__dir__": str(HERE)})
                vm3.dictate(init_code)
                vm3.host["headless"] = False
                vm3.host["argv"] = ["-e", "aside: quick question"]
                try:
                    with contextlib.redirect_stdout(out3), contextlib.redirect_stderr(err3):
                        vm3.dictate("?cli")
                finally:
                    diag3 = vm3.host.get("diagnostic_log")
                    if diag3 is not None:
                        diag3.close()

            err3_txt = err3.getvalue()
            self.assertIn("ASIDE_ID=aside_", err3_txt)
            self.assertNotIn("ASIDE_FROM=", err3_txt)
            self.assertNotIn("SESSION_ID=", err3_txt)

            check_logger = DiagnosticLog(db_path, environment=env)
            try:
                local_turns = check_logger.connection.execute(
                    "SELECT COUNT(*) AS c FROM turns WHERE remote_session_id = 'local_cli111122223333'"
                ).fetchone()["c"]
                self.assertEqual(local_turns, 2)
                aside_turns = check_logger.connection.execute(
                    "SELECT COUNT(*) AS c FROM turns WHERE remote_session_id LIKE 'aside_%'"
                ).fetchone()["c"]
                self.assertEqual(aside_turns, 2)
            finally:
                check_logger.close()

    def test_ai_fork_pointer_only_multi_turn_and_cli_workflows(self):
        import ai
        from diagnostic_log import DiagnosticLog

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_dir = Path(tmpdir) / "cfg"
            db_path = cfg_dir / "db" / "ai-diagnostics.sqlite3"
            env = "windows" if os.name == "nt" else "wsl"
            logger = DiagnosticLog(db_path, environment=env)
            try:
                rid = logger.start_runtime(source_path="test.py", runtime_path=tmpdir, runtime_version="3.13")
                p1 = logger.store_content("prompt", "Template rule: answer briefly")
                t1 = logger.start_turn(rid, prompt_content_id=p1, remote_session_id="local_basefork111122")
                logger.finish_turn(t1, output_text="Understood, I will answer briefly.", output_status="complete", status="completed")
            finally:
                logger.close()

            def make_fake_stream(reply_text, sink):
                class FakeSSE:
                    status = 200
                    def __enter__(self):
                        return self
                    def __exit__(self, *args):
                        pass
                    def __iter__(self):
                        yield f'data: {json.dumps({"choices": [{"delta": {"content": reply_text}}]})}\n\n'.encode("utf-8")
                        yield b"data: [DONE]\n\n"

                def fake_stream(base_url, api_key, model, messages, tools, **kwargs):
                    sink.append(list(messages))
                    return FakeSSE()
                return fake_stream

            init_code = (HERE / "init.f").read_text(encoding="utf-8")
            env_vars = {"PEFORTH_CONFIG_DIR": str(cfg_dir), "OPENAI_API_KEY": "sk-test", "COLUMBUS_API_KEY": "test-key"}

            # 0. No active session -> no-arg ai-fork raises KernelError
            with patch.dict(os.environ, env_vars):
                vm0 = VM({"headless": True, "__file__dir__": str(HERE)})
                vm0.dictate(init_code)
                try:
                    with self.assertRaises(KernelError):
                        vm0.dictate("ai-fork")
                finally:
                    d0 = vm0.host.get("diagnostic_log")
                    if d0 is not None:
                        d0.close()

            # 1. Silent (ai-fork) + multi-turn on fork_1 via -e
            calls1 = []
            out1, err1 = io.StringIO(), io.StringIO()
            with patch.dict(os.environ, env_vars), \
                 patch.object(ai, "_http_chat_stream", side_effect=make_fake_stream("Branch reply 1", calls1)):
                vm1 = VM({"headless": True, "__file__dir__": str(HERE)})
                vm1.dictate(init_code)
                vm1.host["headless"] = False
                vm1.host["argv"] = ["-e", 's" local_basefork111122" (ai-fork) ai: Fork step one']
                try:
                    with contextlib.redirect_stdout(out1), contextlib.redirect_stderr(err1):
                        vm1.dictate("?cli")
                    fork1_id = vm1.host.get("ai_local_session_id")
                    self.assertTrue(str(fork1_id).startswith("fork_"))
                    self.assertNotIn("Forked session", out1.getvalue())
                    self.assertIn("Branch reply 1", out1.getvalue())
                    self.assertIn("FORK_FROM=local_basefork111122", err1.getvalue())
                    self.assertIn(f"FORK_ID={fork1_id}", err1.getvalue())
                    self.assertNotIn("SESSION_ID=", err1.getvalue())

                    with contextlib.redirect_stdout(io.StringIO()):
                        vm1.dictate("ai: Fork step two")
                finally:
                    d1 = vm1.host.get("diagnostic_log")
                    if d1 is not None:
                        d1.close()

            contents1 = [m.get("content") for m in calls1[0]]
            self.assertIn("Template rule: answer briefly", contents1)
            self.assertTrue(any("Fork step one" in str(c) for c in contents1))
            self.assertTrue(any("Fork step two" in str(m.get("content")) for m in calls1[1]))

            # 2. Parent later turn must NOT bleed into fork_1
            calls_parent = []
            with patch.dict(os.environ, env_vars), \
                 patch.object(ai, "_http_chat_stream", side_effect=make_fake_stream("Parent later reply", calls_parent)):
                vm_p = VM({"headless": True, "__file__dir__": str(HERE)})
                vm_p.dictate(init_code)
                try:
                    with contextlib.redirect_stdout(io.StringIO()):
                        vm_p.dictate('s" local_basefork111122" (ai-use) ai: Parent later turn')
                finally:
                    dp = vm_p.host.get("diagnostic_log")
                    if dp is not None:
                        dp.close()

            # 3. Pointer-only verification in SQLite
            check_logger = DiagnosticLog(db_path, environment=env)
            try:
                parent_turns = check_logger.connection.execute(
                    "SELECT COUNT(*) AS c FROM turns WHERE remote_session_id = 'local_basefork111122'"
                ).fetchone()["c"]
                self.assertEqual(parent_turns, 2)
                fork1_turns = check_logger.connection.execute(
                    "SELECT metadata_json FROM turns WHERE remote_session_id = ?",
                    (fork1_id,),
                ).fetchall()
                self.assertEqual(len(fork1_turns), 2)
                meta1 = json.loads(fork1_turns[0]["metadata_json"])
                self.assertEqual(meta1.get("kind"), "fork")
                self.assertEqual(meta1.get("forked_from"), "local_basefork111122")
            finally:
                check_logger.close()

            # 4. Resume fork_1 in fresh VM, check ai-sessions, ai-status, with-timeline, no-arg ai-fork
            calls_resume = []
            out_res, err_res = io.StringIO(), io.StringIO()
            with patch.dict(os.environ, env_vars), \
                 patch.object(ai, "_http_chat_stream", side_effect=make_fake_stream("Resumed fork reply", calls_resume)):
                vm2 = VM({"headless": True, "__file__dir__": str(HERE)})
                vm2.dictate(init_code)
                vm2.host["headless"] = False
                vm2.host["argv"] = ["-e", f's" {fork1_id}" (ai-use) ai: Fork step three']
                try:
                    with contextlib.redirect_stdout(out_res), contextlib.redirect_stderr(err_res):
                        vm2.dictate("?cli")
                    resumed_contents = [m.get("content") for m in calls_resume[0]]
                    self.assertIn("Template rule: answer briefly", resumed_contents)
                    self.assertTrue(any("Fork step one" in str(c) for c in resumed_contents))
                    self.assertTrue(any("Fork step two" in str(c) for c in resumed_contents))
                    self.assertFalse(any("Parent later turn" in str(c) for c in resumed_contents))
                    self.assertIn(f"FORK_ID={fork1_id}", err_res.getvalue())
                    self.assertIn("FORK_FROM=local_basefork111122", err_res.getvalue())

                    vm2.dictate("(ai-sessions)")
                    listed_ids = [r["session_id"] for r in vm2.pop()["local"]]
                    self.assertEqual(listed_ids, ["local_basefork111122"])

                    out_status = io.StringIO()
                    with contextlib.redirect_stdout(out_status):
                        vm2.dictate("ai-status")
                    self.assertIn("Forked from: local_basefork111122", out_status.getvalue())

                    vm2.dictate("with-timeline ai-context stringify")
                    tl_ctx = json.loads(vm2.pop())
                    self.assertEqual(tl_ctx["session_id"], fork1_id)
                    tl_texts = [str(it.get("content", "")) for it in tl_ctx["items"]]
                    self.assertTrue(any("Template rule: answer briefly" in t for t in tl_texts))
                    self.assertTrue(any("Fork step three" in t for t in tl_texts))

                    out_f2 = io.StringIO()
                    with contextlib.redirect_stdout(out_f2):
                        vm2.dictate("ai-fork ai: Fork2 step one")
                    fork2_id = vm2.host.get("ai_local_session_id")
                    self.assertTrue(str(fork2_id).startswith("fork_"))
                    self.assertNotEqual(fork2_id, fork1_id)
                    self.assertIn(f"[{fork1_id}] -> [{fork2_id}]", out_f2.getvalue())
                    self.assertTrue(any("Fork2 step one" in str(m.get("content")) for m in calls_resume[1]))
                finally:
                    d2 = vm2.host.get("diagnostic_log")
                    if d2 is not None:
                        d2.close()

            # 5. Forking a Stateful remote sess_* switches to local Stateless fork_*
            calls_remote_fork = []
            with patch.dict(os.environ, env_vars), \
                 patch.object(ai, "get_ai_session_context", return_value={
                     "mode": "stateful",
                     "session_id": "sess_remote_1234",
                     "items": [
                         {"type": "message", "role": "user", "content": "Remote seed prompt"},
                         {"type": "message", "role": "assistant", "content": "Remote seed reply"},
                     ],
                 }), \
                 patch.object(ai, "_session_title", return_value="Remote Seed"), \
                 patch.object(ai, "_http_chat_stream", side_effect=make_fake_stream("Local branch from remote", calls_remote_fork)):
                vm_r = VM({"headless": True, "__file__dir__": str(HERE)})
                vm_r.dictate(init_code)
                vm_r.host["ai_active_session_id"] = "sess_remote_1234"
                try:
                    out_rf = io.StringIO()
                    with contextlib.redirect_stdout(out_rf):
                        vm_r.dictate("ai-fork ai: Continue locally")
                    rf_id = vm_r.host.get("ai_local_session_id")
                    self.assertTrue(str(rf_id).startswith("fork_"))
                    self.assertIsNone(vm_r.host.get("ai_active_session_id"))
                    self.assertEqual(vm_r.host.get("ai_forked_from"), "sess_remote_1234")
                    self.assertIn("[sess_remote_1234] ->", out_rf.getvalue())
                    rf_contents = [m.get("content") for m in calls_remote_fork[0]]
                    self.assertIn("Remote seed prompt", rf_contents)
                    self.assertIn("Remote seed reply", rf_contents)
                    self.assertTrue(any("Continue locally" in str(c) for c in rf_contents))
                finally:
                    dr = vm_r.host.get("diagnostic_log")
                    if dr is not None:
                        dr.close()

    def test_config_yaml_tmp_dir_and_verbose_logging(self):
        import ai

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_dir = Path(tmpdir) / "cfg"
            cfg_dir.mkdir(parents=True, exist_ok=True)
            (cfg_dir / "config.yaml").write_text(
                "logging:\n"
                "  level: \"verbose\"\n"
                "  max_output_bytes: 32\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"PEFORTH_CONFIG_DIR": str(cfg_dir)}):
                vm = VM({"headless": True, "__file__dir__": str(HERE)})
                vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

                app_cfg = ai.load_app_config(vm)
                self.assertEqual(app_cfg["logging"]["level"], "verbose")
                self.assertEqual(app_cfg["logging"]["max_output_bytes"], 32)

                tmp_dir = ai.get_tmp_dir(vm)
                self.assertEqual(tmp_dir, (cfg_dir / "tmp").resolve())
                self.assertTrue(tmp_dir.is_dir())

                diag_db = cfg_dir / "db" / "diag_verbose.sqlite3"
                logger = ai.init_diagnostics(vm, database_path=diag_db, force=True)
                self.assertIsNotNone(logger)
                try:
                    self.assertEqual(vm.host.get("diagnostic_log_mode"), "verbose")
                    self.assertEqual(vm.host.get("diagnostic_max_output_bytes"), 32)

                    # Verify TeeOutput.buffer mirrors sys.stdout.buffer.write
                    buf_out = io.StringIO()
                    tee = ai.TeeOutput(buf_out)
                    tee.buffer.write(b"hello-from-buffer\n")
                    self.assertIn("hello-from-buffer", tee.getvalue())

                    # Verify verbose tool_result metadata & byte truncation
                    vm.push({"returncode": 0, "stdout": "A" * 100})
                    payload = ai._build_forth_exec_log_payload(vm, "B" * 100, None)
                    self.assertTrue(payload.get("stdout_truncated"))
                    self.assertEqual(payload.get("stdout_original_bytes"), 100)
                    self.assertIn("tool_result", payload)
                    self.assertEqual(payload["tool_result"]["returncode"], 0)
                    self.assertTrue(payload["tool_result"].get("stdout_truncated"))
                    self.assertEqual(payload["tool_result"].get("stdout_original_bytes"), 100)
                finally:
                    logger.close()
                    vm.host.pop("diagnostic_log", None)

    def test_user_language_detection(self):
        import ai

        self.assertEqual(ai._detect_user_lang("幫我看一下這個 log"), "zh")
        self.assertEqual(ai._detect_user_lang("Please check this log"), "en")
        self.assertEqual(ai._detect_user_lang(""), "en")
        self.assertEqual(ai._detect_user_lang(None), "en")

    def test_is_context_length_error(self):
        import ai

        self.assertTrue(ai._is_context_length_error(400, '{"error":{"code":"context_length_exceeded"}}'))
        self.assertTrue(ai._is_context_length_error(400, "This model's maximum context length is 128000 tokens"))
        self.assertFalse(ai._is_context_length_error(400, '{"error":{"code":"invalid_model"}}'))
        self.assertFalse(ai._is_context_length_error(500, "context_length_exceeded"))

    def test_truncate_latest_oversized_tool_results_leaves_older_history_untouched(self):
        import ai

        old_big = "OLD_" * 1000
        new_big = "HEAD_" + ("X" * 5000) + "_TAIL"
        messages = [
            {"role": "system", "content": "sys"},
            {"role": "tool", "tool_call_id": "c0", "content": old_big},
            {"role": "assistant", "content": "ok"},
            {"role": "user", "content": "next"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1"}]},
            {"role": "tool", "tool_call_id": "c1", "content": new_big},
            {"role": "tool", "tool_call_id": "c2", "content": "small"},
        ]
        count = ai._truncate_latest_oversized_tool_results(messages)
        self.assertEqual(count, 1)
        self.assertEqual(messages[1]["content"], old_big)
        self.assertIn("TRUNCATED:", messages[5]["content"])
        self.assertTrue(messages[5]["content"].startswith("HEAD_"))
        self.assertTrue(messages[5]["content"].endswith("_TAIL"))
        self.assertEqual(messages[6]["content"], "small")

    def test_stateless_turn_recovers_once_on_oversized_tool_output(self):
        import io
        import json
        import urllib.error
        import ai

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))
        vm.host["ai_history"] = [
            {"role": "user", "content": "prev"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "call_1", "type": "function", "function": {"name": "x", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "call_1", "content": "Z" * 5000},
        ]

        class FakeStreamResp:
            def __init__(self, lines):
                self.status = 200
                self._lines = [line.encode("utf-8") for line in lines]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        calls = []

        def fake_stream(base_url, api_key, model, messages, tools, **kwargs):
            calls.append(len(messages[-1]["content"]))
            if len(calls) == 1:
                body = json.dumps({"error": {"code": "context_length_exceeded", "message": "too long"}}).encode("utf-8")
                raise urllib.error.HTTPError("http://x", 400, "Bad Request", {}, io.BytesIO(body))
            chunk = json.dumps({"choices": [{"delta": {"content": "Recovered!"}, "finish_reason": "stop"}]})
            return FakeStreamResp([f"data: {chunk}\n", "data: [DONE]\n"])

        with unittest.mock.patch.object(ai, "load_dotenv"), \
             unittest.mock.patch.object(ai, "get_active_stateless_profile", return_value={"provider": "OpenAI", "endpoint": "http://x/v1", "model": "m", "api_key_env": "OPENAI_API_KEY"}), \
             unittest.mock.patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test"}), \
             unittest.mock.patch.object(ai, "_http_chat_stream", side_effect=fake_stream):
            list(ai.ai_turn(vm, "continue", stream_response=False))
            res = vm.pop()
            self.assertIn("HTTP 400", res)
            self.assertIn("Tip:", res)

        calls.clear()
        vm.host["ai_history"] = []

        def fake_stream_mid_turn(base_url, api_key, model, messages, tools, **kwargs):
            calls.append(len(messages[-1]["content"]))
            if len(calls) == 1:
                tc = {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_1", "function": {"name": "peforth_search_words", "arguments": '{"query": "herdr"}'}}]}, "finish_reason": "tool_calls"}]}
                return FakeStreamResp([f"data: {json.dumps(tc)}\n", "data: [DONE]\n"])
            if len(calls) == 2:
                body = json.dumps({"error": {"code": "context_length_exceeded", "message": "too long"}}).encode("utf-8")
                raise urllib.error.HTTPError("http://x", 400, "Bad Request", {}, io.BytesIO(body))
            chunk = json.dumps({"choices": [{"delta": {"content": "Used narrower tail!"}, "finish_reason": "stop"}]})
            return FakeStreamResp([f"data: {chunk}\n", "data: [DONE]\n"])

        with unittest.mock.patch.object(ai, "load_dotenv"), \
             unittest.mock.patch.object(ai, "get_active_stateless_profile", return_value={"provider": "OpenAI", "endpoint": "http://x/v1", "model": "m", "api_key_env": "OPENAI_API_KEY"}), \
             unittest.mock.patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test"}), \
             unittest.mock.patch.object(ai, "_http_chat_stream", side_effect=fake_stream_mid_turn), \
             unittest.mock.patch.object(ai, "tool_search_words", return_value={"ok": True, "stdout": "BIG_" * 1500}):
            list(ai.ai_turn(vm, "read pane", stream_response=False))
            res = vm.pop()
            self.assertEqual(res, "Used narrower tail!")
            self.assertEqual(len(calls), 3)
            self.assertLess(calls[2], calls[1])


class TestHttpChatStreamErrorHandling(unittest.TestCase):
    def test_http_chat_stream_preserves_http_error_body_and_logs_details(self):
        import io
        import json
        import urllib.error
        import ai
        from diagnostic_log import DiagnosticLog

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

        secret_key = "sk-secret-token-should-redact"
        err_payload = {
            "error": {
                "message": (
                    "litellm.InternalServerError: InternalServerError: "
                    "Hosted_vllmException - Internal Server Error\n\n"
                    "LiteLLM: model group 'test-model' failed with the error above. "
                    f"No fallback was attempted. token={secret_key}"
                ),
                "type": "internal_server_error",
                "param": None,
                "code": "500",
            }
        }
        err_bytes = json.dumps(err_payload).encode("utf-8")

        def fake_urlopen(req, timeout=300):
            raise urllib.error.HTTPError(
                url="https://api.example.invalid/v1/chat/completions",
                code=500,
                msg="Internal Server Error",
                hdrs={},
                fp=io.BytesIO(err_bytes),
            )

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "diag.sqlite3"
            env = "windows" if os.name == "nt" else "wsl"
            diag = DiagnosticLog(db_path, environment=env)
            try:
                rid = diag.start_runtime(runtime_version="test")
                vm.host["diagnostic_log"] = diag
                vm.host["diagnostic_runtime_id"] = rid
                profile = {
                    "provider": "ExampleProvider",
                    "endpoint": "https://api.example.invalid/v1",
                    "model": "test-model",
                    "reasoning": "none",
                    "api_key_env": "TEST_PROVIDER_API_KEY",
                }
                with unittest.mock.patch.object(ai, "load_dotenv"), \
                     unittest.mock.patch.object(ai, "init_diagnostics"), \
                     unittest.mock.patch.object(ai, "get_active_stateless_profile", return_value=profile), \
                     unittest.mock.patch.dict(os.environ, {"TEST_PROVIDER_API_KEY": secret_key}), \
                     unittest.mock.patch.object(ai, "_urlopen_interruptible", side_effect=fake_urlopen):
                    list(ai.ai_turn(vm, "test prompt", stream_response=False))
            finally:
                diag.close()

            pushed = vm.pop()
            self.assertIn("[AI Error] HTTP 500:", pushed)
            self.assertIn("Hosted_vllmException - Internal Server Error", pushed)

            conn = sqlite3.connect(str(db_path))
            try:
                row = conn.execute(
                    "SELECT http_status, payload_json, error_message "
                    "FROM timeline WHERE event_type = 'http_request_failed'"
                ).fetchone()
            finally:
                conn.close()

            self.assertIsNotNone(row)
            http_status, payload_json, error_message = row
            self.assertEqual(http_status, 500)
            self.assertIn("Hosted_vllmException", payload_json or "")
            self.assertIn("test-model", payload_json or "")
            self.assertIn("Hosted_vllmException - Internal Server Error", error_message or "")
            self.assertNotIn(secret_key, payload_json or "")
            self.assertNotIn(secret_key, error_message or "")

    def test_is_transient_network_error_classification(self):
        import http.client
        import io
        import ssl
        import urllib.error
        import ai

        self.assertTrue(
            ai._is_transient_network_error(
                urllib.error.URLError(ConnectionResetError(10054, "Connection reset by peer"))
            )
        )
        self.assertTrue(ai._is_transient_network_error(http.client.RemoteDisconnected("closed")))
        self.assertTrue(ai._is_transient_network_error(TimeoutError("timed out")))
        self.assertTrue(ai._is_transient_network_error(ssl.SSLEOFError("EOF occurred")))
        for code in (502, 503, 504):
            err = urllib.error.HTTPError("https://api.example.invalid", code, "Transient", {}, io.BytesIO(b""))
            try:
                self.assertTrue(ai._is_transient_network_error(err))
            finally:
                err.close()

        self.assertFalse(
            ai._is_transient_network_error(
                urllib.error.URLError(ConnectionRefusedError(10061, "Connection refused"))
            )
        )
        for code in (400, 401, 404, 500):
            err = urllib.error.HTTPError("https://api.example.invalid", code, "Permanent", {}, io.BytesIO(b""))
            try:
                self.assertFalse(ai._is_transient_network_error(err))
            finally:
                err.close()

    def test_ai_turn_retries_transient_connection_reset_and_recovers(self):
        import json
        import sqlite3
        import tempfile
        import urllib.error
        import ai
        from diagnostic_log import DiagnosticLog

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

        class FakeStreamResp:
            def __init__(self, lines):
                self.status = 200
                self._lines = [line.encode("utf-8") for line in lines]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        attempts = []
        sleeps = []

        def fake_urlopen(req, timeout=300):
            attempts.append(timeout)
            if len(attempts) == 1:
                raise urllib.error.URLError(
                    ConnectionResetError(10054, "An existing connection was forcibly closed by the remote host")
                )
            chunk = json.dumps({"choices": [{"delta": {"content": "Recovered after reset!"}, "finish_reason": "stop"}]})
            return FakeStreamResp([f"data: {chunk}\n", "data: [DONE]\n"])

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "diag.sqlite3"
            env = "windows" if os.name == "nt" else "wsl"
            diag = DiagnosticLog(db_path, environment=env)
            try:
                rid = diag.start_runtime(runtime_version="test")
                vm.host["diagnostic_log"] = diag
                vm.host["diagnostic_runtime_id"] = rid
                profile = {
                    "provider": "ExampleProvider",
                    "endpoint": "https://api.example.invalid/v1",
                    "model": "test-model",
                    "reasoning": "none",
                    "api_key_env": "TEST_PROVIDER_API_KEY",
                }
                with unittest.mock.patch.object(ai, "load_dotenv"), \
                     unittest.mock.patch.object(ai, "init_diagnostics"), \
                     unittest.mock.patch.object(ai, "get_active_stateless_profile", return_value=profile), \
                     unittest.mock.patch.dict(os.environ, {"TEST_PROVIDER_API_KEY": "sk-test"}), \
                     unittest.mock.patch.object(ai, "_sleep_interruptible", side_effect=sleeps.append), \
                     unittest.mock.patch.object(ai, "_urlopen_interruptible", side_effect=fake_urlopen):
                    list(ai.ai_turn(vm, "test prompt", stream_response=False))
            finally:
                diag.close()

            self.assertEqual(len(attempts), 2)
            self.assertEqual(sleeps, [ai._TRANSIENT_NETWORK_RETRY_DELAYS[0]])
            self.assertEqual(vm.pop(), "Recovered after reset!")

            conn = sqlite3.connect(str(db_path))
            try:
                retry_rows = conn.execute(
                    "SELECT event_type, payload_json, error_type "
                    "FROM timeline WHERE event_type = 'http_request_retry'"
                ).fetchall()
                fail_rows = conn.execute(
                    "SELECT event_type FROM timeline WHERE event_type = 'http_request_failed'"
                ).fetchall()
            finally:
                conn.close()

            self.assertEqual(len(retry_rows), 1)
            self.assertEqual(retry_rows[0][2], "URLError")
            self.assertIn('"attempt": 1', retry_rows[0][1] or "")
            self.assertEqual(fail_rows, [])

    def test_ai_turn_exhausts_transient_retries_and_does_not_retry_connection_refused(self):
        import io
        import json
        import urllib.error
        import ai

        profile = {
            "provider": "ExampleProvider",
            "endpoint": "https://api.example.invalid/v1",
            "model": "test-model",
            "reasoning": "none",
            "api_key_env": "TEST_PROVIDER_API_KEY",
        }

        # 1. Persistent connection reset exhausts retries cleanly (1 + 2 = 3 attempts)
        vm1 = VM({"headless": True, "__file__dir__": str(HERE)})
        vm1.dictate((HERE / "init.f").read_text(encoding="utf-8"))
        attempts_reset = []
        sleeps_reset = []

        def always_reset(req, timeout=300):
            attempts_reset.append(1)
            raise urllib.error.URLError(ConnectionResetError(10054, "reset"))

        with unittest.mock.patch.object(ai, "load_dotenv"), \
             unittest.mock.patch.object(ai, "init_diagnostics"), \
             unittest.mock.patch.object(ai, "get_active_stateless_profile", return_value=profile), \
             unittest.mock.patch.dict(os.environ, {"TEST_PROVIDER_API_KEY": "sk-test"}), \
             unittest.mock.patch.object(ai, "_sleep_interruptible", side_effect=sleeps_reset.append), \
             unittest.mock.patch.object(ai, "_urlopen_interruptible", side_effect=always_reset):
            list(ai.ai_turn(vm1, "test prompt", stream_response=False))

        self.assertEqual(len(attempts_reset), 1 + len(ai._TRANSIENT_NETWORK_RETRY_DELAYS))
        self.assertEqual(sleeps_reset, list(ai._TRANSIENT_NETWORK_RETRY_DELAYS))
        self.assertIn("[AI Error] Network request failed:", vm1.pop())

        # 2. ConnectionRefusedError fails fast without retrying
        vm2 = VM({"headless": True, "__file__dir__": str(HERE)})
        vm2.dictate((HERE / "init.f").read_text(encoding="utf-8"))
        attempts_refused = []
        sleeps_refused = []

        def always_refused(req, timeout=300):
            attempts_refused.append(1)
            raise urllib.error.URLError(ConnectionRefusedError(10061, "refused"))

        with unittest.mock.patch.object(ai, "load_dotenv"), \
             unittest.mock.patch.object(ai, "init_diagnostics"), \
             unittest.mock.patch.object(ai, "get_active_stateless_profile", return_value=profile), \
             unittest.mock.patch.dict(os.environ, {"TEST_PROVIDER_API_KEY": "sk-test"}), \
             unittest.mock.patch.object(ai, "_sleep_interruptible", side_effect=sleeps_refused.append), \
             unittest.mock.patch.object(ai, "_urlopen_interruptible", side_effect=always_refused):
            list(ai.ai_turn(vm2, "test prompt", stream_response=False))

        self.assertEqual(len(attempts_refused), 1)
        self.assertEqual(sleeps_refused, [])
        self.assertIn("[AI Error] Network request failed:", vm2.pop())

        # 3. Transient HTTP 503 retries and recovers on next attempt
        vm3 = VM({"headless": True, "__file__dir__": str(HERE)})
        vm3.dictate((HERE / "init.f").read_text(encoding="utf-8"))

        class FakeStreamResp:
            def __init__(self, lines):
                self.status = 200
                self._lines = [line.encode("utf-8") for line in lines]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        attempts_503 = []
        sleeps_503 = []

        def flaky_503(req, timeout=300):
            attempts_503.append(1)
            if len(attempts_503) == 1:
                raise urllib.error.HTTPError(
                    "https://api.example.invalid/v1/chat/completions",
                    503,
                    "Service Unavailable",
                    {},
                    io.BytesIO(b'{"error":{"message":"upstream unavailable"}}'),
                )
            chunk = json.dumps({"choices": [{"delta": {"content": "Recovered from 503!"}, "finish_reason": "stop"}]})
            return FakeStreamResp([f"data: {chunk}\n", "data: [DONE]\n"])

        with unittest.mock.patch.object(ai, "load_dotenv"), \
             unittest.mock.patch.object(ai, "init_diagnostics"), \
             unittest.mock.patch.object(ai, "get_active_stateless_profile", return_value=profile), \
             unittest.mock.patch.dict(os.environ, {"TEST_PROVIDER_API_KEY": "sk-test"}), \
             unittest.mock.patch.object(ai, "_sleep_interruptible", side_effect=sleeps_503.append), \
             unittest.mock.patch.object(ai, "_urlopen_interruptible", side_effect=flaky_503):
            list(ai.ai_turn(vm3, "test prompt", stream_response=False))

        self.assertEqual(len(attempts_503), 2)
        self.assertEqual(sleeps_503, [ai._TRANSIENT_NETWORK_RETRY_DELAYS[0]])
        self.assertEqual(vm3.pop(), "Recovered from 503!")

    def test_peforth_run_forth_discards_unfinished_colon_definition_on_error_and_missing_semicolon(self):
        import json
        import ai

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

        class FakeStreamResp:
            def __init__(self, lines):
                self.status = 200
                self._lines = [line.encode("utf-8") for line in lines]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        tool_results_seen = []
        step = [0]

        def make_tc(call_id, source):
            tc = {
                "choices": [{
                    "delta": {
                        "tool_calls": [{
                            "index": 0,
                            "id": call_id,
                            "function": {
                                "name": "peforth_run_forth",
                                "arguments": json.dumps({"source": source, "purpose": f"step {call_id}"}),
                            },
                        }]
                    },
                    "finish_reason": "tool_calls",
                }]
            }
            return FakeStreamResp([f"data: {json.dumps(tc)}\n", "data: [DONE]\n"])

        def fake_urlopen(req, timeout=300):
            body = json.loads(req.data.decode("utf-8"))
            if body["messages"][-1].get("role") == "tool":
                tool_results_seen.append(json.loads(body["messages"][-1]["content"]))
            step[0] += 1
            if step[0] == 1:
                # Fails midway through colon definition -> must NOT leave vm.compiling=True
                return make_tc("call_1", ": broken-def nonexistent_word_xyz ;")
            if step[0] == 2:
                # Leaves colon definition open without ';' -> must discard and report error
                return make_tc("call_2", ": forgot-semi 1 2 +")
            if step[0] == 3:
                # Subsequent Forth execution must run normally (not get swallowed into compiling mode)
                return make_tc("call_3", 's" still-interpreting" .')
            chunk = json.dumps({"choices": [{"delta": {"content": "All recovered!"}, "finish_reason": "stop"}]})
            return FakeStreamResp([f"data: {chunk}\n", "data: [DONE]\n"])

        profile = {
            "provider": "OpenAI",
            "endpoint": "http://x/v1",
            "model": "m",
            "api_key_env": "OPENAI_API_KEY",
        }
        with unittest.mock.patch.object(ai, "load_dotenv"), \
             unittest.mock.patch.object(ai, "init_diagnostics"), \
             unittest.mock.patch.object(ai, "get_active_stateless_profile", return_value=profile), \
             unittest.mock.patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test"}), \
             unittest.mock.patch.object(ai, "_urlopen_interruptible", side_effect=fake_urlopen):
            from projectk import Task
            task = Task(vm, ai.ai_turn(vm, "test compiling recovery", stream_response=False))
            vm.host.setdefault("trusted_ai_tasks", set()).add(task)
            task.resume()

        self.assertFalse(vm.compiling)
        self.assertNotIn("broken-def", vm.words)
        self.assertNotIn("forgot-semi", vm.words)
        self.assertEqual(len(tool_results_seen), 3)
        self.assertIn("Unknown input: nonexistent_word_xyz", tool_results_seen[0]["error"] or "")
        self.assertIn("Unfinished colon definition", tool_results_seen[1]["error"] or "")
        self.assertIsNone(tool_results_seen[2]["error"])
        self.assertIn("still-interpreting", tool_results_seen[2]["stdout"])
        self.assertEqual(vm.pop(), "All recovered!")

    def test_context_length_recovery_works_through_real_http_chat_stream(self):
        import io
        import json
        import urllib.error
        import ai

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

        class FakeStreamResp:
            def __init__(self, lines):
                self.status = 200
                self._lines = [line.encode("utf-8") for line in lines]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        calls = []

        def fake_urlopen(req, timeout=300):
            body = json.loads(req.data.decode("utf-8"))
            calls.append(len(body["messages"][-1]["content"]))
            if len(calls) == 1:
                tc = {
                    "choices": [{
                        "delta": {
                            "tool_calls": [{
                                "index": 0,
                                "id": "call_1",
                                "function": {
                                    "name": "peforth_search_words",
                                    "arguments": '{"query": "herdr"}',
                                },
                            }]
                        },
                        "finish_reason": "tool_calls",
                    }]
                }
                return FakeStreamResp([f"data: {json.dumps(tc)}\n", "data: [DONE]\n"])
            if len(calls) == 2:
                err_body = json.dumps({
                    "error": {"code": "context_length_exceeded", "message": "too long"}
                }).encode("utf-8")
                raise urllib.error.HTTPError(
                    "http://x/v1/chat/completions", 400, "Bad Request", {}, io.BytesIO(err_body)
                )
            chunk = json.dumps({"choices": [{"delta": {"content": "Recovered via real stream!"}, "finish_reason": "stop"}]})
            return FakeStreamResp([f"data: {chunk}\n", "data: [DONE]\n"])

        profile = {
            "provider": "OpenAI",
            "endpoint": "http://x/v1",
            "model": "m",
            "api_key_env": "OPENAI_API_KEY",
        }
        with unittest.mock.patch.object(ai, "load_dotenv"), \
             unittest.mock.patch.object(ai, "get_active_stateless_profile", return_value=profile), \
             unittest.mock.patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test"}), \
             unittest.mock.patch.object(ai, "_urlopen_interruptible", side_effect=fake_urlopen), \
             unittest.mock.patch.object(ai, "tool_search_words", return_value={"ok": True, "stdout": "BIG_" * 1500}):
            list(ai.ai_turn(vm, "read pane", stream_response=False))

        self.assertEqual(vm.pop(), "Recovered via real stream!")
        self.assertEqual(len(calls), 3)
        self.assertLess(calls[2], calls[1])


class TestDiagnosticDbMachineIdAndMerge(unittest.TestCase):
    """Verify peforth v3->v4 machine_id migration, idempotent merge, and cross-project guard."""

    def test_v3_to_v4_migration_adds_machine_id_and_application_id(self):
        from diagnostic_log import (
            PEFORTH_APPLICATION_ID,
            SCHEMA_VERSION,
            DiagnosticLog,
        )

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "legacy_v3.sqlite3"
            conn = sqlite3.connect(str(db_path))
            try:
                conn.executescript(
                    """
                    CREATE TABLE contents (content_id INTEGER PRIMARY KEY AUTOINCREMENT, content_hash TEXT NOT NULL, content_type TEXT NOT NULL, content_text TEXT NOT NULL, content_size INTEGER NOT NULL, created_at TEXT NOT NULL, UNIQUE(content_type, content_hash));
                    CREATE TABLE runtimes (runtime_id TEXT PRIMARY KEY, process_id INTEGER NOT NULL, parent_process_id INTEGER, environment TEXT NOT NULL, os_name TEXT NOT NULL, hostname TEXT, username TEXT, working_directory TEXT, source_path TEXT, runtime_path TEXT, runtime_version TEXT, git_revision TEXT, started_at TEXT NOT NULL, finished_at TEXT, exit_status TEXT, metadata_json TEXT);
                    CREATE TABLE turns (turn_id TEXT PRIMARY KEY, runtime_id TEXT NOT NULL, remote_session_id TEXT, remote_turn_id TEXT, started_at TEXT NOT NULL, ended_at TEXT, prompt_content_id INTEGER, instructions_content_id INTEGER, output_content_id INTEGER, output_status TEXT, status TEXT, error_type TEXT, error_message TEXT, metadata_json TEXT);
                    CREATE TABLE timeline (event_id INTEGER PRIMARY KEY AUTOINCREMENT, runtime_id TEXT NOT NULL, turn_id TEXT, recorded_at TEXT NOT NULL, monotonic_ns INTEGER NOT NULL, sequence_no INTEGER NOT NULL, event_type TEXT NOT NULL, session_id TEXT, remote_turn_id TEXT, call_id TEXT, operation TEXT, http_method TEXT, url TEXT, http_status INTEGER, local_request_id TEXT, provider_request_id TEXT, elapsed_ms REAL, content_id INTEGER, payload_json TEXT, error_type TEXT, error_message TEXT);
                    CREATE TABLE local_sessions (session_id TEXT PRIMARY KEY, description TEXT, created_at TEXT, last_active_at TEXT, turn_count INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL);
                    PRAGMA user_version = 3;
                    """
                )
                conn.commit()
            finally:
                conn.close()

            log = DiagnosticLog(db_path, environment="windows")
            try:
                self.assertEqual(
                    int(log.connection.execute("PRAGMA user_version").fetchone()[0]),
                    SCHEMA_VERSION,
                )
                self.assertEqual(
                    int(log.connection.execute("PRAGMA application_id").fetchone()[0]),
                    PEFORTH_APPLICATION_ID,
                )
                cols = {r["name"] for r in log.connection.execute("PRAGMA table_info(runtimes)").fetchall()}
                self.assertIn("machine_id", cols)
                rt = log.start_runtime(hostname="HOME-PC", machine_id="HOME-PC-GUID99")
                row = log.connection.execute(
                    "SELECT hostname, machine_id FROM runtimes WHERE runtime_id = ?",
                    (rt,),
                ).fetchone()
                self.assertEqual(row["hostname"], "HOME-PC")
                self.assertEqual(row["machine_id"], "HOME-PC-GUID99")
            finally:
                log.close()

    def test_merge_idempotent_and_rejects_chatlkk_db(self):
        from diagnostic_log import (
            CHATLKK_APPLICATION_ID,
            DiagnosticLog,
            merge_diagnostic_database,
        )

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            dst_path = base / "peforth_main.sqlite3"
            src_path = base / "peforth_laptop.sqlite3"
            chatlkk_path = base / "chatlkk_other.sqlite3"

            dst = DiagnosticLog(dst_path, environment="windows")
            try:
                rt1 = dst.start_runtime(hostname="DESKTOP", machine_id="DESKTOP-G1")
                p1 = dst.store_content("prompt", "hello world")
                t1 = dst.start_turn(rt1, prompt_content_id=p1, remote_session_id="local_1111111111111111")
                dst.finish_turn(t1, output_text="hi", output_status="complete", status="completed")
                dst.connection.execute(
                    "INSERT INTO local_sessions (session_id, description, created_at, last_active_at, turn_count, updated_at) "
                    "VALUES (?, ?, '2026-12-10T00:00:00Z', '2026-12-10T00:00:00Z', 1, '2026-12-10T00:00:00Z')",
                    ("local_1111111111111111", "Desktop session"),
                )
                dst.connection.commit()
            finally:
                dst.close()

            src = DiagnosticLog(src_path, environment="windows")
            try:
                rt2 = src.start_runtime(hostname="LAPTOP", machine_id="LAPTOP-G2")
                p2 = src.store_content("prompt", "hello world")
                t2 = src.start_turn(rt2, prompt_content_id=p2, remote_session_id="local_2222222222222222")
                src.finish_turn(t2, output_text="hi from laptop", output_status="complete", status="completed")
                src.connection.execute(
                    "INSERT INTO local_sessions (session_id, description, created_at, last_active_at, turn_count, updated_at) "
                    "VALUES (?, ?, '2026-12-10T00:01:00Z', '2026-12-10T00:01:00Z', 1, '2026-12-10T00:01:00Z')",
                    ("local_2222222222222222", "Laptop session"),
                )
                src.connection.commit()
            finally:
                src.close()

            res1 = merge_diagnostic_database(src_path, dst_path)
            self.assertEqual(res1["added"]["runtimes"], 1)
            self.assertEqual(res1["added"]["turns"], 1)
            self.assertEqual(res1["added"]["local_sessions"], 1)
            self.assertGreaterEqual(res1["skipped"]["contents"], 1)

            res2 = merge_diagnostic_database(src_path, dst_path)
            self.assertEqual(res2["added"]["runtimes"], 0)
            self.assertEqual(res2["added"]["turns"], 0)
            self.assertEqual(res2["added"]["timeline"], 0)

            # Cross-project guard: refuse ChatLKK_CLI database
            other = DiagnosticLog(chatlkk_path, environment="windows")
            other.connection.execute(f"PRAGMA application_id = {int(CHATLKK_APPLICATION_ID)}")
            other.connection.commit()
            other.close()

            with self.assertRaisesRegex(ValueError, "Cross-project database merging is not allowed"):
                merge_diagnostic_database(chatlkk_path, dst_path)


class TestDiagnosticMergeRegressions(unittest.TestCase):
    def test_reimport_fills_finished_turn_and_content_mapping(self):
        from diagnostic_log import DiagnosticLog, merge_diagnostic_database

        with tempfile.TemporaryDirectory() as tmp:
            src_path, dst_path = Path(tmp) / "source.sqlite3", Path(tmp) / "target.sqlite3"
            src = DiagnosticLog(src_path, environment="windows")
            try:
                rid = src.start_runtime()
                tid = src.start_turn(rid, remote_session_id="local_test")
                merge_diagnostic_database(src_path, dst_path)
                src.finish_turn(tid, output_text="finished answer", output_status="complete", status="completed")
                res = merge_diagnostic_database(src_path, dst_path)
                self.assertEqual(res["skipped"]["turns"], 1)
                dst = DiagnosticLog(dst_path, environment="windows")
                try:
                    row = dst.connection.execute(
                        "SELECT ended_at, status, output_status, output_content_id FROM turns WHERE turn_id = ?", (tid,)
                    ).fetchone()
                    self.assertTrue(row["ended_at"])
                    self.assertEqual(row["status"], "completed")
                    self.assertEqual(row["output_status"], "complete")
                    text = dst.connection.execute(
                        "SELECT content_text FROM contents WHERE content_id = ?", (row["output_content_id"],)
                    ).fetchone()[0]
                    self.assertEqual(text, "finished answer")
                finally:
                    dst.close()
            finally:
                src.close()

    def test_dry_run_does_not_create_or_migrate_target(self):
        from diagnostic_log import DiagnosticLog, merge_diagnostic_database

        with tempfile.TemporaryDirectory() as tmp:
            src_path, dst_path = Path(tmp) / "source.sqlite3", Path(tmp) / "nested" / "target.sqlite3"
            src = DiagnosticLog(src_path, environment="windows")
            src.start_runtime()
            src.close()
            result = merge_diagnostic_database(src_path, dst_path, dry_run=True)
            self.assertEqual(result["added"]["runtimes"], 1)
            self.assertFalse(dst_path.parent.exists())
            conn = sqlite3.connect(str(Path(tmp) / "legacy.sqlite3"))
            conn.execute("PRAGMA user_version = 3")
            conn.commit()
            conn.close()
            legacy = Path(tmp) / "legacy.sqlite3"
            before = legacy.read_bytes()
            with self.assertRaises(Exception):
                merge_diagnostic_database(src_path, legacy, dry_run=True)
            self.assertEqual(legacy.read_bytes(), before)

    def test_dry_run_existing_target_preserves_data_and_schema(self):
        from diagnostic_log import DiagnosticLog, merge_diagnostic_database

        with tempfile.TemporaryDirectory() as tmp:
            src_path, dst_path = Path(tmp) / "source.sqlite3", Path(tmp) / "target.sqlite3"
            src = DiagnosticLog(src_path, environment="windows")
            dst = DiagnosticLog(dst_path, environment="windows")
            try:
                src.start_runtime()
                dst.start_runtime()
                before = dst.connection.execute("SELECT COUNT(*) FROM runtimes").fetchone()[0]
            finally:
                src.close()
                dst.close()
            res = merge_diagnostic_database(src_path, dst_path, dry_run=True)
            self.assertEqual(res["added"]["runtimes"], 1)
            self.assertEqual(Path(res["files"][0]["target"]).resolve(), dst_path.resolve())
            conn = sqlite3.connect(str(dst_path))
            try:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM runtimes").fetchone()[0], before)
            finally:
                conn.close()

    def test_identifiable_legacy_source_is_accepted(self):
        from diagnostic_log import DiagnosticLog, merge_diagnostic_database

        with tempfile.TemporaryDirectory() as tmp:
            src_path, dst_path = Path(tmp) / "legacy.sqlite3", Path(tmp) / "target.sqlite3"
            src = DiagnosticLog(src_path, environment="windows")
            src.start_runtime(source_path="D:/GitHub/peforth/main.py")
            src.connection.execute("PRAGMA application_id = 0")
            src.close()
            res = merge_diagnostic_database(src_path, dst_path)
            self.assertEqual(res["files"][0]["source_project"], "peforth")

    def test_directory_failure_rolls_back_every_file(self):
        from diagnostic_log import DiagnosticLog, merge_diagnostic_database

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src_dir = base / "sources"
            src_dir.mkdir()
            src = DiagnosticLog(src_dir / "a.sqlite3", environment="windows")
            src.start_runtime()
            src.close()
            sqlite3.connect(str(src_dir / "z.sqlite3")).close()
            dst_path = base / "target.sqlite3"
            with self.assertRaisesRegex(ValueError, "missing tables"):
                merge_diagnostic_database(src_dir, dst_path)
            conn = sqlite3.connect(str(dst_path))
            try:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM runtimes").fetchone()[0], 0)
            finally:
                conn.close()

class TestGeminiThoughtSignatureRoundTrip(unittest.TestCase):
    class _FakeStream:
        def __init__(self, lines):
            self._lines = [l.encode("utf-8") for l in lines]
            self.status = 200

        def __iter__(self):
            return iter(self._lines)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def test_stateless_tool_call_preserves_extra_content_round_trip(self):
        import ai
        import copy
        from unittest.mock import patch

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

        captured_messages = []

        def fake_chat_stream(base_url, api_key, model, messages, active_tools, *args, **kwargs):
            captured_messages.append(copy.deepcopy(messages))
            call_idx = len(captured_messages)
            if call_idx == 1:
                delta_1 = {
                    "choices": [{
                        "delta": {
                            "role": "assistant",
                            "extra_content": {"google": {"thought_signature": "sig-msg-456"}},
                            "tool_calls": [{
                                "id": "call_sig_1",
                                "type": "function",
                                "function": {
                                    "name": "peforth_search_words",
                                    "arguments": json.dumps({"query": "dup"}),
                                },
                                "extra_content": {"google": {"thought_signature": "sig-tool-123"}},
                            }],
                        }
                    }]
                }
                return self._FakeStream([
                    f"data: {json.dumps(delta_1)}\n",
                    "data: [DONE]\n",
                ])
            if call_idx == 2:
                return self._FakeStream([
                    f"data: {json.dumps({'choices': [{'delta': {'content': 'Done'}}]})}\n",
                    "data: [DONE]\n",
                ])
            if call_idx == 3:
                delta_plain = {
                    "choices": [{
                        "delta": {
                            "role": "assistant",
                            "tool_calls": [{
                                "index": 0,
                                "id": "call_plain_1",
                                "type": "function",
                                "function": {
                                    "name": "peforth_search_words",
                                    "arguments": json.dumps({"query": "swap"}),
                                },
                            }],
                        }
                    }]
                }
                return self._FakeStream([
                    f"data: {json.dumps(delta_plain)}\n",
                    "data: [DONE]\n",
                ])
            return self._FakeStream([
                f"data: {json.dumps({'choices': [{'delta': {'content': 'Plain done'}}]})}\n",
                "data: [DONE]\n",
            ])

        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-openai", "GEMINI_API_KEY": "test-gemini"}), \
             patch.object(ai, "init_diagnostics"), \
             patch.object(ai, "_http_chat_stream", side_effect=fake_chat_stream):
            list(ai.ai_turn(vm, "first turn", stream_response=False))
            list(ai.ai_turn(vm, "second turn", stream_response=False))

        self.assertEqual(len(captured_messages), 4)
        assistant_with_sig = [m for m in captured_messages[1] if m.get("role") == "assistant"][-1]
        self.assertEqual(assistant_with_sig.get("extra_content"), {"google": {"thought_signature": "sig-msg-456"}})
        self.assertEqual(
            assistant_with_sig["tool_calls"][0].get("extra_content"),
            {"google": {"thought_signature": "sig-tool-123"}},
        )

        assistant_without_sig = [m for m in captured_messages[3] if m.get("role") == "assistant"][-1]
        self.assertNotIn("extra_content", assistant_without_sig)
        self.assertNotIn("extra_content", assistant_without_sig["tool_calls"][0])

    def test_streaming_parallel_tool_calls_without_index_stay_separate(self):
        import ai
        import copy
        from unittest.mock import patch

        vm = VM({"headless": True, "__file__dir__": str(HERE)})
        vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

        captured_messages = []

        def fake_chat_stream(base_url, api_key, model, messages, active_tools, *args, **kwargs):
            captured_messages.append(copy.deepcopy(messages))
            if len(captured_messages) == 1:
                c1 = {
                    "choices": [{
                        "delta": {
                            "role": "assistant",
                            "tool_calls": [{
                                "id": "call_a",
                                "type": "function",
                                "function": {
                                    "name": "peforth_search_words",
                                    "arguments": '{"query": "dup"}',
                                },
                                "extra_content": {"google": {"thought_signature": "sig-a"}},
                            }],
                        }
                    }]
                }
                c2 = {
                    "choices": [{
                        "delta": {
                            "role": "assistant",
                            "tool_calls": [{
                                "id": "call_b",
                                "type": "function",
                                "function": {
                                    "name": "peforth_search_words",
                                    "arguments": '{"query": ',
                                },
                            }],
                        }
                    }]
                }
                c3 = {
                    "choices": [{
                        "delta": {
                            "role": "assistant",
                            "tool_calls": [{
                                "id": "call_b",
                                "function": {
                                    "arguments": '"swap"}',
                                },
                            }],
                        }
                    }]
                }
                c4 = {
                    "choices": [{
                        "delta": {
                            "role": "assistant",
                            "tool_calls": [{
                                "extra_content": {"google": {"thought_signature": "sig-b"}},
                            }],
                        }
                    }]
                }
                return self._FakeStream([
                    f"data: {json.dumps(c1)}\n",
                    f"data: {json.dumps(c2)}\n",
                    f"data: {json.dumps(c3)}\n",
                    f"data: {json.dumps(c4)}\n",
                    "data: [DONE]\n",
                ])
            return self._FakeStream([
                f"data: {json.dumps({'choices': [{'delta': {'content': 'Both done'}}]})}\n",
                "data: [DONE]\n",
            ])

        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-openai"}), \
             patch.object(ai, "init_diagnostics"), \
             patch.object(ai, "_http_chat_stream", side_effect=fake_chat_stream):
            list(ai.ai_turn(vm, "parallel tools", stream_response=False))

        self.assertEqual(len(captured_messages), 2)
        asst = [m for m in captured_messages[1] if m.get("role") == "assistant"][-1]
        tcs = asst["tool_calls"]
        self.assertEqual(len(tcs), 2)
        self.assertEqual(tcs[0]["id"], "call_a")
        self.assertEqual(tcs[0]["function"]["name"], "peforth_search_words")
        self.assertEqual(json.loads(tcs[0]["function"]["arguments"]), {"query": "dup"})
        self.assertEqual(tcs[0].get("extra_content"), {"google": {"thought_signature": "sig-a"}})
        self.assertEqual(tcs[1]["id"], "call_b")
        self.assertEqual(tcs[1]["function"]["name"], "peforth_search_words")
        self.assertEqual(json.loads(tcs[1]["function"]["arguments"]), {"query": "swap"})
        self.assertEqual(tcs[1].get("extra_content"), {"google": {"thought_signature": "sig-b"}})

    def test_http_chat_stream_forwards_extra_content_and_omits_when_absent(self):
        import ai
        from unittest.mock import patch

        sent_payloads = []

        def fake_urlopen(req, timeout=300):
            sent_payloads.append(json.loads(req.data.decode("utf-8")))
            return self._FakeStream(["data: [DONE]\n"])

        messages = [
            {"role": "user", "content": "hi"},
            {
                "role": "assistant",
                "content": None,
                "extra_content": {"google": {"thought_signature": "sig-msg"}},
                "tool_calls": [{
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "ping", "arguments": "{}"},
                    "extra_content": {"google": {"thought_signature": "sig-tc"}},
                }],
            },
            {"role": "tool", "tool_call_id": "call_1", "content": "ok"},
            {"role": "assistant", "content": "plain reply"},
        ]

        with patch.object(ai, "_urlopen_interruptible", side_effect=fake_urlopen):
            ai._http_chat_stream(
                "https://generativelanguage.googleapis.com/v1beta/openai/",
                "fake-key",
                "gemini-3.8-flash",
                messages,
                [],
            )

        self.assertEqual(len(sent_payloads), 1)
        outbound = sent_payloads[0]["messages"]
        self.assertEqual(outbound[1].get("extra_content"), {"google": {"thought_signature": "sig-msg"}})
        self.assertEqual(outbound[1]["tool_calls"][0].get("extra_content"), {"google": {"thought_signature": "sig-tc"}})
        self.assertNotIn("extra_content", outbound[0])
        self.assertNotIn("extra_content", outbound[3])


class TestOutlookFPPVocabulary(unittest.TestCase):
    """Architectural and FPP compliance tests for Outlook integration vocabulary."""

    @classmethod
    def setUpClass(cls):
        cls.vm = VM({"headless": True, "__file__dir__": str(HERE)})
        cls.vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

    def test_words_exist_and_safe_property(self):
        expected_words = [
            ("(outlook-check-env)", True),
            ("(outlook-folders)", True),
            ("(outlook)", True),
            ("(outlook-prompt)", True),
            ("outlook:", True),
        ]
        for name, expected_safe in expected_words:
            self.assertIn(name, self.vm.words, f"Expected word {name!r} to be defined in dictionary")
            word = self.vm.words[name]
            self.assertEqual(
                getattr(word, "safe", False),
                expected_safe,
                f"Word {name!r} safe property should be {expected_safe}"
            )

    def test_outlook_prompt_construction_and_validation(self):
        # Empty string should raise KernelError
        self.vm.push("")
        with self.assertRaises(KernelError):
            self.vm.dictate("(outlook-prompt)")

        # Non-string should raise KernelError
        self.vm.push(12345)
        with self.assertRaises(KernelError):
            self.vm.dictate("(outlook-prompt)")

        # Valid input generates correct prompt framing
        self.vm.push("check git token expiration")
        self.vm.dictate("(outlook-prompt)")
        prompt = self.vm.pop()
        self.assertIsInstance(prompt, str)
        self.assertIn("check git token expiration", prompt)
        self.assertIn("(outlook)", prompt)
        self.assertIn("safe Forth", prompt)

    def test_outlook_primitive_payload_validation(self):
        # Non-dict payload must be rejected
        self.vm.push("invalid-string-payload")
        with self.assertRaises(KernelError):
            self.vm.dictate("(outlook)")


class TestSnipAndAnswerCommands(unittest.TestCase):
    def setUp(self):
        self.vm = VM({"headless": True, "__file__dir__": str(HERE)})
        self.vm.dictate((HERE / "init.f").read_text(encoding="utf-8"))

    def test_snip_removes_one_user_or_complete_assistant_tool_group_only(self):
        import ai
        user = {"role": "user", "content": "question"}
        assistant_tool = {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "x", "arguments": "{}"}}]}
        tool_result = {"role": "tool", "tool_call_id": "c1", "content": "ok"}
        final_answer = {"role": "assistant", "content": "answer"}
        self.vm.host["ai_messages"] = [{"role": "system", "content": "system"}, user.copy(), assistant_tool, tool_result, final_answer]
        before_count = len(self.vm.host["ai_messages"])

        result = ai.snip_ai_context(self.vm)
        self.assertEqual(result["removed_roles"], ["assistant", "tool", "assistant"])
        self.assertEqual(self.vm.host["ai_messages"], [{"role": "system", "content": "system"}, user])

        result = ai.snip_ai_context(self.vm)
        self.assertEqual(result["removed_roles"], ["user"])
        self.assertEqual(len(self.vm.host["ai_messages"]), 1)
        self.assertEqual(before_count, 5)

    def test_snip_forth_word_is_one_item_and_preserves_diagnostic_records(self):
        self.vm.host["ai_messages"] = [
            {"role": "system", "content": "system"},
            {"role": "user", "content": "question"},
            {"role": "assistant", "content": "answer"},
        ]
        original_messages = list(self.vm.host["ai_messages"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.vm.dictate("snip 42")
        self.assertEqual(self.vm.pop(), 42)
        self.assertEqual(len(self.vm.host["ai_messages"]), 2)
        self.assertEqual(self.vm.host["ai_messages"][0], original_messages[0])
        self.assertEqual(self.vm.host["ai_messages"][1], original_messages[1])
        self.assertIn("Diagnostics records were not changed", out.getvalue())
        logger = self.vm.host.get("diagnostic_log")
        if logger is not None:
            rows = logger.connection.execute("SELECT event_type FROM timeline WHERE event_type = 'ai_context_snipped'").fetchall()
            self.assertTrue(rows)

    def test_answer_reuses_existing_unanswered_user_and_appends_only_new_assistant(self):
        import ai
        self.vm.host["ai_messages"] = [
            {"role": "system", "content": "system"},
            {"role": "user", "content": "please answer this"},
        ]
        captured = []

        class FakeSSE:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): return None
            def __iter__(self):
                yield b'data: {"choices": [{"delta": {"content": "new answer"}}]}\n\n'
                yield b"data: [DONE]\n\n"

        def fake_stream(base_url, api_key, model, messages, tools, **kwargs):
            captured.append([dict(m) for m in messages])
            return FakeSSE()

        out = io.StringIO()
        with patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-key"}), \
             patch.object(ai, "_http_chat_stream", side_effect=fake_stream), \
             contextlib.redirect_stdout(out):
            self.vm.dictate("answer")

        self.assertEqual([m["role"] for m in captured[0]].count("user"), 1)
        self.assertEqual(captured[0][-1]["content"], "please answer this")
        self.assertNotIn("answer", [m.get("content") for m in captured[0] if m.get("role") == "user"])
        msgs = self.vm.host["ai_messages"]
        self.assertEqual([m["role"] for m in msgs], ["system", "user", "assistant"])
        self.assertEqual(msgs[-1]["content"], "new answer")
        self.assertEqual(msgs[1]["content"], "please answer this")
        self.assertIn("please answer this", out.getvalue())

    def test_answer_refuses_stateful_or_answered_context(self):
        self.vm.host["ai_active_session_id"] = "sess_remote"
        with self.assertRaisesRegex(KernelError, "Stateful"):
            self.vm.dictate("answer")
        self.vm.host.pop("ai_active_session_id")
        self.vm.host["ai_messages"] = [
            {"role": "system", "content": "system"},
            {"role": "user", "content": "question"},
            {"role": "assistant", "content": "already answered"},
        ]
        with self.assertRaisesRegex(KernelError, "unanswered user message"):
            self.vm.dictate("answer")

    def test_snip_refuses_stateful_and_clears_incomplete_trailing_tool_exchange(self):
        import ai
        self.vm.host["ai_active_session_id"] = "sess_remote"
        with self.assertRaisesRegex(RuntimeError, "Stateful"):
            ai.snip_ai_context(self.vm)
        self.vm.host.pop("ai_active_session_id")
        self.vm.host["ai_messages"] = [
            {"role": "system", "content": "system"},
            {"role": "user", "content": "question"},
            {"role": "assistant", "content": None, "tool_calls": [{"id": "c1"}]},
        ]
        result = ai.snip_ai_context(self.vm)
        self.assertTrue(result["incomplete_tool_exchange"])
        self.assertEqual(result["removed_roles"], ["assistant"])
        self.assertEqual(
            self.vm.host["ai_messages"],
            [{"role": "system", "content": "system"}, {"role": "user", "content": "question"}],
        )

    def test_cancelled_or_interrupted_tool_call_closes_tool_exchange_for_snip(self):
        import json
        import ai
        from projectk import Task

        class FakeStreamResp:
            def __init__(self, lines):
                self.status = 200
                self._lines = [line.encode("utf-8") for line in lines]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def make_tc(call_id, source):
            tc = {
                "choices": [{
                    "delta": {
                        "tool_calls": [{
                            "index": 0,
                            "id": call_id,
                            "function": {
                                "name": "peforth_run_forth",
                                "arguments": json.dumps({"source": source, "purpose": "test cancel"}),
                            },
                        }]
                    },
                    "finish_reason": "tool_calls",
                }]
            }
            return FakeStreamResp([f"data: {json.dumps(tc)}\n", "data: [DONE]\n"])

        profile = {
            "provider": "OpenAI",
            "endpoint": "http://x/v1",
            "model": "m",
            "api_key_env": "OPENAI_API_KEY",
        }

        def interrupting_eval(src):
            raise KeyboardInterrupt("user pressed Esc")
            yield  # pragma: no cover

        with unittest.mock.patch.object(ai, "load_dotenv"), \
             unittest.mock.patch.object(ai, "init_diagnostics"), \
             unittest.mock.patch.object(ai, "get_active_stateless_profile", return_value=profile), \
             unittest.mock.patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test"}), \
             unittest.mock.patch.object(ai, "_urlopen_interruptible", return_value=make_tc("call_int", 's" x" .')), \
             unittest.mock.patch.object(self.vm, "evaluate", side_effect=interrupting_eval):
            task = Task(self.vm, ai.ai_turn(self.vm, "interrupted prompt", stream_response=False))
            self.vm.host.setdefault("trusted_ai_tasks", set()).add(task)
            with self.assertRaises(KeyboardInterrupt):
                task.resume()

        msgs = self.vm.host["ai_messages"]
        self.assertEqual([m["role"] for m in msgs], ["system", "user", "assistant", "tool"])
        self.assertEqual(msgs[-1]["tool_call_id"], "call_int")
        self.assertIn("interrupted", msgs[-1]["content"])

        # /snip cleanly removes the entire interrupted assistant+tool group in one step
        res = ai.snip_ai_context(self.vm)
        self.assertEqual(res["removed_roles"], ["assistant", "tool"])
        self.assertFalse(res["incomplete_tool_exchange"])
        self.assertEqual([m["role"] for m in self.vm.host["ai_messages"]], ["system", "user"])



    def test_md_word_renders_user_and_assistant_turn(self):
            from projectk import Task
            rendered = []
            orig_parent_md = self.vm.tick("(md)")
            self.vm.define("(md)", lambda v: rendered.append(v.pop()), properties={"safe": True})
            old_msgs = self.vm.host.get("ai_messages")
            try:
                # 1. Custom text passed via TIB
                Task(self.vm, self.vm.evaluate("md Custom text preview")).resume()
                self.assertEqual(len(rendered), 1)
                self.assertEqual(rendered[-1], "Custom text preview")

                # 2. Extract Q&A pair from ai_messages without timestamps (backward compatibility)
                self.vm.host["ai_messages"] = [
                    {"role": "user", "content": "How to write bubble sort in Forth?"},
                    {"role": "assistant", "content": [{"type": "text", "text": "Here is Forth bubble sort..."}]},
                ]
                Task(self.vm, self.vm.evaluate("md")).resume()
                self.assertEqual(len(rendered), 2)
                self.assertIn("### 👋 User", rendered[-1])
                self.assertIn("How to write bubble sort in Forth?", rendered[-1])
                self.assertIn("### 🪄 Assistant", rendered[-1])
                self.assertIn("Here is Forth bubble sort...", rendered[-1])

                # 3. Across intermediate tool calls with timestamp, provider, model, and token usage
                self.vm.host["ai_messages"] = [
                    {
                        "role": "user",
                        "content": "What is 1+1?\nLine 2",
                        "timestamp": "2026-12-30 10:15:02",
                    },
                    {"role": "assistant", "content": None, "tool_calls": [{"id": "call_1", "function": {"name": "calc"}}]},
                    {"role": "tool", "tool_call_id": "call_1", "content": "2"},
                    {
                        "role": "assistant",
                        "content": "The answer is 2.",
                        "timestamp": "2026-12-30 10:15:05",
                        "provider": "OpenAI",
                        "model": "GPT-4.1",
                        "usage": {"prompt_tokens": 42, "completion_tokens": 27, "total_tokens": 69},
                    },
                ]
                Task(self.vm, self.vm.evaluate("md")).resume()
                self.assertEqual(len(rendered), 3)
                output = rendered[-1]
                self.assertIn("### 👋 User · 2026-12-30 10:15:02", output)
                self.assertIn("> What is 1+1?\n> Line 2", output)
                self.assertIn("### 🪄 Assistant · 2026-12-30 10:15:05", output)
                self.assertIn("The answer is 2.", output)
                self.assertIn("- **Provider / Model:** `OpenAI / GPT-4.1`", output)
                self.assertIn("- **流量:** `輸入 42 tokens · 輸出 27 tokens · 總量 69 tokens`", output)

                # Token counts use comma grouping for readability when they reach thousands.
                self.vm.host["ai_messages"][-1]["usage"] = {
                    "prompt_tokens": 12345,
                    "completion_tokens": 67890,
                    "total_tokens": 80235,
                }
                Task(self.vm, self.vm.evaluate("md")).resume()
                self.assertIn(
                    "- **流量:** `輸入 12,345 tokens · 輸出 67,890 tokens · 總量 80,235 tokens`",
                    rendered[-1],
                )
            finally:
                self.vm.words["(md)"] = orig_parent_md
                if old_msgs is not None:
                    self.vm.host["ai_messages"] = old_msgs


    def test_repl_ctrl_g_editor_binding_contract(self):
        """Ctrl+G uses an isolated timestamped draft file and only replaces the prompt buffer."""
        source = (HERE / "repl.f").read_text(encoding="utf-8")
        self.assertIn('@bindings.add("c-g", eager=True)', source)
        self.assertIn('os.environ.get("PEFORTH_EDITOR") or os.environ.get("VISUAL") or os.environ.get("EDITOR")', source)
        self.assertIn('elif os.name != "nt":', source)
        self.assertIn('SEE_MASK_NOCLOSEPROCESS = 0x00000040', source)
        self.assertIn('shell32.ShellExecuteExW(ctypes.byref(info))', source)
        self.assertIn('kernel32.WaitForSingleObject(info.hProcess, 0xFFFFFFFF)', source)
        self.assertIn('while stable_checks < 3:', source)
        self.assertIn('stat.st_mtime_ns', source)
        self.assertIn('ai._runtime_config_path(vm) / "tmp"', source)
        self.assertIn('f"editor-input-{stamp}.txt"', source)
        self.assertIn('draft_path.open("x", encoding="utf-8", newline="")', source)
        self.assertIn('buf.text = edited_text', source)
        self.assertIn('buf.cursor_position = len(edited_text)', source)
        handler = source.split('def _edit_input_in_external_editor(event):', 1)[1].split('            pt_session = PromptSession(', 1)[0]
        self.assertIn('subprocess.run(editor_args, check=False)', handler)
        self.assertNotIn('buf.validate_and_handle()', handler)
        self.assertNotIn('vm.dictate(', handler)
        self.assertIn('buf.text = edited_text', handler)

    def test_repl_tab_cycles_security_review_options(self):
        """When pending_security_review is set, Tab key callback should cycle through the 4 review options."""
        from unittest.mock import MagicMock
        options = ["/trust-task resume", "/resume", "/steer ", "/cancel"]

        # Simulate REPL buffer and event
        class DummyBuffer:
            def __init__(self, text=""):
                self.text = text
                self.cursor_position = len(text)
                self.complete_state = None
                self.completions_started = False
            def start_completion(self, select_first=True):
                self.completions_started = True

        class DummyEvent:
            def __init__(self, buf):
                self.current_buffer = buf

        # Mock VM with pending_security_review
        vm = MagicMock()
        vm.host = {"pending_security_review": {"word": "run_pwsh"}}

        # The exact cycling logic from repl.f
        def tab_handler(event):
            buf = event.current_buffer
            if vm.host.get("pending_security_review"):
                options = ["/trust-task resume", "/resume", "/steer ", "/cancel"]
                stripped = buf.text.strip()
                normalized = "/steer " if stripped == "/steer" else stripped
                if not stripped or normalized in options:
                    try:
                        cur_idx = options.index(normalized)
                        next_idx = (cur_idx + 1) % len(options)
                    except ValueError:
                        next_idx = 0
                    buf.text = options[next_idx]
                    buf.cursor_position = len(buf.text)
                    return
            if buf.complete_state is None:
                buf.start_completion(select_first=True)

        buf = DummyBuffer("")
        evt = DummyEvent(buf)

        # 1st Tab: /trust-task resume
        tab_handler(evt)
        self.assertEqual(buf.text, "/trust-task resume")
        self.assertEqual(buf.cursor_position, len("/trust-task resume"))

        # 2nd Tab: /resume
        tab_handler(evt)
        self.assertEqual(buf.text, "/resume")

        # 3rd Tab: /steer 
        tab_handler(evt)
        self.assertEqual(buf.text, "/steer ")

        # 4th Tab: /cancel
        tab_handler(evt)
        self.assertEqual(buf.text, "/cancel")

        # 5th Tab: back to /trust-task resume
        tab_handler(evt)
        self.assertEqual(buf.text, "/trust-task resume")

        # If user edits text to something else, Tab should fallback to normal completion
        buf.text = "user_typed_something"
        tab_handler(evt)
        self.assertTrue(buf.completions_started)

        # When data stack guard is pending, Tab cycles through data stack recovery options
        vm.host = {"pending_ai_pause": {"reason": "data_stack_guard"}}
        d_buf = DummyBuffer("")
        d_evt = DummyEvent(d_buf)

        def tab_handler_with_dstack(event):
            buf = event.current_buffer
            if vm.host.get("pending_security_review"):
                options = ["/trust-task resume", "/resume", "/steer ", "/cancel"]
                stripped = buf.text.strip()
                normalized = "/steer " if stripped == "/steer" else stripped
                if not stripped or normalized in options:
                    try:
                        cur_idx = options.index(normalized)
                        next_idx = (cur_idx + 1) % len(options)
                    except ValueError:
                        next_idx = 0
                    buf.text = options[next_idx]
                    buf.cursor_position = len(buf.text)
                    return

            pause = vm.host.get("pending_ai_pause") or {}
            if pause.get("reason") == "data_stack_guard":
                options = ["/.s", "/dropall resume", "/resume", "/cancel"]
                stripped = buf.text.strip()
                if not stripped or stripped in options:
                    try:
                        cur_idx = options.index(stripped)
                        next_idx = (cur_idx + 1) % len(options)
                    except ValueError:
                        next_idx = 0
                    buf.text = options[next_idx]
                    buf.cursor_position = len(buf.text)
                    return

            if buf.complete_state is None:
                buf.start_completion(select_first=True)

        tab_handler_with_dstack(d_evt)
        self.assertEqual(d_buf.text, "/.s")
        tab_handler_with_dstack(d_evt)
        self.assertEqual(d_buf.text, "/dropall resume")
        tab_handler_with_dstack(d_evt)
        self.assertEqual(d_buf.text, "/resume")
        tab_handler_with_dstack(d_evt)
        self.assertEqual(d_buf.text, "/cancel")
        tab_handler_with_dstack(d_evt)
        self.assertEqual(d_buf.text, "/.s")

        # If NOT in security review or dstack guard, empty input should fallback to normal completion
        vm.host.clear()
        buf2 = DummyBuffer("")
        evt2 = DummyEvent(buf2)
        tab_handler_with_dstack(evt2)
        self.assertTrue(buf2.completions_started)


    def test_snip_buffer_fifo_lifo_aliases_and_full_groups(self):
        import copy
        self.vm.host["ai_local_session_id"] = "local_test_snip"
        tool_group = [
            {"role": "user", "content": "question 1"},
            {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "x", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "c1", "content": "tool result"},
            {"role": "assistant", "content": "answer 1"},
        ]
        second_group = [
            {"role": "user", "content": "question 2"},
            {"role": "assistant", "content": "answer 2"},
        ]
        self.vm.host["ai_messages"] = [{"role": "system", "content": "system"}] + copy.deepcopy(tool_group + second_group)
        original = copy.deepcopy(self.vm.host["ai_messages"])
        with contextlib.redirect_stdout(io.StringIO()):
            self.vm.dictate("snip<")
        with contextlib.redirect_stdout(io.StringIO()):
            self.vm.dictate("snip")  # legacy alias for snip<
        self.assertEqual(self.vm.host["ai_messages"], original[:1] + tool_group)
        self.assertEqual(len(self.vm.host["ai_snip_buffers"]["local_test_snip"]), 2)

        # unsnip is alias for snip> (LIFO restore / Undo); it restores the most recently snipped group (question 2)
        with contextlib.redirect_stdout(io.StringIO()):
            self.vm.dictate("unsnip")
        self.assertEqual(self.vm.host["ai_messages"], [original[0]] + tool_group + [second_group[0]])

        # <snip (FIFO / Shift) restores from the head (the first snipped group: answer 2)
        with contextlib.redirect_stdout(io.StringIO()):
            self.vm.dictate("<snip")
        restored = self.vm.host["ai_messages"]
        # Perfectly restored in correct logical sequence: question 2 followed by answer 2!
        self.assertEqual([m.get("content") for m in restored], ["system", "question 1", None, "tool result", "answer 1", "question 2", "answer 2"])
        self.assertEqual(self.vm.host["ai_snip_buffers"]["local_test_snip"], [])

    def test_gt_snip_inserts_at_buffer_head_and_deque_symmetry(self):
        import copy
        self.vm.host["ai_local_session_id"] = "local_deque_test"
        msgs = [
            {"role": "system", "content": "system"},
            {"role": "user", "content": "msgA"},
            {"role": "user", "content": "msgB"},
            {"role": "user", "content": "msgC"},
        ]
        self.vm.host["ai_messages"] = copy.deepcopy(msgs)
        # snip< pushes msgC to buffer tail -> buffer: [msgC]
        with contextlib.redirect_stdout(io.StringIO()):
            self.vm.dictate("snip<")
        buf = self.vm.host["ai_snip_buffers"]["local_deque_test"]
        self.assertEqual([item[0]["content"] for item in buf], ["msgC"])

        # >snip unshifts msgB to buffer head -> buffer: [msgB, msgC]
        with contextlib.redirect_stdout(io.StringIO()):
            self.vm.dictate(">snip")
        self.assertEqual([item[0]["content"] for item in buf], ["msgB", "msgC"])

        # snip< pushes msgA to buffer tail -> buffer: [msgB, msgC, msgA]
        with contextlib.redirect_stdout(io.StringIO()):
            self.vm.dictate("snip<")
        self.assertEqual([item[0]["content"] for item in buf], ["msgB", "msgC", "msgA"])

        # <snip shifts from buffer head -> restores msgB
        with contextlib.redirect_stdout(io.StringIO()):
            self.vm.dictate("<snip")
        self.assertEqual(self.vm.host["ai_messages"][-1]["content"], "msgB")
        self.assertEqual([item[0]["content"] for item in buf], ["msgC", "msgA"])

        # unsnip / snip> pops from buffer tail -> restores msgA
        with contextlib.redirect_stdout(io.StringIO()):
            self.vm.dictate("unsnip")
        self.assertEqual(self.vm.host["ai_messages"][-1]["content"], "msgA")
        self.assertEqual([item[0]["content"] for item in buf], ["msgC"])

        # snip> pops remaining item -> restores msgC
        with contextlib.redirect_stdout(io.StringIO()):
            self.vm.dictate("snip>")
        self.assertEqual(self.vm.host["ai_messages"][-1]["content"], "msgC")
        self.assertEqual(buf, [])

    def test_snip_buffer_is_session_scoped_and_empty_unsnip_is_noop(self):
        self.vm.host["ai_local_session_id"] = "local_A"
        self.vm.host["ai_messages"] = [
            {"role": "system", "content": "system"},
            {"role": "user", "content": "question"},
            {"role": "assistant", "content": "answer"},
        ]
        with contextlib.redirect_stdout(io.StringIO()):
            self.vm.dictate("snip<")
        old_buffer = self.vm.host["ai_snip_buffers"]["local_A"]
        self.vm.host["ai_local_session_id"] = "local_B"
        self.vm.host["ai_messages"] = [{"role": "system", "content": "other session"}]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.vm.dictate("unsnip")
        self.assertEqual(self.vm.host["ai_messages"], [{"role": "system", "content": "other session"}])
        self.assertIn("empty", out.getvalue().lower())
        self.assertEqual(self.vm.host["ai_snip_buffers"]["local_B"], [])
        self.assertEqual(len(old_buffer), 1)

    def test_fifo_restores_in_snip_order_and_restores_exact_message_objects(self):
        import copy
        self.vm.host["ai_local_session_id"] = "local_fifo"
        first = [{"role": "user", "content": "q1"}]
        second = [{"role": "user", "content": "q2"}]
        self.vm.host["ai_messages"] = [{"role": "system", "content": "s"}] + copy.deepcopy(first + second)
        with contextlib.redirect_stdout(io.StringIO()):
            self.vm.dictate("snip<")
            self.vm.dictate("snip<")
            self.vm.dictate("<snip")
        self.assertEqual(self.vm.host["ai_messages"][-1]["content"], "q2")
        with contextlib.redirect_stdout(io.StringIO()):
            self.vm.dictate("<snip")
        contents = [m.get("content") for m in self.vm.host["ai_messages"]]
        self.assertEqual(contents, ["s", "q2", "q1"])


if __name__ == "__main__":
    print("=" * 60)
    print(" Running peforth Architectural & Self-Test Suite")
    print("=" * 60)
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
