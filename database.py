from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, declarative_base
from pgvector.psycopg2 import register_vector

DATABASE_URL = "postgresql+psycopg2://piudaadmin:vldnekdntmd1!@piuda-postgresql-vector-db.czwmu86ms4yl.us-east-1.rds.amazonaws.com:5432/postgres"

engine = create_engine(DATABASE_URL, echo=True)

@event.listens_for(engine, "connect")
def connect(dbapi_connection, connection_record):
    """
    Numpy 배열이 DB에 전달될 때 pgvector 타입으로
    올바르게 변환되도록 어댑터를 등록.
    """
    register_vector(dbapi_connection)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()
Base.metadata.create_all(bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def get_db_session_maker():
    return SessionLocal

BACKEND_DATABASE_URL = "postgresql+psycopg2://piudaadmin:vldnekdntmd1!@piuda-postgresql-dev.czwmu86ms4yl.us-east-1.rds.amazonaws.com:5432/postgres"
backend_engine = create_engine(BACKEND_DATABASE_URL, echo=True)
BackSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=backend_engine)
BackendBase = declarative_base()
def get_backend_db():
    db = BackSessionLocal()
    try:
        yield db
    finally:
        db.close()