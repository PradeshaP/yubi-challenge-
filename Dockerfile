# Runtime has no third-party packages: it can execute with network disabled.
# Verified Docker Hub OCI index digest for this exact tag (retrieved 2026-12-04 UTC).
FROM python:3.12.11-slim-bookworm@sha256:519591d6871b7bc437060736b9f7456b8731f1499a57e22e6c285135ae657bf7

WORKDIR /app
COPY src /app/src
COPY policies /app/policies
COPY data /app/data
ENV PYTHONPATH=/app/src

ENTRYPOINT ["python", "-m", "voiceguard.cli"]
CMD ["audit", "--input", "/app/data/sample.jsonl", "--policies", "/app/policies/invariants.toml", "--output", "/tmp/voiceguard-results.jsonl"]
