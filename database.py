import os
from datetime import datetime

from dotenv import load_dotenv
from sqlalchemy import Column, Date, DateTime, Float, Integer, String, create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

load_dotenv()

DATABASE_URL = os.environ["DATABASE_URL"]

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


class CCIPrice(Base):
    __tablename__ = "cci_prices"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    date = Column(Date, unique=True, nullable=False, index=True)
    latest = Column(Float)
    dod = Column(Float)  # Day over Day
    wow = Column(Float)  # Week over Week
    mom = Column(Float)  # Month over Month
    yoy = Column(Float)  # Year over Year
    scraped_at = Column(DateTime, default=datetime.utcnow)


def init_db():
    Base.metadata.create_all(bind=engine)
