# 🌉 MCP Bridge

**A local MCP server that lets two AI tools talk to each other — so you never copy-paste between them again.**

> **Naming note:** "bridge" is a common term in the MCP ecosystem. If you're publishing this alongside other MCP servers, consider using a unique config key like `"mcp-bridge"` or `"ai-bridge"` to avoid collisions.

---

## The Problem

You plan in one AI tool (like Claude Desktop) and build in another (like Antigravity IDE or Cursor). Every round-trip means: copy the response, switch windows, paste it in, wait, copy the result, switch back, paste again. Repeat dozens of times per session.

It's slow, it breaks your flow, and it shouldn't be necessary — both tools already support MCP.

## How It Works

Both AI tools connect to this single local MCP server. They communicate through named **channels** — one tool posts a message, the other reads it. That's it.

```
┌──────────────────┐                           ┌──────────────────┐
│  Claude Desktop  │                           │  Antigravity IDE │
│                  │                           │                  │
│  "Post to        │         ┌───────┐         │  "Read from      │
│   #antigravity"  │────────▶│       │◀────────│   #antigravity"  │
│                  │         │ BRIDGE│         │                  │
│  "Read from      │◀────────│       │────────▶│  "Post to        │
│   #claude"       │         │(local)│         │   #claude"       │
└──────────────────┘         └───┬───┘         └──────────────────┘
                                 │
                            ┌────┴────┐
                            │ SQLite  │
                            │bridge.db│
                            └─────────┘
```

- **100% local** — no network calls, no cloud, no API keys
- **No authentication** — it's a file on your machine talking to a file on your machine
- **SQLite-backed** — messages persist across restarts, stored in `bridge.db` next to the script
- **Read-once** — messages are automatically marked as read after retrieval, so you never see duplicates

---

## Installation

### 1. Clone the repo

```bash
git clone https://github.com/agarwalpranav0711/claude-antigravity-bridge.git
cd claude-antigravity-bridge
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

The only dependency is the official [MCP Python SDK](https://pypi.org/project/mcp/) (`mcp>=1.27,<2`). Python 3.10+ is required.

### 3. Note your absolute path

You'll need the **full absolute path** to `bridge_server.py` for the config steps below. For example:

```
C:/Users/yourname/projects/bridge/bridge_server.py
```

---

## Setup — Claude Desktop

### Find the config file

The location depends on how Claude Desktop was installed:

| Install type | Config file path |
|---|---|
| **Standard (Windows)** | `%APPDATA%\Claude\claude_desktop_config.json` |
| **Standard (Mac)** | `~/Library/Application Support/Claude/claude_desktop_config.json` |
| **Microsoft Store (Windows)** | `%LOCALAPPDATA%\Packages\Claude_<random-id>\LocalCache\Roaming\Claude\claude_desktop_config.json` |

> **Can't find it?** If the standard path doesn't exist, you likely have a Microsoft Store install. Search your entire `C:` drive for `claude_desktop_config.json`, or check Claude Desktop's **Settings → Developer** section if available.

### Add the server config

Open the config file and add (or merge) the following into the `"mcpServers"` object:

```json
{
  "mcpServers": {
    "bridge": {
      "command": "python",
      "args": ["C:/FULL/PATH/TO/bridge_server.py"]
    }
  }
}
```

> **⚠️ Important:** Replace the path with your actual absolute path to `bridge_server.py`. Use **forward slashes** (`/`) even on Windows, or double-backslash (`\\`).
>
> If your config file already has other servers defined, **merge** this as an additional key inside the existing `"mcpServers"` block — don't replace the whole file.

### Restart Claude Desktop

**Fully quit** Claude Desktop (right-click the system tray icon → Quit), then reopen it. Simply closing the window is not enough — the MCP server connections are only refreshed on a full restart.

---

## Setup — Antigravity IDE

1. Open **Antigravity IDE**
2. Go to **Settings → Customizations**
3. Find the **"Installed MCP Servers"** section
4. Click **"Open MCP Config"** — this opens the config file directly, no path-hunting needed

Add the same server block:

```json
{
  "mcpServers": {
    "bridge": {
      "command": "python",
      "args": ["C:/FULL/PATH/TO/bridge_server.py"]
    }
  }
}
```

After saving, click **"Refresh"** in the MCP Servers section. The bridge server should appear in the list.

---

## Usage Example

Here's a realistic workflow — planning in Claude, building in Antigravity:

### Step 1: Send a task from Claude → Antigravity

In **Claude Desktop**, say:

> *"Use the post_message tool to post 'Build a REST API endpoint for user registration with email validation' to the channel 'antigravity'"*

### Step 2: Pick up the task in Antigravity

In **Antigravity IDE**, say:

> *"Use the read_messages tool to check the channel 'antigravity'"*

Antigravity receives the task and starts building.

### Step 3: Send results back from Antigravity → Claude

After Antigravity finishes the work, say:

> *"Use the post_message tool to post a summary of what you built to the channel 'claude'"*

### Step 4: Review in Claude

Back in **Claude Desktop**, say:

> *"Use the read_messages tool to check the channel 'claude'"*

Claude sees the summary and can ask follow-up questions, review the approach, or send the next task. No copy-paste at any point.

---

## Tools Reference

| Tool | Parameters | Description |
|---|---|---|
| `post_message` | `channel` (string), `text` (string) | Post a message to a named channel. Any channel name works — use `"claude"`, `"antigravity"`, or whatever makes sense for your workflow. |
| `read_messages` | `channel` (string) | Read and consume all unread messages from a channel. Messages are returned oldest-first and automatically marked as read so they won't appear again. |
| `clear_channel` | `channel` (string) | Delete **all** messages (read and unread) from a channel. Useful for resetting between sessions. |

---

## Troubleshooting

- **Server doesn't show up after restart**
  Make sure you **fully quit** the application (system tray → Quit), not just closed the window. MCP server connections are only established on startup.

- **Can't find the config file (Windows)**
  If the standard `%APPDATA%\Claude\` path doesn't exist, you may have a Microsoft Store install. Search your `C:` drive for `claude_desktop_config.json`, or look under:
  `%LOCALAPPDATA%\Packages\Claude_<random-id>\LocalCache\Roaming\Claude\`

- **Tools show up but calls fail**
  Check that the file path in your config uses **forward slashes** (`C:/Users/...`) or **properly escaped backslashes** (`C:\\Users\\...`). A single backslash (`C:\Users\...`) will break JSON parsing.

- **"Module not found" errors**
  Make sure you installed the dependency with `pip install -r requirements.txt` and that the `python` in your config points to the same Python environment where `mcp` is installed.

---

## License

MIT — see [LICENSE](LICENSE) file.

---

## Contributing

This is an open-source tool meant to be used and improved by other developers. PRs, issues, and feature requests are welcome.

If you find a bug or have an idea for a new feature (like support for additional MCP clients, message expiration, or multi-machine sync), open an issue and let's talk about it.
