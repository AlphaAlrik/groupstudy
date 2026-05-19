import os
import subprocess
import re
from datetime import timedelta
from typing import List
from pydantic_settings import BaseSettings
from dotenv import load_dotenv

load_dotenv()

def get_wifi_ipv4() -> str:
    """Detects the current Wi-Fi IPv4 address via ipconfig (Windows)."""
    try:
        result = subprocess.run(['ipconfig'], capture_output=True, text=True)
        output = result.stdout
        sections = re.split(r'\n(?=\S)', output)

        for section in sections:
            if 'Wireless LAN adapter Wi-Fi' in section:
                for line in section.split('\n'):
                    if 'IPv4 Address' in line:
                        ip = line.split(':')[-1].strip()
                        print(f"[Network] Detected Wi-Fi IP: {ip}")
                        return ip
    except Exception as e:
        print(f"[Network] Could not detect Wi-Fi IP: {e}")

    # Fallback IP if detection fails
    fallback = "127.0.0.1"
    print(f"[Network] Falling back to: {fallback}")
    return fallback


# Detect IP once at startup
_detected_ip = get_wifi_ipv4()
_api_port = os.getenv("API_PORT", "8001")
_dynamic_api_url = f"http://{_detected_ip}:{_api_port}"


class Settings(BaseSettings):
    # Database
    DB_HOST: str = os.getenv("DB_HOST", "localhost")
    DB_NAME: str = os.getenv("DB_NAME", "study_group_app")
    DB_USER: str = os.getenv("DB_USER", "root")
    DB_PASS: str = os.getenv("DB_PASS", "")
    
    # SQLite path (for development)
    SQLITE_PATH: str = os.getenv("SQLITE_PATH", "study_app.db")
    @property
    def UPLOAD_PATH(self) -> str:
        """Get upload path - different for local vs production"""
        if self.APP_ENV == "production":
            # Use absolute path on PythonAnywhere
            return "/home/alphalrik/study_app_uploads"
        return "uploads/"
    @property
    def DATABASE_URL(self) -> str:
        """Get database URL based on environment"""
        if self.APP_ENV == "production":
            # Use absolute path for SQLite on PythonAnywhere
            return "sqlite://///home/alphalrik/study_app.db"
        return f"sqlite:///{self.SQLITE_PATH}"
    
    # JWT Settings
    JWT_SECRET: str = os.getenv("JWT_SECRET", "your_jwt_secret_key_here_change_in_production")
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRY: timedelta = timedelta(days=7)

    # OTP Settings
    OTP_EXPIRY: int = 600  # 10 minutes in seconds
    OTP_LENGTH: int = 6

    # File Upload
    MAX_FILE_SIZE: int = 10 * 1024 * 1024  # 10MB
    UPLOAD_PATH: str = os.getenv("UPLOAD_PATH", "uploads/")

    # API — auto-detected from Wi-Fi, overridable via .env
    API_BASE_URL: str = os.getenv("API_BASE_URL", _dynamic_api_url)
    APP_ENV: str = os.getenv("APP_ENV", "development")

    # CORS
    CORS_ORIGINS: List[str] = ["*"]

    # Programs
    PROGRAMS: List[str] = [
        "Computer Science",
        "Information Technology",
        "Software Engineering",
        "Data Science",
        "Cybersecurity",
        "Business Information Systems",
        "Computer Engineering",
        "Other"
    ]
    UNIVERSITIES: List[str] = ["CUT", "HIT", "UZ", "NUST", "MSU", "AU"]

    # Study levels
    STUDY_LEVELS: List[str] = ["1.1", "1.2", "2.1", "2.2", "3.1", "3.2", "4.1", "4.2"]

    class Config:
        case_sensitive = True


settings = Settings()
print(f"[Config] APP_ENV: {settings.APP_ENV}")
print(f"[Config] API_BASE_URL set to: {settings.API_BASE_URL}")
print(f"[Config] DATABASE_URL: {settings.DATABASE_URL}")