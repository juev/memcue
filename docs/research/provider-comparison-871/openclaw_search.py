"""Exercise the pinned OpenClaw CLI on the same synthetic facts; no LLM or gateway."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=lambda s: Path(s).absolute())
    parser.add_argument("home", type=Path)
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    root = args.home.resolve()
    assert root.is_dir() and not list(root.iterdir()) and root != Path.home().resolve()
    os.umask(0o077)
    fixture = Path(__file__).with_name("cases.json").read_bytes()
    data = json.loads(fixture)
    cases = [dict(zip(data["columns"], values, strict=True)) for values in data["cases"]]
    workspace = root / "workspace"
    workspace.mkdir()
    (workspace / "memory").mkdir()
    config = root / "openclaw.json"
    state = root / "state"
    state.mkdir()
    env = {"PATH": os.environ["PATH"], "HOME": str(root), "OPENCLAW_HOME": str(root),
           "OPENCLAW_STATE_DIR": str(state), "OPENCLAW_CONFIG_PATH": str(config)}
    config.write_text(json.dumps({"agents": {"defaults": {"workspace": str(workspace)}},
                                 "memory": {"search": {"provider": "none", "fallback": "none",
                                                       "sources": ["memory"], "rememberAcrossConversations": False}},
                                 "plugins": {"slots": {"memory": "memory-core"}, "entries": {
                                     "memory-core": {"config": {"dreaming": {"enabled": False}}}}}}))

    def claw(*argv):
        result = subprocess.run([str(args.binary), *argv], cwd=root, env=env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=50)
        if result.returncode:
            raise RuntimeError((argv, result.returncode, result.stderr[-1500:], result.stdout[-1500:]))
        return result.stdout

    version = claw("--version").strip()
    assert "2026.11.10" in version, version
    files = {}
    for case in cases:
        if case["initial"]:
            path = workspace / "memory" / (case["id"].lower() + ".md")
            files[case["id"]] = path
            path.write_text(case["initial"] + "\n")
    (workspace / "memory" / "distractor.md").write_text(data["project_distractor"] + "\n")
    claw("memory", "index", "--agent", "main")
    for case in cases:
        if case["current"] == "WITHDRAWN":
            files[case["id"]].unlink()
        elif case["current"]:
            files[case["id"]].write_text(case["current"] + "\n")
    claw("memory", "index", "--agent", "main")
    status = json.loads(claw("memory", "status", "--agent", "main", "--json"))
    rows = []
    for case in cases:
        if args.pilot and case["id"] not in {"D01", "P01", "X01", "U01", "N01", "S04"}:
            continue
        start = time.perf_counter_ns()
        result = json.loads(claw("memory", "search", "--agent", "main", "--max-results", "5", "--json",
                                 "--query", case["question"]))
        duration = (time.perf_counter_ns() - start) / 1e6
        assert "results" in result and len(result["results"]) <= 5, result
        snippets = [item["snippet"].strip() for item in result["results"]]
        target = case["current"] or case["initial"]
        rank = next((i for i, text in enumerate(snippets, 1) if case["expected"] != "UNKNOWN" and
                     target and target in text), None)
        rows.append(dict(case=case["id"], stratum=case["stratum"], expected=case["expected"], snippets=snippets,
                         rank=rank, stale=bool(case["current"] and any(case["initial"] in t for t in snippets)),
                         wrong_project=case["project"] == "junco" and any(
                             a["initial"] in t for a in cases if a["project"] == "acorn" for t in snippets), ms=duration))
    assert len(rows) == (6 if args.pilot else 36)
    assert rows[0]["rank"] == 1, "index or output parser did not retrieve the first direct fact"
    assert not any(r["stale"] for r in rows), "index did not honor changed/deleted files"
    # Do not publish filesystem paths or runtime stderr.
    (root / "openclaw-search.json").write_text(json.dumps({"version": version, "status_payload": type(status).__name__,
               "fixture_sha256": hashlib.sha256(fixture).hexdigest(), "rows": rows}, ensure_ascii=False, indent=2) + "\n")
    print(f"{version}: {len(rows)} cases, {sum(r['rank'] is not None for r in rows)} top-five target hits")


if __name__ == "__main__":
    main()
