import firebase_admin
from firebase_admin import credentials, messaging, auth
from typing import Dict, Any, List, Optional
import json
import os
import logging

logger = logging.getLogger(__name__)

class FirebaseService:
    _initialized = False
    
    @classmethod
    def initialize(cls, credentials_path: str = "firebase-adminsdk.json"):
        """Initialize Firebase Admin SDK"""
        if cls._initialized:
            return
        
        try:
            if os.path.exists(credentials_path):
                cred = credentials.Certificate(credentials_path)
                firebase_admin.initialize_app(cred)
                cls._initialized = True
                logger.info("Firebase initialized successfully")
            else:
                logger.warning(f"Firebase credentials file not found at {credentials_path}")
        except Exception as e:
            logger.error(f"Failed to initialize Firebase: {e}")
    
    @classmethod
    def send_push_notification(cls, token: str, title: str, body: str, data: Dict[str, str] = None) -> bool:
        """Send push notification to a specific device"""
        if not cls._initialized:
            logger.warning("Firebase not initialized. Skipping push notification.")
            return False
        
        try:
            message = messaging.Message(
                notification=messaging.Notification(
                    title=title,
                    body=body,
                ),
                data=data or {},
                token=token,
            )
            
            response = messaging.send(message)
            logger.info(f"Push notification sent: {response}")
            return True
        except Exception as e:
            logger.error(f"Failed to send push notification: {e}")
            return False
    
    @classmethod
    def send_multicast_notification(cls, tokens: List[str], title: str, body: str, data: Dict[str, str] = None) -> Dict[str, Any]:
        """Send push notification to multiple devices"""
        if not cls._initialized:
            logger.warning("Firebase not initialized. Skipping push notification.")
            return {"success_count": 0, "failure_count": len(tokens)}
        
        if not tokens:
            return {"success_count": 0, "failure_count": 0}
        
        try:
            message = messaging.MulticastMessage(
                notification=messaging.Notification(
                    title=title,
                    body=body,
                ),
                data=data or {},
                tokens=tokens,
            )
            
            response = messaging.send_multicast(message)
            logger.info(f"Multicast notification sent: {response.success_count} successes, {response.failure_count} failures")
            
            return {
                "success_count": response.success_count,
                "failure_count": response.failure_count
            }
        except Exception as e:
            logger.error(f"Failed to send multicast notification: {e}")
            return {"success_count": 0, "failure_count": len(tokens)}
    
    @classmethod
    def send_topic_notification(cls, topic: str, title: str, body: str, data: Dict[str, str] = None) -> bool:
        """Send push notification to a topic"""
        if not cls._initialized:
            logger.warning("Firebase not initialized. Skipping push notification.")
            return False
        
        try:
            message = messaging.Message(
                notification=messaging.Notification(
                    title=title,
                    body=body,
                ),
                data=data or {},
                topic=topic,
            )
            
            response = messaging.send(message)
            logger.info(f"Topic notification sent: {response}")
            return True
        except Exception as e:
            logger.error(f"Failed to send topic notification: {e}")
            return False
    
    @classmethod
    def create_custom_token(cls, uid: str, claims: Dict[str, Any] = None) -> Optional[str]:
        """Create a custom token for Firebase Authentication"""
        try:
            token = auth.create_custom_token(uid, claims)
            return token.decode('utf-8') if isinstance(token, bytes) else token
        except Exception as e:
            logger.error(f"Failed to create custom token: {e}")
            return None
    
    @classmethod
    def verify_id_token(cls, id_token: str) -> Optional[Dict[str, Any]]:
        """Verify a Firebase ID token"""
        try:
            decoded_token = auth.verify_id_token(id_token)
            return decoded_token
        except Exception as e:
            logger.error(f"Failed to verify ID token: {e}")
            return None