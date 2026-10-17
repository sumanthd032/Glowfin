"""Glowfin as a Model Context Protocol server (``glowfin mcp``).

Coding agents (Claude Code, Cursor, VS Code, Claude Desktop and other MCP clients) start it
over stdio and get Glowfin's search, symbol lookup, verified answers, fact-checks and drift
reports as tools. :mod:`glowfin.mcp.protocol` speaks the protocol; :mod:`glowfin.mcp.tools`
defines the tools on top of the same engine the CLI and the web app use.
"""
