"""Does a session behind `later` get what it would get from the server itself? Each check runs in its own folder."""
import json, os, random, signal, subprocess, sys, tempfile, threading, time, traceback
from concurrent.futures import ThreadPoolExecutor

sys.dont_write_bytecode = True
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here)
from mcp import CAPS, INFO, LATER, SUB, VERSION, Session

FAKE = [sys.executable, os.path.join(here, "fake_server.py")]
checks = []


def check(f):
    checks.append(f)
    return f


class Place:
    """A private home for `later`, a fake server, and the record of what that server received."""

    def __init__(s, *chosen, tools=None):
        s.dir = os.path.realpath(tempfile.mkdtemp(prefix="later-", dir=os.environ.get("TMPDIR")))
        s.fake, s.home, s.work = s.dir + "/fake", s.dir + "/home", s.dir + "/work"
        [os.mkdir(d) for d in (s.fake, s.work)]
        [open(f"{s.fake}/{c}", "w").close() for c in chosen]
        if tools:
            s.set_tools(tools)
        s.env = {**os.environ, "FAKE": s.fake, "LATER_DIR": s.home, "COLOUR": "teal"}

    def set_tools(s, names):
        with open(s.fake + "/tools", "w") as f:
            f.write(names)

    def session(s, *more, before=(), cmd=None, **env):
        return Session([LATER, *before, *(cmd or FAKE), *more], cwd=s.work, env={**s.env, **env})

    def direct(s):
        return Session(FAKE, cwd=s.work, env=s.env)

    def seen(s):
        try:
            return [json.loads(l) for l in open(s.fake + "/seen")]
        except FileNotFoundError:
            return []

    def starts(s):
        return sum("start" in x for x in s.seen())

    def running(s):
        rows = subprocess.run(["ps", "-axEwwo", "pid=,command="], capture_output=True, text=True).stdout.splitlines()
        return [r for r in rows if s.dir in r and "ps -ax" not in r]

    def learn(s):
        a = s.session()
        a.open()
        a.tools()
        a.close()
        assert s.starts() == 1

    def log(s):
        return "".join(open(os.path.join(d, f)).read() for d, _, fs in os.walk(s.home) for f in fs if f == "log")


def wait_until(test, seconds=6):
    end = time.time() + seconds
    while time.time() < end:
        if test():
            return True
        time.sleep(0.02)
    return False


text = lambda r: r["result"]["content"][0]["text"]
me = lambda r: r["result"]["me"]


@check
def the_answers_from_memory_equal_the_real_ones():
    p = Place(tools="echo rename")
    ask = lambda s: (s.open()["result"], s.do("tools/list", {})["result"], s.do("ping", {})["result"])
    d = p.direct(); real = ask(d); d.close()
    a = p.session(); assert ask(a) == real; a.close()
    n = p.starts()
    b = p.session(); assert ask(b) == real; b.close()
    assert p.starts() == n, "the second session started the server"


@check
def the_first_call_starts_the_server_as_the_client_opened_it():
    p = Place(); p.learn(); before = len(p.seen())
    s = p.session(); s.open(); s.tools()
    assert p.starts() == 1
    r = s.tool(tag="hello", size=3)
    assert text(r) == "helloxxx"
    got = p.seen()[before:]
    assert [x.get("got") for x in got] == [None, "initialize", "notifications/initialized", "tools/list", "tools/call"], got
    assert got[1]["params"] == {"protocolVersion": "2025-11-25", "capabilities": CAPS, "clientInfo": INFO}
    assert s.notes == [] and s.twice == 0, "an unchanged list must not be announced"
    assert me(s.tool()) == {"pid": got[0]["pid"], "cwd": p.work, "colour": "teal", "umask": 0o22, "signals": [True, True]}
    s.close()


@check
def calls_sent_before_the_server_is_ready_arrive_in_order():
    p = Place(); p.learn()
    s = p.session(); s.open()
    ids = [s.ask("tools/call", {"name": "echo", "arguments": {"tag": str(i)}}) for i in range(50)]
    assert [text(s.wait(i)) for i in ids] == [str(i) for i in range(50)]
    sent = [x["params"]["arguments"]["tag"] for x in p.seen() if x.get("got") == "tools/call"]
    assert sent == [str(i) for i in range(50)] and p.starts() == 2
    s.close()


@check
def a_changed_tool_list_reaches_the_session_and_the_next_one():
    p = Place(tools="old"); p.learn(); p.set_tools("new")
    s = p.session(); s.open(); assert s.tools() == ["old"]
    s.tool()
    assert s.until(lambda: s.heard("notifications/tools/list_changed")), "the session was not told"
    assert s.tools() == ["new"] and len(s.heard("notifications/tools/list_changed")) == 1
    s.close(); n = p.starts()
    t = p.session(); t.open(); assert t.tools() == ["new"] and p.starts() == n; t.close()


@check
def what_one_session_changes_is_not_remembered_for_others():
    p = Place(tools="echo rename"); p.learn()
    s = p.session(); s.open(); s.tools(); s.tool("rename")
    assert s.tools() == ["renamed"] and s.heard("notifications/tools/list_changed")
    t = p.session(); t.open(); assert t.tools() == ["echo", "rename"]
    s.close(); t.close()


@check
def lists_in_pages_are_not_remembered():
    p = Place(); a = p.session(); a.open()
    assert a.do("prompts/list", {})["result"]["nextCursor"] == "2"; a.close()
    b = p.session(); b.open()
    assert "nextCursor" in b.do("prompts/list", {})["result"] and "nextCursor" not in b.do("prompts/list", {"cursor": "2"})["result"]
    assert p.starts() == 2; b.close()


def age(p, days):
    for d, _, fs in os.walk(p.home):
        [os.utime(os.path.join(d, f), (time.time() - days * 86400,) * 2) for f in fs]


@check
def a_week_old_memory_is_asked_again():
    p = Place(tools="old"); p.learn(); p.set_tools("new"); age(p, 8)
    s = p.session(); s.open(); assert s.tools() == ["new"]; s.close()


@check
def a_day_old_memory_answers_at_once_and_is_then_checked():
    p = Place(tools="old"); p.learn(); p.set_tools("new"); age(p, 2)
    s = p.session(); s.open(); assert s.tools() == ["old"] and p.starts() == 1
    assert s.until(lambda: s.heard("notifications/tools/list_changed"), 6) and s.tools() == ["new"]
    t = p.session(); t.open(); assert t.tools() == ["new"]; time.sleep(3); assert p.starts() == 2, "checked again although it was fresh"
    s.close(); t.close()


@check
def every_open_session_hears_about_a_change():
    p = Place(tools="old"); p.learn(); p.set_tools("new")
    S = [p.session() for _ in range(3)]
    for s in S: s.open(); assert s.tools() == ["old"]
    for s in S:
        s.tool(); assert s.until(lambda: s.heard("notifications/tools/list_changed"), 3), "a later session was not told"
    for s in S: s.close()


@check
def a_change_across_a_crash_is_announced():
    p = Place(tools="old"); s = p.session(); s.open(); assert s.tools() == ["old"]
    s.tool(die=True); assert not s.heard("notifications/tools/list_changed"); p.set_tools("new"); s.tool()
    assert s.until(lambda: s.heard("notifications/tools/list_changed"), 3) and s.tools() == ["new"]; s.close()


@check
def an_empty_tool_list_is_not_remembered():
    p = Place(tools=" "); s = p.session(); s.open(); assert s.tools() == []; s.close(); p.set_tools("back")
    s = p.session(); s.open(); assert s.tools() == ["back"]; s.close()


@check
def the_same_file_name_in_two_folders_is_two_servers():
    p = Place(tools="a-tool"); cmd = [sys.executable, "server.py"]; other = p.dir + "/other"; os.mkdir(other)
    for d in (p.work, other): open(d + "/server.py", "w").write(open(FAKE[1]).read())
    s = p.session(cmd=cmd); s.open(); s.tools(); s.close(); p.set_tools("b-tool")
    s = Session([LATER, *cmd], cwd=other, env=p.env); s.open(); assert s.tools() == ["b-tool"]; s.close()


@check
def awkward_servers_work_from_memory_too():
    for kind in ("numbers", "curious"):
        p = Place(kind); p.learn(); s = p.session(); s.open()
        assert text(s.wait(s.ask("tools/call", {"name": "echo", "arguments": {"tag": kind}}), 5)) == kind; s.close()


@check
def a_slow_start_is_not_taken_for_an_older_server():
    p = Place("modern", "slow"); s = p.session(); x = s.ask("server/discover", {"_meta": META}); time.sleep(0.3)
    y = s.ask("initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": INFO}); s.wait(x); s.wait(y); s.close()
    s = p.session(); assert "result" in s.do("server/discover", {"_meta": META}) and p.starts() == 1; s.close()


@check
def a_client_in_a_hurry_leaves_nothing_behind():
    p = Place("stubborn", "deaf"); s = p.session(); s.open(); s.tool(); n = len(p.running()); assert n >= 3, p.running()
    os.kill(s.p.pid, signal.SIGINT); time.sleep(0.1)
    if s.p.poll() is None: os.kill(s.p.pid, signal.SIGTERM)
    time.sleep(0.39); s.p.kill(); time.sleep(0.2); assert not p.running(), p.running()


@check
def batches_and_unfinished_lines_reach_the_server():
    p = Place(); p.learn(); lines = [{"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": INFO}}, {"method": "notifications/initialized"}, {"id": 2, "method": "tools/call", "params": {"name": "echo", "arguments": {"tag": "last"}}}]
    r = subprocess.run([LATER, *FAKE], input="\n".join(json.dumps({"jsonrpc": "2.0", **l}) for l in lines).encode(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=p.work, env=p.env, timeout=10)
    assert [json.loads(l)["id"] for l in r.stdout.splitlines()] == [1, 2]
    n = p.starts(); s = p.session(); s.open(); s.p.stdin.write(b"[]\n"); s.p.stdin.flush(); assert wait_until(lambda: p.starts() == n + 1, 3); s.close()


@check
def our_error_output_stays_as_it_was():
    p = Place(); a, b = os.pipe()
    q = subprocess.Popen([LATER, *FAKE], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=b, cwd=p.work, env=p.env); time.sleep(0.3)
    assert os.get_blocking(b); q.stdin.close(); q.wait(5); q.stdout.close(); os.close(a); os.close(b)


@check
def a_crash_is_explained_and_the_next_call_works():
    p = Place(); p.learn(); s = p.session(); s.open()
    slow = s.ask("tools/call", {"name": "echo", "arguments": {"sleep": 9}})
    first = me(s.tool())["pid"]
    r = s.tool(die=True)
    assert "exit code 3" in r["error"]["message"] and "the disk is on fire" in r["error"]["message"], r
    assert "error" in s.wait(slow, 3)
    assert me(s.tool())["pid"] != first
    open(p.fake + "/loud", "w").close(); r = s.tool(die=True)["error"]["message"]; assert len(r) < 2500 and "the disk is on fire" in r, len(r)
    x = s.ask("tools/call", {"name": "echo", "arguments": {"sleep": 9}}); s.send({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": x}}); s.tool(die=True); assert x not in s.box
    os.kill(me(s.tool())["pid"], signal.SIGKILL)
    assert wait_until(lambda: "signal 9" in p.log()) and text(s.tool(tag="back")) == "back"
    s.close()


@check
def sessions_do_not_touch_each_other():
    p = Place(); p.learn()
    a, b = p.session(), p.session(); a.open(); b.open()
    pa, pb = me(a.tool())["pid"], me(b.tool())["pid"]
    assert pa != pb
    a.p.kill()
    assert me(b.tool())["pid"] == pb; b.close()


@check
def questions_progress_and_cancelling_pass_through():
    p = Place(); p.learn(); s = p.session(); s.open()
    r = s.do("tools/call", {"name": "echo", "arguments": {"ask": 1, "steps": 5, "tag": "t"}, "_meta": {"progressToken": "é"}}, id=77)
    assert text(r) == "t" and r["result"]["roots"] == [{"uri": "file:///from-the-client"}]
    assert [n["params"] for n in s.heard("notifications/progress")] == [{"progressToken": "é", "progress": i} for i in range(5)]
    x = s.ask("tools/call", {"name": "echo", "arguments": {"sleep": 1}})
    time.sleep(0.1); s.send({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": x}})
    time.sleep(1.2); assert x not in s.box and text(s.tool(tag="on")) == "on"; s.close()


@check
def many_and_large_messages_survive():
    p = Place(); p.learn(); s = p.session(); s.open(); r = random.Random(1); want = {}
    for i in range(3000):
        size = r.choice([0, 50, 70000 if i % 50 == 0 else 5]); id = i + 5000 if i % 2 else f"é-{i}"
        s.ask("tools/call", {"name": "echo", "arguments": {"tag": str(i), "size": size, "sleep": r.random() * 0.01}}, id=id); want[id] = str(i) + "x" * size
    assert all(text(s.wait(k)) == v for k, v in want.items()) and s.twice == 0
    big = s.tool(tag="y" * 5_000_000, size=20_000_000); assert len(text(big)) == 25_000_000; s.close()


@check
def a_client_that_does_not_read_cannot_fill_the_memory():
    p = Place(); p.learn()
    q = subprocess.Popen([LATER, *FAKE], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=p.work, env=p.env)
    lines = [{"id": 0, "method": "initialize", "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": INFO}}, {"method": "notifications/initialized"}]
    lines += [{"id": i, "method": "tools/call", "params": {"name": "echo", "arguments": {"size": 1_000_000}}} for i in range(1, 101)]
    q.stdin.write("".join(json.dumps({"jsonrpc": "2.0", **l}) + "\n" for l in lines).encode()); q.stdin.flush(); time.sleep(2)
    used = int(subprocess.run(["ps", "-o", "rss=", "-p", str(q.pid)], capture_output=True, text=True).stdout) // 1024
    got = {json.loads(q.stdout.readline())["id"] for _ in range(101)}
    q.stdin.close(); q.wait(10)
    assert got == set(range(101)) and used < 30, f"{used} MB"


@check
def nothing_is_left_behind():
    for how in ("close", signal.SIGTERM, signal.SIGINT, signal.SIGHUP, signal.SIGKILL):
        p = Place() if how == signal.SIGKILL else Place("stubborn")
        s = p.session(); s.open(); s.tool(); assert len(p.running()) >= 2
        if how == "close": s.close()
        else: os.kill(s.p.pid, how); s.p.wait(10)
        assert wait_until(lambda: not p.running(), 4), (how, p.running())
        if how != signal.SIGKILL: assert os.listdir(p.home + "/live") == []


@check
def a_server_that_cannot_run_says_why():
    p = Place(); s = p.session(cmd=["no-such-command-here"]); r = s.do("initialize", {"protocolVersion": "2025-11-25"})
    assert "no-such-command-here was not found" in r["error"]["message"], r; s.close()
    p = Place("broken"); s = p.session(); r = s.do("initialize", {"protocolVersion": "2025-11-25"})
    assert "exit code 7" in r["error"]["message"] and "cannot read the settings file" in r["error"]["message"], r; s.close()
    p = Place(); p.learn(); open(p.fake + "/broken", "w").close(); s = p.session(); s.open(); r = s.tool()
    assert "cannot read the settings file" in r["error"]["message"]; os.remove(p.fake + "/broken")
    assert text(s.tool(tag="fixed")) == "fixed"; s.close()


@check
def a_server_started_only_for_its_lists_goes_away():
    p = Place(); s = p.session(); s.open(); s.tools()
    assert any("fake_server" in r for r in p.running())
    assert wait_until(lambda: "only needed for its lists" in p.log(), 14)
    assert wait_until(lambda: not any(LATER not in r for r in p.running()), 3), p.running()
    assert text(s.tool(tag="again")) == "again" and p.starts() == 2; s.close()


@check
def a_used_server_stays():
    p = Place(); s = p.session(); s.open(); pid = me(s.tool())["pid"]
    time.sleep(12); assert me(s.tool())["pid"] == pid; s.close()


META = {VERSION: "2026-07-28", "io.modelcontextprotocol/clientInfo": INFO, "io.modelcontextprotocol/clientCapabilities": {}}


def open_new(s, id="listen:0"):
    r = s.do("server/discover", {"_meta": META})
    s.ask("subscriptions/listen", {"_meta": META, "notifications": {"toolsListChanged": True}}, id=id)
    assert s.until(lambda: s.heard("notifications/subscriptions/acknowledged"))
    return r


@check
def the_newer_protocol_works_too():
    p = Place("modern", tools="old")
    d = p.direct(); real = (open_new(d)["result"], d.notes, d.do("tools/list", {"_meta": META})["result"]); d.close()
    a = p.session(); assert (open_new(a)["result"], a.notes, a.do("tools/list", {"_meta": META})["result"]) == real; a.close(); n = p.starts()
    p.set_tools("new")
    b = p.session(); assert (open_new(b, "listen:7")["result"], b.tools(META)) == (real[0], ["old"]) and p.starts() == n
    assert b.heard("notifications/subscriptions/acknowledged")[0]["params"] == {"_meta": {SUB: "listen:7"}, "notifications": {"toolsListChanged": True}}
    b.tool(meta=META); assert b.until(lambda: b.heard("notifications/tools/list_changed"))
    assert b.heard("notifications/tools/list_changed")[0]["params"]["_meta"] == {SUB: "listen:7"} and b.tools(META) == ["new"]
    assert len(b.heard("notifications/subscriptions/acknowledged")) == 1, "acknowledged twice"
    assert "initialize" not in [x.get("got") for x in p.seen()]; b.close()


@check
def an_older_server_is_recognised_without_starting_it():
    p = Place()
    for i in range(2):
        s = p.session(); r = s.do("server/discover", {"_meta": META}); assert r["error"]["code"] == -32601; s.open(); s.tools(); s.close()
    assert p.starts() == 1
    p = Place("silent"); s = p.session(); x = s.ask("server/discover", {"_meta": META}); time.sleep(0.5); assert x not in s.box; s.open(); s.close()
    s = p.session(); assert s.do("server/discover", {"_meta": META})["error"]["code"] == -32601 and p.starts() == 1; s.close()


@check
def it_works_without_a_place_to_remember():
    p = Place(); open(p.home, "w").close()
    for _ in range(2):
        s = p.session(); s.open(); assert s.tools() == ["echo"] and text(s.tool(tag="ok")) == "ok"; s.close()
    assert p.starts() == 2


@check
def passwords_and_contents_stay_off_the_disk():
    p = Place(); s = p.session("--password=hunter2"); s.open(); s.tools(); s.tool(tag="private words"); s.close()
    open(p.fake + "/secretive", "w").close(); s = p.session("--password=hunter2"); s.open(); r = s.tool(); assert "sk-SECRET" in r["error"]["message"], r; s.close()
    all_ = "".join(open(os.path.join(d, f), errors="replace").read() for d, _, fs in os.walk(p.home) for f in fs)
    assert "tools/call echo" in all_ and "hunter2" not in all_ and "private words" not in all_ and "sk-SECRET" not in all_
    assert os.stat(p.home).st_mode & 0o777 == 0o700


@check
def names_keep_two_uses_of_one_command_apart():
    p = Place(tools="work-tool"); a = p.session(before=["--as", "work"]); a.open(); a.tools(); a.close()
    p.set_tools("home-tool"); b = p.session(before=["--as", "home"]); b.open(); assert b.tools() == ["home-tool"]
    c = p.session(before=["--as", "work"]); c.open(); assert c.tools() == ["work-tool"]
    b.tool(); open(p.home + "/live/999999", "w").close()
    rows = [l.split("\t") for l in subprocess.run([LATER, "list"], env=p.env, capture_output=True, text=True).stdout.splitlines()]
    assert rows[0] == ["SERVER", "STATE", "PID", "FOLDER"] and [r[:2] for r in rows[1:]] == [["home", "running"], ["work", "waiting"]], rows
    assert rows[1][2] == str(p.seen()[-1]["pid"]) and rows[1][3] == p.work and not os.path.exists(p.home + "/live/999999"); b.close(); c.close()


def run(f):
    try:
        f(); return f, None
    except Exception:
        return f, traceback.format_exc(limit=-2)


checks.sort(key=lambda f: f.__name__ not in ("a_server_started_only_for_its_lists_goes_away", "a_used_server_stays"))
wanted = [f for f in checks if not sys.argv[1:] or any(a in f.__name__ for a in sys.argv[1:])]
failed = 0
with ThreadPoolExecutor(6) as pool:
    for f, why in pool.map(run, wanted):
        failed += bool(why)
        print("FAIL" if why else "ok  ", f.__name__.replace("_", " "), "\n" + why if why else "", flush=True)
print(f"\n{len(wanted) - failed} of {len(wanted)} passed")
sys.exit(failed > 0)
