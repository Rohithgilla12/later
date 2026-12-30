"""Three sessions with the five real servers behind `later`: same tools as without it, memory, and times."""
import json, os, re, subprocess, sys, tempfile, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mcp import CAPS, INFO, LATER, Session
from servers import SERVERS

tmp = os.path.realpath(tempfile.mkdtemp(prefix="later-", dir=os.environ.get("TMPDIR")))
env = {**os.environ, "YGGDRASIL_PLANS_DIR": tmp, "LATER_DIR": tmp + "/home"}


def memory(roots):
    kids, mem, tree, todo = {}, {}, [], list(roots)
    for l in subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True).stdout.splitlines():
        p, q = map(int, l.split()); kids.setdefault(q, []).append(p)
    while todo:
        p = todo.pop(); tree.append(p); todo += kids.get(p, [])
    unit = {"B": 1e-6, "K": 1 / 1024, "M": 1, "G": 1024}
    for l in subprocess.run(["top", "-l", "1", "-stats", "pid,mem"], capture_output=True, text=True).stdout.splitlines():
        m = re.match(r"\s*(\d+)\*?\s+([\d.]+)([BKMG])", l)
        if m: mem[int(m[1])] = float(m[2]) * unit[m[3]]
    return round(sum(mem[p] for p in tree if p in mem), 1), len(tree)


def session(before):
    t = time.time(); S = {n: Session(before + SERVERS[n][0], tmp, env) for n in SERVERS}
    I = {n: s.ask("initialize", {"protocolVersion": "2025-11-25", "capabilities": CAPS, "clientInfo": INFO}) for n, s in S.items()}
    for n, s in S.items(): s.wait(I[n]); s.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
    L = {n: s.ask("tools/list", {}) for n, s in S.items()}
    said = {n: (s.wait(I[n])["result"], s.wait(L[n])["result"]) for n, s in S.items()}
    return S, round((time.time() - t) * 1000), said


def close(S): [s.close() for s in S.values()]


direct, ms, real = session([]); out = {"direct_ready_ms": ms}; out["direct_MB_one_session"] = memory([s.p.pid for s in direct.values()])[0]; close(direct)
first, out["first_ever_ready_ms"], learned = session([LATER]); close(first)
A = [session([LATER]) for _ in range(3)]; pids = [s.p.pid for x in A for s in x[0].values()]
out["ready_ms"] = [x[1] for x in A]
out["tools"] = sum(len(v[1]["tools"]) for v in A[0][2].values())
out["same_as_direct"] = {n: all(x[2][n] == real[n] for x in A) and learned[n] == real[n] for n in SERVERS}
time.sleep(1); out["MB_three_sessions"], out["processes"] = memory(pids)
cpu = lambda: subprocess.run(["ps", "-o", "time=", "-p", ",".join(map(str, pids))], capture_output=True, text=True).stdout
c = cpu(); time.sleep(5); out["idle_cpu_unchanged"] = c == cpu()
S = A[0][0]
think = {"thought": "t", "nextThoughtNeeded": True, "thoughtNumber": 1, "totalThoughts": 1}
calls = {"yggdrasil": ("sequential_thinking", think), "st": ("sequentialthinking", think), "kg": ("aim_memory_list_stores", {}), "playwright": ("browser_tabs", {"action": "list"})}
for n, (tool, a) in calls.items():
    if n == "playwright" and "browser" not in sys.argv: continue
    T = []
    for _ in range(2):
        t = time.time(); r = S[n].do("tools/call", {"name": tool, "arguments": a}); T.append(round((time.time() - t) * 1000, 1)); assert "result" in r, r
    out[f"{n}_first_and_next_call_ms"] = T
    if n == "yggdrasil": out["MB_after_one_server_used"] = memory(pids)[0]
time.sleep(1); out["false_alarms"] = sum(len(s.notes) for s in S.values())
for x in A: close(x[0])
time.sleep(0.5); out["left_running"] = [l[:90] for l in subprocess.run(["ps", "-axEwwo", "command="], capture_output=True, text=True).stdout.splitlines() if tmp in l]
print(json.dumps(out, indent=1))
