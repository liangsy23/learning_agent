FROM python:3.12-slim
WORKDIR /app
COPY ark-requirements.txt .
RUN pip install --no-cache-dir -r ark-requirements.txt
COPY ark_server.py .
RUN useradd -m -u 10001 app
USER app
EXPOSE 8000
CMD ["python","-m","uvicorn","ark_server:app","--host","0.0.0.0","--port","8000","--no-access-log"]
