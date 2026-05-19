# database.py
from sqlalchemy import create_engine, text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session
from typing import Generator
import logging
from contextlib import contextmanager
import os

# Import NullPool to disable pooling
from sqlalchemy.pool import NullPool

from config import settings

logger = logging.getLogger(__name__)

# Configure engine based on database type
if "sqlite" in settings.DATABASE_URL:
    # For SQLite:
    # 1. Use NullPool to disable connection pooling entirely (fixes QueuePool error)
    # 2. Use check_same_thread=False to allow usage across threads (necessary for FastAPI)
    engine = create_engine(
        settings.DATABASE_URL,
        connect_args={"check_same_thread": False},
        poolclass=NullPool,  # This is the key fix! Disables connection pooling for SQLite
        echo=False,
    )
    logger.info("Using SQLite database for development (pooling disabled)")
else:
    # For MySQL/PostgreSQL
    engine = create_engine(
        settings.DATABASE_URL,
        pool_size=20,
        max_overflow=30,
        pool_recycle=3600,
        pool_pre_ping=True,
        pool_timeout=60,
        echo=False,
    )
    logger.info("Using MySQL/PostgreSQL database for production")

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db() -> Generator[Session, None, None]:
    """Dependency for FastAPI endpoints - automatically closes connection"""
    db = SessionLocal()
    try:
        yield db
    except Exception as e:
        db.rollback()
        logger.error(f"Database error: {e}")
        raise
    finally:
        db.close()  # CRITICAL: Always close connection

@contextmanager
def get_db_context():
    """Context manager for non-FastAPI functions (background tasks, etc.)"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Initialize database and seed data
def init_db():
    """Initialize database tables and seed initial data"""
    try:
        # Import all models here
        import models
        
        # Create tables
        Base.metadata.create_all(bind=engine)
        logger.info("Database tables created successfully")
        
        # Seed initial data (skip for SQLite if table doesn't exist)
        if settings.APP_ENV != "development":
            seed_class_rep_codes()
        else:
            logger.info("Skipping class rep codes seed for SQLite (development mode)")
        
    except Exception as e:
        logger.error(f"Error creating database tables: {e}")
        raise

# Seed class rep codes (only for MySQL)
def seed_class_rep_codes():
    """Insert default class rep codes if they don't exist (MySQL only)"""
    with get_db_context() as db:
        try:
            # Check if class_rep_codes table exists
            from sqlalchemy import inspect
            inspector = inspect(db.get_bind())
            
            if not inspector.has_table("class_rep_codes"):
                logger.info("Class rep codes table doesn't exist, skipping seed")
                return
            
            # Check if codes already exist
            result = db.execute(text("SELECT COUNT(*) FROM class_rep_codes")).scalar()
            
            if result == 0:
                logger.info("Seeding class rep codes...")
                
                # Insert default codes
                db.execute(
                    text("""
                        INSERT INTO class_rep_codes (code, program, used) VALUES 
                        ('CSREP2024', 'Computer Science', 0),
                        ('ITREP2024', 'Information Technology', 0),
                        ('SEREP2024', 'Software Engineering', 0),
                        ('DSREP2024', 'Data Science', 0),
                        ('CYREP2024', 'Cybersecurity', 0)
                    """)
                )
                db.commit()
                logger.info("✅ Class rep codes seeded successfully")
            else:
                logger.info("Class rep codes already exist, skipping seed")
                
        except Exception as e:
            logger.error(f"Error seeding class rep codes: {e}")
            db.rollback()