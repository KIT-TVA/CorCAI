FROM maven:3.9.11-eclipse-temurin-21 AS builder
COPY . /home/app
WORKDIR /home/app
RUN mvn mn:dockerfile -Dpackaging=docker

FROM eclipse-temurin:21-jre
COPY requirements.txt /tmp/orchestrator-requirements.txt
RUN apt-get update && apt-get install -y --no-install-recommends python3-venv && rm -rf /var/lib/apt/lists/* \
    && python3 -m venv /opt/orchestrator && /opt/orchestrator/bin/pip install --no-cache-dir -r /tmp/orchestrator-requirements.txt
ENV PATH="/opt/orchestrator/bin:$PATH"
WORKDIR /home/app
COPY --from=builder /home/app/target/classes /home/app/classes
COPY --from=builder /home/app/target/dependency/* /home/app/libs/
EXPOSE 8080
ENTRYPOINT ["java", "-cp", "/home/app/libs/*:/home/app/classes/", "edu.kit.cbc.Application"]
