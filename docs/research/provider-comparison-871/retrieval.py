"""Offline retrieval diagnostic using the installed providers, not an agent benchmark."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import statistics
import subprocess
import sys
import time
from collections import Counter


def plugin(root, name):
    path = root / name / "__init__.py"
    spec = importlib.util.spec_from_file_location(f"fixture_{name}", path)
    assert spec is not None and spec.loader is not None, path
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def call(provider, tool, **args):
    result = json.loads(provider.handle_tool_call(tool, args))
    assert "error" not in result, (tool, result)
    return result


def metrics(rows):
    positives = [row for row in rows if row["expected"] != "UNKNOWN"]
    negatives = [row for row in rows if row["expected"] == "UNKNOWN"]
    return dict(positive=len(positives), hit1=sum(row["rank"] == 1 for row in positives),
                hit5=sum(row["rank"] is not None for row in positives),
                negatives=len(negatives), negative_returns=sum(bool(row["facts"]) for row in negatives),
                stale=sum(row["stale"] for row in rows), wrong_project=sum(row["wrong_project"] for row in rows),
                returned=sum(len(row["facts"]) for row in rows),
                median_ms=round(statistics.median(row["ms"] for row in rows), 3))


def main():
    # shortcut: this offline harness denies Python sockets, not arbitrary native binaries; only Git
    # local config and the pinned memcue binary with a cleared backend environment are spawned.
    home, plugins, binary = map(Path, sys.argv[1:])
    assert home.is_absolute() and home.resolve() == Path.home().resolve() == Path(os.environ["HERMES_HOME"]).resolve()
    assert not list(home.iterdir()), "choose a fresh, empty test home"
    assert not any(k.startswith("MEMCUE_") for k in os.environ)
    os.umask(0o077)
    os.chdir(home)
    def denied(*args, **kwargs):
        raise AssertionError("offline harness attempted a socket connection")
    socket.socket.connect = socket.socket.connect_ex = denied
    from hermes_agent.compat import install
    install()
    from tools.memory_tool_store import MemoryStore

    fixture = Path(__file__).resolve().with_name("cases.json").read_bytes()
    data = json.loads(fixture)
    cases = [dict(zip(data["columns"], values, strict=True)) for values in data["cases"]]
    assert len({c["id"] for c in cases}) == len(cases) == 36
    assert list(Counter(c["stratum"] for c in cases).values()) == [6] * 6
    for c in cases:
        text = c["current"] or c["initial"]
        assert c["expected"] not in c["question"]
        assert (c["expected"] == "UNKNOWN") == (text in (None, "WITHDRAWN"))
        assert c["expected"] == "UNKNOWN" or c["expected"] in text

    def git(*args):
        subprocess.run(["git", *args], check=True, stdout=subprocess.DEVNULL)
    repos = {}
    for project in ("acorn", "junco"):
        path = home / project
        git("init", "-q", str(path))
        git("-C", str(path), "remote", "add", "origin", f"https://example.com/fixtures/{project}.git")
        repos[project] = str(path)

    mc_module = plugin(plugins, "memcue")
    hm_module = plugin(plugins, "holographic")
    def memcue(session, cwd):
        mc = mc_module.MemcueMemoryProvider(dict(binary=str(binary), facts=str(home / "facts.db"),
                                                  state_dir=str(home / "state"), host="fixture-host"))
        mc.initialize(session, hermes_home=str(home), agent_context="primary", cwd=cwd)
        return mc
    def holo(session):
        hm = hm_module.HolographicMemoryProvider(dict(db_path=str(home / "holographic.db"),
                                                       auto_extract=False, embedding_enabled=False, scope="profile"))
        assert hm._embedding is None
        hm.initialize(session, hermes_home=str(home), agent_context="primary")
        return hm

    hm = holo("seed")
    # An exact repo selector intentionally rejects unknown keys; Junco exists but lacks the queried rules.
    distractor = data["project_distractor"]
    call(memcue("seed", repos["junco"]), "memcue_add", content=distractor, kind="rule", source="user", scope="repo")
    call(hm, "fact_store", action="add", content=distractor, origin="said")
    for c in cases:
        if not c["initial"]:
            continue
        mc = memcue("seed", repos.get(c["project"], str(home)))
        mid = call(mc, "memcue_add", content=c["initial"], kind="rule", source="user",
                   scope="repo" if c["project"] else "global")["result"]
        hid = call(hm, "fact_store", action="add", content=c["initial"], origin="said")["fact_id"]
        if c["current"] == "WITHDRAWN":
            call(mc, "memcue_retire", id=mid, expected_version=1, reason="User withdrew this rule")
            assert call(hm, "fact_store", action="remove", fact_id=hid)["removed"]
        elif c["current"]:
            call(mc, "memcue_correct", id=mid, expected_version=1, content=c["current"])
            assert call(hm, "fact_store", action="update", fact_id=hid, content=c["current"], origin="said")["updated"]
    hm.shutdown()

    # Reopen the stores for each case. This phase only tests explicit search.
    rows = []
    for c in cases:
        cwd = repos.get(c["project"], str(home))
        mc, hm = memcue(c["id"], cwd), holo(c["id"])
        query = c["question"]
        methods = {
            "memcue": lambda: call(mc, "memcue_search", query=query, limit=5)["facts"],
            "holographic": lambda: call(hm, "fact_store", action="search", query=query, limit=5)["results"],
        }
        if c["project"]:
            methods["memcue_repo"] = lambda: call(mc, "memcue_search", query=query, limit=5,
                                                   **{"in": "repo:" + c["project"]})["facts"]
        for label, search in methods.items():
            start = time.perf_counter_ns()
            facts = [f["content"] for f in search()]
            ms = (time.perf_counter_ns() - start) / 1e6
            assert len(facts) <= 5
            rank = next((i for i, f in enumerate(facts, 1) if c["expected"] != "UNKNOWN" and
                         f == (c["current"] or c["initial"])), None)
            rows.append(dict(case=c["id"], stratum=c["stratum"], arm=label, expected=c["expected"], facts=facts,
                             rank=rank, stale=bool(c["current"] and c["initial"] in facts),
                             wrong_project=c["project"] == "junco" and any(f in facts for f in (
                                 a["initial"] for a in cases if a["project"] == "acorn")), ms=ms))
        hm.shutdown()

    note = MemoryStore()
    note.load_from_disk()
    initial, current = cases[18]["initial"], cases[18]["current"]
    assert note.add("memory", initial)["success"]
    assert note.replace("memory", initial, current)["success"]
    note = MemoryStore()
    note.load_from_disk()
    snapshot = note.format_for_system_prompt("memory")
    assert snapshot and current in snapshot and initial not in snapshot
    assert len(rows) == 78 and len({(row["case"], row["arm"]) for row in rows}) == len(rows)
    report = dict(fixture_sha256=hashlib.sha256(fixture).hexdigest(), builtin_update_smoke=True,
                  summary={arm: metrics([r for r in rows if r["arm"] == arm]) for arm in dict.fromkeys(r["arm"] for r in rows)},
                  rows=rows)
    (home / "results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()
