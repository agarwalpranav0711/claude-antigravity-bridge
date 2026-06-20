"""
bridge_server.py — MCP Bridge Server (stdio transport)

A lightweight local MCP server that acts as a shared "mailbox" between
two MCP-compatible AI tools (e.g. Claude Desktop and Antigravity IDE).

How it works:
  - Both tools connect to this server via their MCP config (stdio transport).
  - One tool posts a message to a named "channel" (e.g. "claude").
  - The other tool reads from that channel to pick it up.
  - Messages are stored in a local SQLite database (bridge.db) — no network,
    no API keys, no authentication. Everything stays on your machine.

Exposed MCP Tools:
  1. post_message(channel, text)  — Drop a message into a channel.
  2. read_messages(channel)       — Pick up all unread messages from a channel.
  3. clear_channel(channel)       — Delete all messages in a channel.

Requirements:
  pip install mcp            (the official MCP Python SDK, v1.x)
  Python 3.10+               (for modern type hints)

Usage:
  python bridge_server.py    (started automatically by MCP clients via config)

License: MIT
"""

# =============================================================================
# Imports
# =============================================================================

import asyncio                  # For running the async MCP event loop
import sqlite3                  # Built-in — local database, no install needed
import os                       # For resolving the database file path
from datetime import datetime, timezone  # For UTC timestamps
from typing import Any          # Type hint used by the call_tool handler

# MCP SDK imports — these come from `pip install mcp`
import mcp.server.stdio         # stdio transport (how Claude Desktop / Antigravity connect)
import mcp.types as types        # MCP protocol types: Tool, TextContent, etc.
from mcp.server.lowlevel import NotificationOptions, Server  # Low-level server API
from mcp.server.models import InitializationOptions           # Server init config


# =============================================================================
# Database Setup
# =============================================================================

# The database file lives next to this script, not in some temp folder.
# This way you always know where your data is.
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bridge.db")


def get_db_connection() -> sqlite3.Connection:
    """
    Open (or create) the SQLite database and ensure the messages table exists.

    Schema:
      - id:         Auto-incrementing primary key.
      - channel:    A label string like "claude" or "antigravity". Not restricted
                    to specific values — any string works.
      - message:    The actual message text.
      - created_at: UTC timestamp, auto-set when the row is inserted.
      - is_read:    0 = unread (default), 1 = already read. This prevents the
                    same message from being returned twice by read_messages.
    """
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            channel     TEXT NOT NULL,
            message     TEXT NOT NULL,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            is_read     BOOLEAN DEFAULT 0
        )
    """)
    conn.commit()
    return conn


# =============================================================================
# Tool Implementation Functions
# =============================================================================
# Each function below implements one MCP tool. They are plain Python functions
# that interact with SQLite and return a human-readable string result.
# The MCP plumbing (list_tools / call_tool handlers) is defined further below.
# =============================================================================


def _post_message(channel: str, text: str) -> str:
    """
    Insert a new message into the given channel.

    Args:
        channel: The channel name (e.g. "claude", "antigravity", or any string).
        text:    The message content to store.

    Returns:
        A short confirmation string.
    """
    try:
        conn = get_db_connection()
        # Use a parameterized query to avoid SQL injection
        conn.execute(
            "INSERT INTO messages (channel, message) VALUES (?, ?)",
            (channel, text),
        )
        conn.commit()
        conn.close()
        return f"✅ Message posted to channel '{channel}'."
    except sqlite3.Error as e:
        return f"❌ Database error while posting message: {e}"


def _read_messages(channel: str) -> str:
    """
    Fetch all unread messages from a channel, then mark them as read.

    This is a "consume once" pattern: each message is returned exactly once.
    After being read, its is_read flag is set to 1 so it won't appear again.

    Args:
        channel: The channel name to read from.

    Returns:
        A formatted string of messages (with timestamps and dividers),
        or a "no new messages" notice if the channel is empty/fully read.
    """
    try:
        conn = get_db_connection()

        # Step 1: Fetch all unread messages, oldest first
        cursor = conn.execute(
            "SELECT id, message, created_at FROM messages "
            "WHERE channel = ? AND is_read = 0 "
            "ORDER BY created_at ASC",
            (channel,),
        )
        rows = cursor.fetchall()

        # Step 2: If nothing is unread, return a clean "no messages" notice
        if not rows:
            conn.close()
            return f"No new messages in channel '{channel}'."

        # Step 3: Mark these messages as read so they aren't returned again
        row_ids = [row[0] for row in rows]
        placeholders = ",".join("?" for _ in row_ids)
        conn.execute(
            f"UPDATE messages SET is_read = 1 WHERE id IN ({placeholders})",
            row_ids,
        )
        conn.commit()
        conn.close()

        # Step 4: Format the messages into a readable string
        # Each message gets a divider, its timestamp, and its text.
        parts: list[str] = []
        for _id, message_text, created_at in rows:
            parts.append(f"---\n[{created_at}]\n{message_text}\n---")

        return "\n".join(parts)

    except sqlite3.Error as e:
        return f"❌ Database error while reading messages: {e}"


def _clear_channel(channel: str) -> str:
    """
    Delete ALL messages (read and unread) from a channel.

    Useful for resetting a channel or cleaning up after a coding session.

    Args:
        channel: The channel name to clear.

    Returns:
        A confirmation string.
    """
    try:
        conn = get_db_connection()
        conn.execute("DELETE FROM messages WHERE channel = ?", (channel,))
        conn.commit()
        conn.close()
        return f"🗑️ Cleared all messages in channel '{channel}'."
    except sqlite3.Error as e:
        return f"❌ Database error while clearing channel: {e}"


# =============================================================================
# MCP Server Definition
# =============================================================================
# This section wires the tool functions above into the MCP protocol so that
# any MCP client (Claude Desktop, Antigravity IDE, MCP Inspector, etc.) can
# discover and call them over stdio.
# =============================================================================

# Create the low-level MCP server instance.
# The name "bridge" is what MCP clients will see when they connect.
server = Server("bridge")


@server.list_tools()
async def handle_list_tools() -> list[types.Tool]:
    """
    MCP handler: Tell connecting clients what tools this server exposes.

    This is called automatically when a client connects and asks
    "what tools do you have?" Each tool is described with:
      - name:        The programmatic identifier clients use to call it.
      - description: A human-readable summary (shown in tool UIs).
      - inputSchema: A JSON Schema describing the expected arguments.
    """
    return [
        # ---- Tool 1: post_message ----
        types.Tool(
            name="post_message",
            description=(
                "Post a message to a named channel. Use this to send a message "
                "that another MCP-connected tool can later pick up. "
                "Example channels: 'claude', 'antigravity'."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "channel": {
                        "type": "string",
                        "description": (
                            "The channel name to post to "
                            "(e.g. 'claude' or 'antigravity')."
                        ),
                    },
                    "text": {
                        "type": "string",
                        "description": "The message text to post.",
                    },
                },
                "required": ["channel", "text"],
            },
        ),
        # ---- Tool 2: read_messages ----
        types.Tool(
            name="read_messages",
            description=(
                "Read all unread messages from a named channel. "
                "Messages are returned oldest-first and automatically "
                "marked as read so they won't be returned again."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "channel": {
                        "type": "string",
                        "description": (
                            "The channel name to read from "
                            "(e.g. 'claude' or 'antigravity')."
                        ),
                    },
                },
                "required": ["channel"],
            },
        ),
        # ---- Tool 3: clear_channel ----
        types.Tool(
            name="clear_channel",
            description=(
                "Delete ALL messages (read and unread) from a named channel. "
                "Useful for resetting a channel after a coding session."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "channel": {
                        "type": "string",
                        "description": (
                            "The channel name to clear "
                            "(e.g. 'claude' or 'antigravity')."
                        ),
                    },
                },
                "required": ["channel"],
            },
        ),
    ]


@server.call_tool()
async def handle_call_tool(
    name: str, arguments: dict[str, Any]
) -> list[types.TextContent]:
    """
    MCP handler: Execute a tool when a client calls it.

    The MCP client sends the tool name and a dictionary of arguments.
    We dispatch to the right function and wrap the result in a TextContent
    block — the standard way to return text from an MCP tool.
    """
    if name == "post_message":
        # Extract and validate arguments
        channel = arguments.get("channel", "")
        text = arguments.get("text", "")
        if not channel or not text:
            return [types.TextContent(
                type="text",
                text="❌ Both 'channel' and 'text' are required.",
            )]
        result = _post_message(channel, text)

    elif name == "read_messages":
        channel = arguments.get("channel", "")
        if not channel:
            return [types.TextContent(
                type="text",
                text="❌ 'channel' is required.",
            )]
        result = _read_messages(channel)

    elif name == "clear_channel":
        channel = arguments.get("channel", "")
        if not channel:
            return [types.TextContent(
                type="text",
                text="❌ 'channel' is required.",
            )]
        result = _clear_channel(channel)

    else:
        result = f"❌ Unknown tool: '{name}'."

    return [types.TextContent(type="text", text=result)]


# =============================================================================
# Server Entrypoint
# =============================================================================
# When this script is run directly (`python bridge_server.py`), it starts
# the MCP server using stdio transport. This is the standard way MCP clients
# like Claude Desktop and Antigravity IDE launch and communicate with local
# MCP servers — they spawn this script as a subprocess and talk to it over
# stdin/stdout using the MCP JSON-RPC protocol.
# =============================================================================

async def run():
    """Start the MCP stdio server."""
    async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            InitializationOptions(
                server_name="bridge",
                server_version="1.0.0",
                capabilities=server.get_capabilities(
                    notification_options=NotificationOptions(),
                    experimental_capabilities={},
                ),
            ),
        )


if __name__ == "__main__":
    asyncio.run(run())
