FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY crosswalk ./crosswalk
COPY data/oscal ./data/oscal

RUN pip install --no-cache-dir .

ENTRYPOINT ["crosswalk"]
CMD ["map", "-a", "soc2", "-b", "nist_csf", "-o", "/output"]
