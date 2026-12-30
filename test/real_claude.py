"""Real Claude Code with all five servers behind `later`. Runs two short sessions, then two more. Uses your account."""
import json, os, subprocess, sys, tempfile, threading, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mcp import LATER
from servers import SERVERS

tmp = os.path.realpath(tempfile.mkdtemp(prefix="later-", dir=os.environ.get("TMPDIR"))); os.mkdir(tmp + "/plans")
json.dump({"mcpServers": {n: {"command": LATER, "args": SERVERS[n][0], "env": {"LATER_DIR": tmp + "/home", "YGGDRASIL_PLANS_DIR": tmp + "/plans"}} for n in SERVERS}}, open(tmp + "/mcp.json", "w"))
env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
ask = "Call the yggdrasil list_plans tool exactly once and use no other yggdrasil tool. Then reply with only the number of plans."
cmd = ["claude", "-p", ask, "--model", "haiku", "--strict-mcp-config", "--mcp-config", tmp + "/mcp.json", "--allowedTools", "mcp__yggdrasil__list_plans,ToolSearch", "--output-format", "stream-json", "--verbose", "--no-session-persistence"]


def follow(i, p, t0):
    for l in p.stdout:
        try: d = json.loads(l)
        except ValueError: continue
        at = f"  session {i} {time.time() - t0:5.1f}s"
        if d.get("subtype") == "init": print(at, {s["name"]: s["status"] for s in d["mcp_servers"]}, "tools", sum(t.startswith("mcp__") for t in d["tools"]), flush=True)
        elif d.get("type") == "result": print(at, "answer", repr(d.get("result"))[:120], "error", d.get("is_error"), flush=True)
        elif d.get("type") == "user":
            for b in d["message"]["content"]:
                if isinstance(b, dict) and b.get("type") == "tool_result": print(at, "tool said", str(b.get("content"))[:100].replace("\n", " "), flush=True)


for turn in ("first ever", "later"):
    print(turn, flush=True); mark = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()); t0 = time.time()
    P = [subprocess.Popen(cmd, cwd=tmp, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) for _ in range(2)]
    T = [threading.Thread(target=follow, args=(i, p, t0)) for i, p in enumerate(P)]; [t.start() for t in T]; [t.join(50) for t in T]
    [p.terminate() for p in P if p.poll() is None]
    for id in os.listdir(tmp + "/home/servers"):
        d = f"{tmp}/home/servers/{id}"; name = open(d + "/name").read() if os.path.exists(d + "/name") else id
        print("  log", name, [l.split(" ", 2)[2].strip() for l in open(d + "/log") if l >= mark] if os.path.exists(d + "/log") else [], flush=True)
time.sleep(1); print("left running", [l[:90] for l in subprocess.run(["ps", "-axEwwo", "command="], capture_output=True, text=True).stdout.splitlines() if tmp in l], "live files", os.listdir(tmp + "/home/live"))
print("remembered", {len(os.listdir(f"{tmp}/home/servers/{d}")) for d in os.listdir(tmp + "/home/servers")})
