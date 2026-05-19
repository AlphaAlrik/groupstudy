# config/subscription_config.py

from datetime import datetime, timedelta

class SubscriptionConfig:
    """Subscription tier configuration"""
    
    # Trial settings
    TRIAL_DURATION_DAYS = 14
    
    # Free tier limits
    FREE_MAX_GROUPS = 1
    FREE_MAX_AI_CHATS_PER_DAY = 10
    
    # Feature access by tier
    FEATURES = {
        "trial": {
            # Everything unlocked during trial
            "ai_chat_basic": True,
            "ai_chat_study_mode": True,
            "ai_document_upload": True,
            "ai_document_summary": True,
            "ai_flashcards": True,
            "ai_quiz": True,
            "direct_messages": True,
            "group_create": 999,  # unlimited
            "group_join": True,
            "file_sharing": True,
            "voice_calls": True,
            "video_calls": True,
        },
        
        "free": {
            # Basic features only
            "ai_chat_basic": True,
            "ai_chat_study_mode": False,      # PREMIUM
            "ai_document_upload": False,       # PREMIUM
            "ai_document_summary": False,      # PREMIUM
            "ai_flashcards": False,            # PREMIUM
            "ai_quiz": False,                  # PREMIUM
            "direct_messages": True,
            "group_create": 1,                 # Only 1 group
            "group_join": True,
            "file_sharing": False,             # PREMIUM
            "voice_calls": False,              # PREMIUM
            "video_calls": False,              # PREMIUM
        },
        
        "premium": {
            # Everything unlocked
            "ai_chat_basic": True,
            "ai_chat_study_mode": True,
            "ai_document_upload": True,
            "ai_document_summary": True,
            "ai_flashcards": True,
            "ai_quiz": True,
            "direct_messages": True,
            "group_create": 999,  # unlimited
            "group_join": True,
            "file_sharing": True,
            "voice_calls": True,
            "video_calls": True,
        }
    }
    
    @classmethod
    def get_tier(cls, user) -> str:
        """Get user's current effective tier"""
        now = datetime.utcnow()
        
        # Check if trial is still valid
        if user.subscription_tier == "trial":
            if user.trial_ends_at and now < user.trial_ends_at:
                return "trial"
            else:
                # Trial expired, should be moved to free
                return "free"
        
        # Check if premium subscription is valid
        if user.subscription_tier == "premium":
            if user.subscription_expires_at and now < user.subscription_expires_at:
                return "premium"
            else:
                # Premium expired
                return "free"
        
        return user.subscription_tier or "free"
    
    @classmethod
    def has_access(cls, user, feature: str) -> bool:
        """Check if user has access to a feature"""
        tier = cls.get_tier(user)
        tier_features = cls.FEATURES.get(tier, cls.FEATURES["free"])
        return tier_features.get(feature, False)
    
    @classmethod
    def get_limit(cls, user, feature: str) -> int:
        """Get usage limit for a feature"""
        tier = cls.get_tier(user)
        tier_features = cls.FEATURES.get(tier, cls.FEATURES["free"])
        limit = tier_features.get(feature, False)
        if isinstance(limit, bool):
            return 999 if limit else 0
        return limit
    
    @classmethod
    def start_trial(cls, user) -> None:
        """Start trial period for a user"""
        now = datetime.utcnow()
        user.subscription_tier = "trial"
        user.trial_started_at = now
        user.trial_ends_at = now + timedelta(days=cls.TRIAL_DURATION_DAYS)
    
    @classmethod
    def upgrade_to_premium(cls, user, days: int = 30) -> None:
        """Upgrade user to premium"""
        now = datetime.utcnow()
        user.subscription_tier = "premium"
        user.subscription_expires_at = now + timedelta(days=days)
    
    @classmethod
    def get_tier_display(cls, tier: str) -> str:
        """Get display name for tier"""
        return {
            "trial": "Trial",
            "free": "Free",
            "premium": "Premium"
        }.get(tier, "Free")