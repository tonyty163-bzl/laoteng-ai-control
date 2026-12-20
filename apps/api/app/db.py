import os

from sqlalchemy import create_engine

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://laoteng:local_dev_only@localhost:5432/laoteng",
)

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
