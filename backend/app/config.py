from pydantic_settings import BaseSettings
from typing import Optional, List
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    # 项目基础配置
    PROJECT_NAME: str = "SynLPR"
    API_V1_PREFIX: str = "/api/v1"
    SECRET_KEY: str = "Lucky_ff0810"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7天
    
    # 数据库配置
    MYSQL_HOST: str = "localhost"
    MYSQL_PORT: int = 3306
    MYSQL_USER: str = "root"
    MYSQL_PASSWORD: str = "123456"
    MYSQL_DATABASE: str = "synlpr"
    
    # Redis配置
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_PASSWORD: Optional[str] = None
    REDIS_DB: int = 0
    
    # CORS配置
    BACKEND_CORS_ORIGINS: List[str] = [
        "http://localhost:3000",  # 官网
        "http://localhost:3001",  # 用户端
        "http://localhost:3002",  # 管理端
        "http://localhost:5173"   # Vite开发服务器
    ]
    
    # 邮件配置
    MAIL_HOST: str = "smtp.163.com"
    MAIL_PORT: int = 465
    MAIL_USERNAME: str = "15968588744@163.com"
    MAIL_PASSWORD: str = "QSwPWYUaYmh32ggs"
    MAIL_FROM: str = "15968588744@163.com"
    MAIL_FROM_NAME: str = "SynLPR"
    MAIL_USE_TLS: bool = False
    MAIL_USE_SSL: bool = True
    
    # 短信配置（短信宝）
    SMS_PROVIDER: str = "smsbao"  # 短信服务商
    SMS_API_URL: str = "http://api.smsbao.com/sms"  # 短信宝API地址
    SMS_USER: Optional[str] = None  # 短信宝账号
    SMS_PASSWORD: Optional[str] = None  # 短信宝密码（原始密码，会自动MD5加密）
    SMS_SIGN_NAME: str = "SynLPR"  # 短信签名（需与短信平台审核签名一致）
    
    # OSS配置（阿里云）
    OSS_ENDPOINT: Optional[str] = None
    OSS_ACCESS_KEY_ID: Optional[str] = None
    OSS_ACCESS_KEY_SECRET: Optional[str] = None
    OSS_BUCKET_NAME: Optional[str] = None
    OSS_URL: Optional[str] = None
    
    # 实名认证配置（阿里云市场）
    ALIYUN_MARKET_APPCODE: str = "387511e0bc40494ea8f35dc670493eb7"
    
    # LPR模型配置
    # 注意：当前 v1 权重文件名与模型角色为历史命名（参见 pipeline_test.py）
    YOLO_MODEL_PATH: str = str(BACKEND_DIR / "weights/LPRNet_v1.pt")
    LPRNET_MODEL_PATH: str = str(BACKEND_DIR / "weights/yolov11-pose_v1.pt")
    UPLOAD_DIR: str = "static/uploads"

    # 开发模式
    DEBUG: bool = True
    RETURN_VERIFICATION_CODE: bool = True  # 开发环境返回验证码
    
    class Config:
        env_file = ".env"
        case_sensitive = True


settings = Settings()