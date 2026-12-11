FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY mock ./mock
EXPOSE 8080
# One worker: the fetch counter for corrections lives in memory.
CMD ["uvicorn", "mock.app:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1"]
