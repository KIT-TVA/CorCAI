FROM maven:3.9.11-eclipse-temurin-21
COPY requirements.txt /tmp/orchestrator-requirements.txt
RUN apt-get update && apt-get install -y --no-install-recommends python3-venv && rm -rf /var/lib/apt/lists/* \
    && python3 -m venv /opt/orchestrator && /opt/orchestrator/bin/pip install --no-cache-dir -r /tmp/orchestrator-requirements.txt
ENV PATH="/opt/orchestrator/bin:$PATH"
WORKDIR /app
COPY ./ /app/
ENTRYPOINT ["mvn", "mn:run"]
