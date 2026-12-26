code (ai-search)
    import ai, sqlite3
    from pathlib import Path
    from urllib.parse import quote

    req = vm.pop()
    if isinstance(req, str):
        req = {"query": req}
    if not isinstance(req, dict):
        raise TypeError("(ai-search) expects a query string or request dict.")

    original_query = str(req.get("query") or req.get("original_query") or "").strip()
    improved_query = req.get("improved_query")
    if improved_query is not None and not isinstance(improved_query, str):
        raise TypeError("improved_query must be a string when provided.")
    improved_query = improved_query.strip() if isinstance(improved_query, str) else ""
    search_text = improved_query or original_query
    if not search_text:
        raise ValueError("(ai-search) requires a non-empty query (or improved_query).")
    scope = str(req.get("scope", "stateless") or "stateless").strip().casefold()

    if scope not in ("stateless", "stateful", "both"):
        raise ValueError("scope must be stateless, stateful, or both")

    terms = [x.casefold() for x in search_text.split() if x.strip()]
    results = []

    # 1. Stateless (ai-diagnostics.sqlite3 in mode=ro)
    if scope in ("stateless", "both"):
        db = Path(ai._diagnostic_db_path(vm))
        if db.is_file():
            uri = "file:" + quote(str(db.resolve()), safe="/:\\") + "?mode=ro"
            with sqlite3.connect(uri, uri=True, timeout=5) as c:
                c.row_factory = sqlite3.Row
                tables = {r[0] for r in c.execute("select name from sqlite_master where type='table'")}
                if {"turns", "contents"} <= tables:
                    sql = """
                        SELECT t.remote_session_id AS sid,
                               MIN(t.started_at) AS created,
                               MAX(COALESCE(t.ended_at, t.started_at)) AS active,
                               c.content_text AS txt
                        FROM turns t
                        LEFT JOIN contents c
                          ON c.content_id = t.prompt_content_id OR c.content_id = t.output_content_id
                        WHERE t.remote_session_id LIKE 'local_%'
                           OR t.remote_session_id LIKE 'fork_%'
                        GROUP BY t.remote_session_id, t.turn_id, c.content_id
                    """
                    groups = {}
                    for r in c.execute(sql):
                        sid = r["sid"]
                        row = groups.setdefault(sid, {
                            "source": "stateless",
                            "session_id": sid,
                            "description": "",
                            "created_at": r["created"],
                            "last_active_at": r["active"],
                            "matches": [],
                            "_texts": []
                        })
                        txt = str(r["txt"] or "")
                        if txt:
                            row["_texts"].append(txt)
                            if any(k in txt.casefold() for k in terms):
                                snippet = " ".join(txt.split())
                                if len(snippet) > 220:
                                    hit = min((snippet.casefold().find(k) for k in terms if k in snippet.casefold()), default=0)
                                    lo = max(0, hit - 80)
                                    snippet = ("..." if lo else "") + snippet[lo:lo + 220] + "..."
                                row["matches"].append("[diagnostic] " + snippet)
                    for sid, row in groups.items():
                        if "local_sessions" in tables:
                            d = c.execute("SELECT description FROM local_sessions WHERE session_id=?", (sid,)).fetchone()
                            row["description"] = str(d[0] or "") if d else ""
                        hay = " ".join(row.pop("_texts")).casefold()
                        if any(k in hay or k in row["description"].casefold() for k in terms):
                            row["matches"] = list(dict.fromkeys(row["matches"]))
                            results.append(row)

    # 2. Stateful (local mirror)
    if scope in ("stateful", "both"):
        for r in ai.search_local_sessions(search_text):
            results.append({
                "source": "stateful",
                "session_id": r.get("id") or r.get("session_id") or "",
                "description": r.get("description") or "",
                "created_at": r.get("created_at"),
                "last_active_at": r.get("last_active_at"),
                "status": r.get("status"),
                "model": r.get("model"),
                "remote_deleted": r.get("remote_deleted", False),
                "matches": list(r.get("matches") or [])
            })

    results.sort(key=lambda r: str(r.get("last_active_at") or ""), reverse=True)
    vm.push(results)
    end-code last :: safe=True
    // ( query-string | request-dict -- results-list ) Search prior AI conversations; AI may call this directly.
    /// Simplest use: pass a natural-language query string. A request dict may instead contain query (or original_query), optional improved_query, and optional scope.
    /// improved_query is optional; when omitted or blank, the original query is used. Supply it only when you already have concise search terms.
    /// scope defaults to stateless. Use stateful for mirrored sess_* conversations, or both to search both sources.
    /// Stateless searches local_*/fork_* sessions in the diagnostics DB read-only; stateful searches sessions in the local SQLite mirror.
    /// Returns result dicts with source, session_id, description, timestamps, and matching snippets; does not print or invoke another AI.

code ai-search:
    import shlex, json, re, datetime, ai
    from pathlib import Path

    raw = vm.input.rest().strip()
    scope = "stateless"
    args = shlex.split(raw) if raw else []
    if args and args[0].startswith("--"):
        opt = args.pop(0)
        scope = {"--stateless": "stateless", "--stateful": "stateful", "--both": "both"}.get(opt)
        if scope is None:
            raise ValueError("Use --stateless, --stateful, or --both")

    original_query = " ".join(args).strip()
    if not original_query:
        raise ValueError("ai-search: query required")

    print(f"[ai-search:] 分析查詢意圖 (scope: {scope})...")

    # Step 1: AI 改良 query
    rewrite_prompt = f"""你是對話記錄搜尋專家。請分析使用者的自然語言查詢，提取並改寫成 1 到 4 個最精準的全文檢索關鍵詞（請以空格分隔，只輸出關鍵詞，不要任何引號或多餘說明）：
使用者查詢：{original_query}
關鍵詞："""
    vm.push({"tools": "none"})
    vm.push(rewrite_prompt)
    vm.push(False)
    yield from vm.call(vm.tick("(subagent)"))
    improved_query = str(vm.pop() or "").strip().strip('"\'\n')
    if not improved_query:
        raise RuntimeError("ai-search: query improvement returned an empty result; search aborted (no fallback to the original query).")
    print(f"[ai-search:] 改良檢索詞: {improved_query}")

    # Step 2: 發給 (ai-search) 找候選
    req = {
        "query": original_query,
        "improved_query": improved_query,
        "scope": scope
    }
    vm.push(req)
    yield from vm.call(vm.tick("(ai-search)"))
    rows = vm.pop() or []

    if not rows:
        payload = {
            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "original_query": original_query,
            "improved_query": improved_query,
            "scope": scope,
            "results": []
        }
        tmp_dir = ai._runtime_config_path(vm) / "tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        artifact = tmp_dir / ("ai-search-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".json")
        artifact.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"No {scope} sessions matched {improved_query!r} (original: {original_query!r}).")
        print(f"Search artifact: {artifact}")
        return

    print(f"[ai-search:] 檢索到 {len(rows)} 個候選 session，進行 AI Re-rank...")

    # Step 3: AI Re-rank
    candidate_summary = []
    for r in rows[:15]:
        candidate_summary.append({
            "session_id": r.get("session_id"),
            "source": r.get("source"),
            "description": r.get("description") or "(untitled)",
            "snippets": (r.get("matches") or [])[:3]
        })

    rerank_prompt = f"""你是歷史對話搜尋 Re-rank 專家。
使用者原始問題是：{original_query}
檢索關鍵字是：{improved_query}

以下是檢索到的候選對話 session 清單：
{json.dumps(candidate_summary, ensure_ascii=False, indent=2)}

請判斷哪些 session 最能真正回答使用者的原始問題。
優先挑選直接相關、有實際動作或確認結果的對話；排除只是本輪搜尋、道歉、偶然提及的無關項目。
請只輸出純 JSON 陣列（不要 markdown 程式碼區塊標記，不要多餘文字）：
[
  {{"session_id": "...", "reason": "簡短繁體中文說明為什麼相關"}}
]
"""
    vm.push({"tools": "none"})
    vm.push(rerank_prompt)
    vm.push(False)
    yield from vm.call(vm.tick("(subagent)"))
    rerank_raw = str(vm.pop() or "").strip()

    ranked_items = []
    try:
        clean_json = re.sub(r"^```(?:json)?|```$", "", rerank_raw.strip(), flags=re.MULTILINE).strip()
        parsed = json.loads(clean_json)
        if isinstance(parsed, list):
            ranked_items = parsed
    except Exception:
        ranked_items = []

    rows_by_id = {r.get("session_id"): r for r in rows}

    # 4. 回報給 User
    print(f"\n=== [ai-search: 結果重排] ===")
    seen = set()
    rank = 1
    for item in ranked_items:
        sid = item.get("session_id")
        if sid in rows_by_id and sid not in seen:
            seen.add(sid)
            r = rows_by_id[sid]
            reason = item.get("reason", "")
            print(f"{rank}. [{r.get('source')}] {r.get('description') or '(untitled)'} [{sid}]")
            if reason:
                print(f"   ★ 相關理由: {reason}")
            for m in (r.get("matches") or [])[:2]:
                print(f"     {m}")
            rank += 1

    # Build a durable artifact containing the original structured records and AI ranking.
    ranked_results = []
    for item in ranked_items:
        sid = item.get("session_id") if isinstance(item, dict) else None
        if sid in rows_by_id:
            ranked_results.append({**rows_by_id[sid], "rank_reason": item.get("reason", "")})
    ranked_ids = {r.get("session_id") for r in ranked_results}
    ranked_results.extend(r for r in rows if r.get("session_id") not in ranked_ids)
    payload = {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "original_query": original_query,
        "improved_query": improved_query,
        "scope": scope,
        "rerank_raw": rerank_raw,
        "results": ranked_results
    }
    tmp_dir = ai._runtime_config_path(vm) / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    artifact = tmp_dir / ("ai-search-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".json")
    artifact.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Search artifact: {artifact}")

    # 補上未被 rerank 顯式列出但有檢索到的項目
    for r in rows:
        sid = r.get("session_id")
        if sid not in seen:
            seen.add(sid)
            print(f"{rank}. [{r.get('source')}] {r.get('description') or '(untitled)'} [{sid}]")
            for m in (r.get("matches") or [])[:2]:
                print(f"     {m}")
            rank += 1
    end-code last :: safe=True
    // ( [--stateless|--stateful|--both] <query> -- ) Search prior sessions with query expansion, candidate retrieval, and AI re-ranking.
    /// Defaults to --stateless. Parses natural language, expands query with AI, calls (ai-search), re-ranks matches by relevance, and displays results.
