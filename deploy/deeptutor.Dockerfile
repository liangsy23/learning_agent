FROM python:3.12-slim
WORKDIR /src
COPY requirements requirements
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca; fi; \
    pip install --no-cache-dir -r requirements/server.txt -r requirements/modules/calendar.txt -r requirements/modules/notebook.txt
# The pinned API imports the EPUB parser at startup, including in notebook-only deployments.
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca; fi; \
    pip install --no-cache-dir defusedxml==0.7.1
COPY --chown=10001:10001 . .
ENV PYTHONPATH=/src
RUN useradd -m -u 10001 app && mkdir /runtime && chown app /runtime
USER app
WORKDIR /runtime
CMD ["python","-m","uvicorn","deeptutor.api.main:app","--host","0.0.0.0","--port","8001"]
