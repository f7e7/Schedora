FROM postgres:16
RUN apt-get update && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends age python3 \
    && rm -rf /var/lib/apt/lists/*
COPY recovery.py /opt/schedora/recovery.py
USER postgres
ENTRYPOINT ["python3", "/opt/schedora/recovery.py"]
