# Antioch engine image: Isaac Sim 6.0.1, matching antioch-sim 0.5.748 (same as Antioch's hackathon starter).
FROM antioch-engine/isaac-sim-6.0.1:0.5.748
ENV ANTIOCH_PROJECT_DIR=/workspace/project
WORKDIR /workspace/project
# The MCAP writer. If this line fails to build, delete it: the scenario falls back to JSON-lines telemetry,
# and `python -m antioch_alloy upload` converts it to MCAP after download.
RUN python -m pip install --no-cache-dir "mcap>=1.2,<2" || true
