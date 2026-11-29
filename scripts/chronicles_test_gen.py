#!/usr/bin/env python3
"""Chronicles test-generation harness — DRY-RUN ONLY.

Builds a fixture token's research pack + long-form prompt with the
repo's own code, sends the prompt to gpt-6-luna through the Coarena
helper, validates the reply with parse_json_reply +
validate_article_json, and writes the prompt, the raw response, and
(on PASS) the parsed article to <OUT_DIR>.

Usage:
  python3 scripts/chronicles_test_gen.py <TOKEN_NAME> <OUT_DIR>

TOKEN_NAME is a Chronicles fixture (GALA, SSV, FLAT, VOLT). The
model is fixed to gpt-6-luna, temperature 0.5, max_tokens 6000,
response_format json_object. No live LLM call is made by the tests
in this repo — they pass a stubbed request function instead.

DRY-RUN ONLY, by construction: this module imports NOTHING from
schedulers/poster.py, schedulers/orchestrator.py, or any other
posting/queue module, and it NEVER calls prepare_draft,
prepare_post, or finalize_draft. Nothing here can schedule or post
anything; it only writes files under <OUT_DIR>.
"""
import json
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

MODEL = "gpt-6-luna"
TEMPERATURE = 0.5
MAX_TOKENS = 6000


def _coarena_request(method, path, body):
    """The established Coarena helper's request(), imported from its
    own file (never a raw key, never an env var, never a CLI arg).
    Imported lazily so importing this module (and stubbing the
    request in tests) needs no Coarena setup at all."""
    helper_dir = os.path.expanduser(
        "~/workspace/custom-connectors/custom.coarena-answering/bin")
    if helper_dir not in sys.path:
        sys.path.insert(0, helper_dir)
    import coarena_answering

    return coarena_answering.request(method, path, body)


def _extract_content(payload):
    """(content, finish_reason) from a chat-completions payload."""
    try:
        choice = payload["choices"][0]
        content = choice["message"]["content"]
        finish = choice.get("finish_reason")
    except (KeyError, IndexError, TypeError):
        return None, None
    if not isinstance(content, str):
        return None, finish
    return content, finish


def generate(token_name, out_dir, request_fn=None):
    """One test generation for a fixture token.

    `request_fn` is (method, path, body) -> response payload; it
    defaults to the Coarena helper's request(). Tests pass a stub
    that records its calls and returns a canned payload. Returns
    {"ok", "reason", "article", "files"}; "reason" is None on PASS.
    Files: <TOKEN>_prompt.txt and <TOKEN>_raw.json are always
    written (when a response was received); <TOKEN>_article.json
    is written ONLY when validation passes.
    """
    # Local imports: generators/ must never be imported at module
    # load by a script that also needs a clean import graph for the
    # no-poster check (and importing generators.post_generator
    # attaches a file handler under logs/, so the CLI chdirs to the
    # repo root first — see main()).
    from generators.json_validate import parse_json_reply, validate_article_json
    from generators.post_generator import (
        build_longform_prompt,
        build_research_pack,
    )
    from prompts.rebate import REBATE_SYSTEM_CORE
    from tests.test_chronicles_fixtures import fixture_snapshot, get_fixture

    fx = get_fixture(token_name)
    token = dict(fx["token"])
    symbol = token["symbol"]
    snapshot = fixture_snapshot(token_name)
    pack = build_research_pack(token, snapshot, fx["category"],
                               fx["justification"])
    prompt = build_longform_prompt(token, fx["category"],
                                   research_pack=pack)

    os.makedirs(out_dir, exist_ok=True)
    prompt_path = os.path.join(out_dir, f"{symbol}_prompt.txt")
    raw_path = os.path.join(out_dir, f"{symbol}_raw.json")
    article_path = os.path.join(out_dir, f"{symbol}_article.json")
    files = {"prompt": prompt_path, "raw": raw_path,
             "article": article_path}
    with open(prompt_path, "w") as f:
        f.write(prompt)

    request = request_fn or _coarena_request
    body = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": REBATE_SYSTEM_CORE},
            {"role": "user", "content": prompt},
        ],
        "temperature": TEMPERATURE,
        "max_tokens": MAX_TOKENS,
        "response_format": {"type": "json_object"},
    }
    try:
        payload = request("POST", "/chat/completions", body)
    except Exception as exc:  # transport failure: FAIL, keep prompt
        return {"ok": False, "reason": f"request_failed:{exc}",
                "article": None, "files": files}
    with open(raw_path, "w") as f:
        json.dump(payload, f, indent=2)

    content, finish = _extract_content(payload)
    if finish == "length":
        return {"ok": False, "reason": "truncated_length",
                "article": None, "files": files}
    if content is None:
        return {"ok": False, "reason": "no_content",
                "article": None, "files": files}
    parsed = parse_json_reply(content)
    if parsed is None:
        return {"ok": False, "reason": "json_invalid",
                "article": None, "files": files}
    ok, reason, gate = validate_article_json(parsed, pack["facts"], pack)
    if not ok:
        return {"ok": False, "reason": f"gate {gate}: {reason}",
                "article": None, "files": files}
    with open(article_path, "w") as f:
        json.dump(parsed, f, indent=2)
    return {"ok": True, "reason": None, "article": parsed,
            "files": files}


def main(argv=None):
    import argparse

    from tests.test_chronicles_fixtures import FIXTURES

    ap = argparse.ArgumentParser(
        description="Chronicles test generation (DRY-RUN ONLY — "
                    "writes files, never posts).")
    ap.add_argument("token_name", help="fixture token: "
                    + ", ".join(sorted(FIXTURES)))
    ap.add_argument("out_dir", help="directory for the output files")
    args = ap.parse_args(argv)

    # generators.post_generator attaches a log file handler under
    # logs/ at import time, so run from the repo root.
    os.chdir(REPO_ROOT)
    try:
        result = generate(args.token_name, args.out_dir)
    except KeyError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 2
    symbol = args.token_name.upper()
    if result["ok"]:
        print(f"PASS {symbol}")
        print(f"  prompt:  {result['files']['prompt']}")
        print(f"  raw:     {result['files']['raw']}")
        print(f"  article: {result['files']['article']}")
        return 0
    print(f"FAIL {symbol}: {result['reason']}")
    print(f"  prompt: {result['files']['prompt']}")
    print(f"  raw:    {result['files']['raw']}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
