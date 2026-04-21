import os
from typing import Optional, List
from datetime import datetime
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.utils import formataddr

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


class EmailConfig:
    SMTP_HOST: Optional[str] = os.getenv("SMTP_HOST", "smtp.qq.com")
    SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER: Optional[str] = os.getenv("SMTP_USER")
    SMTP_PASSWORD: Optional[str] = os.getenv("SMTP_PASSWORD")
    FROM_EMAIL: Optional[str] = os.getenv("FROM_EMAIL") or os.getenv("SMTP_USER")
    FROM_NAME: str = os.getenv("FROM_NAME", "AI冰箱饮食管理系统")


class EmailModule:
    def __init__(self):
        self.config = EmailConfig()
    
    def send_expiration_alert(
        self,
        email: str,
        expired_ingredients: List[str],
        expiring_ingredients: List[str]
    ) -> dict:
        if not email:
            return {"success": False, "message": "邮箱地址不能为空"}
        
        if not expired_ingredients and not expiring_ingredients:
            return {"success": False, "message": "没有需要提醒的食材"}
        
        subject, body = self._build_expiration_email(expired_ingredients, expiring_ingredients)
        
        if all([self.config.SMTP_HOST, self.config.SMTP_USER, self.config.SMTP_PASSWORD]):
            return self._send_via_smtp(email, subject, body)
        else:
            return self._send_via_debug(email, subject, body)
    
    def _build_expiration_email(
        self,
        expired_ingredients: List[str],
        expiring_ingredients: List[str]
    ) -> tuple:
        subject = "【AI饮食管理】食材过期提醒"
        
        body_lines = [
            "尊敬的用户，您好！",
            "",
            "根据您的冰箱食材检测情况，我们为您整理了以下提醒：",
            ""
        ]
        
        if expired_ingredients:
            body_lines.append(f"⚠️ 已过期食材（{len(expired_ingredients)}种）：")
            for ing in expired_ingredients:
                body_lines.append(f"  • {ing}")
            body_lines.append("请尽快处理这些食材，避免食用后对健康造成影响。")
            body_lines.append("")
        
        if expiring_ingredients:
            body_lines.append(f"⏰ 即将过期食材（{len(expiring_ingredients)}种）：")
            for ing in expiring_ingredients:
                body_lines.append(f"  • {ing}")
            body_lines.append("建议尽快食用这些食材，以免造成浪费。")
            body_lines.append("")
        
        body_lines.extend([
            "您可以登录系统查看详细的食谱推荐，利用这些食材制作美味佳肴。",
            "",
            "祝您健康饮食！",
            "AI冰箱饮食管理系统",
            datetime.now().strftime("%Y年%m月%d日")
        ])
        
        return subject, "\n".join(body_lines)
    
    def _send_via_smtp(self, email: str, subject: str, body: str) -> dict:
        try:
            msg = MIMEMultipart()
            msg['From'] = formataddr([self.config.FROM_NAME, self.config.FROM_EMAIL])
            msg['To'] = formataddr(["", email])
            msg['Subject'] = subject
            
            msg.attach(MIMEText(body, 'plain', 'utf-8'))
            
            if self.config.SMTP_PORT == 465:
                server = smtplib.SMTP_SSL(self.config.SMTP_HOST, self.config.SMTP_PORT)
            else:
                server = smtplib.SMTP(self.config.SMTP_HOST, self.config.SMTP_PORT)
                if self.config.SMTP_PORT == 587:
                    server.starttls()
            
            server.login(self.config.SMTP_USER, self.config.SMTP_PASSWORD)
            server.sendmail(self.config.FROM_EMAIL, [email], msg.as_string())
            server.quit()
            
            return {"success": True, "message": "邮件发送成功", "provider": "smtp"}
        except Exception as e:
            return {"success": False, "message": f"邮件发送失败: {str(e)}"}
    
    def _send_via_debug(self, email: str, subject: str, body: str) -> dict:
        print(f"\n{'='*60}")
        print(f"[邮件模拟发送] 时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"收件邮箱: {email}")
        print(f"邮件主题: {subject}")
        print(f"{'-'*60}")
        print(body)
        print(f"{'='*60}\n")
        
        return {
            "success": True,
            "message": "邮件发送成功（模拟模式）",
            "provider": "debug",
            "email": email,
            "subject": subject
        }


email_module = EmailModule()
