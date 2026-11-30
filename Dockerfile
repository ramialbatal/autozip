# The throwaway box the agent and the encoder run in. research.sh builds it.
# gcc compiles the C that a codec may carry in its own source.
FROM python:3.13.18-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends git nodejs npm ca-certificates gcc libc6-dev \
 && rm -rf /var/lib/apt/lists/* \
 && npm install -g @anthropic-ai/claude-code@2.1.332 \
 && useradd -m -d /home/research research

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

USER research
WORKDIR /home/research
