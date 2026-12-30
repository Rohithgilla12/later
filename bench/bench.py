"""Compares three ways to run the five servers. The sides alternate, and every answer is checked against the first one.

npx:   as configured before `later`       node:  the same servers without the npx launchers       later: `later` in front of npx

`bench.py main REPS` measures memory for 1, 3, and 5 sessions, time to all tools, and call times.
`bench.py aged` follows one idle session for ten minutes.    `bench.py calls REPS` times the first call to each server.    `bench.py used REPS` measures what one used server adds.
`bench.py claude REPS` times real Claude Code until all five are connected.
"""
import json, os, random, statistics, subprocess, sys, tempfile, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "test"))
from mcp import CAPS, INFO, LATER, Session
from servers import SERVERS

tmp = os.path.realpath(tempfile.mkdtemp(prefix="later-", dir=os.environ.get("TMPDIR")))
env = {**os.environ, "YGGDRASIL_PLANS_DIR": tmp, "LATER_DIR": tmp + "/home"}
COMMAND = {"npx": lambda n: SERVERS[n][0], "node": lambda n: SERVERS[n][1], "later": lambda n: [LATER, "--as", n, *SERVERS[n][0]]}
THINK = {"thought": "t", "nextThoughtNeeded": True, "thoughtNumber": 1, "totalThoughts": 1}
CALLS = {"playwright": ("browser_close", {}), "st": ("sequentialthinking", THINK), "kg": ("aim_memory_list_stores", {}), "yggdrasil": ("sequential_thinking", THINK), "rea": ("list_unknowns", {})}
expected, errors, OUT = {}, [], sys.stdout
ms = lambda t: round((time.perf_counter() - t) * 1000, 2)


def memory(roots):
    """Physical footprint in MB of these processes and everything below them, and how many there are."""
    kids, mem, tree, todo = {}, {}, [], list(roots)
    for l in subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True).stdout.splitlines():
        p, q = map(int, l.split()); kids.setdefault(q, []).append(p)
    while todo:
        p = todo.pop(); tree.append(p); todo += kids.get(p, [])
    unit = {"B": 1 / 1048576, "K": 1 / 1024, "M": 1, "G": 1024}
    for l in subprocess.run(["top", "-l", "1", "-stats", "pid,mem"], capture_output=True, text=True).stdout.splitlines():
        w = l.split()
        if len(w) >= 2 and w[0].rstrip("*").isdigit() and w[1].rstrip("+-")[-1:] in unit: mem[int(w[0].rstrip("*"))] = float(w[1].rstrip("+-")[:-1]) * unit[w[1].rstrip("+-")[-1]]
    if any(p not in mem for p in tree): errors.append("a process was missing from the memory reading")
    return round(sum(mem.get(p, 0) for p in tree), 1), len(tree)


def session(side):
    t = time.perf_counter()
    S = {n: Session(COMMAND[side](n), tmp, env) for n in SERVERS}
    I = {n: s.ask("initialize", {"protocolVersion": "2025-11-25", "capabilities": CAPS, "clientInfo": INFO}) for n, s in S.items()}
    for n, s in S.items(): s.wait(I[n]); s.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
    L = {n: s.ask("tools/list", {}) for n, s in S.items()}
    for n, s in S.items():
        got = s.wait(L[n]).get("result")
        if got is None or got != expected.setdefault(n, got): errors.append(f"{side} {n} gave another tool list")
    return S, ms(t)


def close(all_):
    for S in all_:
        for s in S.values(): s.close()


def call(s, tool, args):
    t = time.perf_counter(); r = s.do("tools/call", {"name": tool, "arguments": args}); took = ms(t)
    if "result" not in r or r["result"].get("isError"): errors.append(f"call failed: {str(r)[:120]}")
    return took


def one_run(side):
    out, all_ = {"side": side, "ready_ms": [], "MB": {}, "processes": {}}, []
    for n in range(1, 6):
        S, took = session(side); all_.append(S); out["ready_ms"].append(took)
        if n in (1, 3, 5):
            time.sleep(1); out["MB"][n], out["processes"][n] = memory([s.p.pid for S in all_ for s in S.values()])
    st = all_[0]["st"]
    out["first_call_ms"] = call(st, "sequentialthinking", THINK)
    out["next_call_ms"] = statistics.median(call(st, "sequentialthinking", THINK) for _ in range(200))
    out["MB"]["5, one server used"] = memory([s.p.pid for S in all_ for s in S.values()])[0]
    close(all_); return out


def main(reps):
    S, _ = session("later"); close([S])
    order = list(COMMAND)
    for rep in range(reps):
        random.Random(rep).shuffle(order)
        for side in order: print(json.dumps({"rep": rep, **one_run(side), "load": round(os.getloadavg()[0], 1), "errors": len(errors)}), flush=True)


def aged():
    S, _ = session("later"); close([S])
    sides = {side: session(side)[0] for side in COMMAND}; t0 = time.time()
    for minute in (0.1, 1, 2, 5, 10):
        time.sleep(max(0, t0 + minute * 60 - time.time()))
        print(json.dumps({"minute": minute, **{side: memory([s.p.pid for s in S.values()])[0] for side, S in sides.items()}, "errors": len(errors)}), flush=True)
    close(sides.values())


def calls(reps):
    """The first call to each server with `later`, against the same call to a server that is already running."""
    S, _ = session("later"); close([S])
    for rep in range(reps):
        for side in ("later", "npx") if rep % 2 else ("npx", "later"):
            S, _ = session(side); time.sleep(1)
            for n in random.Random(rep).sample(list(CALLS), 5): print(json.dumps({"rep": rep, "side": side, "server": n, "ms": call(S[n], *CALLS[n]), "load": round(os.getloadavg()[0], 1), "errors": len(errors)}), flush=True)
            close([S])


def used(reps):
    """Memory of one session before and one second after each server's first call."""
    S, _ = session("later"); close([S])
    for rep in range(reps):
        for n in CALLS:
            S, _ = session("later"); time.sleep(1); pids = [s.p.pid for s in S.values()]; before = memory(pids)[0]
            call(S[n], *CALLS[n]); time.sleep(1)
            print(json.dumps({"rep": rep, "server": n, "MB_before": before, "MB_after": memory(pids)[0], "errors": len(errors)}), flush=True); close([S])


def claude(reps):
    S, _ = session("later"); close([S])
    clean = {k: v for k, v in env.items() if not k.startswith("CLAUDE")}
    for side in COMMAND: json.dump({"mcpServers": {n: {"command": COMMAND[side](n)[0], "args": COMMAND[side](n)[1:]} for n in SERVERS}}, open(f"{tmp}/{side}.json", "w"))
    order = list(COMMAND)
    for rep in range(reps + 1):
        random.Random(rep).shuffle(order)
        for side in order:
            t = time.perf_counter()
            p = subprocess.Popen(["claude", "-p", "ok", "--model", "haiku", "--strict-mcp-config", "--mcp-config", f"{tmp}/{side}.json", "--output-format", "stream-json", "--verbose", "--no-session-persistence"], cwd=tmp, env=clean, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            for l in p.stdout:
                d = json.loads(l) if l.startswith("{") else {}
                if d.get("subtype") == "init":
                    row = {"rep": rep, "side": side, "ms": ms(t), "connected": sum(s["status"] == "connected" for s in d["mcp_servers"]), "tools": sum(x.startswith("mcp__") for x in d["tools"])}
                    if rep: print(json.dumps(row), flush=True)
                    break
            p.terminate(); p.wait()


{"main": lambda: main(int(sys.argv[2])), "aged": aged, "used": lambda: used(int(sys.argv[2])), "calls": lambda: calls(int(sys.argv[2])), "claude": lambda: claude(int(sys.argv[2]))}[sys.argv[1]]()
print(json.dumps({"errors": errors}))
