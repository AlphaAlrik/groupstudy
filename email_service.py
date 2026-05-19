import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import os
from typing import List
import logging

logger = logging.getLogger(__name__)

class EmailService:
    # Configure these with your email settings
    SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
    SMTP_PORT = int(os.getenv("SMTP_PORT", 587))
    SMTP_USER = os.getenv("SMTP_USER", "")
    SMTP_PASS = os.getenv("SMTP_PASS", "pxxvhbcxjjpnhtmp")
    FROM_EMAIL = os.getenv("FROM_EMAIL", "studentsgroupstudies@gmail.com")
    
    @classmethod
    async def send_email(cls, to_email: str, subject: str, html_content: str):
        """Send an email"""
        if not cls.SMTP_USER or not cls.SMTP_PASS:
            logger.warning("Email credentials not configured. Skipping email send.")
            logger.info(f"Would send email to {to_email}: {subject}")
            return
        
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = cls.FROM_EMAIL
            msg["To"] = to_email
            
            # Create HTML part
            html_part = MIMEText(html_content, "html")
            msg.attach(html_part)
            
            # Send email
            with smtplib.SMTP(cls.SMTP_HOST, cls.SMTP_PORT) as server:
                server.starttls()
                server.login(cls.SMTP_USER, cls.SMTP_PASS)
                server.send_message(msg)
            
            logger.info(f"Email sent to {to_email}")
        except Exception as e:
            logger.error(f"Failed to send email: {e}")
            raise
    
    @classmethod
    async def send_otp_email(cls, to_email: str, otp: str):
        """Send OTP verification email"""
        subject = "Your OTP for Study Group App"
        
        html_content = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <style>
                body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                .header {{ background-color: #4f46e5; color: white; padding: 20px; text-align: center; }}
                .content {{ padding: 20px; background-color: #f9f9f9; }}
                .otp {{ font-size: 32px; font-weight: bold; color: #4f46e5; text-align: center; padding: 20px; }}
                .footer {{ text-align: center; padding: 20px; color: #666; font-size: 12px; }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="header">
                    <h1>Study Group App</h1>
                </div>
                <div class="content">
                    <h2>Email Verification</h2>
                    <p>Thank you for registering with Study Group App. Please use the following OTP to verify your email address:</p>
                    <div class="otp">{otp}</div>
                    <p>This OTP will expire in 10 minutes.</p>
                    <p>If you didn't request this, please ignore this email.</p>
                </div>
                <div class="footer">
                    <p>&copy; 2024 Study Group App. All rights reserved.</p>
                </div>
            </div>
        </body>
        </html>
        """
        
        await cls.send_email(to_email, subject, html_content)
    
    @classmethod
    async def send_welcome_email(cls, to_email: str, name: str):
        """Send welcome email after registration"""
        subject = "Welcome to Study Group App!"
        
        html_content = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <style>
                body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                .header {{ background-color: #4f46e5; color: white; padding: 20px; text-align: center; }}
                .content {{ padding: 20px; background-color: #f9f9f9; }}
                .button {{ display: inline-block; padding: 10px 20px; background-color: #4f46e5; color: white; text-decoration: none; border-radius: 5px; }}
                .footer {{ text-align: center; padding: 20px; color: #666; font-size: 12px; }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="header">
                    <h1>Welcome to Study Group App!</h1>
                </div>
                <div class="content">
                    <h2>Hello {name}!</h2>
                    <p>Thank you for joining Study Group App. We're excited to have you on board!</p>
                    <p>With Study Group App, you can:</p>
                    <ul>
                        <li>Join study groups with classmates</li>
                        <li>Collaborate on projects and assignments</li>
                        <li>Schedule study sessions and events</li>
                        <li>Chat with class representatives</li>
                        <li>Track tasks and deadlines</li>
                    </ul>
                    <p>Ready to get started?</p>
                    <p style="text-align: center;">
                        <a href="#" class="button">Explore Groups</a>
                    </p>
                </div>
                <div class="footer">
                    <p>&copy; 2024 Study Group App. All rights reserved.</p>
                </div>
            </div>
        </body>
        </html>
        """
        
        await cls.send_email(to_email, subject, html_content)
    
    @classmethod
    async def send_password_reset_email(cls, to_email: str, name: str, reset_link: str):
        """Send password reset email"""
        subject = "Password Reset Request - Study Group App"
        
        html_content = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <style>
                body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                .header {{ background-color: #4f46e5; color: white; padding: 20px; text-align: center; }}
                .content {{ padding: 20px; background-color: #f9f9f9; }}
                .button {{ display: inline-block; padding: 10px 20px; background-color: #4f46e5; color: white; text-decoration: none; border-radius: 5px; }}
                .footer {{ text-align: center; padding: 20px; color: #666; font-size: 12px; }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="header">
                    <h1>Password Reset Request</h1>
                </div>
                <div class="content">
                    <h2>Hello {name}!</h2>
                    <p>We received a request to reset your password for your Study Group App account.</p>
                    <p>Click the button below to reset your password. This link will expire in 15 minutes.</p>
                    <p style="text-align: center;">
                        <a href="{reset_link}" class="button">Reset Password</a>
                    </p>
                    <p>If you didn't request a password reset, please ignore this email or contact support if you have concerns.</p>
                </div>
                <div class="footer">
                    <p>&copy; 2024 Study Group App. All rights reserved.</p>
                </div>
            </div>
        </body>
        </html>
        """
        
        await cls.send_email(to_email, subject, html_content)