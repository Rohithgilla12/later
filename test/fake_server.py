"""An MCP server that is awkward on purpose. It writes everything it receives to $FAKE/seen.

Files in $FAKE choose its behaviour: `tools` (the tool names, or none), `modern`, `silent`, `slow`, `numbers`, `curious`,
`secretive`, `loud`, `broken`, `stubborn`.
"""
import json, os, signal, subprocess, sys, threading, time

home = os.environ["FAKE"]
chosen = lambda name: os.path.exists(f"{home}/{name}")
lock, cancelled, asked = threading.Lock(), set(), {}
SUB = "io.modelcontextprotocol/subscriptionId"


def seen(what):
    with open(f"{home}/seen", "a") as f:
        f.write(json.dumps({"pid": os.getpid(), **what}) + "\n")


def out(m):
    with lock:
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", **m}) + "\n")
        sys.stdout.flush()


def call(m):
    p, id = m["params"], m["id"]
    a, token = p.get("arguments", {}), (p.get("_meta") or {}).get("progressToken")
    for step in range(a.get("steps", 0)):
        out({"method": "notifications/progress", "params": {"progressToken": token, "progress": step}})
    if a.get("ask"):
        asked[77] = threading.Event()
        out({"id": 77, "method": "roots/list"})
        asked[77].wait(5)
    end = time.time() + a.get("sleep", 0)
    while time.time() < end:
        if id in cancelled:
            return
        time.sleep(0.005)
    if a.get("die"):
        print("noise " * 200000 * chosen("loud") + "the disk is on fire", file=sys.stderr, flush=True)
        os._exit(3)
    me = {"pid": os.getpid(), "cwd": os.getcwd(), "colour": os.environ.get("COLOUR"), "umask": os.umask(0o22),
          "signals": [signal.getsignal(signal.SIGTERM) == signal.SIG_DFL, signal.getsignal(signal.SIGINT) == signal.default_int_handler]}
    out({"id": id, "result": {"resultType": "complete", "content": [{"type": "text", "text": a.get("tag", "") + "x" * a.get("size", 0)}], "id": "decoy", "me": me, "roots": getattr(asked.get(77), "answer", None)}})


if chosen("broken"):
    print("cannot read the settings file", file=sys.stderr, flush=True)
    sys.exit(7)
seen({"start": 1})
if chosen("slow"):
    time.sleep(1)
if chosen("deaf"):
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
if chosen("stubborn"):
    subprocess.Popen([sys.executable, "-c", "import signal,time; signal.signal(15, signal.SIG_IGN); time.sleep(300)", home])
names = open(f"{home}/tools").read().split() if chosen("tools") else ["echo"]
modern = chosen("modern")
for line in sys.stdin:
    m = json.loads(line)
    k, id = m.get("method"), m.get("id")
    seen({"got": k, "params": m.get("params")} if k else {"answer": m})
    if chosen("numbers") and id is not None and not isinstance(id, int):
        continue
    if k is None:
        if id in asked:
            asked[id].answer = m["result"]["roots"]
            asked[id].set()
    elif k == "server/discover" and modern:
        out({"id": id, "result": {"supportedVersions": ["2026-07-28"], "capabilities": {"tools": {"listChanged": True}}, "resultType": "complete", "ttlMs": 0, "_meta": {"io.modelcontextprotocol/serverInfo": {"name": "fake-new", "version": "1"}}}})
    elif k == "server/discover" and chosen("silent"):
        pass
    elif k == "initialize":
        time.sleep(0.1)
        if chosen("secretive"):
            out({"id": id, "error": {"code": -32000, "message": "bad key sk-SECRET"}})
            continue
        if chosen("curious"):
            out({"id": 78, "method": "roots/list"})
            seen({"answer": json.loads(sys.stdin.readline())})
        out({"id": id, "result": {"protocolVersion": m["params"]["protocolVersion"], "capabilities": {"tools": {"listChanged": True}, "prompts": {}}, "serverInfo": {"name": "fake", "version": "1"}, "instructions": "Say \"é\" / <b>"}})
    elif k == "subscriptions/listen":
        out({"method": "notifications/subscriptions/acknowledged", "params": {"_meta": {SUB: id}, "notifications": {"toolsListChanged": True}}})
    elif k == "tools/list":
        out({"id": id, "result": {"tools": [{"name": n, "inputSchema": {"type": "object"}} for n in names], "meta": m.get("params", {}).get("_meta")}})
    elif k == "prompts/list":
        out({"id": id, "result": {"prompts": [], **({"nextCursor": "2"} if not m["params"].get("cursor") else {})}})
    elif k == "tools/call" and m["params"]["name"] == "rename":
        names = ["renamed"]
        out({"method": "notifications/tools/list_changed"})
        out({"id": id, "result": {}})
    elif k == "tools/call":
        threading.Thread(target=call, args=(m,), daemon=True).start()
    elif k == "ping":
        out({"id": id, "result": {}})
    elif k == "notifications/cancelled":
        cancelled.add(m["params"]["requestId"])
    elif id is not None:
        out({"id": id, "error": {"code": -32601, "message": "Method not found"}})
