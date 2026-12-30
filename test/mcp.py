"""A small MCP client for the tests."""
import json, os, signal, subprocess, threading

LATER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin", "later")
VERSION, SUB = "io.modelcontextprotocol/protocolVersion", "io.modelcontextprotocol/subscriptionId"
INFO = {"name": "test", "version": "1"}
CAPS = {"roots": {"listChanged": True}}


class Session:
    def __init__(s, cmd, cwd=None, env=None):
        s.box, s.notes, s.questions, s.raw = {}, [], [], {}
        s.n, s.twice, s.closed, s.cv = 1000, 0, False, threading.Condition()
        s.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd, env=env, start_new_session=True)
        s.err = []
        threading.Thread(target=s._read, daemon=True).start()
        threading.Thread(target=lambda: s.err.extend(s.p.stderr), daemon=True).start()

    def _read(s):
        for line in s.p.stdout:
            m = json.loads(line)
            if m.get("method") == "roots/list":
                s.send({"jsonrpc": "2.0", "id": m["id"], "result": {"roots": [{"uri": "file:///from-the-client"}]}})
            with s.cv:
                if "method" in m:
                    (s.questions if "id" in m else s.notes).append(m)
                else:
                    s.twice += m["id"] in s.box
                    s.box[m["id"]] = m
                s.cv.notify_all()
        with s.cv:
            s.closed = True
            s.cv.notify_all()

    def send(s, m):
        s.p.stdin.write((json.dumps(m) + "\n").encode())
        s.p.stdin.flush()

    def until(s, test, timeout=20):
        with s.cv:
            return s.cv.wait_for(lambda: test() or s.closed, timeout) and bool(test())

    def ask(s, method, params, id=None):
        s.n += 1
        id = s.n if id is None else id
        s.send({"jsonrpc": "2.0", "id": id, "method": method, "params": params})
        return id

    def wait(s, id, timeout=60):
        if not s.until(lambda: id in s.box, timeout):
            raise TimeoutError(f"no answer to {id}")
        return s.box[id]

    def do(s, method, params, **k):
        return s.wait(s.ask(method, params, **k))

    def open(s, version="2025-11-25"):
        r = s.do("initialize", {"protocolVersion": version, "capabilities": CAPS, "clientInfo": INFO})
        s.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return r

    def tool(s, name="echo", meta=None, **args):
        return s.do("tools/call", {"name": name, "arguments": args, **({"_meta": meta} if meta else {})})

    def tools(s, meta=None):
        return [t["name"] for t in s.do("tools/list", {"_meta": meta} if meta else {})["result"]["tools"]]

    def heard(s, method):
        return [n for n in s.notes if n["method"] == method]

    def close(s):
        try:
            s.p.stdin.close()
        except OSError:
            pass
        try:
            return s.p.wait(10)
        except subprocess.TimeoutExpired:
            os.killpg(s.p.pid, signal.SIGKILL)
            raise
