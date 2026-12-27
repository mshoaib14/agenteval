# MCP

AgentEval can read the tools of a [Model Context Protocol](https://modelcontextprotocol.io) server, so you can test whether
your agent chooses and calls them correctly. This is optional.

## Connect a server

1. Under Integrations, choose “MCP server”. Enter its streamable HTTP address and, if needed, a bearer token.
2. AgentEval connects and lists the tools with their descriptions, parameters and read-only hints.
3. Choose tools and copy them into a project. This makes a new project version.
4. Write cases with the expected tool calls, and score them with tool selection, argument validity and workflow completion.

Local (stdio) servers are not supported, because AgentEval would have to run a program of your choice on its server.

## What is executed

**Evaluations never call the MCP server.** Imported tools are copies: a call returns the simulated result stored on the
version. You can edit that result.

An admin can call a tool by hand to see a real result. All of these must hold:

- the tool was found on the last sync,
- an admin put its name on the integration's allowlist,
- the server marks it as read-only.

A server describes its own tools, so its read-only hint is not trusted by itself. Every call is in the audit log.

Imported tools that can write are marked as such. A security scan reports them when they do not require approval.

## MCP Integration Hub

[MCP Integration Hub](https://github.com/mshoaib14/mcp-integration-hub) is a separate project. AgentEval does not depend on
it, does not include its code, and works without it. If your hub offers a streamable HTTP endpoint, connect it like any
other server:

1. Run the hub and note its MCP address.
2. If it runs on a private network, list its host in `AGENTEVAL_OUTBOUND_PRIVATE_HOSTS`.
3. Add it as an MCP server under Integrations.

This path has been tested with a local MCP server in the test suite, not with the hub itself.
