# file_service.py - Add/update this method

import os
import shutil
import time
import magic
from fastapi import UploadFile, HTTPException, status
from pathlib import Path
import uuid
from typing import Dict, Any

from config import settings

class FileService:
    # Allowed MIME types
    ALLOWED_TYPES = {
        "image": ["image/jpeg", "image/png", "image/gif", "image/webp"],
        "document": [
            "application/pdf",
            "application/msword",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/vnd.ms-excel",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "application/vnd.ms-powerpoint",
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "text/plain"
        ],
        "profiles": ["image/jpeg", "image/png", "image/gif", "image/webp"],  # Add this
        "audio": ["audio/mpeg", "audio/wav", "audio/ogg", "audio/webm"]
    }
    
    @classmethod
    async def upload_file(cls, file: UploadFile, file_type: str, custom_path: str = None) -> Dict[str, Any]:
        """
        Upload a file to the server
        Returns: Dict with file info (file_name, original_name, file_url, file_size, mime_type)
        """
        # Validate file
        if not file:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No file provided"
            )
        
        # Check file size
        file_size = 0
        content = await file.read()
        file_size = len(content)
        
        if file_size > settings.MAX_FILE_SIZE:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"File size exceeds maximum allowed size of {settings.MAX_FILE_SIZE // (1024*1024)}MB"
            )
        
        # Reset file position
        await file.seek(0)
        
        # Get MIME type
        mime_type = magic.from_buffer(content, mime=True)
        
        # Validate file type
        if file_type not in cls.ALLOWED_TYPES or mime_type not in cls.ALLOWED_TYPES[file_type]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"File type {mime_type} not allowed for {file_type} upload"
            )
        
        # Generate unique filename
        original_filename = file.filename
        extension = os.path.splitext(original_filename)[1]
        unique_filename = f"{uuid.uuid4().hex}_{int(time.time())}{extension}"
        
        # Determine upload path
        upload_dir = Path(custom_path) if custom_path else Path(settings.UPLOAD_PATH) / f"{file_type}s"
        upload_dir.mkdir(parents=True, exist_ok=True)
        
        file_path = upload_dir / unique_filename
        
        # Save file
        try:
            with open(file_path, "wb") as buffer:
                shutil.copyfileobj(file.file, buffer)
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to save file: {str(e)}"
            )
        finally:
            await file.close()
        
        # Construct file URL
        relative_path = f"{file_type}s/{unique_filename}"
        file_url = f"{settings.API_BASE_URL}/uploads/{relative_path}"
        
        return {
            "file_name": unique_filename,
            "original_name": original_filename,
            "file_path": str(file_path),
            "file_url": file_url,
            "file_size": file_size,
            "mime_type": mime_type
        }
    
    @classmethod
    def delete_file(cls, file_path: str) -> bool:
        """Delete a file from the server"""
        try:
            if os.path.exists(file_path):
                os.remove(file_path)
                return True
        except Exception as e:
            print(f"Error deleting file: {e}")
        return False
    
    @classmethod
    def get_file_url(cls, relative_path: str) -> str:
        """Get full URL for a file"""
        return f"{settings.API_BASE_URL}/uploads/{relative_path}"