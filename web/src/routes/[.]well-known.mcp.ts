import { createFileRoute } from '@tanstack/react-router'

import { proxyAgentFile } from '#/lib/agent-files'

// MCP server card: endpoint, transport, authentication, tools and prompts of the API's MCP server
export const Route = createFileRoute('/.well-known/mcp')({
  server: { handlers: { GET: ({ request }) => proxyAgentFile('/.well-known/mcp', request) } },
})
