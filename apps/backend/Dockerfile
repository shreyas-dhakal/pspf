FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends \
      curl ca-certificates git libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b \
    && rm -rf /var/lib/apt/lists/*

# Pinned scanner binaries (upstream install scripts, pinned versions).
ARG SYFT_VERSION=v1.57.2
ARG GRYPE_VERSION=v0.122.1
ARG TRIVY_VERSION=v0.76.2
RUN curl -sSfL https://raw.githubusercontent.com/anchore/syft/main/install.sh | sh -s -- -b /usr/local/bin ${SYFT_VERSION} \
 && curl -sSfL https://raw.githubusercontent.com/anchore/grype/main/install.sh | sh -s -- -b /usr/local/bin ${GRYPE_VERSION} \
 && curl -sSfL https://raw.githubusercontent.com/aquasecurity/trivy/main/contrib/install.sh | sh -s -- -b /usr/local/bin ${TRIVY_VERSION}

RUN useradd -m -u 10001 appuser && mkdir -p /data/storage /home/appuser/.cache && chown -R appuser /data /home/appuser
WORKDIR /srv/backend
COPY apps/backend/requirements.lock.txt ./
RUN pip install -r requirements.lock.txt
COPY apps/backend/ ./
RUN pip install --no-deps -e .
COPY knowledge/ /srv/knowledge/
ENV KNOWLEDGE_ROOT=/srv/knowledge
USER appuser
EXPOSE 8000
