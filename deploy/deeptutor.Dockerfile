FROM python:3.12-slim
WORKDIR /src
COPY requirements requirements
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca; fi; \
    pip install --no-cache-dir -r requirements/server.txt -r requirements/modules/calendar.txt -r requirements/modules/notebook.txt -r requirements/modules/knowledge.txt
# The pinned API imports the EPUB parser at startup, including in notebook-only deployments.
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca; fi; \
    pip install --no-cache-dir defusedxml==0.7.1 PyMuPDF==2.2 python-pptx==1.0.2
# DeepTutor uses headless Impress to preserve slide layout in the PDF preview.
RUN --mount=type=secret,id=build_ca \
    sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources && \
    if [ -f /run/secrets/build_ca ]; then cp /run/secrets/build_ca /tmp/build-ca.crt; else cp /etc/ssl/certs/ca-certificates.crt /tmp/build-ca.crt; fi && \
    chmod 644 /tmp/build-ca.crt && \
    apt-get -o Acquire::https::CaInfo=/tmp/build-ca.crt update && \
    apt-get -o Acquire::https::CaInfo=/tmp/build-ca.crt install -y --no-install-recommends libreoffice-impress fonts-noto-cjk && \
    rm -rf /var/lib/apt/lists/* /tmp/build-ca.crt
COPY --chown=10001:10001 . .
COPY --from=alan_deeptutor --chown=10001:10001 / /opt/alan-deeptutor
ENV PYTHONPATH=/src:/opt/alan-deeptutor
RUN useradd -m -u 10001 app && mkdir /runtime && chown app /runtime
USER app
WORKDIR /runtime
CMD ["python","-m","uvicorn","alan_runtime:app","--host","0.0.0.0","--port","8001"]
