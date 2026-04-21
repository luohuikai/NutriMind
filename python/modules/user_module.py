from pydantic import BaseModel, Field
from typing import Optional, List
import re

class UserInfo(BaseModel):
    name: str = Field(description="用户名")
    age: int = Field(ge=1, le=120, description="年龄")
    gender: str = Field(pattern="^(男|女|其他)$", description="性别")
    height: float = Field(ge=50, le=250, description="身高(cm)")
    weight: float = Field(ge=10, le=300, description="体重(kg)")
    personalized_needs: Optional[List[str]] = Field(default=None, description="个性化饮食需求")
    email: Optional[str] = Field(default=None, description="邮箱（用于邮件提醒）")
    
    def validate_email(self) -> bool:
        if not self.email:
            return True
        return bool(re.match(r'^[^\s@]+@[^\s@]+\.[^\s@]+$', self.email))

# 用户信息管理类
class UserManager:
    def __init__(self):
        self.users = {}  # 存储用户信息，key=用户名，value=UserInfo对象

    # 录入/更新用户信息
    def add_or_update_user(self, user_info: UserInfo):
        self.users[user_info.name] = user_info
        return f"用户 {user_info.name} 信息已保存"

    # 获取用户信息
    def get_user(self, name: str) -> Optional[UserInfo]:
        return self.users.get(name)