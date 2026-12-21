FROM python:3.13-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py *.sql ./
USER 10001
CMD ["uvicorn","api:app","--host","0.0.0.0","--port","8765"]
