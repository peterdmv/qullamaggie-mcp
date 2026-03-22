FROM python:3.13-slim

# Install server dependencies
RUN pip install --no-cache-dir "mcp[cli]>=1.7.1"

# Copy source
WORKDIR /app
COPY server.py .
COPY knowledge/ knowledge/

ENV PYTHONPATH=/app

# MCP server config for your client:
#
# "mcpServers": {
#   "qullamaggie": {
#     "command": "docker",
#     "args": ["run", "--rm", "-i", "qullamaggie-mcp:latest"]
#   }
# }

CMD ["python", "server.py"]
