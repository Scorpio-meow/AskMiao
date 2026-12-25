
import re
from pydantic import AfterValidator, BaseModel, EmailStr, Field, ConfigDict, validator
from typing import Annotated, Optional
from datetime import datetime
from app.core.limits import MAX_EMAIL_LINK_TOKEN_CHARS, MAX_LOGIN_IDENTIFIER_CHARS, MAX_PASSWORD_CHARS, MIN_PASSWORD_CHARS
USERNAME_PATTERN = re.compile(r"[A-Za-z0-9_\-㐀-䶿一-鿿]+")
def validate_username(value: str) -> str:
    if not USERNAME_PATTERN.fullmatch(value):
        raise ValueError('使用者名稱只能包含中文、英文字母、數字、底線和連字號')
    return value
def _refuse_encoded_word(value: str) -> str:
    if "=?" in value:
        raise ValueError('電子郵件不可包含「=?」')
    return value
EmailAddress = Annotated[EmailStr, AfterValidator(_refuse_encoded_word)]
class NewCredentials(BaseModel):
    username: str = Field(..., min_length=3, max_length=50, description="使用者名稱")
    password: str = Field(..., min_length=MIN_PASSWORD_CHARS, max_length=MAX_PASSWORD_CHARS, description="密碼")
    @validator('username')
    def username_alphanumeric(cls, v):
        return validate_username(v)
class RegistrationEmail(BaseModel):
    email: EmailAddress = Field(..., description="電子郵件地址")
class RegistrationCompletion(NewCredentials):
    token: str = Field(..., max_length=MAX_EMAIL_LINK_TOKEN_CHARS, description="信中連結的權杖")
class EmailConfirmation(BaseModel):
    token: str = Field(..., max_length=MAX_EMAIL_LINK_TOKEN_CHARS, description="信中連結的權杖")
class UserRegister(NewCredentials):
    email: EmailAddress = Field(..., description="電子郵件地址")
    class Config:
        json_schema_extra = {
            "example": {
                "username": "john_doe",
                "email": "john@example.com",
                "password": "SecurePass123"
            }
        }
class UserLogin(BaseModel):
    username: str = Field(..., max_length=MAX_LOGIN_IDENTIFIER_CHARS, description="使用者名稱或電子郵件")
    password: str = Field(..., max_length=MAX_PASSWORD_CHARS, description="密碼")
    
    class Config:
        json_schema_extra = {
            "example": {
                "username": "john_doe",
                "password": "SecurePass123"
            }
        }
class Token(BaseModel):
    access_token: str = Field(..., description="存取權杖")
    refresh_token: str = Field(..., description="重新整理權杖")
    token_type: str = Field(default="bearer", description="權杖類型")
    expires_in: Optional[int] = Field(default=1800, description="過期時間(秒)")
    
    class Config:
        json_schema_extra = {
            "example": {
                "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                "refresh_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                "token_type": "bearer",
                "expires_in": 1800
            }
        }
class UserProfile(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    
    id: int
    username: str
    email: str
    role: str
    is_active: bool
    is_admin: bool
    created_at: datetime
    last_login: Optional[datetime] = None
    email_verified: Optional[bool] = None
class ProfileUpdateResponse(UserProfile):
    verification_sent: bool
class UserUpdate(BaseModel):
    email: Optional[EmailAddress] = None
    current_password: Optional[str] = Field(default=None, max_length=MAX_PASSWORD_CHARS, description="目前的密碼")
    
    class Config:
        json_schema_extra = {
            "example": {
                "email": "newemail@example.com",
                "current_password": "SecurePass123"
            }
        }
class PasswordChange(BaseModel):
    current_password: str = Field(..., max_length=MAX_PASSWORD_CHARS, description="目前的密碼")
    new_password: str = Field(..., min_length=MIN_PASSWORD_CHARS, max_length=MAX_PASSWORD_CHARS, description="新密碼")
    confirm_password: str = Field(..., max_length=MAX_PASSWORD_CHARS, description="確認新密碼")
    
    @validator('confirm_password')
    def passwords_match(cls, v, values):
        if 'new_password' in values and v != values['new_password']:
            raise ValueError('兩次輸入的密碼不一致')
        return v
    
    class Config:
        json_schema_extra = {
            "example": {
                "current_password": "OldPass123",
                "new_password": "NewSecurePass456",
                "confirm_password": "NewSecurePass456"
            }
        }
class LoginResponse(BaseModel):
    user: UserProfile
    tokens: Token
    message: str = Field(default="登入成功")
    
    class Config:
        json_schema_extra = {
            "example": {
                "user": {
                    "id": 1,
                    "username": "john_doe",
                    "email": "john@example.com",
                    "role": "user",
                    "is_active": True,
                    "is_admin": False,
                    "created_at": "2024-01-01T00:00:00",
                    "last_login": "2024-01-15T10:30:00"
                },
                "tokens": {
                    "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                    "refresh_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                    "token_type": "bearer",
                    "expires_in": 1800
                },
                "message": "登入成功"
            }
        }
class MessageResponse(BaseModel):
    message: str
    success: bool = True
    
    class Config:
        json_schema_extra = {
            "example": {
                "message": "操作成功",
                "success": True
            }
        }