\ jev.f - TypeSafe Jev System One client extension for peforth
\
\ Usage:
\   include jev.f
\   s" {\"state\":\"The customer was charged twice and requests a refund.\",\"questions\":{\"billing\":{\"type\":\"noul\",\"instructions\":\"Is this message about billing?\"}}}" json> (jev-system-one)
\
\ Jev is a System One model for typed judgments, not a chat/completion model.
\ It evaluates state against Noul, Choice, Score, and Box questions, returning
\ structured answers, probabilities/confidence (question-dependent), and usage.

\ =====================================================================
\ 1. TypeSafe System One API
\ =====================================================================

code (jev-system-one)
    import os
    import json
    import urllib.request
    import urllib.error
    import ai

    request = vm.pop()
    if not isinstance(request, dict):
        raise TypeError("(jev-system-one) expects a request dict on TOS")
    if "state" not in request or "questions" not in request:
        raise ValueError("(jev-system-one) request requires 'state' and 'questions'")
    if not isinstance(request["questions"], dict) or not request["questions"]:
        raise ValueError("(jev-system-one) 'questions' must be a non-empty dict")

    ai.load_dotenv()
    api_key = os.environ.get("TYPESAFE_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("TYPESAFE_API_KEY is not set in the runtime environment or .env")

    payload = dict(request)
    payload.setdefault("model", "jev-latest")
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    for optional_header in ("TypeSafe-Danger-Zone-Images", "TypeSafe-Danger-Zone-Long-Context"):
        if payload.pop(optional_header, False) is True:
            headers[optional_header] = "true"
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    req = urllib.request.Request(
        "https://api.typesafe.ai/v1/systemone",
        data=body,
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            raw = response.read().decode("utf-8", errors="replace")
            result = json.loads(raw)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"TypeSafe System One HTTP {exc.code}: {detail[:4000]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"TypeSafe System One connection failed: {exc.reason}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"TypeSafe System One returned invalid JSON: {exc}") from exc

    if not isinstance(result, dict) or not isinstance(result.get("answers"), dict):
        raise RuntimeError("TypeSafe System One returned an unexpected response shape")
    vm.push(result)
    end-code
    last :: safe=True
    // ( request-dict -- response-dict ) Call TypeSafe Jev System One; return the complete structured response.
    /// AI-facing direct API tool (not a chat model). Requires `state` (string/object/array) and a non-empty `questions` dict; defaults `model` to `jev-latest`. Reads `TYPESAFE_API_KEY` from environment/.env and never prints it. Calls may incur TypeSafe API charges. Supports Noul, Choice, Score, and Box. Box requires base64 image data in JSON assets and `TypeSafe-Danger-Zone-Images: true`; multipart image upload is not implemented here.

\ =====================================================================
\ 2. Jev System One question types
\ =====================================================================

    <comment>
	
        Question types
        --------------
        Noul   Yes/no judgment. `noul` is the probability of yes (0 to 1).
        Choice Select one named criterion; returns the choice, probabilities,
               and confidence.
        Score  Rate against ordered criteria starting at 0; returns the expected
               score, probabilities, confidence, and legend.
        Box    Locate a target in an image; returns normalized box edges and
               confidence.

        Request and response
        -------------------
        Each example is independent. `json>` converts the JSON string to a
        request dict; `(jev-system-one)` returns the complete response dict.
        Image requests need a base64 `assets` entry. Set the boolean
        `TypeSafe-Danger-Zone-Images` request option to enable its HTTP header.
        This word sends JSON requests only; multipart image upload is not implemented.

        Example 1 — Noul
        ----------------
        s" {\"state\":\"The customer says their card was charged twice.\",\"questions\":{\"billing\":{\"type\":\"noul\",\"instructions\":\"Is this message about a billing issue?\"}}}" json> (jev-system-one)
        Read `response["answers"]["billing"]["noul"]` for P(yes).

        Example 2 — Choice
        -----------------
        s" {\"state\":\"My running shoes arrived in the wrong size. Can I exchange them?\",\"questions\":{\"department\":{\"type\":\"choice\",\"instructions\":\"Which team should handle this?\",\"criteria\":{\"returns\":\"Exchanges, wrong or damaged items\",\"shipping\":\"Delivery status, delays, lost packages\",\"billing\":\"Charges, invoices, payment problems\"}}}}" json> (jev-system-one)
        Read `choice`, `probabilities`, and `confidence` under the `department`
        answer.

        Example 3 — Score
        ----------------
        s" {\"state\":\"The export button crashes the settings page in Safari; Chrome works.\",\"questions\":{\"severity\":{\"type\":\"score\",\"instructions\":\"How severe is the reported issue?\",\"criteria\":[\"Cosmetic; no functionality impact\",\"Feature is broken but a workaround exists\",\"Blocking issue with no workaround\"]}}}" json> (jev-system-one)
        Read `score`, `probabilities`, `confidence`, and `legend` under the
        `severity` answer.

        Example 4 — Box (image required)
        --------------------------------
        Replace `BASE64_PNG_DATA` with the base64 bytes of a supported PNG image
        (the tested image was 512x512). The state placeholder `photo` is mapped
        to `assets.photo`. Pass the image opt-in as a request option; the word
        moves it to the required HTTP header instead of including it in JSON.
        s" {\"model\":\"jev-latest\",\"TypeSafe-Danger-Zone-Images\":true,\"state\":\"photo\",\"assets\":{\"photo\":{\"type\":\"image\",\"format\":\"png\",\"data_base64\":\"BASE64_PNG_DATA\"}},\"questions\":{\"target\":{\"type\":\"box\",\"instructions\":\"Locate the red rectangle in photo.\"}}}" json> (jev-system-one)
        Read the normalized box coordinates and confidence under the `target`
        answer.

    </comment>
