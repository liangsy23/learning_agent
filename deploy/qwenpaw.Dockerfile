FROM python:3.12-slim
WORKDIR /src
COPY --chown=10001:10001 . .
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca; fi; \
    pip install --no-cache-dir . && useradd -m -u 10001 app && mkdir /runtime && chown app /runtime
COPY --from=foundation_plugin --chown=10001:10001 / /opt/foundation-probe
# Patch this dedicated image, including native tool worker subprocesses.
# The patch checks the pinned upstream source hash before changing anything.
RUN python /opt/foundation-probe/shell_cancellation.py
# QwenPaw uses Git for its per-turn checkpoints.
RUN --mount=type=secret,id=build_ca \
    sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources && \
    if [ -f /run/secrets/build_ca ]; then cp /run/secrets/build_ca /tmp/build-ca.crt; else cp /etc/ssl/certs/ca-certificates.crt /tmp/build-ca.crt; fi && \
    chmod 644 /tmp/build-ca.crt && \
    apt-get -o Acquire::https::CaInfo=/tmp/build-ca.crt update && \
    apt-get -o Acquire::https::CaInfo=/tmp/build-ca.crt install -y --no-install-recommends git && \
    rm -rf /var/lib/apt/lists/* /tmp/build-ca.crt
USER app
WORKDIR /runtime
CMD ["python","/opt/foundation-probe/learning_runtime.py","--host","0.0.0.0","--port","8088"]
