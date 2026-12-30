"""The local servers as they are configured today, and the program each launcher ends up running."""
import glob, os
def real(pattern):
    hits = glob.glob(os.path.expanduser("~/.npm/_npx/*/node_modules/" + pattern)); assert hits, pattern
    return ["node", max(hits, key=os.path.getmtime)]
SERVERS = {
    "playwright": (["npx", "@playwright/mcp@latest"], real("@playwright/mcp/cli.js")),
    "st": (["npx", "-y", "@modelcontextprotocol/server-sequential-thinking"], real("@modelcontextprotocol/server-sequential-thinking/dist/index.js")),
    "kg": (["npx", "-y", "mcp-knowledge-graph"], real("mcp-knowledge-graph/dist/index.js")),
    "yggdrasil": (["npx", "-y", "yggdrasil-mcp"], real("yggdrasil-mcp/dist/index.js")),
    "rea": (["npx", "-y", "rea-agents@6.4.0", "mcp"], real("rea-agents/scripts/rea.mjs") + ["mcp"]),
}
