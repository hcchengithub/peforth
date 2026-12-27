\ browser.f - Optional browser and web automation extension for peforth
\ Powered by Stagehand + Playwright (and optional Crawl4AI)
\
\ Usage:
\   include browser.f
\   browser-selftest

\ =====================================================================
\ 1. Capability Guidance Words
\ =====================================================================

: crawl4ai // ( -- str ) Return AI guidance for the Crawl4AI web-crawling package.
    <text>
    Crawl4AI can fetch/render pages and return Markdown when ordinary HTTP is insufficient.
    Python API: from crawl4ai import AsyncWebCrawler; await crawler.arun(url).
    This word only describes the capability; it does not perform a crawl.
    </text> ;
    last :: safe=True
    /// Best for reading/crawling pages and obtaining Markdown, including pages needing browser rendering.
    /// Requires crawl4ai to be installed in the active peforth Python environment.

: stagehand // ( -- str ) Return AI guidance for the Stagehand browser-automation SDK.
    <text>
    Stagehand + Playwright provide interactive browser automation: observe controls, act, and extract structured data.
    Model-backed actions/extractions need model access; load secrets from environment/.env, never hard-code them.
    These words only report capability. Browser actions may have side effects; review before submission.
    </text> ;
    last :: safe=True
    /// Best for observing interactive pages, clicking/filling controls, and extracting structured data via the async Python SDK.
    /// Requires stagehand and Playwright Chromium to be installed in the active peforth Python environment.

\ =====================================================================
\ 2. Background Stagehand Session Manager
\ =====================================================================

    <py>
        import asyncio
        import os
        import threading
        from pathlib import Path

        class _StagehandSessionManager:
            def __init__(self):
                self.loop = None
                self.thread = None
                self._lock = threading.Lock()
                self.browser = None
                self.client = None
                self.page = None

            def _ensure_loop(self):
                with self._lock:
                    if self.loop is None or self.thread is None or not self.thread.is_alive():
                        self.loop = asyncio.new_event_loop()
                        self.thread = threading.Thread(target=self._run_loop, daemon=True)
                        self.thread.start()

            def _run_loop(self):
                asyncio.set_event_loop(self.loop)
                self.loop.run_forever()

            def run_coro(self, coro, timeout=60):
                self._ensure_loop()
                future = asyncio.run_coroutine_threadsafe(coro, self.loop)
                return future.result(timeout)

            async def _open(self, url, persistent=False, headless=False, allow_dummy_key=False):
                import stagehand

                if self.browser is None or self.browser.closed:
                    kwargs = {"headless": bool(headless)}
                    if persistent:
                        profile = Path.home() / ".peforth" / "profiles" / "stagehand-browser"
                        profile.mkdir(parents=True, exist_ok=True)
                        kwargs["user_data_dir"] = profile
                        kwargs["preserve_user_data_dir"] = True
                    api_key = os.environ.get("OPENAI_API_KEY")
                    if not api_key and allow_dummy_key:
                        api_key = "sk-selftest-unused"
                    self.browser = await stagehand.local_browser.launch(**kwargs)
                    self.client = await stagehand.Stagehand.create(
                        browser=self.browser,
                        model="openai/gpt-4o-mini",
                        model_api_key=api_key,
                    )
                    self.page = await self.client.browser.context.new_page()
                if url:
                    await self.page.goto(url)
                url_val = await self.page.url() if callable(getattr(self.page, "url", None)) else self.page.url
                title_val = await self.page.title()
                return {"url": url_val, "title": title_val}

            async def _get_page_info(self, max_chars=12000):
                if self.page is None or (self.browser and self.browser.closed):
                    raise RuntimeError("No active browser. Use browser-open first.")
                url_val = await self.page.url() if callable(getattr(self.page, "url", None)) else self.page.url
                title_val = await self.page.title()
                text = await self.page.locator("body").inner_text(timeout=10000)
                return {"url": url_val, "title": title_val, "text": text[:max_chars]}

            async def _extract(self, instruction):
                if self.client is None or self.page is None or (self.browser and self.browser.closed):
                    raise RuntimeError("No active browser. Use browser-open first.")
                res = await self.client.extract(instruction, page=self.page)
                url_val = await self.page.url() if callable(getattr(self.page, "url", None)) else self.page.url
                title_val = await self.page.title()
                return {"url": url_val, "title": title_val, "extraction": res}

            async def _close(self):
                if self.client:
                    try:
                        await self.client.close()
                    except Exception:
                        pass
                    self.client = None
                if self.browser and not self.browser.closed:
                    try:
                        await self.browser.close()
                    except Exception:
                        pass
                    self.browser = None
                self.page = None

        vm.host["_StagehandSessionManager"] = _StagehandSessionManager
        if "stagehand_session_mgr" not in vm.host:
            vm.host["stagehand_session_mgr"] = _StagehandSessionManager()
    </py>

\ =====================================================================
\ 3. Interactive Browser Control Words
\ =====================================================================

code browser-open
    url = vm.pop()
    if not isinstance(url, str):
        raise TypeError("browser-open expects a URL string on TOS")
    mgr = vm.host["stagehand_session_mgr"]
    res = mgr.run_coro(mgr._open(url, persistent=False))
    print(f"[browser] Opened: {res.get('url')} - '{res.get('title')}'")
    vm.push(res)
    end-code
    last :: safe=True
    // ( url-str -- info-dict ) Open a URL in visible Chromium via persistent background Stagehand session.
    /// Keeps browser open across Forth turns so user can interact/login manually.

code browser-open-persistent
    url = vm.pop()
    if not isinstance(url, str):
        raise TypeError("browser-open-persistent expects a URL string on TOS")
    mgr = vm.host["stagehand_session_mgr"]
    res = mgr.run_coro(mgr._open(url, persistent=True))
    print(f"[browser-persistent] Opened: {res.get('url')} - '{res.get('title')}'")
    vm.push(res)
    end-code
    last :: safe=True
    // ( url-str -- info-dict ) Open a URL in visible Chromium with persistent local profile ~/.peforth/profiles/stagehand-browser.
    /// Preserves cookies and login credentials across browser restarts.

code browser-page
    mgr = vm.host["stagehand_session_mgr"]
    res = mgr.run_coro(mgr._get_page_info())
    print(f"[browser] Current page: {res.get('url')} - '{res.get('title')}' ({len(res.get('text', ''))} chars)")
    vm.push(res)
    end-code
    last :: safe=True
    // ( -- info-dict ) Read current page URL, title, and body inner_text from the active browser session.
    /// Pure DOM read without invoking AI models or executing side-effect actions.

code browser-extract
    instruction = vm.pop()
    if not isinstance(instruction, str):
        raise TypeError("browser-extract expects an instruction string on TOS")
    mgr = vm.host["stagehand_session_mgr"]
    res = mgr.run_coro(mgr._extract(instruction))
    vm.push(res)
    end-code
    last :: safe=True
    // ( instruction-str -- info-dict ) Use Stagehand AI extraction on the current page.

code browser-close
    mgr = vm.host["stagehand_session_mgr"]
    mgr.run_coro(mgr._close())
    print("[browser] Closed browser session.")
    end-code
    last :: safe=True
    // ( -- ) Close active Stagehand browser and reset background session.

\ =====================================================================
\ 4. Manual Self-Test (Run Explicitly via `browser-selftest`)
\ =====================================================================

: (browser-assert) // ( flag msg -- ) Assert flag is truthy, otherwise print msg and abort.
    swap if
        drop
    else
        cr ." [FAIL] Browser assertion failed: " . cr
        abort
    then ;
    last :: safe=True

code (browser-selftest-headless)
    cls = vm.host.get("_StagehandSessionManager")
    if cls is None:
        raise KernelError("_StagehandSessionManager is not initialized")
    test_mgr = cls()
    test_url = "data:text/html,<title>peforth-browser-selftest</title><h1>Browser OK</h1>"
    try:
        # Verify error when reading before opening a browser
        no_browser_err = None
        try:
            test_mgr.run_coro(test_mgr._get_page_info())
        except RuntimeError as exc:
            no_browser_err = str(exc)
        if not no_browser_err or "No active browser" not in no_browser_err:
            raise KernelError(f"Expected 'No active browser' error, got: {no_browser_err!r}")

        # Verify idempotent close when no browser is active
        test_mgr.run_coro(test_mgr._close())

        # Launch headless Chromium against an offline data: URL (no API key or window needed)
        opened = test_mgr.run_coro(
            test_mgr._open(test_url, persistent=False, headless=True, allow_dummy_key=True)
        )
        if opened.get("title") != "peforth-browser-selftest":
            raise KernelError(f"Unexpected page title: {opened!r}")

        info = test_mgr.run_coro(test_mgr._get_page_info())
        if info.get("title") != "peforth-browser-selftest":
            raise KernelError(f"browser-page title mismatch: {info!r}")
        if "Browser OK" not in (info.get("text") or ""):
            raise KernelError(f"browser-page body mismatch: {info!r}")
    finally:
        try:
            test_mgr.run_coro(test_mgr._close())
        finally:
            if test_mgr.loop is not None and test_mgr.loop.is_running():
                test_mgr.loop.call_soon_threadsafe(test_mgr.loop.stop)
            if test_mgr.thread is not None and test_mgr.thread.is_alive():
                test_mgr.thread.join(timeout=2)
    vm.push(True)
    end-code
    last :: safe=True
    // ( -- flag ) Launch a headless Chromium smoke test against a local data: URL, verify DOM read, and clean up.

: browser-selftest // ( -- ) Verify browser.f words and run a headless Chromium open/read/close smoke test.
    \ 1. Capability guidance words return non-empty strings without leaking stack items
    crawl4ai count 0 > s" crawl4ai returns non-empty string" (browser-assert) drop
    stagehand count 0 > s" stagehand returns non-empty string" (browser-assert) drop

    \ 2. Shared session manager is registered in vm.host
    <py> vm.push("stagehand_session_mgr" in vm.host) </py> s" stagehand_session_mgr registered" (browser-assert)

    \ 3. Real headless browser open, DOM read, and clean close
    (browser-selftest-headless) s" headless browser smoke test" (browser-assert)

    ." [browser.f] Self-test passed." cr ;
    last :: safe=True
    /// Run manually after `include browser.f` to verify Stagehand + Playwright Chromium end-to-end without opening a visible window or calling an LLM API.
