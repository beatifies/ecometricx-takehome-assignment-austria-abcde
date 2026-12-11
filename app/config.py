import os

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://meter:meter@localhost:5432/meter")
UTILITY_API_BASE_URL = os.getenv("UTILITY_API_BASE_URL", "http://localhost:8080")
