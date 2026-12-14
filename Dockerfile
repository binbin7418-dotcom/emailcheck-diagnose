FROM python:3.12-slim

LABEL io.modelcontextprotocol.server.name="io.github.binbin7418-dotcom/emailcheck-diagnose"
LABEL org.opencontainers.image.source="https://github.com/binbin7418-dotcom/emailcheck-diagnose"
LABEL org.opencontainers.image.description="Free email list health check MCP server for AI agents"
LABEL org.opencontainers.image.licenses="MIT"

WORKDIR /app
COPY . /app

# Pure standard library - nothing to install.
CMD ["python", "mcp_server.py"]
