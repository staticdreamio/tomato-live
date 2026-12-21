FROM python:3.13-slim-bookworm AS application
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py *.sql ./
COPY web/ ./web/
USER 10001
CMD ["uvicorn","api:app","--host","0.0.0.0","--port","8765"]

FROM application AS preview
USER root
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-15 postgresql-contrib && \
    useradd --uid 10001 --create-home tomato
ENV PATH="/usr/lib/postgresql/15/bin:${PATH}"
USER tomato
CMD ["python","serve.py"]
