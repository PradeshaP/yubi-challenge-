# Runtime has no third-party packages: it can execute with network disabled.
# The tag is exact; replace it with a verified digest when Docker is available locally.
FROM python:3.12.11-slim-bookworm

WORKDIR /app
COPY src /app/src
COPY policies /app/policies
COPY data /app/data
ENV PYTHONPATH=/app/src

ENTRYPOINT ["python", "-m", "voiceguard.cli"]
CMD ["audit", "--input", "/app/data/sample.jsonl", "--policies", "/app/policies/invariants.toml", "--output", "/tmp/voiceguard-results.jsonl"]
