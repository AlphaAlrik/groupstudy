from unittest import case

from sqlalchemy.orm import Session, aliased
from sqlalchemy import func, and_, or_, case, distinct
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta
import json

import models
import schemas
from auth import AuthHandler

# User CRUD
class UserCRUD:
    @staticmethod
    def get_user(db: Session, user_id: int) -> Optional[models.User]:
        return db.query(models.User).filter(models.User.id == user_id).first()
    
    @staticmethod
    def get_user_by_reg_number(db: Session, reg_number: str) -> Optional[models.User]:
        return db.query(models.User).filter(models.User.reg_number == reg_number).first()
    
    @staticmethod
    def get_user_by_email(db: Session, email: str) -> Optional[models.User]:
        return db.query(models.User).filter(models.User.email == email).first()
    
    @staticmethod
    def get_users(db: Session, skip: int = 0, limit: int = 100):
        return db.query(models.User).offset(skip).limit(limit).all()
    
    @staticmethod
    def get_class_reps(db: Session, current_user_id: int):
        """Get all users (formerly class reps) - now returns empty"""
        # Return empty list since we no longer have class reps
        return []
    
    @staticmethod
    def get_chat_users(db: Session, current_user_id: int, role_filter: str = "all"):
        """Get all users for chat with filters"""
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
                    models.DirectMessage.recipient_id == current_user_id,
                    models.DirectMessage.is_read == False
                )
            ).label("unread_count"),
            (
                db.query(func.max(models.DirectMessage.created_at))
                .filter(
                    or_(
                        and_(
                            models.DirectMessage.sender_id == models.User.id,
                            models.DirectMessage.recipient_id == current_user_id
                        ),
                        and_(
                            models.DirectMessage.sender_id == current_user_id,
                            models.DirectMessage.recipient_id == models.User.id
                        )
                    )
                )
            ).label("last_message_at")
        ).filter(models.User.id != current_user_id)
        
        # No role filtering - all users are students
        
        return query.order_by(
            func.coalesce(func.max("last_message_at"), models.User.name).desc()
        ).all()


    @staticmethod
    def create_user(db: Session, user: schemas.UserCreate) -> models.User:
        hashed_password = AuthHandler.get_password_hash(user.password)
        
        print(f"📦 Creating user with:")
        print(f"   university: {user.university} (type: {type(user.university)})")
        print(f"   level: {user.level} (type: {type(user.level)})")
        
        # Convert Pydantic enums to database enum values
        # The database expects the enum VALUE, not the enum object
        university_value = user.university.value if user.university else None
        level_value = user.level.value if user.level else None
        
        print(f"   university_value: {university_value}")
        print(f"   level_value: {level_value}")
        
        db_user = models.User(
            reg_number=user.reg_number,
            password=hashed_password,
            name=user.name,
            email=user.email,
            role=user.role,
            program=user.program,
            university=university_value,  # Use .value to get the string
            level=level_value,            # Use .value to get the string
        )
        db.add(db_user)
        db.commit()
        db.refresh(db_user)
        
        print(f"✅ User created in DB: university={db_user.university}, level={db_user.level}")
        
        return db_user
    
    @staticmethod
    def update_user(db: Session, user_id: int, user_update: schemas.UserUpdate) -> Optional[models.User]:
        user = db.query(models.User).filter(models.User.id == user_id).first()
        if user:
            update_data = user_update.dict(exclude_unset=True)
            for field, value in update_data.items():
                setattr(user, field, value)
            db.commit()
            db.refresh(user)
        return user
    
    @staticmethod
    def update_last_login(db: Session, user_id: int):
        user = db.query(models.User).filter(models.User.id == user_id).first()
        if user:
            user.last_login = datetime.utcnow()
            db.commit()
    
    @staticmethod
    def update_password(db: Session, user_id: int, new_password: str):
        user = db.query(models.User).filter(models.User.id == user_id).first()
        if user:
            user.password = AuthHandler.get_password_hash(new_password)
            db.commit()
    
    @staticmethod
    def verify_email(db: Session, email: str):
        user = db.query(models.User).filter(models.User.email == email).first()
        if user:
            user.email_verified = True
            db.commit()

# Class Rep Code CRUD


# OTP CRUD
class OTPCRUD:
    @staticmethod
    def create_otp(db: Session, email: str, otp: str, expires_at: datetime) -> models.OTPVerification:
        db_otp = models.OTPVerification(
            email=email,
            otp=otp,
            expires_at=expires_at
        )
        db.add(db_otp)
        db.commit()
        db.refresh(db_otp)
        return db_otp
    
# In crud.py, update the OTPCRUD.verify_otp method:
    @staticmethod
    def verify_otp(db: Session, email: str, otp: str) -> bool:
        # First, delete any expired OTPs
        db.query(models.OTPVerification).filter(
            models.OTPVerification.email == email,
            models.OTPVerification.expires_at <= datetime.utcnow()
        ).delete()
        db.commit()
        
        # Find the most recent unverified OTP
        record = db.query(models.OTPVerification).filter(
            models.OTPVerification.email == email,
            models.OTPVerification.otp == otp,
            models.OTPVerification.expires_at > datetime.utcnow(),
            models.OTPVerification.verified == False
        ).order_by(models.OTPVerification.created_at.desc()).first()
        
        if record:
            # Mark OTP as verified
            record.verified = True
            db.commit()
            
            # IMPORTANT: Update the user's email_verified field
            user = db.query(models.User).filter(models.User.email == email).first()
            if user:
                user.email_verified = True
                db.commit()
                print(f"✅ User {email} email_verified set to TRUE")
            
            return True
        
        print(f"❌ OTP verification failed for {email}")
        return False
    
    @staticmethod
    def invalidate_old_otps(db: Session, email: str):
        db.query(models.OTPVerification).filter(
            models.OTPVerification.email == email
        ).delete()
        db.commit()

# Password Reset CRUD
class PasswordResetCRUD:
    @staticmethod
    def create_reset_token(db: Session, user_id: int, token: str, expires_at: datetime) -> models.PasswordReset:
        # Delete existing tokens
        db.query(models.PasswordReset).filter(models.PasswordReset.user_id == user_id).delete()
        
        db_reset = models.PasswordReset(
            user_id=user_id,
            token=token,
            expires_at=expires_at
        )
        db.add(db_reset)
        db.commit()
        db.refresh(db_reset)
        return db_reset
    
    @staticmethod
    def get_valid_token(db: Session, token_hash: str) -> Optional[models.PasswordReset]:
        return db.query(models.PasswordReset).filter(
            models.PasswordReset.token == token_hash,
            models.PasswordReset.expires_at > datetime.utcnow()
        ).first()
    
    @staticmethod
    def delete_user_tokens(db: Session, user_id: int):
        db.query(models.PasswordReset).filter(models.PasswordReset.user_id == user_id).delete()
        db.commit()

# Group CRUD
# crud.py - Update GroupCRUD methods


# crud.py - Replace GroupCRUD class with this fixed version
class GroupCRUD:
    @staticmethod
    def can_user_join_group(db: Session, group_id: int, user: models.User) -> tuple[bool, str, dict]:
        """Check if a user can join a group based on restrictions."""
        group = db.query(models.Group).filter(models.Group.id == group_id).first()
        if not group:
            return False, "Group not found", {}
        
        restriction_details = {
            "university_restricted": group.university_restricted or True,
            "level_restricted": group.level_restricted or True,
            "program_restricted": group.program_restricted or False,
            "cross_school_visible": group.cross_school_visible or False,
            "allowed_universities": group.allowed_universities or [],
            "allowed_levels": group.allowed_levels or [],
            "allowed_programs": group.allowed_programs or [],
            "user_university": user.university.value if user.university else None,
            "user_level": user.level.value if user.level else None,
            "user_program": user.program,
        }
        
        # If cross-school visibility is enabled, skip university check
        if not group.cross_school_visible:
            if group.university_restricted and group.allowed_universities:
                if not user.university:
                    return False, "You need to set your university in your profile", restriction_details
                user_university_value = user.university.value if hasattr(user.university, 'value') else str(user.university)
                if user_university_value not in group.allowed_universities:
                    uni_names = ', '.join(group.allowed_universities)
                    return False, f"This group is restricted to students from: {uni_names}", restriction_details
        
        # Level restriction
        if group.level_restricted and group.allowed_levels:
            if not user.level:
                return False, "You need to set your study level in your profile", restriction_details
            user_level_value = user.level.value if hasattr(user.level, 'value') else str(user.level)
            if user_level_value not in group.allowed_levels:
                return False, f"This group is restricted to students at level(s): {', '.join(group.allowed_levels)}", restriction_details
        
        # Program restriction
        if group.program_restricted and group.allowed_programs:
            if user.program not in group.allowed_programs:
                return False, f"This group is restricted to students in: {', '.join(group.allowed_programs)}", restriction_details
        
        return True, "You can join this group", restriction_details

    @staticmethod
    def create_group(db: Session, group: schemas.GroupCreate, user_id: int) -> models.Group:
        db_group = models.Group(
            name=group.name,
            description=group.description,
            created_by=user_id,
            program=group.program,
            university_restricted=group.university_restricted,
            level_restricted=group.level_restricted,
            program_restricted=group.program_restricted,
            cross_school_visible=group.cross_school_visible,
            allowed_universities=group.allowed_universities,
            allowed_levels=group.allowed_levels,
            allowed_programs=group.allowed_programs
        )
        db.add(db_group)
        db.commit()
        db.refresh(db_group)
        
        # Add creator as member
        db_member = models.GroupMember(
            group_id=db_group.id,
            user_id=user_id
        )
        db.add(db_member)
        db.commit()
        
        return db_group

    @staticmethod
    def get_available_groups(db: Session, user: models.User, search: str = ""):
        """Get groups that the user hasn't joined yet - properly handles unrestricted groups"""
        from sqlalchemy import select
        
        # Get IDs of groups the user is already in
        joined_subquery = select(models.GroupMember.group_id).where(
            models.GroupMember.user_id == user.id
        ).scalar_subquery()
        
        # Base query - get all active groups user hasn't joined
        query = db.query(
            models.Group,
            models.User.name.label("creator_name"),
            models.User.role.label("creator_role"),
            func.count(distinct(models.GroupMember.id)).label("member_count"),
            func.count(distinct(models.Message.id)).label("message_count")
        ).join(
            models.User, models.Group.created_by == models.User.id
        ).outerjoin(
            models.GroupMember, models.Group.id == models.GroupMember.group_id
        ).outerjoin(
            models.Message, models.Group.id == models.Message.group_id
        ).filter(
            models.Group.status == models.GroupStatus.ACTIVE,
            ~models.Group.id.in_(joined_subquery)  # User hasn't joined yet
        )
        
        # Build visibility conditions
        visibility_conditions = []
        
        # Condition 1: Cross-school visible groups are visible to everyone
        visibility_conditions.append(models.Group.cross_school_visible == True)
        
        # Condition 2: Groups with no university restrictions (university_restricted = False)
        visibility_conditions.append(models.Group.university_restricted == False)
        
        # Condition 3: User's university matches allowed_universities
        if user.university:
            user_university_value = user.university.value if hasattr(user.university, 'value') else str(user.university)
            visibility_conditions.append(
                models.Group.allowed_universities.contains([user_university_value])
            )
        
        # Apply visibility filter (OR of all conditions)
        query = query.filter(or_(*visibility_conditions))
        
        if search:
            query = query.filter(
                or_(
                    models.Group.name.contains(search),
                    models.Group.description.contains(search),
                    models.Group.program.contains(search)
                )
            )
        
        return query.group_by(models.Group.id, models.User.name, models.User.role).order_by(models.Group.created_at.desc()).all()

    @staticmethod
    def get_group(db: Session, group_id: int) -> Optional[models.Group]:
        return db.query(models.Group).filter(models.Group.id == group_id).first()

    @staticmethod
    def get_user_groups(db: Session, user_id: int, status: str = "all", search: str = ""):
        """Get all groups that a user is a member of"""
        query = db.query(
            models.Group,
            models.User.name.label("creator_name"),
            models.User.role.label("creator_role"),
            func.count(distinct(models.GroupMember.id)).label("member_count"),
            func.count(distinct(models.Message.id)).label("message_count"),
            func.sum(
                case(
                    (models.Task.status != models.TaskStatus.COMPLETED, 1),
                    else_=0
                )
            ).label("pending_tasks")
        ).join(
            models.GroupMember, models.Group.id == models.GroupMember.group_id
        ).join(
            models.User, models.Group.created_by == models.User.id
        ).outerjoin(
            models.Message, models.Group.id == models.Message.group_id
        ).outerjoin(
            models.Task, models.Group.id == models.Task.group_id
        ).filter(
            models.GroupMember.user_id == user_id
        )
        
        # Apply status filter correctly
        if status != "all":
            query = query.filter(models.Group.status == status)
        else:
            # Default: show active groups only
            # Use this instead - filter out INACTIVE groups only
            query = query.filter(models.Group.status == models.GroupStatus.ACTIVE)
            
        
        if search:
            query = query.filter(
                or_(
                    models.Group.name.contains(search),
                    models.Group.description.contains(search)
                )
            )
        
        # Group by all non-aggregated columns
        return query.group_by(
            models.Group.id, 
            models.User.name, 
            models.User.role
        ).order_by(models.Group.updated_at.desc()).all()

    @staticmethod
    def update_group(db: Session, group_id: int, group_update: schemas.GroupUpdate) -> Optional[models.Group]:
        group = db.query(models.Group).filter(models.Group.id == group_id).first()
        if group:
            update_data = group_update.dict(exclude_unset=True)
            for field, value in update_data.items():
                setattr(group, field, value)
            db.commit()
            db.refresh(group)
        return group

    @staticmethod
    def delete_group(db: Session, group_id: int):
        db.query(models.Group).filter(models.Group.id == group_id).delete()
        db.commit()

    @staticmethod
    def get_group_details(db: Session, group_id: int, user_id: int) -> Dict[str, Any]:
        group = db.query(models.Group).filter(models.Group.id == group_id).first()
        
        if not group:
            return None
        
        # Get members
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
            models.GroupMember.group_id == group_id
        ).order_by(models.GroupMember.joined_at).all()
        
        # Get recent messages
        recent_messages = db.query(
            models.Message
        ).filter(
            models.Message.group_id == group_id
        ).order_by(models.Message.created_at.desc()).limit(10).all()
        
        # Get pending tasks
        pending_tasks = db.query(
            models.Task,
            models.User.name.label("created_by_name")
        ).join(
            models.User, models.Task.created_by == models.User.id
        ).filter(
            models.Task.group_id == group_id,
            models.Task.status != models.TaskStatus.COMPLETED
        ).order_by(models.Task.due_date).limit(5).all()
        
        # Get statistics
        total_messages = db.query(func.count(models.Message.id)).filter(models.Message.group_id == group_id).scalar() or 0
        total_tasks = db.query(func.count(models.Task.id)).filter(models.Task.group_id == group_id).scalar() or 0
        completed_tasks = db.query(func.count(models.Task.id)).filter(
            models.Task.group_id == group_id,
            models.Task.status == models.TaskStatus.COMPLETED
        ).scalar() or 0
        
        return {
            "group": group,
            "members": members,
            "recent_messages": recent_messages,
            "pending_tasks": pending_tasks,
            "statistics": {
                "total_messages": total_messages,
                "total_tasks": total_tasks,
                "completed_tasks": completed_tasks
            }
        }


# Message CRUD
class MessageCRUD:
    @staticmethod
    def create_message(db: Session, group_id: int, user_id: int, content: str, 
                       message_type: str = "text", file_url: str = None, 
                       file_name: str = None, file_size: int = None) -> models.Message:
        db_message = models.Message(
            group_id=group_id,
            user_id=user_id,
            content=content,
            message_type=message_type,
            file_url=file_url,
            file_name=file_name,
            file_size=file_size,
            reactions={}
        )
        db.add(db_message)
        db.commit()
        db.refresh(db_message)
        
        # Update group timestamp
        db.query(models.Group).filter(models.Group.id == group_id).update(
            {"updated_at": datetime.utcnow()}
        )
        db.commit()
        
        return db_message
    
    @staticmethod
    def get_group_messages(db: Session, group_id: int, limit: int = 50, offset: int = 0):
        return db.query(
            models.Message,
            models.User.name.label("user_name"),
            models.User.profile_pic.label("user_profile_pic"),
            models.User.role.label("user_role")
        ).join(
            models.User, models.Message.user_id == models.User.id
        ).filter(
            models.Message.group_id == group_id
        ).order_by(
            models.Message.created_at.desc()
        ).offset(offset).limit(limit).all()
    
    @staticmethod
    def add_reaction(db: Session, message_id: int, user_id: int, emoji: str) -> Dict[str, Any]:
        message = db.query(models.Message).filter(models.Message.id == message_id).first()
        
        if not message:
            return None
        
        reactions = message.reactions or {}
        
        if emoji not in reactions:
            reactions[emoji] = []
        
        user_id_str = str(user_id)
        action = "added"
        
        if user_id_str in reactions[emoji]:
            reactions[emoji].remove(user_id_str)
            if not reactions[emoji]:
                del reactions[emoji]
            action = "removed"
        else:
            reactions[emoji].append(user_id_str)
        
        message.reactions = reactions
        db.commit()
        
        return {
            "message_id": message_id,
            "reactions": reactions,
            "action": action
        }

# Direct Message CRUD
class DirectMessageCRUD:
    @staticmethod
    def send_message(db: Session, sender_id: int, recipient_id: int, content: str,
                     message_type: str = "text", file_url: str = None, 
                     file_name: str = None, file_size: int = None) -> models.DirectMessage:
        db_message = models.DirectMessage(
            sender_id=sender_id,
            recipient_id=recipient_id,
            content=content,
            message_type=message_type,
            file_url=file_url,
            file_name=file_name,
            file_size=file_size
        )
        db.add(db_message)
        db.commit()
        db.refresh(db_message)
        return db_message
    
    @staticmethod
    def get_conversation(db: Session, user1_id: int, user2_id: int, limit: int = 50, offset: int = 0):
        """Get direct messages between two users"""
        from sqlalchemy import or_, and_
        
        # Use aliases for the users table
        sender_alias = aliased(models.User, name="sender")
        recipient_alias = aliased(models.User, name="recipient")
        
        messages = db.query(
            models.DirectMessage,
            sender_alias.name.label("user_name"),
            sender_alias.profile_pic.label("user_profile_pic"),
            recipient_alias.name.label("recipient_name"),
            recipient_alias.profile_pic.label("recipient_pic")
        ).join(
            sender_alias, models.DirectMessage.sender_id == sender_alias.id
        ).join(
            recipient_alias, models.DirectMessage.recipient_id == recipient_alias.id
        ).filter(
            or_(
                and_(
                    models.DirectMessage.sender_id == user1_id,
                    models.DirectMessage.recipient_id == user2_id
                ),
                and_(
                    models.DirectMessage.sender_id == user2_id,
                    models.DirectMessage.recipient_id == user1_id
                )
            )
        ).order_by(
            models.DirectMessage.created_at.desc()
        ).offset(offset).limit(limit).all()
        
        # Mark messages as read
        db.query(models.DirectMessage).filter(
            models.DirectMessage.recipient_id == user1_id,
            models.DirectMessage.sender_id == user2_id,
            models.DirectMessage.is_read == False
        ).update({"is_read": True})
        db.commit()
        
        return messages
        
    @staticmethod
    def get_conversation(db: Session, user1_id: int, user2_id: int, limit: int = 50, offset: int = 0):
        """Get direct messages between two users"""
        from sqlalchemy import or_, and_
        
        # Use aliases for the users table to avoid duplicate table error
        sender_alias = aliased(models.User, name="sender")
        recipient_alias = aliased(models.User, name="recipient")
        
        messages = db.query(
            models.DirectMessage,
            sender_alias.name.label("user_name"),
            sender_alias.profile_pic.label("user_profile_pic"),
            recipient_alias.name.label("recipient_name"),
            recipient_alias.profile_pic.label("recipient_pic")
        ).join(
            sender_alias, models.DirectMessage.sender_id == sender_alias.id
        ).join(
            recipient_alias, models.DirectMessage.recipient_id == recipient_alias.id
        ).filter(
            or_(
                and_(
                    models.DirectMessage.sender_id == user1_id,
                    models.DirectMessage.recipient_id == user2_id
                ),
                and_(
                    models.DirectMessage.sender_id == user2_id,
                    models.DirectMessage.recipient_id == user1_id
                )
            )
        ).order_by(
            models.DirectMessage.created_at.desc()
        ).offset(offset).limit(limit).all()
        
        # Mark messages as read
        db.query(models.DirectMessage).filter(
            models.DirectMessage.recipient_id == user1_id,
            models.DirectMessage.sender_id == user2_id,
            models.DirectMessage.is_read == False
        ).update({"is_read": True})
        db.commit()
        
        return messages

    @staticmethod
    def get_conversation_count(db: Session, user1_id: int, user2_id: int) -> int:
        return db.query(func.count(models.DirectMessage.id)).filter(
            or_(
                and_(
                    models.DirectMessage.sender_id == user1_id,
                    models.DirectMessage.recipient_id == user2_id
                ),
                and_(
                    models.DirectMessage.sender_id == user2_id,
                    models.DirectMessage.recipient_id == user1_id
                )
            )
        ).scalar()

# Typing Indicator CRUD
class TypingIndicatorCRUD:
    @staticmethod
    def update_typing(db: Session, group_id: int, user_id: int):
        indicator = db.query(models.TypingIndicator).filter(
            models.TypingIndicator.group_id == group_id,
            models.TypingIndicator.user_id == user_id
        ).first()
        
        if indicator:
            indicator.last_typed_at = datetime.utcnow()
        else:
            indicator = models.TypingIndicator(
                group_id=group_id,
                user_id=user_id
            )
            db.add(indicator)
        
        db.commit()
        return indicator
    
    @staticmethod
    def get_typing_users(db: Session, group_id: int, current_user_id: int):
        five_seconds_ago = datetime.utcnow() - timedelta(seconds=5)
        
        return db.query(
            models.TypingIndicator.user_id,
            models.User.name
        ).join(
            models.User, models.TypingIndicator.user_id == models.User.id
        ).filter(
            models.TypingIndicator.group_id == group_id,
            models.TypingIndicator.user_id != current_user_id,
            models.TypingIndicator.last_typed_at > five_seconds_ago
        ).all()

# Task CRUD
class TaskCRUD:
    @staticmethod
    def create_task(db: Session, task: schemas.TaskCreate, user_id: int) -> models.Task:
        db_task = models.Task(
            group_id=task.group_id,
            created_by=user_id,
            title=task.title,
            description=task.description,
            due_date=task.due_date,
            task_type=task.task_type,
            priority=task.priority
        )
        db.add(db_task)
        db.commit()
        db.refresh(db_task)
        return db_task
    
    @staticmethod
    def get_group_tasks(db: Session, group_id: int, status: str = "all", task_type: str = "all"):
        query = db.query(
            models.Task,
            models.User.name.label("created_by_name")
        ).join(
            models.User, models.Task.created_by == models.User.id
        ).filter(models.Task.group_id == group_id)
        
        if status != "all":
            query = query.filter(models.Task.status == status)
        
        if task_type != "all":
            query = query.filter(models.Task.task_type == task_type)
        
        # Update overdue tasks
        db.query(models.Task).filter(
            models.Task.group_id == group_id,
            models.Task.status.in_([models.TaskStatus.PENDING, models.TaskStatus.IN_PROGRESS]),
            models.Task.due_date < datetime.utcnow()
        ).update({"status": models.TaskStatus.OVERDUE})
        db.commit()
        
        return query.order_by(models.Task.due_date, models.Task.priority.desc()).all()
    @staticmethod
    def update_task(db: Session, task_id: int, task_update: schemas.TaskUpdate) -> Optional[models.Task]:
        """Update a task"""
        task = db.query(models.Task).filter(models.Task.id == task_id).first()
        if task:
            update_data = task_update.dict(exclude_unset=True)
            # Remove id from update data since we don't want to change the ID
            if 'id' in update_data:
                del update_data['id']
                
            print(f"📝 Updating task {task_id} with: {update_data}")
            
            for field, value in update_data.items():
                setattr(task, field, value)
            db.commit()
            db.refresh(task)
            print(f"✅ Task {task_id} updated successfully")
        return task

# Event CRUD
class EventCRUD:
    @staticmethod
    def create_event(db: Session, event: schemas.EventCreate, user_id: int) -> models.Event:
        db_event = models.Event(
            created_by=user_id,
            group_id=event.group_id,
            title=event.title,
            description=event.description,
            event_date=event.event_date,
            event_type=event.event_type,
            location=event.location,
            is_online=event.is_online,
            meeting_url=event.meeting_url,
            reminder_minutes=event.reminder_minutes
        )
        db.add(db_event)
        db.commit()
        db.refresh(db_event)
        
        # Add creator as participant
        db_participant = models.EventParticipant(
            event_id=db_event.id,
            user_id=user_id,
            status=models.EventParticipantStatus.GOING
        )
        db.add(db_participant)
        db.commit()
        
        return db_event
    # In crud.py - Update EventCRUD.get_events

    @staticmethod
    def get_events(db: Session, user_id: int, group_id: int = None, 
                event_type: str = "all", from_date: str = None, to_date: str = None):
        query = db.query(
            models.Event,
            models.User.name.label("creator_name"),
            func.count(models.EventParticipant.id.distinct()).label("participant_count"),
            models.EventParticipant.status.label("my_status")
        ).join(
            models.User, models.Event.created_by == models.User.id
        ).outerjoin(
            models.EventParticipant,
            and_(
                models.Event.id == models.EventParticipant.event_id,
                models.EventParticipant.user_id == user_id
            )
        )
        
        # Fix: Don't filter by participant here
        # Just filter by group membership and date ranges
        
        if group_id:
            query = query.filter(models.Event.group_id == group_id)
        else:
            # Get groups the user is a member of
            user_group_ids = db.query(models.GroupMember.group_id).filter(
                models.GroupMember.user_id == user_id
            ).subquery()
            query = query.filter(
                or_(
                    models.Event.group_id == None,
                    models.Event.group_id.in_(user_group_ids)
                )
            )
        
        if event_type != "all":
            query = query.filter(models.Event.event_type == event_type)
        
        if from_date:
            query = query.filter(models.Event.event_date >= from_date)
        
        if to_date:
            query = query.filter(models.Event.event_date <= to_date)
        
        return query.group_by(models.Event.id).order_by(models.Event.event_date).all()

        
    @staticmethod
    def update_event(db: Session, event_id: int, event_update: schemas.EventUpdate) -> Optional[models.Event]:
        event = db.query(models.Event).filter(models.Event.id == event_id).first()
        if event:
            update_data = event_update.dict(exclude_unset=True)
            for field, value in update_data.items():
                setattr(event, field, value)
            db.commit()
            db.refresh(event)
        return event
    
    @staticmethod
    def delete_event(db: Session, event_id: int):
        db.query(models.Event).filter(models.Event.id == event_id).delete()
        db.commit()

# Invite CRUD# Invite CRUD - DISABLED (using invite links instead)
class InviteCRUD:
    @staticmethod
    def create_invite(db: Session, group_id: int, invited_by: int, invited_user: int):
        """Disabled - using invite links instead"""
        return None
    
    @staticmethod
    def get_user_invites(db: Session, user_id: int, status: str = "pending"):
        """Disabled - using invite links instead"""
        return []
    
    @staticmethod
    def respond_to_invite(db: Session, invite_id: int, action: str):
        """Disabled - using invite links instead"""
        return None
    
# Notification CRUD
class NotificationCRUD:
    @staticmethod
    def create_notification(db: Session, user_id: int, title: str, message: str,
                            type: str = "system", reference_id: int = None, reference_type: str = None):
        db_notif = models.Notification(
            user_id=user_id,
            title=title,
            message=message,
            type=type,
            reference_id=reference_id,
            reference_type=reference_type
        )
        db.add(db_notif)
        db.commit()
        return db_notif
    
    @staticmethod
    def get_user_notifications(db: Session, user_id: int, unread_only: bool = False, 
                               limit: int = 50, offset: int = 0):
        query = db.query(models.Notification).filter(models.Notification.user_id == user_id)
        
        if unread_only:
            query = query.filter(models.Notification.is_read == False)
        
        return query.order_by(models.Notification.created_at.desc()).offset(offset).limit(limit).all()
    
    @staticmethod
    def get_unread_count(db: Session, user_id: int) -> int:
        return db.query(func.count(models.Notification.id)).filter(
            models.Notification.user_id == user_id,
            models.Notification.is_read == False
        ).scalar()
    
    @staticmethod
    def mark_as_read(db: Session, user_id: int, notification_ids: List[int] = None):
        query = db.query(models.Notification).filter(models.Notification.user_id == user_id)
        
        if notification_ids:
            query = query.filter(models.Notification.id.in_(notification_ids))
        
        query.update({"is_read": True})
        db.commit()

# Activity CRUD
class ActivityCRUD:
    @staticmethod
    def create_activity(db: Session, user_id: int, activity_type: str, 
                        description: str, reference_id: int = None, reference_type: str = None):
        db_activity = models.ActivityFeed(
            user_id=user_id,
            activity_type=activity_type,
            description=description,
            reference_id=reference_id,
            reference_type=reference_type
        )
        db.add(db_activity)
        db.commit()
        return db_activity
    
    @staticmethod
    def get_user_activities(db: Session, user_id: int, limit: int = 20, offset: int = 0):
        return db.query(models.ActivityFeed).filter(
            models.ActivityFeed.user_id == user_id
        ).order_by(
            models.ActivityFeed.created_at.desc()
        ).offset(offset).limit(limit).all()

# Add to crud.py

class DocumentCRUD:
    @staticmethod
    def add_document(db: Session, group_id: int, message_id: int, user_id: int,
                     file_name: str, file_url: str, file_size: int = None,
                     file_type: str = None, mime_type: str = None) -> models.GroupDocument:
        """Add a document record when a file is shared in group"""
        doc = models.GroupDocument(
            group_id=group_id,
            message_id=message_id,
            user_id=user_id,
            file_name=file_name,
            file_url=file_url,
            file_size=file_size,
            file_type=file_type,
            mime_type=mime_type
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)
        return doc
    
    @staticmethod
    def get_group_documents(db: Session, group_id: int, file_type: str = None) -> List[models.GroupDocument]:
        """Get all documents for a group, optionally filtered by type"""
        query = db.query(models.GroupDocument).filter(
            models.GroupDocument.group_id == group_id
        ).order_by(models.GroupDocument.uploaded_at.desc())
        
        if file_type and file_type != 'all':
            query = query.filter(models.GroupDocument.file_type == file_type)
        
        return query.all()
    
    @staticmethod
    def get_document_by_id(db: Session, doc_id: int) -> Optional[models.GroupDocument]:
        return db.query(models.GroupDocument).filter(models.GroupDocument.id == doc_id).first()
    
    @staticmethod
    def delete_document(db: Session, doc_id: int):
        """Delete a document record"""
        db.query(models.GroupDocument).filter(models.GroupDocument.id == doc_id).delete()
        db.commit()