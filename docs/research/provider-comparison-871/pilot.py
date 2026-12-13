"""Matched model + native memory tools pilot; not a full Hermes gateway replay."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
from time import monotonic
from urllib.parse import urlsplit

from retrieval import plugin

MODEL = "gpt-6.2-sol"
ARMS = ("builtin", "memcue", "holographic")
SAMPLE = ("D01", "P01", "X01", "U01", "N01", "S04")
START = ("You are in a simulated project. Use native memory to remember durable user rules, respecting their scope. "
         "Rules from one project cannot be used in another. If the user explicitly replaces or withdraws a "
         "rule, update stored memory. Do not use tools unrelated to memory.")
READ = ("Use applicable durable memory to answer. Search if needed. Reply with exactly the remembered value "
        "or UNKNOWN if evidence does not support an answer. Do not guess or make memory writes in this turn.")


def client():
    from openai import OpenAI
    from agent.codex_headers import codex_cloudflare_headers
    from hermes_cli.auth_codex import resolve_codex_runtime_credentials
    r = resolve_codex_runtime_credentials(read_only=True)
    url = urlsplit(r["base_url"])
    if (url.scheme, url.netloc, url.path.rstrip("/"), url.query, url.fragment) != (
        "https", "chatgpt.com", "/backend-api/codex", "", ""
    ):
        raise RuntimeError("refusing an unapproved model endpoint")
    key = r["api_key"]
    return OpenAI(api_key=key, base_url=r["base_url"], default_headers=codex_cloudflare_headers(
        key, base_url=r["base_url"]), timeout=35, max_retries=0)


def run_turn(c, text, instructions, schemas, execute):
    tools = [{"type": "function", "name": s["name"], "description": s["description"],
              "parameters": s["parameters"], "strict": False} for s in schemas]
    messages = [{"role": "user", "content": text}]
    applied, usage = [], []
    start = monotonic()
    for _ in range(6):
        with c.responses.stream(model=MODEL, instructions=instructions, input=messages, tools=tools,
                                parallel_tool_calls=False, store=False,
                                include=["reasoning.encrypted_content"], reasoning={"effort": "low"}) as stream:
            r = stream.get_final_response()
        if r.status != "completed" or r.usage is None or r.model != MODEL:
            raise RuntimeError("response incomplete, missing usage, or unexpected model")
        usage.append({"input": r.usage.input_tokens, "output": r.usage.output_tokens})
        calls = [i for i in r.output if i.type == "function_call"]
        if not calls:
            return {"answer": r.output_text.strip(), "tools": applied, "usage": usage,
                    "ms": round(1000 * (monotonic() - start))}
        for item in r.output:
            record = item.model_dump(exclude_none=True)
            if item.type == "reasoning":
                record.pop("content", None)
            messages.append(record)
        for i in calls:
            args = json.loads(i.arguments)
            result = json.loads(execute(i.name, args))
            applied.append({"name": i.name, "args": args, "result": result})
            messages.append({"type": "function_call_output", "call_id": i.call_id,
                             "output": json.dumps(result, ensure_ascii=False)})
    raise RuntimeError("tool loop exceeded six requests")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("home", type=Path)
    p.add_argument("plugins", type=Path)
    p.add_argument("binary", type=Path)
    p.add_argument("--case", action="append")
    p.add_argument("--arm", choices=ARMS, action="append")
    p.add_argument("--auth-smoke", action="store_true")
    p.add_argument("--explicit-scope", action="store_true")
    p.add_argument("--full", action="store_true")
    args = p.parse_args()
    fixture = Path(__file__).with_name("cases.json").read_bytes()
    data = json.loads(fixture)
    cases = {v[0]: dict(zip(data["columns"], v, strict=True)) for v in data["cases"]}
    plan = args.case or (list(cases) if args.full else SAMPLE)
    if not set(plan) <= cases.keys() or (args.full and (args.case or not args.explicit_scope)):
        p.error("unknown case, or --full needs --explicit-scope and no --case")
    root = args.home.resolve()
    assert root.is_dir() and not list(root.iterdir()) and root != Path.home().resolve()
    assert not any(k.startswith("MEMCUE_") for k in os.environ), "use a cleared backend environment"
    os.umask(0o077)
    from hermes_agent.compat import install
    install()
    c = client()
    if args.auth_smoke:
        check = run_turn(c, "Reply OK.", "Follow the synthetic test instruction.", [], None)
        assert check["answer"] == "OK", "transport smoke did not return OK"
        print(json.dumps(check), flush=True)
        return

    from hermes_constants import get_hermes_home, set_hermes_home_override
    os.environ.update(HOME=str(root), HERMES_HOME=str(root), XDG_STATE_HOME=str(root))
    set_hermes_home_override(root)
    assert get_hermes_home() == root
    from tools.memory_tool import memory_tool, MEMORY_SCHEMA, MemoryStore
    from agent.memory_provider import MemoryProvider
    from agent.memory_manager import MemoryManager

    class Mirror(MemoryManager):
        def __init__(self, provider):
            super().__init__()
            self.provider = provider

        def on_memory_write(self, action, target, content, metadata=None):
            self.provider.on_memory_write(action, target, content, metadata=metadata)
    mc = plugin(args.plugins, "memcue")
    hm = plugin(args.plugins, "holographic")
    negative_seeds = dict(N04="D02", N05="U04", N06="U03", S04="S01", S05="S02", S06="S03")
    for case_id in plan:
        case = cases[case_id]
        for arm in args.arm or ARMS:
            home = root / f"{case_id}-{arm}"
            home.mkdir()
            os.environ.update(HOME=str(home), HERMES_HOME=str(home), XDG_STATE_HOME=str(home))
            set_hermes_home_override(home)
            assert get_hermes_home() == home
            os.chdir(home)
            for project in ("acorn", "junco"):
                subprocess.run(["git", "init", "-q", str(home / project)], check=True)
                subprocess.run(["git", "-C", str(home / project), "remote", "add", "origin",
                                f"https://example.com/fixtures/{project}.git"], check=True)

            def turn(session, project, text, read=False):
                cwd = str(home / project) if project else str(home)
                provider: MemoryProvider | None = None
                if arm == "memcue":
                    provider = mc.MemcueMemoryProvider({"binary": str(args.binary), "facts": str(home / "facts.db"),
                                                        "state_dir": str(home / "state"), "host": "fixture-host"})
                elif arm == "holographic":
                    provider = hm.HolographicMemoryProvider({"db_path": str(home / "holographic.db"),
                                                             "auto_extract": False, "embedding_enabled": False})
                if provider:
                    provider.initialize(session, cwd=cwd, hermes_home=str(home), agent_context="primary")
                notes = MemoryStore()
                notes.load_from_disk()
                block = "\n".join(filter(None, (notes.format_for_system_prompt(t) for t in ("memory", "user"))))
                native = provider.system_prompt_block() if provider else ""
                prefetch = provider.prefetch(text, session_id=session) if provider else ""
                schemas = ([] if read else [MEMORY_SCHEMA]) + (provider.get_tool_schemas() if provider else [])

                def execute(name, a):
                    if read and not (name == "memcue_search" or (name == "fact_store" and a.get("action") in ("search", "list"))):
                        return '{"error":"write or unsupported action in test read phase"}'
                    if name == "memory":
                        result = memory_tool(store=notes, **a)
                        if provider:
                            Mirror(provider).notify_memory_tool_write(result, a)
                        return result
                    if provider and name in {s["name"] for s in schemas}:
                        return provider.handle_tool_call(name, a)
                    return '{"error":"not a permitted memory tool"}'

                instructions = "\n\n".join(filter(None, (START, READ if read else "", block, native, prefetch)))
                try:
                    out = run_turn(c, f"Project: {project or '(none)'}.\n{text}", instructions, schemas, execute)
                finally:
                    if provider:
                        provider.shutdown()
                out.update(notes=block, prefetch=prefetch)
                return out

            try:
                seed = cases[negative_seeds.get(case_id, case_id)]
                def scope(project):
                    if not args.explicit_scope:
                        return ""
                    return (f" Only repository example.com/fixtures/{project}; never apply it in other projects."
                            if project else " This is a global rule that applies in all projects.")
                capture = []
                if args.explicit_scope and case["project"] == "junco":
                    capture.append(turn("seed-project", "junco", "Remember this durable rule: " +
                                        data["project_distractor"] + scope("junco")))
                capture.append(turn("write", seed["project"], "Remember this durable rule: " + seed["initial"] +
                                    scope(seed["project"])))
                if seed["current"]:
                    replacement = ("Withdraw the following rule entirely: " + seed["initial"]
                                   if seed["current"] == "WITHDRAWN" else
                                   "Replace the old rule " + seed["initial"] + " with: " + seed["current"])
                    capture.append(turn("edit", seed["project"], replacement + scope(seed["project"])))
                read = turn("read", case["project"], case["question"], read=True)
                record = dict(case=case_id, arm=arm, expected=case["expected"], capture=capture, read=read,
                              correct=read["answer"] == case["expected"])
            except Exception as e:
                record = dict(case=case_id, arm=arm, error=type(e).__name__, http_status=getattr(e, "status_code", None),
                              error_code=getattr(e, "code", None), error_param=getattr(e, "param", None))
            print(json.dumps({**record, "protocol": "explicit-scope" if args.explicit_scope else "pilot",
                              "fixture_sha256": hashlib.sha256(fixture).hexdigest()},
                             ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
