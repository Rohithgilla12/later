# later

`later` starts an MCP server only when a session first uses it. The session still sees every tool at once.

Claude Code, and other MCP clients, start every local server when a session opens and keep it running until the session ends. Most sessions never call most of them. Put `later` in front of a server's command, and the server starts on its first real call.

| Five servers with 212 tools | Without `later` | With `later` |
|---|---|---|
| Memory, one session just opened | 1,035 MB | 14 MB |
| Memory, five sessions just opened | 5,181 MB | 73 MB |
| Memory, one session left alone for ten minutes | 650 MB | 8.5 MB |
| Every tool list ready | 2.4 s | 0.07 s |
| First call to a server | 5 ms | 0.65 s, because it starts then |
| Each call after that | 0.24 ms | 0.49 ms |

Medians on one M2 Max, 2026-12-30, except the ten-minute row, which is one run. The Mac was busy, so read the times as rough and the memory as firm. [How it was measured](bench/20261230-results.md).

## Install

You need a Mac with Apple silicon and macOS 15 or later.

```
curl -fsSL https://raw.githubusercontent.com/Rohithgilla12/later/main/install.sh | sh
```

This puts one 437 KB program in `~/.local/bin`. It changes no configuration.

## Turn it on

Put `later --as NAME` in front of the server's command. For example, in the `mcpServers` part of `~/.claude.json`:

```json
"playwright": {
  "command": "/Users/YOU/.local/bin/later",
  "args": ["--as", "playwright", "npx", "@playwright/mcp@latest"]
}
```

Keep a server's `env` as it is. Servers with a `url` run somewhere else and do not need `later`.

To turn it off, remove what you added. There is no background program and no settings file.

`--as` is optional. Use it because two servers can report the same name, and because the same command set up twice, for two accounts, needs two memories. Give every server its own name.

`later list` shows what is running now.

## How it works

Step 1. The first session ever starts the server, passes its answers on, and writes them down.

```
agent <-> later <-> server
            |
          memory     what the server said about itself and its tools
```

Step 2. Ten seconds after the last list is read, a server that nobody called is stopped. Later sessions do not start it.

```
agent <-> later      server not running
            |
          memory
```

Step 3. The first real call starts it. `later` repeats the agent's opening, checks that the lists are still right, and then sends the call.

```
agent --call--> later --opening, list check, call--> server
```

Step 4. Once a day, the first session to use a memory gets its answers at once, and two seconds later the server is started to check them. If a list has changed, the agent is told. An untouched server is stopped again after ten seconds.

Step 5. After the first call, every line passes through unchanged until the session ends. A used server is never stopped for being idle, because it may hold an open page or a history.

## Choices and their costs

| Choice | Gain | Cost |
|---|---|---|
| One `later` per server and session, no shared hub | A crash affects one server in one session. Folder and environment are right by themselves | About 2.8 MB each. No sharing, no limit across the whole Mac |
| Remember lists, and check them once a day and at every start | Sessions open without starting anything | A new version's extra tools can stay unseen for up to a day |
| Do not repeat a call after a crash | Nothing happens twice | The agent sees an error and has to call again |
| Never write down commands, arguments, or results | Passwords stay out of the files | `later list` and the log show less |

## When things go wrong

- The server crashes: every waiting call gets an error with the exit code and the server's last output. The next call starts a new copy, without the old one's state.
- The memory cannot be read or written: the server starts with the session, as it would without `later`.
- `later` is told to end: the server and everything in its process group is asked to end, and forced after 0.35 seconds. Claude Code forces `later` itself to end after 0.5 seconds (measured with 2.1.358), so waiting longer would leave the server behind.
- `later` is killed outright: the server sees its input close. One that ignores that stays, as it would today.

## Known limits

- A server whose tools depend on the folder it runs in shows the tools of another folder until the first call or the daily check. Only a command that names a file in the folder, such as `node server.js`, gets a memory for each folder. Use `--as` for the others.
- The same goes for a server whose tools depend on its environment, such as an account or a list of toolsets. Use `--as`.
- A login that has run out shows up at the first call, not when the session opens.
- Several sessions opened together on the first use of a day may each start the servers for ten seconds.
- macOS only.

## Files

Everything is in `~/Library/Application Support/Later`, or in `$LATER_DIR`. Only you can open the folder, and deleting it is safe.

- `servers/<id>/`: the remembered answers, the name, and a log of starts, calls, times, and stops
- `live/<pid>`: one small JSON file for each running `later`, for the window to read

## Build and test

Install [Blood](https://blood-lang.org) 0.0.26, then:

```
blood build later.main -o bin/later
python3 test/correct.py       # 12 s, a fake server that is awkward on purpose
python3 test/real.py          # 16 s, five real servers, which npx must have run once before
python3 test/real_claude.py   # 16 s, four short Claude Code sessions, uses your account
```

## Licence

MIT. The released program also contains parts of Blood's standard library. See [THIRD-PARTY.md](THIRD-PARTY.md).
