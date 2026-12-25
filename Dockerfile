# The public demo: generated sample data only, one private copy per visitor.
FROM python:3.13-slim
WORKDIR /srv
COPY pyproject.toml README.md ./
COPY rifttessera ./rifttessera
COPY app ./app
COPY mcp_tools ./mcp_tools
RUN pip install --no-cache-dir -e . && useradd --create-home demo
USER demo
ENV RIFT_DATA=sample RIFT_PUBLIC=1 PORT=8080
EXPOSE 8080
# One worker only: visitors' drafts live in this process's memory.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
