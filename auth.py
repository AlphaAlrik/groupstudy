
from sqlalchemy import func

from subscription_config import SubscriptionConfig
from datetime import datetime, timedelta
from typing import Optional, Dict, Any
from jose import JWTError, jwt
from passlib.context import CryptContext
from fastapi import HTTPException, status, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError
import secrets
import hashlib
import logging

from config import settings
from database import get_db
import models
import schemas

# Set up logging
logger = logging.getLogger(__name__)

# Password hashing
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Security
security = HTTPBearer()

class AuthHandler:
    @staticmethod
    def verify_password(plain_password: str, hashed_password: str) -> bool:
        """Verify a plain password against a hashed password"""
        return pwd_context.verify(plain_password, hashed_password)

    @staticmethod
    def get_password_hash(password: str) -> str:
        """Hash a password"""
        return pwd_context.hash(password)

    @staticmethod
    def create_access_token(data: Dict[str, Any], expires_delta: Optional[timedelta] = None) -> str:
        """Create a JWT token"""
        to_encode = data.copy()
        
        if expires_delta:
            expire = datetime.utcnow() + expires_delta
        else:
            expire = datetime.utcnow() + settings.JWT_EXPIRY
        
        to_encode.update({"exp": expire})
        encoded_jwt = jwt.encode(to_encode, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)
        
        return encoded_jwt

    @staticmethod
    def decode_token(token: str) -> Dict[str, Any]:
        """Decode and validate a JWT token"""
        try:
            payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
            return payload
        except JWTError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )

    @staticmethod
    def generate_otp() -> str:
        """Generate a random OTP"""
        return ''.join(secrets.choice('0123456789') for _ in range(settings.OTP_LENGTH))

    @staticmethod
    def hash_token(token: str) -> str:
        """Hash a token for storage"""
        return hashlib.sha256(token.encode()).hexdigest()

    @staticmethod
    def generate_reset_token() -> str:
        """Generate a password reset token"""
        return secrets.token_urlsafe(32)


# Dependency to get current user - ONLY ONE DEFINITION
async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
) -> models.User:
    """Get the current authenticated user"""
    token = credentials.credentials
    
    try:
        payload = AuthHandler.decode_token(token)
        user_id: int = payload.get("user_id")
        
        if user_id is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication credentials",
            )
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
        )
    
    try:
        user = db.query(models.User).filter(models.User.id == user_id).first()
    except SQLAlchemyError as e:
        logger.error(f"Database error in get_current_user: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database connection error. Please try again.",
        )
    
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )
    
    return user


# Dependency to get current user with class-rep role
async def get_current_class_rep(
    current_user: models.User = Depends(get_current_user)
) -> models.User:
    """Get the current authenticated user and verify they are a class rep"""
    if current_user.role != models.UserRole.CLASS_REP:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You don't have permission to access this resource. Class representative role required.",
        )
    
    return current_user


# Optional authentication (returns None if no token)
async def get_optional_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: Session = Depends(get_db)
) -> Optional[models.User]:
    """Get the current user if authenticated, otherwise return None"""
    if credentials is None:
        return None
    
    try:
        payload = AuthHandler.decode_token(credentials.credentials)
        user_id: int = payload.get("user_id")
        
        if user_id:
            user = db.query(models.User).filter(models.User.id == user_id).first()
            return user
    except Exception as e:
        logger.debug(f"Optional auth failed: {e}")
        pass
    
    return None

async def check_premium_feature(
    feature: str,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> models.User:
    """Check if user has access to a premium feature"""
    
    # Get effective tier (handles expiry)
    effective_tier = SubscriptionConfig.get_tier(current_user)
    
    # Update user's tier if it changed
    if current_user.subscription_tier != effective_tier:
        current_user.subscription_tier = effective_tier
        db.commit()
    
    has_access = SubscriptionConfig.has_access(current_user, feature)
    
    if not has_access:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "message": f"This feature requires Premium. Your current plan: {SubscriptionConfig.get_tier_display(effective_tier)}",
                "feature": feature,
                "current_tier": effective_tier,
                "required_tier": "premium",
                "can_upgrade": effective_tier != "premium"
            }
        )
    
    return current_user


async def check_group_creation_limit(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> models.User:
    """Check if user can create more groups"""
    
    effective_tier = SubscriptionConfig.get_tier(current_user)
    max_groups = SubscriptionConfig.get_limit(current_user, "group_create")
    
    created_count = db.query(func.count(models.Group.id)).filter(
        models.Group.created_by == current_user.id
    ).scalar() or 0
    
    if created_count >= max_groups:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "message": f"Free tier allows only {max_groups} group. Upgrade to Premium for unlimited groups!",
                "current_count": created_count,
                "max_allowed": max_groups,
                "upgrade_needed": True
            }
        )
    
    return current_user
