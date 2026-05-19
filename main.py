from enum import Enum

from fastapi import FastAPI, Depends, HTTPException, status, UploadFile, File, Form,Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func
from sqlalchemy.orm import Session
from typing import Optional, List
from datetime import datetime, timedelta
import os
import shutil
import json
from pathlib import Path
from sqlalchemy import func, and_, or_, distinct, case
from database import get_db, init_db, engine
import models
import schemas
from auth import AuthHandler, get_current_user, get_current_class_rep, get_optional_user
from crud import (
    DocumentCRUD, UserCRUD, OTPCRUD, PasswordResetCRUD,
    GroupCRUD, MessageCRUD, DirectMessageCRUD, TypingIndicatorCRUD,
    TaskCRUD, EventCRUD, InviteCRUD, NotificationCRUD, ActivityCRUD
)
from email_service import EmailService
from file_service import FileService
from config import settings
from subscription_config import SubscriptionConfig

# Create upload directories
UPLOAD_DIR = Path(settings.UPLOAD_PATH)
UPLOAD_DIR.mkdir(exist_ok=True)
(UPLOAD_DIR / "profiles").mkdir(exist_ok=True) 
(UPLOAD_DIR / "documents").mkdir(exist_ok=True)
(UPLOAD_DIR / "profiles").mkdir(exist_ok=True)
(UPLOAD_DIR / "voice").mkdir(exist_ok=True)

# Initialize database
init_db()

# Create FastAPI app
app = FastAPI(
    title="Study Group App API",
    description="REST API for the Collaborative Mobile Study Group Application",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc"
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static files for uploads
app.mount("/uploads", StaticFiles(directory=settings.UPLOAD_PATH), name="uploads")

# Root endpoint - API Documentation
@app.get("/", response_model=schemas.SuccessResponse)
async def root():
    """API Root - Returns API information"""
    return schemas.SuccessResponse(
        message="Study Group App API",
        data={
            "name": "Study Group App API",
            "version": "1.0.0",
            "docs": "/api/docs",
            "redoc": "/api/redoc",
            "endpoints": {
                "Authentication": "/api/auth/*",
                "Groups": "/api/groups/*",
                "Chat": "/api/chat/*",
                "Tasks": "/api/tasks/*",
                "Calendar": "/api/calendar/*",
                "Invites": "/api/invites/*",
                "Profile": "/api/profile/*",
                "AI": "/api/ai/*"
            }
        }
    )

# ==================== Auth Routes ====================
# Add this helper function after imports
def get_day_of_week_column(date_column):
    """Return appropriate day-of-week function for current database"""
    from sqlalchemy import func
    if settings.APP_ENV == "development":
        # SQLite: strftime('%w', date) returns 0-6 (0=Sunday)
        return func.strftime('%w', date_column)
    else:
        # MySQL: DAYOFWEEK returns 1=Sunday, 7=Saturday
        return func.DAYOFWEEK(date_column)
    
# Add this middleware to ensure connections are always closed
@app.middleware("http")
async def close_db_connections(request: Request, call_next):
    response = await call_next(request)
    # Force garbage collection if needed
    return response
  
@app.post("/api/auth/send-otp", response_model=schemas.SuccessResponse)
async def send_otp(request: schemas.SendOTPRequest, db: Session = Depends(get_db)):
    """Send OTP for email verification"""
    # Check if email already exists
    user = UserCRUD.get_user_by_email(db, request.email)
    if user and user.email_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already verified"
        )
    
    # Generate OTP
    otp = AuthHandler.generate_otp()
    expires_at = datetime.utcnow() + timedelta(seconds=settings.OTP_EXPIRY)
    
    # Invalidate old OTPs
    OTPCRUD.invalidate_old_otps(db, request.email)
    
    # Save OTP
    OTPCRUD.create_otp(db, request.email, otp, expires_at)
    
    # Send email
    try:
        await EmailService.send_otp_email(request.email, otp)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to send OTP email: {str(e)}"
        )
    
    return schemas.SuccessResponse(
        message="OTP sent successfully",
        data={"expires_in": settings.OTP_EXPIRY}
    )
@app.post("/api/auth/verify-otp", response_model=schemas.SuccessResponse)
async def verify_otp(request: schemas.VerifyOTPRequest, db: Session = Depends(get_db)):
    """Verify OTP code before registration"""
    print(f"🔍 Verifying OTP for email: {request.email}, otp: {request.otp}")
    
    current_time = datetime.utcnow()
    print(f"🕐 Current UTC time: {current_time}")
    
    # Debug: Show all OTP records for this email
    all_records = db.query(models.OTPVerification).filter(
        models.OTPVerification.email == request.email
    ).all()
    
    print(f"📋 Found {len(all_records)} OTP records for {request.email}")
    for record in all_records:
        print(f"   - OTP: {record.otp}, verified: {record.verified}, expires: {record.expires_at}")
    
    # Find valid OTP
    otp_record = db.query(models.OTPVerification).filter(
        models.OTPVerification.email == request.email,
        models.OTPVerification.otp == request.otp
    ).first()
    
    if not otp_record:
        print(f"❌ No OTP record found with matching OTP")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid OTP. Please check and try again."
        )
    
    # Check if expired
    if otp_record.expires_at <= current_time:
        print(f"❌ OTP expired at {otp_record.expires_at}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTP has expired. Please request a new one."
        )
    
    # Check if already verified
    if otp_record.verified:
        print(f"⚠️ OTP already verified")
        return schemas.SuccessResponse(
            message="OTP already verified. You can complete registration.",
            data={
                "email": request.email,
                "verified": True
            }
        )
    
    # Mark OTP as verified
    otp_record.verified = True
    db.commit()
    
    print(f"✅ OTP verified for {request.email}")
    
    return schemas.SuccessResponse(
        message="OTP verified successfully. You can now complete registration.",
        data={
            "email": request.email,
            "verified": True,
            "expires_in": settings.OTP_EXPIRY
        }
    )

@app.post("/api/auth/verify-and-update", response_model=schemas.SuccessResponse)
async def verify_and_update_user(
    request: schemas.VerifyOTPRequest, 
    db: Session = Depends(get_db)
):
    """Verify OTP and directly update user's email_verified field"""
    print(f"🔍 Direct verification for email: {request.email}, otp: {request.otp}")
    
    # First, let's check all OTP records for this email (for debugging)
    all_records = db.query(models.OTPVerification).filter(
        models.OTPVerification.email == request.email
    ).all()
    
    print(f"📋 Found {len(all_records)} OTP records for {request.email}")
    for record in all_records:
        print(f"   - OTP: {record.otp}, verified: {record.verified}, expires: {record.expires_at}, created: {record.created_at}")
    
    # Check current UTC time
    current_time = datetime.utcnow()
    print(f"🕐 Current UTC time: {current_time}")
    
    # Find the OTP record with more lenient conditions for debugging
    otp_record = db.query(models.OTPVerification).filter(
        models.OTPVerification.email == request.email,
        models.OTPVerification.otp == request.otp
    ).first()
    
    if not otp_record:
        print(f"❌ No OTP record found with matching OTP")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid OTP. Please check and try again."
        )
    
    print(f"📌 Found OTP record: expires_at={otp_record.expires_at}, verified={otp_record.verified}")
    
    # Check if expired
    if otp_record.expires_at <= current_time:
        print(f"❌ OTP expired at {otp_record.expires_at}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTP has expired. Please request a new one."
        )
    
    # Check if already verified
    if otp_record.verified:
        print(f"⚠️ OTP already verified")
        # Still allow proceeding if already verified
        user = db.query(models.User).filter(models.User.email == request.email).first()
        if user:
            return schemas.SuccessResponse(
                message="Email already verified",
                data={
                    "email": user.email,
                    "email_verified": user.email_verified,
                    "user_id": user.id
                }
            )
        else:
            return schemas.SuccessResponse(
                message="OTP already verified. You can complete registration.",
                data={
                    "email": request.email,
                    "verified": True
                }
            )
    
    # Mark OTP as verified
    otp_record.verified = True
    print(f"✅ Marked OTP as verified")
    
    # Find and update the user if they exist
    user = db.query(models.User).filter(models.User.email == request.email).first()
    
    if user:
        # Update email_verified to True
        user.email_verified = True
        db.commit()
        db.refresh(user)
        print(f"✅ User {user.email} email_verified set to {user.email_verified}")
        
        return schemas.SuccessResponse(
            message="Email verified successfully",
            data={
                "email": user.email,
                "email_verified": user.email_verified,
                "user_id": user.id
            }
        )
    else:
        # If user doesn't exist yet, just return success for OTP verification
        db.commit()
        print(f"✅ OTP verified. User will be created during registration.")
        return schemas.SuccessResponse(
            message="OTP verified successfully. User will be created during registration.",
            data={"email": request.email, "verified": True}
        )
# main.py - Key changes

# Remove these imports
# from auth import get_current_class_rep

# Update group creation endpoint - ANYONE can create
# main.py - Fixed create_group endpoint
# In main.py - Update the create_group endpoint

@app.post("/api/groups/create", response_model=schemas.SuccessResponse)
async def create_group(
    group_data: schemas.GroupCreate,
    current_user: models.User = Depends(get_current_user),  # Any authenticated user
    db: Session = Depends(get_db)
):
    """Create group (Any authenticated user)"""
    print(f"🔍 Creating group: {group_data.name}, user: {current_user.id}")
    print(f"   University Restricted: {group_data.university_restricted}")
    print(f"   Level Restricted: {group_data.level_restricted}")
    print(f"   Program Restricted: {group_data.program_restricted}")
    print(f"   Cross School Visible: {group_data.cross_school_visible}")
    
    # CRITICAL: Set default allowed values for unrestricted groups
    # When restrictions are False, allowed lists should be empty or None
    
    # If university is NOT restricted, clear allowed_universities
    if not group_data.university_restricted:
        group_data.allowed_universities = None
    
    # If level is NOT restricted, clear allowed_levels
    if not group_data.level_restricted:
        group_data.allowed_levels = None
    
    # If program is NOT restricted, clear allowed_programs
    if not group_data.program_restricted:
        group_data.allowed_programs = None
    
    # Only set defaults if restrictions are enabled but no values provided
    if group_data.university_restricted and not group_data.allowed_universities:
        if current_user.university:
            group_data.allowed_universities = [current_user.university.value if hasattr(current_user.university, 'value') else str(current_user.university)]
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="University restriction enabled but no universities selected and creator has no university set"
            )
    
    if group_data.level_restricted and not group_data.allowed_levels:
        if current_user.level:
            group_data.allowed_levels = [current_user.level.value if hasattr(current_user.level, 'value') else str(current_user.level)]
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Level restriction enabled but no levels selected and creator has no level set"
            )
    
    if group_data.program_restricted and not group_data.allowed_programs:
        group_data.allowed_programs = [current_user.program]
    
    # Create group
    try:
        group = GroupCRUD.create_group(db, group_data, current_user.id)
    except Exception as e:
        print(f"❌ Error creating group: {e}")
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create group: {str(e)}"
        )
    
    # Create activity
    ActivityCRUD.create_activity(
        db, current_user.id, "group_join",
        f"Created group: {group.name}",
        group.id, "group"
    )
    
    # Get group with details - FIX THE QUERY
    result = db.query(
        models.Group,
        models.User.name.label("creator_name"),
        models.User.role.label("creator_role"),
        func.count(distinct(models.GroupMember.id)).label("member_count")
    ).join(
        models.User, models.Group.created_by == models.User.id
    ).outerjoin(
        models.GroupMember, models.Group.id == models.GroupMember.group_id
    ).filter(
        models.Group.id == group.id
    ).group_by(models.Group.id, models.User.name, models.User.role).first()
    
    if not result:
        group_dict = {
            "id": group.id,
            "name": group.name,
            "description": group.description,
            "program": group.program,
            "created_by": group.created_by,
            "creator_name": current_user.name,
            "creator_role": "Group Rep",
            "status": group.status.value if hasattr(group.status, 'value') else str(group.status),
            "university_restricted": group.university_restricted if group.university_restricted is not None else False,
            "level_restricted": group.level_restricted if group.level_restricted is not None else False,
            "program_restricted": getattr(group, 'program_restricted', False) or False,
            "cross_school_visible": getattr(group, 'cross_school_visible', False) or False,
            "allowed_universities": group.allowed_universities,
            "allowed_levels": group.allowed_levels,
            "allowed_programs": getattr(group, 'allowed_programs', None),
            "member_count": 1,
            "created_at": group.created_at.isoformat() if group.created_at else None,
            "updated_at": group.updated_at.isoformat() if group.updated_at else None
        }
    else:
        group_obj, creator_name, creator_role, member_count = result
        
        group_dict = {
            "id": group_obj.id,
            "name": group_obj.name,
            "description": group_obj.description,
            "program": group_obj.program,
            "created_by": group_obj.created_by,
            "creator_name": creator_name,
            "creator_role": "Group Rep",
            "status": group_obj.status.value if hasattr(group_obj.status, 'value') else str(group_obj.status),
            "university_restricted": group_obj.university_restricted if group_obj.university_restricted is not None else False,
            "level_restricted": group_obj.level_restricted if group_obj.level_restricted is not None else False,
            "program_restricted": getattr(group_obj, 'program_restricted', False) or False,
            "cross_school_visible": getattr(group_obj, 'cross_school_visible', False) or False,
            "allowed_universities": group_obj.allowed_universities,
            "allowed_levels": group_obj.allowed_levels,
            "allowed_programs": getattr(group_obj, 'allowed_programs', None),
            "member_count": member_count or 1,
            "created_at": group_obj.created_at.isoformat() if group_obj.created_at else None,
            "updated_at": group_obj.updated_at.isoformat() if group_obj.updated_at else None
        }
    
    return schemas.SuccessResponse(
        message="Group created successfully",
        data=group_dict,
        status_code=status.HTTP_201_CREATED
    )
# Update available_groups to pass user object
@app.get("/api/groups/available", response_model=schemas.SuccessResponse)
async def available_groups(
    search: str = "",
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get available groups filtered by user's school/level"""
    groups = GroupCRUD.get_available_groups(db, current_user, search)
    
    result = []
    for item in groups:
        group_obj = item[0]
        creator_name = item[1]
        creator_role = item[2]
        member_count = item[3] or 0
        message_count = item[4] or 0
        
        can_join, _, _ = GroupCRUD.can_user_join_group(db, group_obj.id, current_user)
        
        # Determine creator's display role (they are the "Group Rep")
        creator_display_role = "Group Rep" if group_obj.created_by == current_user.id else "Member"
        
        group_dict = {
            "id": group_obj.id,
            "name": group_obj.name,
            "description": group_obj.description,
            "program": group_obj.program,
            "created_by": group_obj.created_by,
            "creator_name": creator_name,
            "creator_role": creator_display_role,
            "status": group_obj.status.value if hasattr(group_obj.status, 'value') else group_obj.status,
            "university_restricted": group_obj.university_restricted or True,
            "level_restricted": group_obj.level_restricted or True,
            "program_restricted": group_obj.program_restricted or False,
            "cross_school_visible": group_obj.cross_school_visible or False,
            "allowed_universities": group_obj.allowed_universities,
            "allowed_levels": group_obj.allowed_levels,
            "allowed_programs": group_obj.allowed_programs,
            "member_count": member_count,
            "message_count": message_count,
            "can_join": can_join,
            "created_at": group_obj.created_at.isoformat() if group_obj.created_at else None,
            "updated_at": group_obj.updated_at.isoformat() if group_obj.updated_at else None
        }
        result.append(group_dict)
    
    return schemas.SuccessResponse(
        message="Available groups retrieved successfully",
        data={"groups": result, "total": len(result)}
    )

# Remove all @app.get("/api/chat/get-reps") endpoint
# main.py - Fix get_class_reps endpoint (return empty array)

@app.get("/api/chat/get-class-reps", response_model=schemas.SuccessResponse)
async def get_class_reps(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get all users (formerly class representatives) - now returns all users for backward compatibility"""
    print(f"🔍 Getting all users for chat (class-reps endpoint - deprecated)")
    
    # Return empty array since we no longer have class reps
    # Or return all users if you want to maintain functionality
    
    return schemas.SuccessResponse(
        message="Class representatives retrieved successfully",
        data={"class_reps": [], "total": 0}
    )

# main.py - Add better error handling and logging

@app.post("/api/auth/register", response_model=schemas.SuccessResponse)
async def register(user_data: schemas.UserCreate, db: Session = Depends(get_db)):
    """Register new user"""
    print(f"🔍 Registration attempt for: {user_data.email}")
    print(f"📦 Received data: university={user_data.university}, level={user_data.level}")
    
    # Check if user exists
    if UserCRUD.get_user_by_reg_number(db, user_data.reg_number):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User with this registration number already exists"
        )
    
    if UserCRUD.get_user_by_email(db, user_data.email):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User with this email already exists"
        )
    
    # Check if email is verified via OTP
    otp_verified = db.query(models.OTPVerification).filter(
        models.OTPVerification.email == user_data.email,
        models.OTPVerification.verified == True
    ).first()
    
    # In development, auto-verify if no OTP record
    if settings.APP_ENV == "development" and not otp_verified:
        print(f"⚠️ Development mode: Auto-verifying email {user_data.email}")
        email_verified = True
    else:
        email_verified = otp_verified is not None
    
    if not email_verified and settings.APP_ENV != "development":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email not verified. Please verify your email first."
        )
    
    try:
        # Create user
        user = UserCRUD.create_user(db, user_data)

        # ========== NEW: Start trial for new users ==========
        SubscriptionConfig.start_trial(user)
        # ===================================================
        
        # If OTP was verified, ensure email_verified is True
        if email_verified:
            user.email_verified = True
            db.commit()
        
        # Create activity
        ActivityCRUD.create_activity(
            db, user.id, "group_join",
            "Joined the Study Group App"
        )
        
        # Generate token
        token = AuthHandler.create_access_token({
            "user_id": user.id,
            "role": user.role.value,
            "name": user.name,
            "email": user.email,
            "program": user.program
        })
        
        # Build response manually to avoid validation issues
        user_dict = {
            "id": user.id,
            "reg_number": user.reg_number,
            "name": user.name,
            "email": user.email,
            "email_verified": user.email_verified,
            "role": user.role.value if user.role else "student",
            "program": user.program,
            "university": user.university.value if user.university else None,
            "level": user.level.value if user.level else None,
            "bio": user.bio,
            "profile_pic": user.profile_pic,
            "theme": user.theme or "light",
            "notification_enabled": user.notification_enabled if user.notification_enabled is not None else True,
            "created_at": user.created_at.isoformat() if user.created_at else None,
            "updated_at": user.updated_at.isoformat() if user.updated_at else None,
            "last_login": user.last_login.isoformat() if user.last_login else None,
        }
        
        return schemas.SuccessResponse(
            message="Registration successful",
            data={
                "token": token,
                "user": user_dict
            },
            status_code=status.HTTP_201_CREATED
        )
        
    except Exception as e:
        print(f"❌ Registration error: {e}")
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create user: {str(e)}"
        )
    
@app.post("/api/auth/login", response_model=schemas.SuccessResponse)
async def login(login_data: schemas.UserLogin, db: Session = Depends(get_db)):
    """User login"""
    user = UserCRUD.get_user_by_reg_number(db, login_data.reg_number)
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid registration number or password"
        )
    
    if not AuthHandler.verify_password(login_data.password, user.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid registration number or password"
        )
    
    if not user.email_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email not verified. Please verify your email first."
        )
    
    UserCRUD.update_last_login(db, user.id)
    
    token = AuthHandler.create_access_token({
        "user_id": user.id,
        "role": user.role.value if user.role else "student",
        "name": user.name,
        "email": user.email,
        "program": user.program
    })
    
    # Convert user to dict with proper enum handling
    user_dict = {
        "id": user.id,
        "reg_number": user.reg_number,
        "name": user.name,
        "email": user.email,
        "email_verified": user.email_verified,
        "role": user.role.value if user.role else "student",
        "program": user.program,
        "university": user.university.value if user.university else None,
        "level": user.level.value if user.level else None,  # Handle NULL properly
        "bio": user.bio,
        "profile_pic": user.profile_pic,
        "theme": user.theme or "light",
        "notification_enabled": user.notification_enabled if user.notification_enabled is not None else True,
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "updated_at": user.updated_at.isoformat() if user.updated_at else None,
        "last_login": user.last_login.isoformat() if user.last_login else None,
        "subscription_tier": user.subscription_tier or "trial",
        "trial_ends_at": user.trial_ends_at.isoformat() if user.trial_ends_at else None,
        "subscription_expires_at": user.subscription_expires_at.isoformat() if user.subscription_expires_at else None,
    }
    
    return schemas.SuccessResponse(
        message="Login successful",
        data={
            "token": token,
            "user": user_dict
        }
    )

@app.get("/api/auth/me", response_model=schemas.SuccessResponse)
async def get_current_user_info(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get current authenticated user info"""
    # Get user statistics
    group_count = db.query(func.count(models.GroupMember.id)).filter(
        models.GroupMember.user_id == current_user.id
    ).scalar()
    
    message_count = db.query(func.count(models.Message.id)).filter(
        models.Message.user_id == current_user.id
    ).scalar()
    
    completed_tasks = db.query(func.count(models.Task.id)).filter(
        models.Task.group_id.in_(
            db.query(models.GroupMember.group_id).filter(models.GroupMember.user_id == current_user.id)
        ),
        models.Task.status == models.TaskStatus.COMPLETED
    ).scalar()
    
    user_data = schemas.UserResponse.model_validate(current_user)
    user_data_dict = user_data.model_dump()
    user_data_dict["statistics"] = {
        "groups_joined": group_count or 0,
        "messages_sent": message_count or 0,
        "tasks_completed": completed_tasks or 0
    }
    
    return schemas.SuccessResponse(
        message="User retrieved successfully",
        data=user_data_dict
    )

@app.post("/api/auth/forgot-password", response_model=schemas.SuccessResponse)
async def forgot_password(request: schemas.ForgotPasswordRequest, db: Session = Depends(get_db)):
    """Forgot password - verify identity"""
    # Find user
    user = db.query(models.User).filter(
        models.User.reg_number == request.reg_number,
        models.User.email == request.email
    ).first()
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No account found with this registration number and email combination"
        )
    
    # If user is class-rep, verify class rep code
    if user.role == models.UserRole.CLASS_REP:
        if not request.class_rep_code:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "message": "Class representative code is required for verification",
                    "requires_class_rep_code": True
                }
            )
        
        # Verify the class rep code was used by this user
        code_record = db.query(models.ClassRepCode).filter(
            models.ClassRepCode.code == request.class_rep_code,
            models.ClassRepCode.used_by == user.id
        ).first()
        
        if not code_record:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid class representative code"
            )
    
    # Generate reset token
    reset_token = AuthHandler.generate_reset_token()
    token_hash = AuthHandler.hash_token(reset_token)
    expires_at = datetime.utcnow() + timedelta(minutes=15)
    
    # Store reset token
    PasswordResetCRUD.create_reset_token(db, user.id, token_hash, expires_at)
    
    return schemas.SuccessResponse(
        message="Identity verified successfully",
        data={
            "reset_token": reset_token,
            "user_name": user.name,
            "expires_in_minutes": 15
        }
    )

@app.post("/api/auth/reset-password", response_model=schemas.SuccessResponse)
async def reset_password(request: schemas.ResetPasswordRequest, db: Session = Depends(get_db)):
    """Reset password"""
    token_hash = AuthHandler.hash_token(request.reset_token)
    
    # Find valid token
    reset_record = PasswordResetCRUD.get_valid_token(db, token_hash)
    
    if not reset_record:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset token. Please request a new password reset."
        )
    
    # Update password
    UserCRUD.update_password(db, reset_record.user_id, request.new_password)
    
    # Delete used token
    PasswordResetCRUD.delete_user_tokens(db, reset_record.user_id)
    
    # Log activity (use group_join as fallback if password_reset not in enum)
    try:
        ActivityCRUD.create_activity(
            db, reset_record.user_id, "group_join",
            "Password was reset successfully"
        )
    except:
        # Ignore activity logging errors
        pass
    
    return schemas.SuccessResponse(
        message="Password reset successfully. You can now log in with your new password.",
        data={"user_name": reset_record.user.name}
    )

# ==================== Groups Routes ====================# main.py - Update create_group endpoint
@app.get("/api/groups/list", response_model=schemas.SuccessResponse)
async def list_groups(
    status: str = "all",
    search: str = "",
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get user's groups with unread message counts"""
    print(f"🔍 Listing groups for user: {current_user.id}, status: {status}, search: {search}")
    
    groups = GroupCRUD.get_user_groups(db, current_user.id, status, search)
    
    result = []
    for item in groups:
        group_obj = item[0]
        creator_name = item[1]
        creator_role = item[2]
        member_count = item[3] or 0
        message_count = item[4] or 0
        pending_tasks = item[5] or 0
        
        # Get the user's last read message ID for this group
        read_status = db.query(models.GroupReadStatus).filter(
            models.GroupReadStatus.group_id == group_obj.id,
            models.GroupReadStatus.user_id == current_user.id
        ).first()
        
        last_read_id = read_status.last_read_message_id if read_status else 0
        
        # Count unread messages (messages with ID > last_read_id, not sent by current user)
        unread_count = db.query(func.count(models.Message.id)).filter(
            models.Message.group_id == group_obj.id,
            models.Message.user_id != current_user.id,
            models.Message.id > last_read_id
        ).scalar() or 0
        
        group_dict = {
            "id": group_obj.id,
            "name": group_obj.name,
            "description": group_obj.description,
            "program": group_obj.program,
            "created_by": group_obj.created_by,
            "creator_name": creator_name,
            "creator_role": creator_role.value if hasattr(creator_role, 'value') else creator_role,
            "status": group_obj.status.value if hasattr(group_obj.status, 'value') else group_obj.status,
            "university_restricted": group_obj.university_restricted or False,
            "level_restricted": group_obj.level_restricted or False,
            "allowed_universities": group_obj.allowed_universities,
            "allowed_levels": group_obj.allowed_levels,
            "member_count": member_count,
            "message_count": message_count,
            "pending_tasks": pending_tasks,
            "unread_count": unread_count,
            "created_at": group_obj.created_at.isoformat() if group_obj.created_at else None,
            "updated_at": group_obj.updated_at.isoformat() if group_obj.updated_at else None
        }
        result.append(group_dict)
    
    return schemas.SuccessResponse(
        message="Groups retrieved successfully",
        data={"groups": result, "total": len(result)}
    )

# main.py - Update available_groups endpoint
@app.get("/api/groups/details", response_model=schemas.SuccessResponse)
async def group_details(
    id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get group details"""
    print(f"🔍 Getting group details for id: {id}, user: {current_user.id}")

    
    # Check if user is a member
    is_member = db.query(models.GroupMember).filter(
        models.GroupMember.group_id == id,
        models.GroupMember.user_id == current_user.id
    ).first()
    
    if not is_member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this group"
        )
    
    group = db.query(models.Group).filter(models.Group.id == id).first()
    
    if not group:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Group not found"
        )
    
    # Get members - FIXED: Use proper aliasing
    members = db.query(
        models.User.id,
        models.User.name,
        models.User.email,
        models.User.role,
        models.User.program,
        models.User.profile_pic,
        models.GroupMember.joined_at
    ).join(
        models.GroupMember, models.User.id == models.GroupMember.user_id
    ).filter(
        models.GroupMember.group_id == id
    ).order_by(models.GroupMember.joined_at).all()
    
    print(f"📊 Found {len(members)} members in group {group.name}")
    
    members_list = []
    for m in members:
        # Convert role to string if it's an enum
        role_value = m.role.value if hasattr(m.role, 'value') else m.role
        
        members_list.append({
            "id": m.id,
            "name": m.name,
            "email": m.email,
            "role": role_value,
            "program": m.program,
            "profile_pic": m.profile_pic,
            "joined_at": m.joined_at.isoformat() if m.joined_at else None
        })
    print(f"📊 Members list: {members_list}")
    print(f"📊 Members count: {len(members_list)}")
    # Get recent messages
    recent_messages = db.query(
        models.Message
    ).filter(
        models.Message.group_id == id
    ).order_by(models.Message.created_at.desc()).limit(10).all()
    
    recent_messages_list = []
    for msg in recent_messages:
        # Get sender name and pic
        sender = db.query(models.User).filter(models.User.id == msg.user_id).first()
        sender_name = sender.name if sender else "Unknown"
        sender_pic = sender.profile_pic if sender else None
        
        recent_messages_list.append({
            "id": msg.id,
            "user_id": msg.user_id,
            "content": msg.content[:100] + "..." if len(msg.content) > 100 else msg.content,
            "created_at": msg.created_at.isoformat() if msg.created_at else None,
            "sender_name": sender_name,
            "sender_pic": sender_pic
        })
    
    # Get pending tasks
    pending_tasks = db.query(
        models.Task,
        models.User.name.label("created_by_name")
    ).join(
        models.User, models.Task.created_by == models.User.id
    ).filter(
        models.Task.group_id == id,
        models.Task.status != models.TaskStatus.COMPLETED
    ).order_by(models.Task.due_date).limit(5).all()
    
    pending_tasks_list = []
    for task, created_by_name in pending_tasks:
        # Convert enums to strings
        task_type_value = task.task_type.value if hasattr(task.task_type, 'value') else task.task_type
        priority_value = task.priority.value if hasattr(task.priority, 'value') else task.priority
        status_value = task.status.value if hasattr(task.status, 'value') else task.status
        
        pending_tasks_list.append({
            "id": task.id,
            "title": task.title,
            "description": task.description,
            "due_date": task.due_date.isoformat() if task.due_date else None,
            "task_type": task_type_value,
            "priority": priority_value,
            "status": status_value,
            "created_by_name": created_by_name
        })
    
    # Get statistics
    total_messages = db.query(func.count(models.Message.id)).filter(
        models.Message.group_id == id
    ).scalar() or 0
    
    total_tasks = db.query(func.count(models.Task.id)).filter(
        models.Task.group_id == id
    ).scalar() or 0
    
    completed_tasks = db.query(func.count(models.Task.id)).filter(
        models.Task.group_id == id,
        models.Task.status == models.TaskStatus.COMPLETED
    ).scalar() or 0
    
    # Get creator info
    creator = db.query(models.User).filter(models.User.id == group.created_by).first()
    creator_name = creator.name if creator else "Unknown"
    creator_role = creator.role.value if creator and hasattr(creator.role, 'value') else (creator.role if creator else "Unknown")
    
    # Convert group status to string
    group_status = group.status.value if hasattr(group.status, 'value') else group.status
    
    result = {
        "id": group.id,
        "name": group.name,
        "description": group.description,
        "program": group.program,
        "created_by": group.created_by,
        "creator_name": creator_name,
        "creator_role": creator_role,
        "status": group_status,
        "created_at": group.created_at.isoformat() if group.created_at else None,
        "updated_at": group.updated_at.isoformat() if group.updated_at else None,
        "members": members_list,
        "recent_messages": recent_messages_list,
        "pending_tasks": pending_tasks_list,
        "statistics": {
            "total_messages": total_messages,
            "total_tasks": total_tasks,
            "completed_tasks": completed_tasks
        }
    }
    
    print(f"✅ Returning group details with {len(members_list)} members")
    
    return schemas.SuccessResponse(
        message="Group details retrieved successfully",
        data=result
    )

@app.post("/api/chat/mark-group-read", response_model=schemas.SuccessResponse)
async def mark_group_messages_read(
    request: Request,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Mark all messages up to a certain ID as read for the current user in a group"""
    
    # Parse body
    try:
        body = await request.json()
        group_id = body.get('group_id')
        last_read_message_id = body.get('last_read_message_id')
    except:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid request body"
        )
    
    if not group_id or not last_read_message_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="group_id and last_read_message_id are required"
        )
    
    # Check if user is a member of the group
    is_member = db.query(models.GroupMember).filter(
        models.GroupMember.group_id == group_id,
        models.GroupMember.user_id == current_user.id
    ).first()
    
    if not is_member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this group"
        )
    
    # Update or create read status
    read_status = db.query(models.GroupReadStatus).filter(
        models.GroupReadStatus.group_id == group_id,
        models.GroupReadStatus.user_id == current_user.id
    ).first()
    
    if read_status:
        # Only update if the new message ID is greater (user has seen newer messages)
        if last_read_message_id > read_status.last_read_message_id:
            read_status.last_read_message_id = last_read_message_id
            read_status.last_read_at = datetime.utcnow()
            print(f"✅ Updated read status for user {current_user.id} in group {group_id} to message {last_read_message_id}")
    else:
        read_status = models.GroupReadStatus(
            group_id=group_id,
            user_id=current_user.id,
            last_read_message_id=last_read_message_id
        )
        db.add(read_status)
        print(f"✅ Created read status for user {current_user.id} in group {group_id} with message {last_read_message_id}")
    
    db.commit()
    
    return schemas.SuccessResponse(
        message="Messages marked as read",
        data={
            "group_id": group_id,
            "last_read_message_id": last_read_message_id
        }
    )
    
@app.put("/api/groups/update", response_model=schemas.SuccessResponse)
async def update_group(
    group_data: schemas.GroupUpdate,
    id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update group (Creator Only)"""
    group = GroupCRUD.get_group(db, id)
    
    if not group:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Group not found"
        )
    
    if group.created_by != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the group creator can update group settings"
        )
    
    updated_group = GroupCRUD.update_group(db, id, group_data)
    
    # Get updated group with details
    result = db.query(
        models.Group,
        models.User.name.label("creator_name"),
        func.count(models.GroupMember.id.distinct()).label("member_count")
    ).join(
        models.User, models.Group.created_by == models.User.id
    ).outerjoin(
        models.GroupMember, models.Group.id == models.GroupMember.group_id
    ).filter(
        models.Group.id == id
    ).group_by(models.Group.id).first()
    
    group_dict = {
        **result[0].__dict__,
        "creator_name": result[1],
        "member_count": result[2] or 0
    }
    
    return schemas.SuccessResponse(
        message="Group updated successfully",
        data=group_dict
    )

@app.delete("/api/groups/delete", response_model=schemas.SuccessResponse)
async def delete_group(
    id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Delete group (Creator Only)"""
    group = GroupCRUD.get_group(db, id)
    
    if not group:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Group not found"
        )
    
    if group.created_by != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the group creator can delete the group"
        )
    
    group_name = group.name
    GroupCRUD.delete_group(db, id)
    
    return schemas.SuccessResponse(
        message="Group deleted successfully",
        data={"group_id": id, "group_name": group_name}
    )
# main.py - Update join_group endpoint
# main.py - Update join_group endpoint

@app.post("/api/groups/join", response_model=schemas.SuccessResponse)
async def join_group(
    request: schemas.JoinGroupRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Join group (Student joins an available group)"""
    print(f"🔍 User {current_user.id} joining group {request.group_id}")
    
    # Verify group exists and is active
    group = db.query(models.Group).filter(models.Group.id == request.group_id).first()
    
    if not group:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Group not found"
        )
    
    if group.status != models.GroupStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This group is not active"
        )
    
    # Check if user can join based on restrictions
    can_join, message, restriction_details = GroupCRUD.can_user_join_group(db, request.group_id, current_user)
    if not can_join:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "message": message,
                "restriction_details": restriction_details
            }
        )
    
    # Check if user is already a member
    is_member = db.query(models.GroupMember).filter(
        models.GroupMember.group_id == request.group_id,
        models.GroupMember.user_id == current_user.id
    ).first()
    
    if is_member:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You are already a member of this group"
        )
    
    # Add user to group
    db_member = models.GroupMember(
        group_id=request.group_id,
        user_id=current_user.id
    )
    db.add(db_member)
    
    # Create activity
    ActivityCRUD.create_activity(
        db, current_user.id, "group_join",
        f"Joined group: {group.name}",
        request.group_id, "group"
    )
    
    # Notify group creator
    NotificationCRUD.create_notification(
        db, group.created_by,
        "New Member",
        f"{current_user.name} joined {group.name}",
        "system", request.group_id, "group"
    )
    
    db.commit()
    
    return schemas.SuccessResponse(
        message="Successfully joined the group",
        data={"group_id": request.group_id, "group_name": group.name}
    )

@app.post("/api/groups/leave", response_model=schemas.SuccessResponse)
async def leave_group(
    group_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Leave group"""
    group = GroupCRUD.get_group(db, group_id)
    
    if not group:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Group not found"
        )
    
    if group.created_by == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Group creator cannot leave the group. Delete the group instead."
        )
    
    # Check if user is a member
    is_member = db.query(models.GroupMember).filter(
        models.GroupMember.group_id == group_id,
        models.GroupMember.user_id == current_user.id
    ).first()
    
    if not is_member:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You are not a member of this group"
        )
    
    # Remove user from group
    db.delete(is_member)
    db.commit()
    
    return schemas.SuccessResponse(
        message="You have left the group successfully",
        data={"group_id": group_id, "group_name": group.name}
    )

# ==================== Chat Routes ====================@

# Add to main.py - Document endpoints

@app.get("/api/groups/documents", response_model=schemas.SuccessResponse)
async def get_group_documents(
    group_id: int,
    file_type: str = "all",
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get all documents for a group"""
    print(f"📄 Getting documents for group: {group_id}, type: {file_type}")
    
    # Verify user is a member
    is_member = db.query(models.GroupMember).filter(
        models.GroupMember.group_id == group_id,
        models.GroupMember.user_id == current_user.id
    ).first()
    
    if not is_member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this group"
        )
    
    documents = DocumentCRUD.get_group_documents(db, group_id, file_type)
    
    result = []
    for doc in documents:
        # Get uploader info
        uploader = db.query(models.User).filter(models.User.id == doc.user_id).first()
        
        result.append({
            "id": doc.id,
            "group_id": doc.group_id,
            "message_id": doc.message_id,
            "file_name": doc.file_name,
            "file_url": doc.file_url,
            "file_size": doc.file_size,
            "file_type": doc.file_type or _get_file_type(doc.file_name),
            "uploaded_at": doc.uploaded_at.isoformat() if doc.uploaded_at else None,
            "uploader_name": uploader.name if uploader else "Unknown",
            "uploader_id": doc.user_id
        })
    
    return schemas.SuccessResponse(
        message="Documents retrieved successfully",
        data={
            "documents": result,
            "total": len(result)
        }
    )


@app.delete("/api/groups/documents/delete", response_model=schemas.SuccessResponse)
async def delete_document(
    document_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Delete a document (creator or group rep only)"""
    doc = DocumentCRUD.get_document_by_id(db, document_id)
    
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found"
        )
    
    # Check if user is the uploader or group creator
    group = db.query(models.Group).filter(models.Group.id == doc.group_id).first()
    is_uploader = doc.user_id == current_user.id
    is_group_creator = group.created_by == current_user.id if group else False
    
    if not (is_uploader or is_group_creator):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You don't have permission to delete this document"
        )
    
    DocumentCRUD.delete_document(db, document_id)
    
    return schemas.SuccessResponse(
        message="Document deleted successfully",
        data={"document_id": document_id}
    )


def _get_file_type(file_name: str) -> str:
    """Helper to determine file type from extension"""
    if not file_name:
        return "file"
    
    ext = file_name.split('.').last.lower() if '.' in file_name else ''
    
    image_exts = ['jpg', 'jpeg', 'png', 'gif', 'webp', 'bmp', 'heic', 'heif']
    doc_exts = ['pdf', 'doc', 'docx', 'txt', 'rtf', 'odt']
    sheet_exts = ['xls', 'xlsx', 'csv', 'ods']
    pres_exts = ['ppt', 'pptx', 'odp']
    audio_exts = ['mp3', 'wav', 'ogg', 'm4a', 'aac', 'flac']
    video_exts = ['mp4', 'mov', 'avi', 'mkv', 'wmv', 'webm']
    
    if ext in image_exts:
        return "image"
    elif ext in doc_exts:
        return "document"
    elif ext in sheet_exts:
        return "spreadsheet"
    elif ext in pres_exts:
        return "presentation"
    elif ext in audio_exts:
        return "audio"
    elif ext in video_exts:
        return "video"
    else:
        return "file"

@app.post("/api/chat/send-message", response_model=schemas.SuccessResponse)
async def send_message(
    request: Request,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Send message to group (handles both text and file uploads)"""
    content_type = request.headers.get('content-type', '')
    print(f"🔍 Content-Type: {content_type}")
    
    group_id = None
    content = ""
    message_type = "text"
    file_url = None
    file_name = None
    file_size = None
    
    # Handle multipart form data (file upload)
    if 'multipart/form-data' in content_type:
        try:
            form = await request.form()
            print(f"📦 Form fields: {dict(form)}")
            
            group_id = int(form.get('group_id'))
            content = form.get('content', '')
            message_type = form.get('message_type', 'file')
            
            # Handle file if present
            if 'file' in form:
                file_field = form['file']
                if hasattr(file_field, 'filename') and file_field.filename:
                    print(f"📎 File received: {file_field.filename}")
                    
                    import aiofiles
                    import os
                    from datetime import datetime
                    
                    upload_dir = "uploads"
                    os.makedirs(upload_dir, exist_ok=True)
                    
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    clean_filename = file_field.filename.replace(' ', '_')
                    safe_filename = f"{timestamp}_{clean_filename}"
                    file_path = os.path.join(upload_dir, safe_filename)
                    
                    file_content = await file_field.read()
                    print(f"📎 File size: {len(file_content)} bytes")
                    
                    async with aiofiles.open(file_path, 'wb') as f:
                        await f.write(file_content)
                    
                    base_url = settings.API_BASE_URL.rstrip('/')
                    file_url = f"{base_url}/uploads/{safe_filename}"
                    file_name = file_field.filename
                    file_size = len(file_content)
                    message_type = 'file'
                    print(f"✅ File URL: {file_url}")
                    print(f"✅ File saved to: {os.path.abspath(file_path)}")
                else:
                    print("⚠️ No valid file in form")
            else:
                print("⚠️ No file field in form")
                
        except Exception as e:
            print(f"❌ Error processing multipart form: {e}")
            import traceback
            traceback.print_exc()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Error processing upload: {str(e)}"
            )
    
    # Handle JSON (text message)
    else:
        try:
            body = await request.json()
            print(f"📦 JSON body: {body}")
            
            group_id = body.get('group_id')
            content = body.get('content', '')
            message_type = body.get('message_type', 'text')
            file_url = body.get('file_url')
            file_name = body.get('file_name')
            file_size = body.get('file_size')
            
        except Exception as e:
            print(f"❌ Error parsing JSON: {e}")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid JSON: {str(e)}"
            )
    
    # Validate required fields
    if not group_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="group_id is required"
        )
    
    if not content and not file_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Either content or file is required"
        )
    
    # Verify user is a member of the group
    is_member = db.query(models.GroupMember).filter(
        models.GroupMember.group_id == group_id,
        models.GroupMember.user_id == current_user.id
    ).first()
    
    if not is_member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this group"
        )
    
    # Create message
    try:
        message = models.Message(
            group_id=group_id,
            user_id=current_user.id,
            content=content,
            message_type=message_type,
            file_url=file_url,
            file_name=file_name,
            file_size=file_size,
            reactions={},
            is_edited=False
        )
        db.add(message)
        db.commit()
        db.refresh(message)
        print(f"✅ Message created with ID: {message.id}, type: {message_type}")
    except Exception as e:
        print(f"❌ Error creating message: {e}")
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create message: {str(e)}"
        )
    
    # ── NEW: Save file to documents table if message has a file ──────────────
    if file_url and file_name:
        try:
            # Helper function to determine file type from extension
            def get_file_type(filename: str) -> str:
                if not filename:
                    return "file"
                ext = filename.split('.')[-1].lower() if '.' in filename else ''
                
                image_exts = ['jpg', 'jpeg', 'png', 'gif', 'webp', 'bmp', 'heic', 'heif']
                doc_exts = ['pdf', 'doc', 'docx', 'txt', 'rtf', 'odt']
                sheet_exts = ['xls', 'xlsx', 'csv', 'ods']
                pres_exts = ['ppt', 'pptx', 'odp']
                audio_exts = ['mp3', 'wav', 'ogg', 'm4a', 'aac', 'flac']
                video_exts = ['mp4', 'mov', 'avi', 'mkv', 'wmv', 'webm']
                
                if ext in image_exts:
                    return "image"
                elif ext in doc_exts:
                    return "document"
                elif ext == 'pdf':
                    return "pdf"
                elif ext in sheet_exts:
                    return "spreadsheet"
                elif ext in pres_exts:
                    return "presentation"
                elif ext in audio_exts:
                    return "audio"
                elif ext in video_exts:
                    return "video"
                else:
                    return "file"
            
            file_type = get_file_type(file_name)
            
            # Add to group_documents table
            doc = models.GroupDocument(
                group_id=group_id,
                message_id=message.id,
                user_id=current_user.id,
                file_name=file_name,
                file_url=file_url,
                file_size=file_size,
                file_type=file_type,
                mime_type=None
            )
            db.add(doc)
            db.commit()
            print(f"📄 Document added to group: {file_name} (type: {file_type})")
            
        except Exception as e:
            # Non-fatal: log the error but don't fail the whole request
            print(f"⚠️ Failed to save document record: {e}")
            import traceback
            traceback.print_exc()
            db.rollback()
            # Re-add the message since we rolled back
            db.add(message)
            db.commit()
    # ─────────────────────────────────────────────────────────────────────────

    # Get message with user details for response
    try:
        result = db.query(
            models.Message,
            models.User.name.label("user_name"),
            models.User.profile_pic.label("user_profile_pic"),
            models.User.role.label("user_role")
        ).join(
            models.User, models.Message.user_id == models.User.id
        ).filter(
            models.Message.id == message.id
        ).first()
        
        if not result:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Message not found after creation"
            )
        
        msg_obj, user_name, user_profile_pic, user_role = result
        
        # Parse reactions if they exist
        reactions = {}
        if msg_obj.reactions:
            try:
                if isinstance(msg_obj.reactions, str):
                    reactions = json.loads(msg_obj.reactions)
                else:
                    reactions = msg_obj.reactions
            except:
                reactions = {}
        
        # Build response dictionary
        msg_dict = {
            "id": msg_obj.id,
            "group_id": msg_obj.group_id,
            "user_id": msg_obj.user_id,
            "user_name": user_name,
            "user_profile_pic": user_profile_pic,
            "user_role": user_role.value if hasattr(user_role, 'value') else user_role,
            "content": msg_obj.content,
            "message_type": msg_obj.message_type.value if hasattr(msg_obj.message_type, 'value') else msg_obj.message_type,
            "file_url": msg_obj.file_url,
            "file_name": msg_obj.file_name,
            "file_size": msg_obj.file_size,
            "reactions": reactions,
            "is_edited": msg_obj.is_edited,
            "created_at": msg_obj.created_at.isoformat() if msg_obj.created_at else None,
            "updated_at": msg_obj.updated_at.isoformat() if msg_obj.updated_at else None
        }
        
        print(f"✅ Sending response with file_url: {msg_dict['file_url']}")
        
        return schemas.SuccessResponse(
            message="Message sent successfully",
            data=msg_dict,
            status_code=status.HTTP_201_CREATED
        )
        
    except Exception as e:
        print(f"❌ Error building response: {e}")
        import traceback
        traceback.print_exc()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error building response: {str(e)}"
        )

@app.get("/api/chat/get-messages", response_model=schemas.SuccessResponse)
async def get_messages(
    group_id: int,
    limit: int = 50,
    offset: int = 0,
    after_id: Optional[int] = None,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get group messages"""
    print(f"🔍 Getting messages for group_id: {group_id}, limit: {limit}, offset: {offset}, after_id: {after_id}")
    
    # Verify user is a member
    is_member = db.query(models.GroupMember).filter(
        models.GroupMember.group_id == group_id,
        models.GroupMember.user_id == current_user.id
    ).first()
    
    if not is_member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this group"
        )
    
    # Build base query
    base_query = db.query(
        models.Message,
        models.User.name.label("user_name"),
        models.User.profile_pic.label("user_profile_pic"),
        models.User.role.label("user_role")
    ).join(
        models.User, models.Message.user_id == models.User.id
    ).filter(
        models.Message.group_id == group_id
    )

    # POLLING MODE: Get messages newer than after_id (for real-time updates)
    if after_id is not None:
        messages = base_query.filter(
            models.Message.id > after_id
        ).order_by(
            models.Message.created_at.asc()  # Ascending for newest-first then we reverse
        ).all()
        
        # Reverse so newest are at the end for display
        messages = list(messages)
        # No limit for polling - get all new messages
    else:
        # INITIAL LOAD: Get the newest `limit` messages, then sort oldest-first for display
        messages = base_query.order_by(
            models.Message.created_at.desc()
        ).offset(offset).limit(limit).all()
        # Reverse to get oldest first for proper display
        messages = list(reversed(messages))
    
    # Convert to dictionaries
    result = []
    for msg, user_name, user_profile_pic, user_role in messages:
        # Parse reactions if they exist
        reactions = {}
        if msg.reactions:
            try:
                if isinstance(msg.reactions, str):
                    reactions = json.loads(msg.reactions)
                else:
                    reactions = msg.reactions
            except:
                reactions = {}
        
        # CRITICAL: Make sure message_type is included and not empty
        message_type = msg.message_type
        if isinstance(message_type, Enum):
            message_type = message_type.value
        
        # If message_type is empty but there's a file, set it to 'file'
        if (not message_type or message_type == "") and (msg.file_url or msg.file_name):
            message_type = "file"
            print(f"⚠️ Fixed empty message_type for message {msg.id} - set to 'file'")
        
        msg_dict = {
            "id": msg.id,
            "group_id": msg.group_id,
            "user_id": msg.user_id,
            "user_name": user_name,
            "user_profile_pic": user_profile_pic,
            "user_role": user_role.value if hasattr(user_role, 'value') else user_role,
            "content": msg.content,
            "message_type": message_type,
            "file_url": msg.file_url,
            "file_name": msg.file_name,
            "file_size": msg.file_size,
            "reactions": reactions,
            "is_edited": msg.is_edited,
            "created_at": msg.created_at.isoformat() if msg.created_at else None,
            "updated_at": msg.updated_at.isoformat() if msg.updated_at else None
        }
        result.append(msg_dict)
    
    # Get total count (only needed for initial load)
    total = None
    if after_id is None:
        total = db.query(func.count(models.Message.id)).filter(
            models.Message.group_id == group_id
        ).scalar() or 0
    
    print(f"✅ Returning {len(result)} messages")
    for msg in result[-3:]:  # Print last 3 messages for debugging
        print(f"  - Message {msg['id']}: type={msg['message_type']}, file={msg['file_url']}")
    
    return schemas.SuccessResponse(
        message="Messages retrieved successfully",
        data={
            "messages": result,
            "total": total if total is not None else len(result),
            "limit": limit,
            "offset": offset
        }
    )
# Add to main.py - after the chat routes

@app.post("/api/chat/group-call-notify", response_model=schemas.SuccessResponse)
async def notify_group_call(
    request: schemas.GroupCallNotifyRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Send call notification to all group members"""
    print(f"🔔 Group call notification from {current_user.name}")
    
    # Verify user is a member
    is_member = db.query(models.GroupMember).filter(
        models.GroupMember.group_id == request.group_id,
        models.GroupMember.user_id == current_user.id
    ).first()
    
    if not is_member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this group"
        )
    
    # Get all group members except the caller
    members = db.query(models.User).join(
        models.GroupMember, models.User.id == models.GroupMember.user_id
    ).filter(
        models.GroupMember.group_id == request.group_id,
        models.User.id != current_user.id
    ).all()
    
    # Get group name
    group = db.query(models.Group).filter(models.Group.id == request.group_id).first()
    group_name = group.name if group else "Group"
    
    # Create notifications for each member
    notification_ids = []
    for member in members:
        notification = NotificationCRUD.create_notification(
            db, member.id,
            f"Incoming Call",
            f"{current_user.name} is starting a {request.call_type} call in {group_name}",
            "call", 
            request.group_id, 
            "group"
        )
        notification_ids.append(notification.id)
    
    return schemas.SuccessResponse(
        message="Call notifications sent",
        data={
            "notified_count": len(notification_ids),
            "call_id": request.call_id,
            "call_type": request.call_type
        }
    )
@app.get("/api/groups/members", response_model=schemas.SuccessResponse)
async def get_group_members(
    group_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get all members of a group (simplified version)"""
    print(f"🔍 Getting members for group: {group_id}")
    
    # Check if user is a member
    is_member = db.query(models.GroupMember).filter(
        models.GroupMember.group_id == group_id,
        models.GroupMember.user_id == current_user.id
    ).first()
    
    if not is_member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this group"
        )
    
    # Get group name
    group = db.query(models.Group).filter(models.Group.id == group_id).first()
    group_name = group.name if group else "Unknown Group"
    
    # Get all members
    members = db.query(
        models.User.id,
        models.User.name,
        models.User.email,
        models.User.role,
        models.User.program,
        models.User.profile_pic
    ).join(
        models.GroupMember, models.User.id == models.GroupMember.user_id
    ).filter(
        models.GroupMember.group_id == group_id
    ).all()
    
    members_list = []
    for m in members:
        role_value = m.role.value if hasattr(m.role, 'value') else m.role
        
        members_list.append({
            "id": m.id,
            "name": m.name,
            "email": m.email,
            "role": role_value,
            "program": m.program,
            "profile_pic": m.profile_pic
        })
    
    print(f"✅ Found {len(members_list)} members in group '{group_name}'")
    
    return schemas.SuccessResponse(
        message="Group members retrieved successfully",
        data={
            "group_id": group_id,
            "group_name": group_name,
            "members": members_list,
            "total": len(members_list)
        }
    )
@app.post("/api/chat/react-message", response_model=schemas.SuccessResponse)
async def react_message(
    request: schemas.ReactMessageRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Add reaction to message"""
    # Get message and verify user is in the group
    message = db.query(models.Message).filter(models.Message.id == request.message_id).first()
    
    if not message:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Message not found"
        )
    
    # Check if user is a member of the group
    is_member = db.query(models.GroupMember).filter(
        models.GroupMember.group_id == message.group_id,
        models.GroupMember.user_id == current_user.id
    ).first()
    
    if not is_member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this group"
        )
    
    result = MessageCRUD.add_reaction(db, request.message_id, current_user.id, request.emoji)
    
    return schemas.SuccessResponse(
        message=f"Reaction {result['action']} successfully",
        data=result
    )


@app.post("/api/chat/typing-indicator", response_model=schemas.SuccessResponse)
async def typing_indicator(
    request: schemas.TypingIndicatorRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update typing status"""
    print(f"🔍 Typing indicator request: group_id={request.group_id}, is_typing={request.is_typing}")
    
    # Verify user is a member
    is_member = db.query(models.GroupMember).filter(
        models.GroupMember.group_id == request.group_id,
        models.GroupMember.user_id == current_user.id
    ).first()
    
    if not is_member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this group"
        )
    
    if request.is_typing:
        TypingIndicatorCRUD.update_typing(db, request.group_id, current_user.id)
    else:
        # Remove typing indicator
        db.query(models.TypingIndicator).filter(
            models.TypingIndicator.group_id == request.group_id,
            models.TypingIndicator.user_id == current_user.id
        ).delete()
        db.commit()
    
    return schemas.SuccessResponse(
        message="Typing status updated"
    )



@app.get("/api/chat/get-typing", response_model=schemas.SuccessResponse)
async def get_typing(
    group_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get typing users"""
    typing_users = TypingIndicatorCRUD.get_typing_users(db, group_id, current_user.id)
    
    result = [
        {"user_id": user_id, "name": name}
        for user_id, name in typing_users
    ]
    
    return schemas.SuccessResponse(
        message="Typing indicators retrieved",
        data={"typing_users": result}
    )


# main.py - Fixed get_chat_users endpoint (NO class-rep references)
# main.py - Updated get_chat_users endpoint (filter by same university)
# main.py - Fixed get_chat_users with proper field mapping

@app.get("/api/chat/get-chat-users", response_model=schemas.SuccessResponse)
async def get_chat_users(
    role: str = "all",
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get users for chat - filtered by same university"""
    print(f"🔍 Getting chat users for user: {current_user.id}")
    print(f"   Current user university: {current_user.university}")
    
    # Base query - get all users except current user
    query = db.query(
        models.User.id,
        models.User.name,
        models.User.email,
        models.User.program,
        models.User.profile_pic,
        models.User.bio,
        models.User.role,
        models.User.university,
        models.User.level,
        (
            db.query(func.count(models.DirectMessage.id))
            .filter(
                models.DirectMessage.sender_id == models.User.id,
                models.DirectMessage.recipient_id == current_user.id,
                models.DirectMessage.is_read == False
            )
        ).label("unread_count"),
        (
            db.query(func.max(models.DirectMessage.created_at))
            .filter(
                or_(
                    and_(
                        models.DirectMessage.sender_id == models.User.id,
                        models.DirectMessage.recipient_id == current_user.id
                    ),
                    and_(
                        models.DirectMessage.sender_id == current_user.id,
                        models.DirectMessage.recipient_id == models.User.id
                    )
                )
            )
        ).label("last_message_at")
    ).filter(models.User.id != current_user.id)
    
    # Filter by same university
    if current_user.university:
        query = query.filter(models.User.university == current_user.university)
        print(f"   Filtering by university: {current_user.university}")
    
    users = query.all()
    print(f"   Found {len(users)} users in same university")
    
    result = []
    for user in users:
        # Debug print
        print(f"   - User: id={user.id}, name={user.name}, program={user.program}")
        
        user_dict = {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "program": user.program or "",
            "profile_pic": user.profile_pic,
            "bio": user.bio,
            "role": user.role.value if hasattr(user.role, 'value') else str(user.role) if user.role else "student",
            "university": user.university.value if hasattr(user.university, 'value') else str(user.university) if user.university else None,
            "level": user.level.value if hasattr(user.level, 'value') else str(user.level) if user.level else None,
            "unread_count": user.unread_count or 0,
            "last_message_at": user.last_message_at.isoformat() if user.last_message_at else None
        }
        result.append(user_dict)
    
    return schemas.SuccessResponse(
        message="Chat users retrieved successfully",
        data={
            "users": result,
            "class_reps": [],  # Empty for compatibility
            "students": result,
            "total": len(result)
        }
    )
    
        
@app.post("/api/chat/direct-message", response_model=schemas.SuccessResponse)
async def send_direct_message(
    request: Request,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Send direct message to another user (any user can message any user)"""
    content_type = request.headers.get('content-type', '')
    print(f"🔍 Direct Message - Content-Type: {content_type}")
    
    recipient_id = None
    content = ""
    message_type = "text"
    file_url = None
    file_name = None
    file_size = None
    
    # Handle multipart form data (file upload)
    if 'multipart/form-data' in content_type:
        try:
            form = await request.form()
            print(f"📦 Form fields: {dict(form)}")
            
            recipient_id = int(form.get('recipient_id'))
            content = form.get('content', '')
            message_type = form.get('message_type', 'file')
            
            # Handle file if present
            if 'file' in form:
                file_field = form['file']
                if hasattr(file_field, 'filename') and file_field.filename:
                    print(f"📎 File received: {file_field.filename}")
                    
                    import aiofiles
                    import os
                    from datetime import datetime
                    
                    upload_dir = "uploads/direct_messages"
                    os.makedirs(upload_dir, exist_ok=True)
                    
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    safe_filename = f"{timestamp}_{file_field.filename.replace(' ', '_')}"
                    file_path = os.path.join(upload_dir, safe_filename)
                    
                    file_content = await file_field.read()
                    print(f"📎 File size: {len(file_content)} bytes")
                    
                    async with aiofiles.open(file_path, 'wb') as f:
                        await f.write(file_content)
                    
                    base_url = settings.API_BASE_URL.rstrip('/')
                    file_url = f"{base_url}/uploads/direct_messages/{safe_filename}"
                    file_name = file_field.filename
                    file_size = len(file_content)
                    message_type = 'file'
                    
                    print(f"✅ File saved to: {os.path.abspath(file_path)}")
                    print(f"✅ File URL: {file_url}")
                    
        except Exception as e:
            print(f"❌ Error processing multipart form: {e}")
            import traceback
            traceback.print_exc()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Error processing upload: {str(e)}"
            )
    
    # Handle JSON (text message)
    else:
        try:
            body = await request.json()
            print(f"📦 JSON body: {body}")
            
            recipient_id = body.get('recipient_id')
            content = body.get('content', '')
            message_type = body.get('message_type', 'text')
            file_url = body.get('file_url')
            file_name = body.get('file_name')
            file_size = body.get('file_size')
            
        except Exception as e:
            print(f"❌ Error parsing JSON: {e}")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid JSON: {str(e)}"
            )
    
    # Validate required fields
    if not recipient_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="recipient_id is required"
        )
    
    if not content and not file_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Either content or file is required"
        )
    
    # Verify recipient exists
    recipient = db.query(models.User).filter(models.User.id == recipient_id).first()
    if not recipient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recipient not found"
        )
    
    # REMOVED: Class rep restriction - ANY user can message ANY user now
    # No restrictions - everyone can message everyone
    
    # Create direct message
    try:
        message = models.DirectMessage(
            sender_id=current_user.id,
            recipient_id=recipient_id,
            content=content,
            message_type=message_type,
            file_url=file_url,
            file_name=file_name,
            file_size=file_size,
            is_read=False
        )
        db.add(message)
        db.commit()
        db.refresh(message)
        print(f"✅ Direct message created with ID: {message.id}, type: {message_type}")
    except Exception as e:
        print(f"❌ Error creating direct message: {e}")
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create message: {str(e)}"
        )
    
    # Create notification for recipient
    try:
        notification = models.Notification(
            user_id=recipient_id,
            title="New Message",
            message=f"{current_user.name} sent you a message",
            type="message",
            reference_id=message.id,
            reference_type="direct_message"
        )
        db.add(notification)
        db.commit()
        print(f"✅ Notification created for recipient")
    except Exception as e:
        print(f"⚠️ Error creating notification: {e}")
        db.rollback()
    
    # Prepare response
    message_dict = {
        "id": message.id,
        "sender_id": message.sender_id,
        "recipient_id": message.recipient_id,
        "content": message.content,
        "message_type": message.message_type.value if hasattr(message.message_type, 'value') else message.message_type,
        "file_url": message.file_url,
        "file_name": message.file_name,
        "file_size": message.file_size,
        "is_read": message.is_read,
        "created_at": message.created_at.isoformat() if message.created_at else None,
        "user_name": current_user.name,
        "user_profile_pic": current_user.profile_pic,
        "recipient_name": recipient.name,
        "recipient_pic": recipient.profile_pic
    }
    
    print(f"✅ Sending response with file_url: {message_dict.get('file_url')}")
    
    return schemas.SuccessResponse(
        message="Message sent successfully",
        data=message_dict,
        status_code=status.HTTP_201_CREATED
    )


@app.get("/api/chat/get-direct-messages", response_model=schemas.SuccessResponse)
async def get_direct_messages(
    user_id: int,
    limit: int = 50,
    offset: int = 0,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get direct messages with a user"""
    print(f"🔍 Getting direct messages between {current_user.id} and {user_id}")
    
    messages = DirectMessageCRUD.get_conversation(db, current_user.id, user_id, limit, offset)
    
    result = []
    for item in messages:
        # item is a tuple: (msg, user_name, user_profile_pic, recipient_name, recipient_pic)
        msg = item[0]
        user_name = item[1]
        user_profile_pic = item[2]
        recipient_name = item[3]
        recipient_pic = item[4]
        
        # Convert to dictionary - this is the key fix!
        msg_dict = {
            "id": msg.id,
            "sender_id": msg.sender_id,
            "recipient_id": msg.recipient_id,
            "user_name": user_name,
            "user_profile_pic": user_profile_pic,
            "recipient_name": recipient_name,
            "recipient_pic": recipient_pic,
            "content": msg.content,
            "message_type": msg.message_type.value if hasattr(msg.message_type, 'value') else msg.message_type,
            "file_url": msg.file_url,
            "file_name": msg.file_name,
            "is_read": msg.is_read,
            "created_at": msg.created_at.isoformat() if msg.created_at else None
        }
        result.append(msg_dict)
    
    # Reverse to show oldest first for display
    result.reverse()
    
    # Get total count
    total = DirectMessageCRUD.get_conversation_count(db, current_user.id, user_id)
    
    return schemas.SuccessResponse(
        message="Direct messages retrieved successfully",
        data={
            "messages": result,
            "total": total or 0
        }
    )


# ==================== Subscription Routes ====================

@app.get("/api/subscription/status", response_model=schemas.SuccessResponse)
async def get_subscription_status(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get current user's subscription status"""
    
    effective_tier = SubscriptionConfig.get_tier(current_user)
    
    # Update in DB if changed
    if current_user.subscription_tier != effective_tier:
        current_user.subscription_tier = effective_tier
        db.commit()
    
    # Get feature access list
    features = SubscriptionConfig.FEATURES.get(effective_tier, {})
    
    # Format features for display
    feature_list = []
    for key, value in features.items():
        feature_list.append({
            "name": key,
            "enabled": bool(value),
            "limit": value if isinstance(value, int) else None
        })
    
    return schemas.SuccessResponse(
        message="Subscription status retrieved",
        data={
            "tier": effective_tier,
            "tier_display": SubscriptionConfig.get_tier_display(effective_tier),
            "is_trial": effective_tier == "trial",
            "is_premium": effective_tier == "premium",
            "is_free": effective_tier == "free",
            "trial_started_at": current_user.trial_started_at.isoformat() if current_user.trial_started_at else None,
            "trial_ends_at": current_user.trial_ends_at.isoformat() if current_user.trial_ends_at else None,
            "subscription_expires_at": current_user.subscription_expires_at.isoformat() if current_user.subscription_expires_at else None,
            "days_left": (
                (current_user.trial_ends_at - datetime.utcnow()).days 
                if effective_tier == "trial" and current_user.trial_ends_at 
                else (
                    (current_user.subscription_expires_at - datetime.utcnow()).days 
                    if effective_tier == "premium" and current_user.subscription_expires_at 
                    else None
                )
            ),
            "features": feature_list,
            "groups_created": current_user.groups_created_count or 0,
            "max_groups": SubscriptionConfig.get_limit(current_user, "group_create")
        }
    )


@app.post("/api/subscription/start-trial", response_model=schemas.SuccessResponse)
async def start_trial(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Start 14-day free trial"""
    
    if current_user.subscription_tier == "trial" and current_user.trial_ends_at:
        if datetime.utcnow() < current_user.trial_ends_at:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="You already have an active trial"
            )
    
    SubscriptionConfig.start_trial(current_user)
    db.commit()
    
    return schemas.SuccessResponse(
        message="Trial started successfully!",
        data={
            "tier": "trial",
            "trial_ends_at": current_user.trial_ends_at.isoformat(),
            "days_left": 14
        }
    )


@app.post("/api/subscription/upgrade", response_model=schemas.SuccessResponse)
async def upgrade_to_premium(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Upgrade to premium (placeholder - integrate with payment later)"""
    
    # For now, just upgrade without payment
    # Later: Add PayNow/PayPal integration here
    
    SubscriptionConfig.upgrade_to_premium(current_user, days=30)
    db.commit()
    
    return schemas.SuccessResponse(
        message="Upgraded to Premium successfully!",
        data={
            "tier": "premium",
            "expires_at": current_user.subscription_expires_at.isoformat(),
            "days_left": 30
        }
    )


# ==================== Tasks Routes ====================
@app.post("/api/tasks/create", response_model=schemas.SuccessResponse)
async def create_task(
    task_data: schemas.TaskCreate,
    current_user: models.User = Depends(get_current_class_rep),
    db: Session = Depends(get_db)
):
    """Create task (Class Rep Only)"""
    # Verify user is the group creator
    group = GroupCRUD.get_group(db, task_data.group_id)
    
    if not group:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Group not found"
        )
    
    if group.created_by != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the group creator can create tasks"
        )
    
    task = TaskCRUD.create_task(db, task_data, current_user.id)
    
    # Create activity
    ActivityCRUD.create_activity(
        db, current_user.id, "task_created",
        f"Created task: {task.title}",
        task.id, "task"
    )
    
    # Notify group members
    members = db.query(models.GroupMember).filter(
        models.GroupMember.group_id == task_data.group_id,
        models.GroupMember.user_id != current_user.id
    ).all()
    
    for member in members:
        NotificationCRUD.create_notification(
            db, member.user_id,
            "New task assigned",
            f"New task: {task.title}",
            "task", task.id, "task"
        )
    
    # Get task with details - CONVERT TO DICTIONARY
    result = db.query(
        models.Task,
        models.User.name.label("created_by_name")
    ).join(
        models.User, models.Task.created_by == models.User.id
    ).filter(
        models.Task.id == task.id
    ).first()
    
    # Convert to dictionary to avoid serialization issues
    task_obj, created_by_name = result
    
    task_dict = {
        "id": task_obj.id,
        "group_id": task_obj.group_id,
        "created_by": task_obj.created_by,
        "created_by_name": created_by_name,
        "title": task_obj.title,
        "description": task_obj.description,
        "task_type": task_obj.task_type.value if hasattr(task_obj.task_type, 'value') else task_obj.task_type,
        "priority": task_obj.priority.value if hasattr(task_obj.priority, 'value') else task_obj.priority,
        "status": task_obj.status.value if hasattr(task_obj.status, 'value') else task_obj.status,
        "due_date": task_obj.due_date.isoformat() if task_obj.due_date else None,
        "created_at": task_obj.created_at.isoformat() if task_obj.created_at else None,
        "updated_at": task_obj.updated_at.isoformat() if task_obj.updated_at else None
    }
    
    return schemas.SuccessResponse(
        message="Task created successfully",
        data=task_dict,
        status_code=status.HTTP_201_CREATED
    )


@app.get("/api/tasks/list", response_model=schemas.SuccessResponse)
async def list_tasks(
    group_id: int,
    status: str = "all",
    task_type: str = "all",
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get group tasks"""
    # Verify user is a member
    is_member = db.query(models.GroupMember).filter(
        models.GroupMember.group_id == group_id,
        models.GroupMember.user_id == current_user.id
    ).first()
    
    if not is_member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this group"
        )
    
    tasks = TaskCRUD.get_group_tasks(db, group_id, status, task_type)
    
    result = []
    for task, created_by_name in tasks:
        # Convert task to dictionary, removing SQLAlchemy internal state
        task_dict = {
            "id": task.id,
            "group_id": task.group_id,
            "created_by": task.created_by,
            "created_by_name": created_by_name,
            "title": task.title,
            "description": task.description,
            "task_type": task.task_type.value if hasattr(task.task_type, 'value') else task.task_type,
            "priority": task.priority.value if hasattr(task.priority, 'value') else task.priority,
            "status": task.status.value if hasattr(task.status, 'value') else task.status,
            "due_date": task.due_date.isoformat() if task.due_date else None,
            "created_at": task.created_at.isoformat() if task.created_at else None,
            "updated_at": task.updated_at.isoformat() if task.updated_at else None
        }
        result.append(task_dict)
    
    return schemas.SuccessResponse(
        message="Tasks retrieved successfully",
        data={"tasks": result, "total": len(result)}
    )

@app.put("/api/tasks/update", response_model=schemas.SuccessResponse)
async def update_task(
    task_data: schemas.TaskUpdate,
    current_user: models.User = Depends(get_current_class_rep),
    db: Session = Depends(get_db)
):
    """Update task (Class Rep Only)"""
    print("="*60)
    print(f"🔍 UPDATE TASK REQUEST")
    print(f"📦 Task data received: {task_data.dict()}")
    print(f"👤 Current user ID: {current_user.id}")
    print(f"👤 Current user role: {current_user.role}")
    
    # Get task id from task_data
    task_id = task_data.id
    print(f"🔍 Looking for task with ID: {task_id}")
    
    # Get task and verify permissions
    task = db.query(models.Task).filter(models.Task.id == task_id).first()
    
    if not task:
        # List all tasks for debugging
        all_tasks = db.query(models.Task).all()
        print(f"❌ Task {task_id} not found")
        print(f"📋 Available tasks: {[{'id': t.id, 'group_id': t.group_id, 'created_by': t.created_by} for t in all_tasks]}")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Task not found"
        )
    
    print(f"✅ Found task: ID={task.id}, Title={task.title}")
    print(f"📊 Task group_id: {task.group_id}")
    print(f"📊 Task created_by: {task.created_by}")
    
    # Get the group
    group = db.query(models.Group).filter(models.Group.id == task.group_id).first()
    if not group:
        print(f"❌ Group {task.group_id} not found")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Group not found"
        )
    
    print(f"📊 Group creator: {group.created_by}")
    print(f"📊 Current user: {current_user.id}")
    print(f"📊 Is creator? {group.created_by == current_user.id}")
    
    if group.created_by != current_user.id:
        # Check if user is a class rep at least
        if current_user.role != models.UserRole.CLASS_REP:
            print(f"❌ User is not a class rep")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only class reps can update tasks"
            )
        else:
            print(f"⚠️ User is class rep but not group creator")
            # You might want to allow class reps to update any tasks in their groups
            # Check if user is a member of the group
            is_member = db.query(models.GroupMember).filter(
                models.GroupMember.group_id == task.group_id,
                models.GroupMember.user_id == current_user.id
            ).first()
            if not is_member:
                print(f"❌ User is not a member of this group")
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You are not a member of this group"
                )
    
    # If status changed to completed, create activity
    if task_data.status and task_data.status == models.TaskStatus.COMPLETED and task.status != models.TaskStatus.COMPLETED:
        ActivityCRUD.create_activity(
            db, current_user.id, "task_completed",
            f"Completed task: {task.title}",
            task.id, "task"
        )
        print(f"✅ Created activity for task completion")
    
    updated_task = TaskCRUD.update_task(db, task_id, task_data)
    print(f"✅ Task updated successfully")
    
    # Get updated task with details
    result = db.query(
        models.Task,
        models.User.name.label("created_by_name")
    ).join(
        models.User, models.Task.created_by == models.User.id
    ).filter(
        models.Task.id == task_id
    ).first()
    
    task_obj, created_by_name = result
    
    task_dict = {
        "id": task_obj.id,
        "group_id": task_obj.group_id,
        "created_by": task_obj.created_by,
        "created_by_name": created_by_name,
        "title": task_obj.title,
        "description": task_obj.description,
        "task_type": task_obj.task_type.value if hasattr(task_obj.task_type, 'value') else task_obj.task_type,
        "priority": task_obj.priority.value if hasattr(task_obj.priority, 'value') else task_obj.priority,
        "status": task_obj.status.value if hasattr(task_obj.status, 'value') else task_obj.status,
        "due_date": task_obj.due_date.isoformat() if task_obj.due_date else None,
        "created_at": task_obj.created_at.isoformat() if task_obj.created_at else None,
        "updated_at": task_obj.updated_at.isoformat() if task_obj.updated_at else None
    }
    
    print("="*60)
    return schemas.SuccessResponse(
        message="Task updated successfully",
        data=task_dict
    )

@app.delete("/api/tasks/delete", response_model=schemas.SuccessResponse)
async def delete_task(
    id: int,
    current_user: models.User = Depends(get_current_class_rep),
    db: Session = Depends(get_db)
):
    """Delete task (Class Rep Only)"""
    # Get task and verify permissions
    task = db.query(models.Task).filter(models.Task.id == id).first()
    
    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task not found"
        )
    
    group = GroupCRUD.get_group(db, task.group_id)
    
    if group.created_by != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the group creator can delete tasks"
        )
    
    task_title = task.title
    TaskCRUD.delete_task(db, id)
    
    return schemas.SuccessResponse(
        message="Task deleted successfully",
        data={"task_id": id, "task_title": task_title}
    )

# ==================== Calendar Routes ====================
@app.post("/api/calendar/create-event", response_model=schemas.SuccessResponse)
async def create_event(
    event_data: schemas.EventCreate,
    current_user: models.User = Depends(get_current_user),  # Any authenticated user can create events
    db: Session = Depends(get_db)
):
    """Create event - Any authenticated user can create events"""
    
    # If group_id provided, verify user is a member
    if event_data.group_id:
        is_member = db.query(models.GroupMember).filter(
            models.GroupMember.group_id == event_data.group_id,
            models.GroupMember.user_id == current_user.id
        ).first()
        
        if not is_member:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You are not a member of this group"
            )
    
    event = EventCRUD.create_event(db, event_data, current_user.id)
    
    # If group event, add all group members as participants and notify them
    if event_data.group_id:
        members = db.query(models.GroupMember).filter(
            models.GroupMember.group_id == event_data.group_id,
            models.GroupMember.user_id != current_user.id
        ).all()
        
        for member in members:
            # Add as participant
            db_participant = models.EventParticipant(
                event_id=event.id,
                user_id=member.user_id,
                status=models.EventParticipantStatus.GOING
            )
            db.add(db_participant)
            
            # Notify
            NotificationCRUD.create_notification(
                db, member.user_id,
                "New event",
                f"New event: {event.title}",
                "event", event.id, "event"
            )
        db.commit()
    
    # Create activity
    ActivityCRUD.create_activity(
        db, current_user.id, "event_created",
        f"Created event: {event.title}",
        event.id, "event"
    )
    
    # Get event with details - FIXED: Build dictionary manually instead of using __dict__
    creator = db.query(models.User).filter(models.User.id == event.created_by).first()
    participant_count = db.query(func.count(models.EventParticipant.id)).filter(
        models.EventParticipant.event_id == event.id
    ).scalar() or 0
    
    # Build event dictionary manually to avoid SQLAlchemy internal state
    event_dict = {
        "id": event.id,
        "created_by": event.created_by,
        "creator_name": creator.name if creator else "Unknown",
        "group_id": event.group_id,
        "title": event.title,
        "description": event.description,
        "event_date": event.event_date.isoformat() if event.event_date else None,
        "event_type": event.event_type.value if hasattr(event.event_type, 'value') else str(event.event_type),
        "location": event.location,
        "is_online": event.is_online,
        "meeting_url": event.meeting_url,
        "reminder_minutes": event.reminder_minutes,
        "participant_count": participant_count,
        "created_at": event.created_at.isoformat() if event.created_at else None,
        "updated_at": event.updated_at.isoformat() if event.updated_at else None,
    }
    
    return schemas.SuccessResponse(
        message="Event created successfully",
        data=event_dict,
        status_code=status.HTTP_201_CREATED
    )
@app.get("/api/calendar/list-events", response_model=schemas.SuccessResponse)
async def list_events(
    group_id: Optional[int] = None,
    type: str = "all",
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get events"""
    events = EventCRUD.get_events(db, current_user.id, group_id, type, from_date, to_date)
    
    result = []
    for event, creator_name, participant_count, my_status in events:
        # Build event dictionary manually
        event_dict = {
            "id": event.id,
            "created_by": event.created_by,
            "creator_name": creator_name,
            "group_id": event.group_id,
            "title": event.title,
            "description": event.description,
            "event_date": event.event_date.isoformat() if event.event_date else None,
            "event_type": event.event_type.value if hasattr(event.event_type, 'value') else str(event.event_type),
            "location": event.location,
            "is_online": event.is_online,
            "meeting_url": event.meeting_url,
            "reminder_minutes": event.reminder_minutes,
            "participant_count": participant_count or 0,
            "my_status": my_status.value if hasattr(my_status, 'value') else my_status,
            "created_at": event.created_at.isoformat() if event.created_at else None,
            "updated_at": event.updated_at.isoformat() if event.updated_at else None,
        }
        result.append(event_dict)
    
    return schemas.SuccessResponse(
        message="Events retrieved successfully",
        data={"events": result, "total": len(result)}
    )
@app.put("/api/calendar/update-event", response_model=schemas.SuccessResponse)
async def update_event(
    id: int,
    event_data: schemas.EventUpdate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update event (Creator Only)"""
    # Verify user is the creator
    event = db.query(models.Event).filter(models.Event.id == id).first()
    
    if not event:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Event not found"
        )
    
    if event.created_by != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the event creator can update it"
        )
    
    updated_event = EventCRUD.update_event(db, id, event_data)
    
    # Get updated event with details - Build dictionary manually
    creator = db.query(models.User).filter(models.User.id == updated_event.created_by).first()
    participant_count = db.query(func.count(models.EventParticipant.id)).filter(
        models.EventParticipant.event_id == updated_event.id
    ).scalar() or 0
    
    event_dict = {
        "id": updated_event.id,
        "created_by": updated_event.created_by,
        "creator_name": creator.name if creator else "Unknown",
        "group_id": updated_event.group_id,
        "title": updated_event.title,
        "description": updated_event.description,
        "event_date": updated_event.event_date.isoformat() if updated_event.event_date else None,
        "event_type": updated_event.event_type.value if hasattr(updated_event.event_type, 'value') else str(updated_event.event_type),
        "location": updated_event.location,
        "is_online": updated_event.is_online,
        "meeting_url": updated_event.meeting_url,
        "reminder_minutes": updated_event.reminder_minutes,
        "participant_count": participant_count,
        "created_at": updated_event.created_at.isoformat() if updated_event.created_at else None,
        "updated_at": updated_event.updated_at.isoformat() if updated_event.updated_at else None,
    }
    
    return schemas.SuccessResponse(
        message="Event updated successfully",
        data=event_dict
    )

    
@app.delete("/api/calendar/delete-event", response_model=schemas.SuccessResponse)
async def delete_event(
    id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Delete event (Creator Only)"""
    # Verify user is the creator
    event = db.query(models.Event).filter(models.Event.id == id).first()
    
    if not event:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Event not found"
        )
    
    if event.created_by != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the event creator can delete it"
        )
    
    event_title = event.title
    EventCRUD.delete_event(db, id)
    
    return schemas.SuccessResponse(
        message="Event deleted successfully",
        data={"event_id": id, "event_title": event_title}
    )

# ==================== Invites Routes ====================

@app.post("/api/invites/send", response_model=schemas.SuccessResponse)
async def send_invite(
    invite_data: schemas.InviteCreate,
    current_user: models.User = Depends(get_current_class_rep),
    db: Session = Depends(get_db)
):
    """Send group invite (Class Rep Only)"""
    # Verify user is the group creator
    group = GroupCRUD.get_group(db, invite_data.group_id)
    
    if not group:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Group not found"
        )
    
    if group.created_by != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the group creator can send invites"
        )
    
    # Check if user exists
    invited_user = UserCRUD.get_user(db, invite_data.user_id)
    
    if not invited_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    
    # Check if user is already a member
    is_member = db.query(models.GroupMember).filter(
        models.GroupMember.group_id == invite_data.group_id,
        models.GroupMember.user_id == invite_data.user_id
    ).first()
    
    if is_member:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User is already a member of this group"
        )
    
    # Check if invite already exists
    existing = db.query(models.GroupInvite).filter(
        models.GroupInvite.group_id == invite_data.group_id,
        models.GroupInvite.invited_user == invite_data.user_id,
        models.GroupInvite.status == models.InviteStatus.PENDING
    ).first()
    
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invite already sent to this user"
        )
    
    invite = InviteCRUD.create_invite(db, invite_data.group_id, current_user.id, invite_data.user_id)
    
    # Create notification
    NotificationCRUD.create_notification(
        db, invite_data.user_id,
        "Group Invitation",
        f"You've been invited to join {group.name}",
        "invite", invite.id, "invite"
    )
    
    return schemas.SuccessResponse(
        message="Invite sent successfully",
        data={
            "invite_id": invite.id,
            "group_name": group.name,
            "invited_user": invited_user.name
        },
        status_code=status.HTTP_201_CREATED
    )
@app.get("/api/invites/list", response_model=schemas.SuccessResponse)
async def list_invites(
    status: str = "pending",
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get user's invites - Returns empty list (using invite links instead)"""
    # Return empty list since we're using invite links, not user-to-user invites
    return schemas.SuccessResponse(
        message="Invites retrieved successfully",
        data={"invites": [], "total": 0}
    )

@app.post("/api/invites/respond", response_model=schemas.SuccessResponse)
async def respond_invite(
    request: schemas.InviteRespond,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Respond to invite (Accept/Reject)"""
    invite = InviteCRUD.respond_to_invite(db, request.invite_id, request.action)
    
    if not invite:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid invite or already responded"
        )
    
    # Get group name
    group = GroupCRUD.get_group(db, invite.group_id)
    
    # If accepted, create activity
    if request.action == "accept":
        ActivityCRUD.create_activity(
            db, current_user.id, "group_join",
            f"Joined group: {group.name}",
            group.id, "group"
        )
        
        # Notify group creator
        NotificationCRUD.create_notification(
            db, invite.invited_by,
            "Invite Accepted",
            f"{current_user.name} accepted your invite to {group.name}",
            "system", group.id, "group"
        )
    
    return schemas.SuccessResponse(
        message=f"Invite {invite.status.value} successfully",
        data={
            "invite_id": request.invite_id,
            "status": invite.status,
            "group_name": group.name
        }
    )

# ==================== Profile Routes ====================

@app.get("/api/profile/notifications", response_model=schemas.SuccessResponse)
async def get_notifications(
    unread_only: bool = False,
    limit: int = 50,
    offset: int = 0,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get user notifications"""
    notifications = NotificationCRUD.get_user_notifications(
        db, current_user.id, unread_only, limit, offset
    )
    
    result = []
    for notif in notifications:
        result.append({
            "id": notif.id,
            "title": notif.title,
            "message": notif.message,
            "type": notif.type,
            "reference_id": notif.reference_id,
            "reference_type": notif.reference_type,
            "is_read": notif.is_read,
            "created_at": notif.created_at
        })
    
    unread_count = NotificationCRUD.get_unread_count(db, current_user.id)
    
    return schemas.SuccessResponse(
        message="Notifications retrieved successfully",
        data={
            "notifications": result,
            "unread_count": unread_count or 0,
            "total": len(result)
        }
    )

@app.post("/api/profile/mark-notifications-read", response_model=schemas.SuccessResponse)
async def mark_notifications_read(
    request: schemas.MarkNotificationsRead,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Mark notifications as read"""
    NotificationCRUD.mark_as_read(db, current_user.id, request.notification_ids)
    
    return schemas.SuccessResponse(
        message="Notifications marked as read"
    )

@app.get("/api/profile/activity", response_model=schemas.SuccessResponse)
async def get_activity(
    limit: int = 20,
    offset: int = 0,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get user activity feed"""
    activities = ActivityCRUD.get_user_activities(db, current_user.id, limit, offset)
    
    result = []
    for activity in activities:
        result.append({
            "id": activity.id,
            "activity_type": activity.activity_type,
            "reference_id": activity.reference_id,
            "reference_type": activity.reference_type,
            "description": activity.description,
            "created_at": activity.created_at
        })
    
    return schemas.SuccessResponse(
        message="Activity feed retrieved successfully",
        data={"activities": result, "total": len(result)}
    )
# main.py - Update the update_profile endpoint
# main.py - Single unified profile update handler

@app.api_route("/api/profile/update", methods=["PUT", "POST"])
async def update_profile(
    request: Request,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update user profile - handles both PUT and POST methods"""
    
    content_type = request.headers.get('content-type', '')
    update_data = {}
    
    # Handle multipart form data (file upload) - usually POST
    if 'multipart/form-data' in content_type:
        try:
            form = await request.form()
            print(f"📦 Profile update form fields: {dict(form)}")
            
            if 'name' in form and form['name']:
                update_data['name'] = form['name']
            if 'bio' in form and form['bio']:
                update_data['bio'] = form['bio']
            if 'program' in form and form['program']:
                update_data['program'] = form['program']
            if 'university' in form and form['university']:
                update_data['university'] = form['university']
            if 'level' in form and form['level']:
                update_data['level'] = form['level']
            
            if 'profile_pic' in form:
                file = form['profile_pic']
                if hasattr(file, 'filename') and file.filename:
                    print(f"📸 Uploading profile picture: {file.filename}")
                    
                    import aiofiles
                    import os
                    from datetime import datetime
                    
                    upload_dir = "uploads/profiles"
                    os.makedirs(upload_dir, exist_ok=True)
                    
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    file_extension = os.path.splitext(file.filename)[1]
                    safe_filename = f"profile_{current_user.id}_{timestamp}{file_extension}"
                    file_path = os.path.join(upload_dir, safe_filename)
                    
                    file_content = await file.read()
                    async with aiofiles.open(file_path, 'wb') as f:
                        await f.write(file_content)
                    
                    base_url = settings.API_BASE_URL.rstrip('/')
                    file_url = f"{base_url}/uploads/profiles/{safe_filename}"
                    
                    # Delete old profile picture
                    if current_user.profile_pic:
                        old_file_path = current_user.profile_pic.replace(f"{base_url}/uploads/", "")
                        old_file_full_path = os.path.join("uploads", old_file_path)
                        if os.path.exists(old_file_full_path):
                            os.remove(old_file_full_path)
                    
                    update_data['profile_pic'] = file_url
                    print(f"✅ Profile picture saved: {file_url}")
                    
        except Exception as e:
            print(f"❌ Error processing multipart form: {e}")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Error processing upload: {str(e)}"
            )
    
    # Handle JSON (text-only update)
    else:
        try:
            body = await request.json()
            print(f"📦 Profile update JSON body: {body}")
            
            if 'name' in body:
                update_data['name'] = body['name']
            if 'bio' in body:
                update_data['bio'] = body['bio']
            if 'program' in body:
                update_data['program'] = body['program']
            if 'university' in body:
                update_data['university'] = body['university']
            if 'level' in body:
                update_data['level'] = body['level']
            if 'profile_pic' in body:
                update_data['profile_pic'] = body['profile_pic']
                
        except Exception as e:
            print(f"❌ Error parsing JSON: {e}")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid JSON: {str(e)}"
            )
    
    if not update_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No fields to update"
        )
    
    # Update user fields
    for field, value in update_data.items():
        if value is not None and value != "":
            setattr(current_user, field, value)
    
    db.commit()
    db.refresh(current_user)
    
    # Build response
    user_dict = {
        "id": current_user.id,
        "reg_number": current_user.reg_number,
        "name": current_user.name,
        "email": current_user.email,
        "email_verified": current_user.email_verified,
        "role": current_user.role.value if current_user.role else "student",
        "program": current_user.program,
        "university": current_user.university.value if current_user.university else None,
        "level": current_user.level.value if current_user.level else None,
        "bio": current_user.bio,
        "profile_pic": current_user.profile_pic,
        "theme": current_user.theme or "light",
        "notification_enabled": current_user.notification_enabled if current_user.notification_enabled is not None else True,
        "created_at": current_user.created_at.isoformat() if current_user.created_at else None,
        "updated_at": current_user.updated_at.isoformat() if current_user.updated_at else None,
        "last_login": current_user.last_login.isoformat() if current_user.last_login else None,
    }
    
    return schemas.SuccessResponse(
        message="Profile updated successfully",
        data=user_dict
    )
    
    # ==================== AI Routes (Placeholder) ====================

# Replace the existing placeholder with this:# In main.py - Update ai_chat endpoint

@app.post("/api/ai/chat", response_model=schemas.SuccessResponse)
async def ai_chat(
    request: schemas.AIChatRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Chat with AI assistant (powered by OpenRouter AI)"""
    from ai_service import ai_service
    
    # Get message from either field
    message = request.message or request.prompt or ""
    
    print(f"🤖 AI Chat request from user {current_user.id}: {message[:50] if message else 'empty'}...")
    
    if not message:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Message field is required"
        )
    
    # Get conversation history from database if conversation_id is provided
    history = []
    if hasattr(request, 'conversation_id') and request.conversation_id:
        # Safely check if conversation_id exists and is not None
        conv_history = db.query(models.AIConversation).filter(
            models.AIConversation.user_id == current_user.id,
            models.AIConversation.id == request.conversation_id
        ).order_by(models.AIConversation.created_at).limit(10).all()
        
        for conv in conv_history:
            history.append({"role": "user", "content": conv.message})
            history.append({"role": "assistant", "content": conv.response})
    
    # Get AI response with context
    result = await ai_service.chat(
        message=message,
        context=request.context,
        history=history
    )
    
    # Save to database
    db_conversation = models.AIConversation(
        user_id=current_user.id,
        message=message,
        response=result["response"],
        context=request.context or "general"
    )
    db.add(db_conversation)
    db.commit()
    db.refresh(db_conversation)
    
    return schemas.SuccessResponse(
        message="AI response generated",
        data={
            "response": result["response"],
            "conversation_id": db_conversation.id,
            "model_used": result.get("model_used", "deepseek/deepseek-chat")
        }
    )

# Replace the existing endpoint with this:
@app.get("/api/ai/group-insights", response_model=schemas.SuccessResponse)
async def group_insights(
    group_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get AI-powered group insights"""
    from ai_service import ai_service
    
    print(f"🤖 Getting AI insights for group_id: {group_id}")
    
    # Verify user is a member
    is_member = db.query(models.GroupMember).filter(
        models.GroupMember.group_id == group_id,
        models.GroupMember.user_id == current_user.id
    ).first()
    
    if not is_member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this group"
        )
    
    # Get group
    group = db.query(models.Group).filter(models.Group.id == group_id).first()
    if not group:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Group not found"
        )
    
    # Get statistics (same as before)
    member_count = db.query(func.count(models.GroupMember.id)).filter(
        models.GroupMember.group_id == group_id
    ).scalar() or 0
    
    message_count = db.query(func.count(models.Message.id)).filter(
        models.Message.group_id == group_id
    ).scalar() or 0
    
    task_count = db.query(func.count(models.Task.id)).filter(
        models.Task.group_id == group_id
    ).scalar() or 0
    
    completed_tasks = db.query(func.count(models.Task.id)).filter(
        models.Task.group_id == group_id,
        models.Task.status == models.TaskStatus.COMPLETED
    ).scalar() or 0
    
    event_count = db.query(func.count(models.Event.id)).filter(
        models.Event.group_id == group_id
    ).scalar() or 0
    
    # Calculate engagement score
    engagement_score = 0
    if member_count > 0:
        engagement_score = min(100, ((message_count // 10) + (completed_tasks * 5)) // member_count)
    
    # Determine activity trend
    one_week_ago = datetime.utcnow() - timedelta(days=7)
    two_weeks_ago = datetime.utcnow() - timedelta(days=14)
    
    recent_messages = db.query(func.count(models.Message.id)).filter(
        models.Message.group_id == group_id,
        models.Message.created_at > one_week_ago
    ).scalar() or 0
    
    previous_messages = db.query(func.count(models.Message.id)).filter(
        models.Message.group_id == group_id,
        models.Message.created_at > two_weeks_ago,
        models.Message.created_at <= one_week_ago
    ).scalar() or 0
    
    activity_trend = "stable"
    if recent_messages > previous_messages * 1.2:
        activity_trend = "increasing"
    elif recent_messages < previous_messages * 0.8:
        activity_trend = "decreasing"
    
    # Find most active day
    # Find most active day
    most_active_day = "Sunday"

    # Use the helper function
    day_column = get_day_of_week_column(models.Message.created_at)

    day_counts = db.query(
        day_column.label('day'),
        func.count(models.Message.id).label('count')
    ).filter(
        models.Message.group_id == group_id
    ).group_by('day').order_by(func.count(models.Message.id).desc()).first()

    days = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
    if day_counts:
        if settings.APP_ENV == "development":
            # SQLite returns 0-6 (0=Sunday)
            day_index = int(day_counts[0])
        else:
            # MySQL returns 1-7 (1=Sunday)
            day_index = day_counts[0] - 1
        
        if 0 <= day_index < 7:
            most_active_day = days[day_index]
    # Get top contributors
    top_contributors = db.query(
        models.User.name,
        func.count(models.Message.id).label('message_count')
    ).join(
        models.Message, models.User.id == models.Message.user_id
    ).filter(
        models.Message.group_id == group_id
    ).group_by(
        models.User.id, models.User.name
    ).order_by(
        func.count(models.Message.id).desc()
    ).limit(3).all()
    
    contributor_names = [tc.name for tc in top_contributors]
    
    # Prepare data for AI analysis
    group_data = {
        "name": group.name,
        "member_count": member_count,
        "total_messages": message_count,
        "total_tasks": task_count,
        "completed_tasks": completed_tasks,
        "total_events": event_count,
        "engagement_score": engagement_score,
        "most_active_day": most_active_day,
        "activity_trend": activity_trend,
        "top_contributors": contributor_names
    }
    
    # Get AI-powered insights
    ai_insights = await ai_service.analyze_group_insights(group_data)
    
    # Get upcoming events
    upcoming_events = db.query(models.Event).filter(
        models.Event.group_id == group_id,
        models.Event.event_date > datetime.utcnow()
    ).order_by(models.Event.event_date).limit(5).all()
    
    events_list = []
    for e in upcoming_events:
        events_list.append({
            "id": e.id,
            "title": e.title,
            "event_date": e.event_date.isoformat() if e.event_date else None,
            "event_type": e.event_type.value if hasattr(e.event_type, 'value') else e.event_type
        })
    
    return schemas.SuccessResponse(
        message="AI-powered group insights",
        data={
            "statistics": {
                "members": member_count,
                "total_messages": message_count,
                "total_tasks": task_count,
                "completed_tasks": completed_tasks,
                "total_events": event_count,
                "engagement_score": engagement_score
            },
            "most_active_day": most_active_day,
            "activity_trend": activity_trend,
            "insights": ai_insights["insights"],
            "ai_analysis": {
                "summary": ai_insights["summary"],
                "recommendations": ai_insights["recommendations"],
                "strengths": ai_insights["strengths"],
                "areas_for_improvement": ai_insights["areas_for_improvement"]
            },
            "top_contributors": contributor_names,
            "upcoming_events": events_list
        }
    )

@app.get("/api/ai/personal-insights", response_model=schemas.SuccessResponse)
async def personal_insights(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get AI-powered personal insights"""
    from ai_service import ai_service
    
    print(f"🤖 Getting personal AI insights for user: {current_user.id}")
    
    # Get actual user data from database
    group_count = db.query(func.count(models.GroupMember.id)).filter(
        models.GroupMember.user_id == current_user.id
    ).scalar() or 0
    
    message_count = db.query(func.count(models.Message.id)).filter(
        models.Message.user_id == current_user.id
    ).scalar() or 0
    
    # Get groups the user is in
    user_group_ids = db.query(models.GroupMember.group_id).filter(
        models.GroupMember.user_id == current_user.id
    ).subquery()
    
    total_tasks = db.query(func.count(models.Task.id)).filter(
        models.Task.group_id.in_(user_group_ids)
    ).scalar() or 0
    
    completed_tasks = db.query(func.count(models.Task.id)).filter(
        models.Task.group_id.in_(user_group_ids),
        models.Task.status == models.TaskStatus.COMPLETED
    ).scalar() or 0
    
    # Calculate engagement score
    engagement_score = 0
    if group_count > 0:
        engagement_score = min(100, ((message_count // 10) + (completed_tasks * 5)) // group_count)
    
    # Find most active day
    most_active_day = None

    # Use the helper function
    day_column = get_day_of_week_column(models.Message.created_at)

    most_active_day_query = db.query(
        day_column.label('day'),
        func.count(models.Message.id).label('count')
    ).filter(
        models.Message.user_id == current_user.id
    ).group_by('day').order_by(func.count(models.Message.id).desc()).first()

    days = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
    if most_active_day_query:
        if settings.APP_ENV == "development":
            # SQLite returns 0-6 (0=Sunday)
            day_index = int(most_active_day_query[0])
        else:
            # MySQL returns 1-7 (1=Sunday)
            day_index = most_active_day_query[0] - 1
        
        if 0 <= day_index < 7:
            most_active_day = days[day_index]
    # Prepare user data for AI
    user_data = {
        "group_count": group_count,
        "message_count": message_count,
        "total_tasks": total_tasks,
        "completed_tasks": completed_tasks,
        "engagement_score": engagement_score,
        "most_active_day": most_active_day,
        "level": current_user.level.value if current_user.level else "University",
        "program": current_user.program
    }
    
    # Get AI-powered personal insights
    ai_insights = await ai_service.analyze_personal_insights(user_data)
    
    return schemas.SuccessResponse(
        message="AI-powered personal insights",
        data={
            "group_count": group_count,
            "message_count": message_count,
            "total_tasks": total_tasks,
            "completed_tasks": completed_tasks,
            "engagement_score": engagement_score,
            "most_active_day": most_active_day,
            "insights": ai_insights["insights"],
            "ai_coach": {
                "assessment": ai_insights["assessment"],
                "recommendations": ai_insights["recommendations"],
                "motivational_message": ai_insights["motivational_message"],
                "study_strategies": ai_insights["study_strategies"]
            }
        }
    )


@app.get("/api/ai/recommendations", response_model=schemas.SuccessResponse)
async def ai_recommendations(
    context: str = "study_time",
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get AI-powered personalized recommendations"""
    from ai_service import ai_service
    
    print(f"🤖 Getting personalized recommendations for context: {context}")
    
    # Get user data for personalization
    group_count = db.query(func.count(models.GroupMember.id)).filter(
        models.GroupMember.user_id == current_user.id
    ).scalar() or 0
    
    message_count = db.query(func.count(models.Message.id)).filter(
        models.Message.user_id == current_user.id
    ).scalar() or 0
    
    user_group_ids = db.query(models.GroupMember.group_id).filter(
        models.GroupMember.user_id == current_user.id
    ).subquery()
    
    total_tasks = db.query(func.count(models.Task.id)).filter(
        models.Task.group_id.in_(user_group_ids)
    ).scalar() or 0
    
    completed_tasks = db.query(func.count(models.Task.id)).filter(
        models.Task.group_id.in_(user_group_ids),
        models.Task.status == models.TaskStatus.COMPLETED
    ).scalar() or 0
    
    engagement_score = 0
    if group_count > 0:
        engagement_score = min(100, ((message_count // 10) + (completed_tasks * 5)) // group_count)
    
    user_data = {
        "group_count": group_count,
        "message_count": message_count,
        "total_tasks": total_tasks,
        "completed_tasks": completed_tasks,
        "engagement_score": engagement_score,
        "level": current_user.level.value if current_user.level else "University",
        "program": current_user.program
    }
    
    # Get AI-powered recommendations
    recommendations = await ai_service.get_personalized_recommendations(context, user_data)
    
    return schemas.SuccessResponse(
        message="AI-powered recommendations",
        data={
            "recommendations": recommendations,
            "context": context
        }
    )
@app.get("/api/ai/overall-insights", response_model=schemas.SuccessResponse)
async def overall_insights(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get AI-powered overall insights for all user's groups"""
    from ai_service import ai_service
    
    print(f"🤖 Getting overall AI insights for user: {current_user.id}")
    
    # Get user's groups
    user_groups = db.query(models.Group).join(
        models.GroupMember, models.Group.id == models.GroupMember.group_id
    ).filter(
        models.GroupMember.user_id == current_user.id
    ).all()
    
    has_groups = len(user_groups) > 0
    
    if not has_groups:
        return schemas.SuccessResponse(
            message="Overall insights",
            data={
                "has_groups": False,
                "message": "Join groups to see AI-powered insights",
                "insights": {},
                "ai_analysis": {}
            }
        )
    
    # Calculate metrics
    total_messages = 0
    total_members = 0
    total_tasks = 0
    completed_tasks = 0
    
    for group in user_groups:
        message_count = db.query(func.count(models.Message.id)).filter(
            models.Message.group_id == group.id
        ).scalar() or 0
        total_messages += message_count
        
        member_count = db.query(func.count(models.GroupMember.id)).filter(
            models.GroupMember.group_id == group.id
        ).scalar() or 0
        total_members += member_count
    
    total_tasks = db.query(func.count(models.Task.id)).filter(
        models.Task.group_id.in_([g.id for g in user_groups])
    ).scalar() or 0
    
    completed_tasks = db.query(func.count(models.Task.id)).filter(
        models.Task.group_id.in_([g.id for g in user_groups]),
        models.Task.status == models.TaskStatus.COMPLETED
    ).scalar() or 0
    
    # Calculate scores
    engagement_rate = 0
    if total_members > 0:
        engagement_rate = min(100, (total_messages * 10) // total_members)
    
    task_completion_rate = 0
    if total_tasks > 0:
        task_completion_rate = (completed_tasks * 100) // total_tasks
    
    collaboration_score = (engagement_rate + task_completion_rate) // 2
    
    # Prepare data for AI analysis
    overall_data = {
        "total_groups": len(user_groups),
        "total_messages": total_messages,
        "total_tasks": total_tasks,
        "completed_tasks": completed_tasks,
        "engagement_rate": engagement_rate,
        "collaboration_score": collaboration_score
    }
    
    # Get AI analysis
    ai_analysis = await ai_service.get_overall_insights_analysis(overall_data)
    
    return schemas.SuccessResponse(
        message="AI-powered overall insights",
        data={
            "has_groups": True,
            "insights": {
                "engagement_rate": engagement_rate,
                "engagement_description": f"Your engagement rate is {engagement_rate}% across {len(user_groups)} groups",
                "peak_activity": "Based on your usage patterns",
                "collaboration_score": collaboration_score,
                "collaboration_description": f"Your collaboration score is {collaboration_score}/100",
                "total_groups": len(user_groups),
                "total_messages": total_messages,
                "total_tasks": total_tasks,
                "completed_tasks": completed_tasks
            },
            "ai_analysis": ai_analysis
        }
    )


# Add to main.py - AI File Summarization Endpoints

@app.post("/api/ai/summarize-file")
async def summarize_file(
    file: UploadFile = File(...),
    current_user: models.User = Depends(get_current_user),
):
    """Summarize an uploaded file using AI"""
    from ai_service import ai_service
    
    # Save the uploaded file temporarily
    import tempfile
    import os
    
    # Create temp directory if not exists
    temp_dir = "temp_uploads"
    os.makedirs(temp_dir, exist_ok=True)
    
    # Save file
    temp_path = os.path.join(temp_dir, file.filename)
    
    content = await file.read()
    with open(temp_path, "wb") as f:
        f.write(content)
    
    try:
        # Use the bot to summarize the file
        summary = await ai_service.upload_and_summarize_file(temp_path)
        
        # Clean up
        os.remove(temp_path)
        
        return schemas.SuccessResponse(
            message="File summarized successfully",
            data={"summary": summary}
        )
    except Exception as e:
        # Clean up on error
        if os.path.exists(temp_path):
            os.remove(temp_path)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to summarize file: {str(e)}"
        )

@app.post("/api/ai/summarize-text")
async def summarize_text(
    request: schemas.SummarizeTextRequest,
    current_user: models.User = Depends(get_current_user),
):
    """Summarize text content using AI"""
    from ai_service import ai_service
    
    try:
        summary = await ai_service.summarize_text(request.text)
        return schemas.SuccessResponse(
            message="Text summarized successfully",
            data={"summary": summary}
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to summarize text: {str(e)}"
        )
# In main.py - Update the ai_mention endpoint

@app.post("/api/ai/mention", response_model=schemas.SuccessResponse)
async def ai_mention(
    request: schemas.AIMentionRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Handle @ai mentions in chat"""
    from ai_service import ai_service
    import asyncio
    
    print(f"🤖 AI mention from user: {current_user.id}")
    print(f"📝 Message: {request.message}")
    
    # Get group context if group_id provided
    group_context = ""
    if request.group_id:
        group = db.query(models.Group).filter(models.Group.id == request.group_id).first()
        if group:
            group_context = f"Group: {group.name}"
    
    # Build user context
    user_context = f"Program: {current_user.program}"
    if current_user.level:
        level_value = current_user.level.value if hasattr(current_user.level, 'value') else current_user.level
        user_context += f", Level: {level_value}"
    
    try:
        # Call AI service with timeout
        result = await asyncio.wait_for(
            ai_service.get_tagged_response(
                message=request.message,
                group_context=group_context,
                user_context=user_context
            ),
            timeout=45.0  # 45 second timeout
        )
        
        return schemas.SuccessResponse(
            message="AI response generated",
            data={"response": result}
        )
    except asyncio.TimeoutError:
        print("❌ AI service timeout")
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="AI service is taking too long. Please try again."
        )
    except Exception as e:
        print(f"❌ AI service error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"AI service error: {str(e)}"
        )

# ==================== Subscription Routes ====================

@app.get("/api/subscription/status", response_model=schemas.SuccessResponse)
async def get_subscription_status(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get current user's subscription status"""
    
    effective_tier = SubscriptionConfig.get_tier(current_user)
    
    # Update in DB if changed
    if current_user.subscription_tier != effective_tier:
        current_user.subscription_tier = effective_tier
        db.commit()
    
    # Get feature access list
    features = SubscriptionConfig.FEATURES.get(effective_tier, {})
    
    # Format features for display
    feature_list = []
    for key, value in features.items():
        feature_list.append({
            "name": key,
            "enabled": bool(value),
            "limit": value if isinstance(value, int) else None
        })
    
    # Calculate days left
    days_left = None
    if effective_tier == "trial" and current_user.trial_ends_at:
        delta = current_user.trial_ends_at - datetime.utcnow()
        days_left = delta.days if delta.total_seconds() > 0 else 0
    elif effective_tier == "premium" and current_user.subscription_expires_at:
        delta = current_user.subscription_expires_at - datetime.utcnow()
        days_left = delta.days if delta.total_seconds() > 0 else 0
    
    return schemas.SuccessResponse(
        message="Subscription status retrieved",
        data={
            "tier": effective_tier,
            "tier_display": SubscriptionConfig.get_tier_display(effective_tier),
            "is_trial": effective_tier == "trial",
            "is_premium": effective_tier == "premium",
            "is_free": effective_tier == "free",
            "trial_started_at": current_user.trial_started_at.isoformat() if current_user.trial_started_at else None,
            "trial_ends_at": current_user.trial_ends_at.isoformat() if current_user.trial_ends_at else None,
            "subscription_expires_at": current_user.subscription_expires_at.isoformat() if current_user.subscription_expires_at else None,
            "days_left": days_left,
            "features": feature_list,
            "groups_created": current_user.groups_created_count or 0,
            "max_groups": SubscriptionConfig.get_limit(current_user, "group_create")
        }
    )


@app.post("/api/subscription/start-trial", response_model=schemas.SuccessResponse)
async def start_trial(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Start 14-day free trial"""
    
    if current_user.subscription_tier == "trial" and current_user.trial_ends_at:
        if datetime.utcnow() < current_user.trial_ends_at:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="You already have an active trial"
            )
    
    SubscriptionConfig.start_trial(current_user)
    db.commit()
    
    return schemas.SuccessResponse(
        message="Trial started successfully!",
        data={
            "tier": "trial",
            "trial_ends_at": current_user.trial_ends_at.isoformat(),
            "days_left": 14
        }
    )


@app.post("/api/subscription/upgrade", response_model=schemas.SuccessResponse)
async def upgrade_to_premium(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Upgrade to premium (placeholder - integrate with payment later)"""
    
    SubscriptionConfig.upgrade_to_premium(current_user, days=30)
    db.commit()
    
    return schemas.SuccessResponse(
        message="Upgraded to Premium successfully!",
        data={
            "tier": "premium",
            "expires_at": current_user.subscription_expires_at.isoformat(),
            "days_left": 30
        }
    )    



# main.py - Add these new endpoints

# Generate invite link for a group
@app.post("/api/groups/generate-invite", response_model=schemas.SuccessResponse)
async def generate_invite_link(
    request: Request,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Generate a new invite link for a group"""
    
    body = await request.json()
    group_id = body.get('group_id')
    
    if not group_id:
        raise HTTPException(status_code=400, detail="group_id is required")
    
    # Verify group exists and user is creator
    group = db.query(models.Group).filter(models.Group.id == group_id).first()
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")
    
    if group.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Only group creator can generate invite links")
    
    # Generate unique token
    import secrets
    token = secrets.token_urlsafe(32)
    
    # Create invite record
    invite = models.GroupInvite(
        group_id=group_id,
        token=token,
        created_by=current_user.id,
        expires_at=datetime.utcnow() + timedelta(days=7),
        max_uses=100,
        uses=0
    )
    db.add(invite)
    db.commit()
    
    # Create deep link URL
    deep_link = f"studyapp://join-group?token={token}"
    
    return schemas.SuccessResponse(
        message="Invite link generated successfully",
        data={
            "invite_link": deep_link,
            "token": token,
            "expires_in_days": 7,
            "max_uses": 100
        }
    )


# Join group using invite token
@app.post("/api/groups/join-by-token", response_model=schemas.SuccessResponse)
async def join_group_by_token(
    request: Request,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Join a group using an invite token from deep link"""
    
    body = await request.json()
    token = body.get('token')
    
    if not token:
        raise HTTPException(status_code=400, detail="Token is required")
    
    # Find valid invite
    invite = db.query(models.GroupInvite).filter(
        models.GroupInvite.token == token,
        models.GroupInvite.expires_at > datetime.utcnow(),
        models.GroupInvite.uses < models.GroupInvite.max_uses
    ).first()
    
    if not invite:
        raise HTTPException(status_code=404, detail="Invalid or expired invite link")
    
    # Check if user is already a member
    existing_member = db.query(models.GroupMember).filter(
        models.GroupMember.group_id == invite.group_id,
        models.GroupMember.user_id == current_user.id
    ).first()
    
    if existing_member:
        group = db.query(models.Group).filter(models.Group.id == invite.group_id).first()
        return schemas.SuccessResponse(
            message="You are already a member of this group",
            data={
                "group_id": invite.group_id,
                "group_name": group.name if group else "Group",
                "already_member": True
            }
        )
    
    # Get group details
    group = db.query(models.Group).filter(models.Group.id == invite.group_id).first()
    
    # Check group restrictions
    can_join, restriction_message, _ = GroupCRUD.can_user_join_group(db, group.id, current_user)
    
    if not can_join:
        raise HTTPException(status_code=403, detail=restriction_message)
    
    # Add user to group
    member = models.GroupMember(
        group_id=invite.group_id,
        user_id=current_user.id
    )
    db.add(member)
    
    # Increment invite usage
    invite.uses += 1
    db.commit()
    
    return schemas.SuccessResponse(
        message="Successfully joined the group",
        data={
            "group_id": invite.group_id,
            "group_name": group.name if group else "Group",
            "already_member": False
        }
    )


# Get invite link info (for displaying in dialog)
@app.get("/api/groups/invite-info", response_model=schemas.SuccessResponse)
async def get_invite_info(
    group_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get invite link information for a group"""
    
    group = db.query(models.Group).filter(models.Group.id == group_id).first()
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")
    
    if group.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Only group creator can view invite info")
    
    # Get the most recent valid invite
    invite = db.query(models.GroupInvite).filter(
        models.GroupInvite.group_id == group_id,
        models.GroupInvite.expires_at > datetime.utcnow(),
        models.GroupInvite.uses < models.GroupInvite.max_uses
    ).order_by(models.GroupInvite.created_at.desc()).first()
    
    if not invite:
        return schemas.SuccessResponse(
            message="No active invite link",
            data={
                "has_invite": False,
                "invite_link": None,
                "token": None,
                "expires_at": None,
                "max_uses": None,
                "uses": None
            }
        )
    
    deep_link = f"studyapp://join-group?token={invite.token}"
    
    return schemas.SuccessResponse(
        message="Invite info retrieved",
        data={
            "has_invite": True,
            "invite_link": deep_link,
            "token": invite.token,
            "expires_at": invite.expires_at.isoformat(),
            "max_uses": invite.max_uses,
            "uses": invite.uses
        }
    )


# Revoke/delete invite link
@app.delete("/api/groups/revoke-invite", response_model=schemas.SuccessResponse)
async def revoke_invite_link(
    group_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Revoke/delete the invite link for a group"""
    
    group = db.query(models.Group).filter(models.Group.id == group_id).first()
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")
    
    if group.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Only group creator can revoke invite links")
    
    # Delete all active invites for this group
    db.query(models.GroupInvite).filter(
        models.GroupInvite.group_id == group_id,
        models.GroupInvite.expires_at > datetime.utcnow()
    ).delete()
    db.commit()
    
    return schemas.SuccessResponse(
        message="Invite link revoked successfully",
        data={}
    )
# ==================== Health Check ====================

@app.get("/health", response_model=schemas.SuccessResponse)
async def health_check(db: Session = Depends(get_db)):
    """Health check endpoint"""
    try:
        # Test database connection
        db.execute("SELECT 1").first()
        db_status = "connected"
    except Exception as e:
        db_status = f"error: {str(e)}"
    
    return schemas.SuccessResponse(
        message="API is running",
        data={
            "status": "healthy",
            "timestamp": datetime.utcnow().isoformat(),
            "database": db_status,
            "environment": settings.APP_ENV
        }
    )