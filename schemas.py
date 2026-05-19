from pydantic import BaseModel, EmailStr, Field, validator
from typing import Optional, List, Dict, Any
from datetime import datetime, date
from enum import Enum

# Enums for Pydantic
class UserRole(str, Enum):
    STUDENT = "student"
    

class GroupStatus(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"

class MessageType(str, Enum):
    TEXT = "text"
    VOICE = "voice"
    DOCUMENT = "document"
    SYSTEM = "system"

class InviteStatus(str, Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"

class TaskStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in-progress"
    COMPLETED = "completed"
    OVERDUE = "overdue"

class TaskPriority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

class TaskType(str, Enum):
    ASSIGNMENT = "assignment"
    PRESENTATION = "presentation"
    STUDY = "study"
    OTHER = "other"

class EventType(str, Enum):
    MEETING = "meeting"
    DEADLINE = "deadline"
    STUDY_SESSION = "study-session"
    EXAM = "exam"
    OTHER = "other"

class EventParticipantStatus(str, Enum):
    GOING = "going"
    MAYBE = "maybe"
    NOT_GOING = "not-going"

class DayOfWeek(str, Enum):
    MONDAY = "Monday"
    TUESDAY = "Tuesday"
    WEDNESDAY = "Wednesday"
    THURSDAY = "Thursday"
    FRIDAY = "Friday"
    SATURDAY = "Saturday"
    SUNDAY = "Sunday"

class NotificationType(str, Enum):
    INVITE = "invite"
    MESSAGE = "message"
    TASK = "task"
    EVENT = "event"
    SYSTEM = "system"

class ActivityType(str, Enum):
    GROUP_JOIN = "group_join"
    MESSAGE_SENT = "message_sent"
    TASK_CREATED = "task_created"
    TASK_COMPLETED = "task_completed"
    EVENT_CREATED = "event_created"
    DOCUMENT_SHARED = "document_shared"
    PASSWORD_RESET = "password_reset"
class UniversityEnum(str, Enum):
    CUT = "CUT"
    UZ = "UZ"
    HIT = "HIT"
    NUST = "NUST"
    MSU = "MSU"
    AU = "AU"

class StudyLevelEnum(str, Enum):
    LEVEL_1_1 = "1.1"
    LEVEL_1_2 = "1.2"
    LEVEL_2_1 = "2.1"
    LEVEL_2_2 = "2.2"
    LEVEL_3_1 = "3.1"
    LEVEL_3_2 = "3.2"
    LEVEL_4_1 = "4.1"
    LEVEL_4_2 = "4.2"


# Base Models
class UserBase(BaseModel):
    reg_number: str = Field(..., min_length=1, max_length=50)
    name: str = Field(..., min_length=2, max_length=100)
    email: EmailStr
    role: UserRole = UserRole.STUDENT
    program: str
    university: Optional[UniversityEnum] = None  
    level: Optional[StudyLevelEnum] = None
    bio: Optional[str] = None
    profile_pic: Optional[str] = None
    theme: str = "light"
    notification_enabled: bool = True

class UserCreate(UserBase):
    password: str = Field(..., min_length=6)
    university: UniversityEnum = Field(...)  # Required for creation
    level: StudyLevelEnum = Field(...)       # Required for creation
    
class UserUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=100)
    university: Optional[UniversityEnum] = None   # Add this
    level: Optional[StudyLevelEnum] = None
    bio: Optional[str] = None
    theme: Optional[str] = None
    notification_enabled: Optional[bool] = None

class UserLogin(BaseModel):
    reg_number: str
    password: str

class UserResponse(UserBase):
    id: int
    email_verified: bool
    subscription_tier: str = "trial"
    trial_ends_at: Optional[datetime] = None
    subscription_expires_at: Optional[datetime] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    last_login: Optional[datetime] = None
    
    class Config:
        from_attributes = True

class UserWithStats(UserResponse):
    statistics: Dict[str, int] = {}

# Auth Schemas
class ForgotPasswordRequest(BaseModel):
    reg_number: str
    email: EmailStr
    class_rep_code: Optional[str] = None

class ResetPasswordRequest(BaseModel):
    reset_token: str
    new_password: str = Field(..., min_length=6)

class VerifyOTPRequest(BaseModel):
    email: EmailStr
    otp: str = Field(..., min_length=6, max_length=6)

class SendOTPRequest(BaseModel):
    email: EmailStr

class TokenResponse(BaseModel):
    token: str
    user: UserResponse

# Group Schemas
class GroupBase(BaseModel):
    name: str = Field(..., min_length=3, max_length=100)
    description: Optional[str] = None
    program: str

class GroupCreate(GroupBase):
    university_restricted: bool = False
    level_restricted: bool = False
    program_restricted: bool = False 
    cross_school_visible: bool = False 
    allowed_universities: Optional[List[str]] = None
    allowed_levels: Optional[List[str]] = None
    allowed_programs: Optional[List[str]] = None 

class GroupUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=3, max_length=100)
    description: Optional[str] = None
    status: Optional[GroupStatus] = None
    university_restricted: Optional[bool] = None
    level_restricted: Optional[bool] = None
    allowed_universities: Optional[List[str]] = None
    allowed_levels: Optional[List[str]] = None
    allowed_programs: Optional[List[str]] = None 


class GroupResponse(GroupBase):
    id: int
    created_by: int
    creator_name: str
    creator_role: str 
    status: GroupStatus
    university_restricted: bool = False
    program_restricted: bool = False      # NEW
    cross_school_visible: bool = False 
    level_restricted: bool = False
    allowed_universities: Optional[List[str]] = None
    allowed_levels: Optional[List[str]] = None
    allowed_programs: Optional[List[str]] = None 
    created_at: datetime
    updated_at: Optional[datetime] = None
    member_count: int
    message_count: Optional[int] = 0
    pending_tasks: Optional[int] = 0
    
    class Config:
        from_attributes = True

class GroupDetailResponse(GroupResponse):
    members: List[Dict[str, Any]]
    recent_messages: List[Dict[str, Any]]
    pending_tasks: List[Dict[str, Any]]
    statistics: Dict[str, int]

class GroupMemberResponse(BaseModel):
    id: int
    name: str
    email: EmailStr
    role: UserRole
    program: str
    profile_pic: Optional[str]
    joined_at: datetime
    
    class Config:
        from_attributes = True

# Message Schemas
class MessageBase(BaseModel):
    content: str
    group_id: int

class MessageCreate(MessageBase):
    pass

class MessageResponse(BaseModel):
    id: int
    group_id: int
    user_id: int
    user_name: str
    user_profile_pic: Optional[str]
    user_role: UserRole
    content: str
    message_type: MessageType
    file_url: Optional[str] = None
    file_name: Optional[str] = None
    file_size: Optional[int] = None
    reactions: Dict[str, List[int]] = {}
    created_at: datetime
    
    class Config:
        from_attributes = True

class DirectMessageCreate(BaseModel):
    recipient_id: int
    content: str

class DirectMessageResponse(BaseModel):
    id: int
    sender_id: int
    recipient_id: int
    user_name: str
    user_profile_pic: Optional[str]
    recipient_name: str
    recipient_pic: Optional[str]
    content: str
    message_type: MessageType
    file_url: Optional[str] = None
    file_name: Optional[str] = None
    is_read: bool
    created_at: datetime
    
    class Config:
        from_attributes = True

class TypingIndicatorResponse(BaseModel):
    user_id: int
    name: str

class ReactMessageRequest(BaseModel):
    message_id: int
    emoji: str

# Task Schemas
class TaskBase(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    description: Optional[str] = None
    due_date: datetime
    task_type: TaskType = TaskType.OTHER
    priority: TaskPriority = TaskPriority.MEDIUM

class TaskCreate(TaskBase):
    group_id: int

class TaskUpdate(BaseModel):
    id: int
    title: Optional[str] = Field(None, min_length=3, max_length=200)
    description: Optional[str] = None
    due_date: Optional[datetime] = None
    status: Optional[TaskStatus] = None
    task_type: Optional[TaskType] = None
    priority: Optional[TaskPriority] = None
    
    class Config:
        use_enum_values = True
        from_attributes = True

class TaskResponse(TaskBase):
    id: int
    group_id: int
    created_by: int
    created_by_name: str
    status: TaskStatus
    created_at: datetime
    updated_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True

# Event Schemas
class EventBase(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    description: Optional[str] = None
    event_date: datetime
    event_type: EventType = EventType.OTHER
    location: Optional[str] = None
    is_online: bool = False
    meeting_url: Optional[str] = None
    reminder_minutes: int = 30

class EventCreate(EventBase):
    group_id: Optional[int] = None

class EventUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=3, max_length=200)
    description: Optional[str] = None
    event_date: Optional[datetime] = None
    event_type: Optional[EventType] = None
    location: Optional[str] = None
    is_online: Optional[bool] = None
    meeting_url: Optional[str] = None
    reminder_minutes: Optional[int] = None

class EventResponse(EventBase):
    id: int
    created_by: int
    creator_name: str
    group_id: Optional[int] = None
    participant_count: int
    my_status: Optional[EventParticipantStatus] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True

# Invite Schemas
class InviteCreate(BaseModel):
    group_id: int
    user_id: int

class InviteResponse(BaseModel):
    id: int
    group_id: int
    group_name: str
    group_description: Optional[str]
    program: str
    invited_by: int
    invited_by_name: str
    invited_by_role: UserRole
    status: InviteStatus
    created_at: datetime
    responded_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True

class InviteRespond(BaseModel):
    invite_id: int
    action: str  # "accept" or "reject"

# Notification Schemas
class NotificationResponse(BaseModel):
    id: int
    title: str
    message: str
    type: NotificationType
    reference_id: Optional[int] = None
    reference_type: Optional[str] = None
    is_read: bool
    created_at: datetime
    
    class Config:
        from_attributes = True

class MarkNotificationsRead(BaseModel):
    notification_ids: Optional[List[int]] = None

# Activity Schemas
class ActivityResponse(BaseModel):
    id: int
    activity_type: ActivityType
    reference_id: Optional[int] = None
    reference_type: Optional[str] = None
    description: str
    created_at: datetime
    
    class Config:
        from_attributes = True

# Profile Schemas
class ProfileUpdateResponse(UserResponse):
    pass

# File Upload Schemas
class FileUploadResponse(BaseModel):
    file_name: str
    original_name: str
    file_url: str
    file_size: int
    mime_type: str

# AI Schemas
class AIChatRequest(BaseModel):
    message: str
    context: Optional[str] = None

class AIChatResponse(BaseModel):
    response: str
    conversation_id: Optional[int] = None

# Response Wrappers
class SuccessResponse(BaseModel):
    success: bool = True
    message: str
    data: Optional[Any] = None
    errors: List = []
    url : Optional[Any] = None

class ErrorResponse(BaseModel):
    success: bool = False
    message: str
    data: Optional[Any] = None
    errors: List[str] = []


class TypingIndicatorRequest(BaseModel):
    group_id: int
    is_typing: bool = True
    
    class Config:
        from_attributes = True

class SendMessageRequest(BaseModel):
    group_id: int
    content: str = ""
    message_type: str = "text"
    file_url: Optional[str] = None
    file_name: Optional[str] = None
    file_size: Optional[int] = None
    
    class Config:
        from_attributes = True


class JoinGroupRequest(BaseModel):
    group_id: int
    
    class Config:
        from_attributes = True


class DirectMessageRequest(BaseModel):
    recipient_id: int
    content: str
    message_type: str = "text"
    
    class Config:
        from_attributes = True


class DirectMessageRequest(BaseModel):
    recipient_id: int
    content: str = ""
    message_type: str = "text"
    file_url: Optional[str] = None
    file_name: Optional[str] = None
    file_size: Optional[int] = None
    
    class Config:
        from_attributes = True


class DirectMessageResponse(BaseModel):
    id: int
    sender_id: int
    recipient_id: int
    user_name: str
    user_profile_pic: Optional[str]
    recipient_name: str
    recipient_pic: Optional[str]
    content: str
    message_type: str
    file_url: Optional[str] = None
    file_name: Optional[str] = None
    file_size: Optional[int] = None
    is_read: bool
    created_at: datetime
    
    class Config:
        from_attributes = True

class GroupCallNotifyRequest(BaseModel):
    group_id: int
    call_id: str
    call_type: str  # "video" or "voice"

# Add to schemas.py

class SummarizeTextRequest(BaseModel):
    text: str

class AIMentionRequest(BaseModel):
    message: str
    group_id: Optional[int] = None