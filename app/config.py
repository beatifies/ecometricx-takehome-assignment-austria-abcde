import os

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://meter:meter@localhost:5432/meter")
UTILITY_API_BASE_URL = os.getenv("UTILITY_API_BASE_URL", "http://localhost:8080")

HTTP_CONNECT_TIMEOUT = float(os.getenv("HTTP_CONNECT_TIMEOUT", "3"))
HTTP_READ_TIMEOUT = float(os.getenv("HTTP_READ_TIMEOUT", "10"))
MAX_ATTEMPTS = int(os.getenv("MAX_ATTEMPTS", "5"))
BACKOFF_BASE = float(os.getenv("BACKOFF_BASE", "0.5"))
BACKOFF_CAP = float(os.getenv("BACKOFF_CAP", "8"))
