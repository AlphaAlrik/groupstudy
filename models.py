from sqlalchemy import Column, Integer, String, Text, Boolean, DateTime, ForeignKey, Enum, JSON, TIMESTAMP, UniqueConstraint
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
import enum
from datetime import datetime

from database import Base
# models.py - Add at the top after imports

from sqlalchemy import Enum as SQLEnum
from config import settings

# For SQLite, use String instead of Enum for compatibility
if settings.APP_ENV == "development":
    # SQLite doesn't properly support ENUM, use String instead
    def get_enum_column(enum_class):
        return String(50)
else:
    def get_enum_column(enum_class):
        return SQLEnum(enum_class)
# Enums
class MessageType(str, Enum):
    TEXT = "text"
    FILE = "file"
    IMAGE = "image"
    DOCUMENT = "document"
    VOICE = "voice"
    VIDEO = "video"

class UserRole(str, enum.Enum):
    STUDENT = "student"

class GroupStatus(str, enum.Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"

class MessageTypeEnum(str, enum.Enum):
    TEXT = "text"
    VOICE = "voice"
    DOCUMENT = "document"
    SYSTEM = "system"
    FILE = "file"  # ADD THIS LINE
    IMAGE = "image" 

class InviteStatus(str, enum.Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"

class TaskStatus(str, enum.Enum):
    PENDING = "pending"
    IN_PROGRESS = "in-progress"
    COMPLETED = "completed"
    OVERDUE = "overdue"

class TaskPriority(str, enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

class TaskType(str, enum.Enum):
    ASSIGNMENT = "assignment"
    PRESENTATION = "presentation"
    STUDY = "study"
    OTHER = "other"

class EventType(str, enum.Enum):
    MEETING = "meeting"
    DEADLINE = "deadline"
    STUDY_SESSION = "study-session"
    EXAM = "exam"
    OTHER = "other"

class EventParticipantStatus(str, enum.Enum):
    GOING = "going"
    MAYBE = "maybe"
    NOT_GOING = "not-going"

class DayOfWeek(str, enum.Enum):
    MONDAY = "Monday"
    TUESDAY = "Tuesday"
    WEDNESDAY = "Wednesday"
    THURSDAY = "Thursday"
    FRIDAY = "Friday"
    SATURDAY = "Saturday"
    SUNDAY = "Sunday"

class NotificationType(str, enum.Enum):
    INVITE = "invite"
    MESSAGE = "message"
    TASK = "task"
    EVENT = "event"
    SYSTEM = "system"

class ActivityType(str, enum.Enum):
    GROUP_JOIN = "group_join"
    MESSAGE_SENT = "message_sent"
    TASK_CREATED = "task_created"
    TASK_COMPLETED = "task_completed"
    EVENT_CREATED = "event_created"
    DOCUMENT_SHARED = "document_shared"
    PASSWORD_RESET = "password_reset"

class University(str, enum.Enum):
    CUT = "CUT"
    HIT = "HIT" 
    UZ = "UZ"
    NUST = "NUST"
    MSU = "MSU"
    AU = "AU"

class StudyLevel(str, enum.Enum):
    LEVEL_1_1 = "1.1"
    LEVEL_1_2 = "1.2"
    LEVEL_2_1 = "2.1"
    LEVEL_2_2 = "2.2"
    LEVEL_3_1 = "3.1"
    LEVEL_3_2 = "3.2"
    LEVEL_4_1 = "4.1"
    LEVEL_4_2 = "4.2"


# Models
class User(Base):
    __tablename__ = "users"
    
    id = Column(Integer, primary_key=True, index=True)
    reg_number = Column(String(50), unique=True, nullable=False, index=True)
    password = Column(String(255), nullable=False)
    name = Column(String(100), nullable=False)
    email = Column(String(100), unique=True, nullable=False, index=True)
    email_verified = Column(Boolean, default=False)
    role = Column(Enum(UserRole), nullable=False, default=UserRole.STUDENT)
    program = Column(String(100), nullable=False)
    university = Column(Enum(University), nullable=True)
    level = Column(Enum(StudyLevel), nullable=True)
    bio = Column(Text, nullable=True)
    profile_pic = Column(String(255), nullable=True)
    theme = Column(String(20), default="light")
    notification_enabled = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    last_login = Column(DateTime(timezone=True), nullable=True)
    
    # ========== SUBSCRIPTION FIELDS ==========
    subscription_tier = Column(String(20), default="trial")
    trial_started_at = Column(DateTime(timezone=True), nullable=True)
    trial_ends_at = Column(DateTime(timezone=True), nullable=True)
    subscription_expires_at = Column(DateTime(timezone=True), nullable=True)
    groups_created_count = Column(Integer, default=0)
    # =========================================
    
    # Relationships
    created_groups = relationship("Group", back_populates="creator")
    group_memberships = relationship("GroupMember", back_populates="user")
    messages = relationship("Message", back_populates="user")
    direct_messages_sent = relationship("DirectMessage", foreign_keys="DirectMessage.sender_id", back_populates="sender")
    direct_messages_received = relationship("DirectMessage", foreign_keys="DirectMessage.recipient_id", back_populates="recipient")
    typing_indicators = relationship("TypingIndicator", back_populates="user")
    tasks_created = relationship("Task", back_populates="created_by_user")
    events_created = relationship("Event", back_populates="creator")
    event_participations = relationship("EventParticipant", back_populates="user")
    timetables = relationship("StudyTimetable", back_populates="user")
    activities = relationship("ActivityFeed", back_populates="user")
    notifications = relationship("Notification", back_populates="user")
    ai_conversations = relationship("AIConversation", back_populates="user")


class OTPVerification(Base):
    __tablename__ = "otp_verifications"
    
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(100), nullable=False, index=True)
    otp = Column(String(6), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    verified = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class PasswordReset(Base):
    __tablename__ = "password_resets"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token = Column(String(64), nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    user = relationship("User")


class Group(Base):
    __tablename__ = "groups"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    description = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    program = Column(String(100), nullable=False)
    status = Column(Enum(GroupStatus), default=GroupStatus.ACTIVE)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    university_restricted = Column(Boolean, default=True)
    level_restricted = Column(Boolean, default=True)
    program_restricted = Column(Boolean, default=False)
    cross_school_visible = Column(Boolean, default=False)
    allowed_universities = Column(JSON, nullable=True)
    allowed_programs = Column(JSON, nullable=True)
    allowed_levels = Column(JSON, nullable=True)
    
    creator = relationship("User", back_populates="created_groups")
    members = relationship("GroupMember", back_populates="group", cascade="all, delete-orphan")
    messages = relationship("Message", back_populates="group", cascade="all, delete-orphan")
    invites = relationship("GroupInvite", back_populates="group", cascade="all, delete-orphan")
    typing_indicators = relationship("TypingIndicator", back_populates="group", cascade="all, delete-orphan")
    tasks = relationship("Task", back_populates="group", cascade="all, delete-orphan")
    events = relationship("Event", back_populates="group", cascade="all, delete-orphan")


class GroupMember(Base):
    __tablename__ = "group_members"
    
    id = Column(Integer, primary_key=True, index=True)
    group_id = Column(Integer, ForeignKey("groups.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    joined_at = Column(DateTime(timezone=True), server_default=func.now())
    
    group = relationship("Group", back_populates="members")
    user = relationship("User", back_populates="group_memberships")
    
    __table_args__ = (UniqueConstraint('group_id', 'user_id', name='unique_member'),)


# class GroupInvite(Base):
#     __tablename__ = "group_invites"
    
#     id = Column(Integer, primary_key=True, index=True)
#     group_id = Column(Integer, ForeignKey("groups.id", ondelete="CASCADE"), nullable=False)
#     invited_by = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
#     invited_user = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
#     status = Column(Enum(InviteStatus), default=InviteStatus.PENDING)
#     created_at = Column(DateTime(timezone=True), server_default=func.now())
#     responded_at = Column(DateTime(timezone=True), nullable=True)
    
#     group = relationship("Group", back_populates="invites")
#     inviter = relationship("User", foreign_keys=[invited_by])
#     invitee = relationship("User", foreign_keys=[invited_user])
    
#     __table_args__ = (UniqueConstraint('group_id', 'invited_user', name='unique_invite'),)


class Message(Base):
    __tablename__ = "messages"
    
    id = Column(Integer, primary_key=True, index=True)
    group_id = Column(Integer, ForeignKey("groups.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    content = Column(Text, nullable=False)
    message_type = Column(Enum(MessageTypeEnum), default=MessageTypeEnum.TEXT)
    file_url = Column(String(255), nullable=True)
    file_name = Column(String(255), nullable=True)
    file_size = Column(Integer, nullable=True)
    reactions = Column(JSON, default={})
    is_edited = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    group = relationship("Group", back_populates="messages")
    user = relationship("User", back_populates="messages")


class DirectMessage(Base):
    __tablename__ = "direct_messages"
    
    id = Column(Integer, primary_key=True, index=True)
    sender_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    recipient_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    content = Column(Text, nullable=False)
    message_type = Column(Enum(MessageTypeEnum), default=MessageTypeEnum.TEXT)
    file_url = Column(String(255), nullable=True)
    file_name = Column(String(255), nullable=True)
    file_size = Column(Integer, nullable=True)
    is_read = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    sender = relationship("User", foreign_keys=[sender_id], back_populates="direct_messages_sent")
    recipient = relationship("User", foreign_keys=[recipient_id], back_populates="direct_messages_received")


class TypingIndicator(Base):
    __tablename__ = "typing_indicators"
    
    id = Column(Integer, primary_key=True, index=True)
    group_id = Column(Integer, ForeignKey("groups.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    last_typed_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    group = relationship("Group", back_populates="typing_indicators")
    user = relationship("User", back_populates="typing_indicators")
    
    __table_args__ = (UniqueConstraint('group_id', 'user_id', name='unique_typing'),)


class Task(Base):
    __tablename__ = "tasks"
    
    id = Column(Integer, primary_key=True, index=True)
    group_id = Column(Integer, ForeignKey("groups.id", ondelete="CASCADE"), nullable=False)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    due_date = Column(DateTime(timezone=True), nullable=False)
    task_type = Column(Enum(TaskType), default=TaskType.OTHER)
    status = Column(Enum(TaskStatus), default=TaskStatus.PENDING)
    priority = Column(Enum(TaskPriority), default=TaskPriority.MEDIUM)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    group = relationship("Group", back_populates="tasks")
    created_by_user = relationship("User", back_populates="tasks_created")


class Event(Base):
    __tablename__ = "events"
    
    id = Column(Integer, primary_key=True, index=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    group_id = Column(Integer, ForeignKey("groups.id", ondelete="CASCADE"), nullable=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    event_date = Column(DateTime(timezone=True), nullable=False)
    event_type = Column(Enum(EventType), default=EventType.OTHER)
    location = Column(String(255), nullable=True)
    is_online = Column(Boolean, default=False)
    meeting_url = Column(String(255), nullable=True)
    reminder_minutes = Column(Integer, default=30)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    creator = relationship("User", back_populates="events_created")
    group = relationship("Group", back_populates="events")
    participants = relationship("EventParticipant", back_populates="event", cascade="all, delete-orphan")


class EventParticipant(Base):
    __tablename__ = "event_participants"
    
    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    status = Column(Enum(EventParticipantStatus), default=EventParticipantStatus.GOING)
    reminded = Column(Boolean, default=False)
    
    event = relationship("Event", back_populates="participants")
    user = relationship("User", back_populates="event_participations")
    
    __table_args__ = (UniqueConstraint('event_id', 'user_id', name='unique_participant'),)


class StudyTimetable(Base):
    __tablename__ = "study_timetables"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    day_of_week = Column(Enum(DayOfWeek), nullable=False)
    start_time = Column(DateTime, nullable=False)
    end_time = Column(DateTime, nullable=False)
    subject = Column(String(100), nullable=False)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    user = relationship("User", back_populates="timetables")


class ActivityFeed(Base):
    __tablename__ = "activity_feed"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    activity_type = Column(Enum(ActivityType), nullable=False)
    reference_id = Column(Integer, nullable=True)
    reference_type = Column(String(50), nullable=True)
    description = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    user = relationship("User", back_populates="activities")


class Notification(Base):
    __tablename__ = "notifications"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title = Column(String(200), nullable=False)
    message = Column(Text, nullable=False)
    type = Column(Enum(NotificationType), default=NotificationType.SYSTEM)
    reference_id = Column(Integer, nullable=True)
    reference_type = Column(String(50), nullable=True)
    is_read = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    user = relationship("User", back_populates="notifications")


class AIConversation(Base):
    __tablename__ = "ai_conversations"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    message = Column(Text, nullable=False)
    response = Column(Text, nullable=False)
    context = Column(String(100), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    user = relationship("User", back_populates="ai_conversations")

# Add to models.py

class GroupDocument(Base):
    __tablename__ = "group_documents"
    
    id = Column(Integer, primary_key=True, index=True)
    group_id = Column(Integer, ForeignKey("groups.id", ondelete="CASCADE"), nullable=False)
    message_id = Column(Integer, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    file_name = Column(String(255), nullable=False)
    file_url = Column(String(500), nullable=False)
    file_size = Column(Integer, nullable=True)
    file_type = Column(String(50), nullable=True)  # pdf, docx, image, video, audio, etc.
    mime_type = Column(String(100), nullable=True)
    uploaded_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationships
    group = relationship("Group", backref="documents")
    message = relationship("Message", backref="documents")
    user = relationship("User", backref="uploaded_documents")


class GroupReadStatus(Base):
    """Track which messages a user has read in a group"""
    __tablename__ = "group_read_status"
    
    id = Column(Integer, primary_key=True, index=True)
    group_id = Column(Integer, ForeignKey("groups.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    last_read_message_id = Column(Integer, nullable=False, default=0)
    last_read_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    # Relationships
    group = relationship("Group", backref="read_statuses")
    user = relationship("User", backref="group_read_statuses")
    
    __table_args__ = (UniqueConstraint('group_id', 'user_id', name='unique_user_group_read'),)

# models.py - Add this new model at the bottom

class GroupInvite(Base):
    __tablename__ = "group_invites"
    
    id = Column(Integer, primary_key=True, index=True)
    group_id = Column(Integer, ForeignKey("groups.id", ondelete="CASCADE"), nullable=False)
    token = Column(String(100), unique=True, nullable=False, index=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    expires_at = Column(DateTime(timezone=True), nullable=False)
    max_uses = Column(Integer, default=100)
    uses = Column(Integer, default=0)
    
    # Relationships
    group = relationship("Group", backref="invite_tokens")
    creator = relationship("User", foreign_keys=[created_by])