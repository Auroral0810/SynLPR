import random
import string
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import desc
from typing import Tuple, List, Optional
from datetime import datetime

from app.models.user import RealNameVerification, User, UserProfile
from app.schemas.admin.verification import VerificationListParams, VerificationListItem
from app.core.cache import get_redis
from app.config import settings
from app.services.email import email_service
from app.services.sms import sms_service
from app.core.exceptions import ParameterException
from app.core.logger import logger

# Redis 验证码 key 前缀与过期时间
VC_PREFIX = "vc:"
VC_RATE_PREFIX = "vc_rate:"
VC_EXPIRE = 300  # 5 分钟
VC_RATE_EXPIRE = 60  # 1 分钟内不可重复发送


class VerificationService:
    @staticmethod
    def _generate_code(length: int = 6) -> str:
        return "".join(random.choices(string.digits, k=length))

    def send_email_code(self, email: str, scene: str) -> str:
        """
        发送邮箱验证码。验证码存入 Redis，并调用邮件服务发送。
        scene: login / register / reset_password
        """
        r = get_redis()
        if not r:
            raise ParameterException("验证码服务暂不可用")
        rate_key = f"{VC_RATE_PREFIX}email:{scene}:{email}"
        if r.get(rate_key):
            raise ParameterException("发送过于频繁，请1分钟后再试")
        code = self._generate_code()
        ok = email_service.send_verification_code(email, code)
        if not ok:
            raise ParameterException("邮件发送失败，请稍后重试")
        key = f"{VC_PREFIX}{scene}:{email}"
        r.setex(key, VC_EXPIRE, code)
        r.setex(rate_key, VC_RATE_EXPIRE, "1")
        return code

    def send_sms_code(self, phone: str, scene: str) -> str:
        """
        发送短信验证码。验证码存入 Redis，并调用短信服务发送。
        scene: login / register / reset_password
        """
        r = get_redis()
        if not r:
            raise ParameterException("验证码服务暂不可用")
        rate_key = f"{VC_RATE_PREFIX}sms:{scene}:{phone}"
        if r.get(rate_key):
            raise ParameterException("发送过于频繁，请1分钟后再试")
        code = self._generate_code()
        try:
            sms_service.send_verification_code(phone, code, scene)
        except Exception as e:
            logger.warning(f"SMS send failed: {e}")
            raise ParameterException("短信发送失败，请稍后重试")
        key = f"{VC_PREFIX}{scene}:{phone}"
        r.setex(key, VC_EXPIRE, code)
        r.setex(rate_key, VC_RATE_EXPIRE, "1")
        return code

    def verify_code(self, scene: str, account: str, code: str) -> bool:
        """
        校验验证码。account 为邮箱或手机号。
        校验成功后删除 Redis 中的验证码。
        """
        r = get_redis()
        if not r:
            return False
        key = f"{VC_PREFIX}{scene}:{account}"
        stored = r.get(key)
        if not stored or stored != code:
            return False
        r.delete(key)
        return True

    def list_verifications(self, db: Session, params: VerificationListParams) -> Tuple[List[RealNameVerification], int]:
        """
        管理员查询实名认证列表
        """
        query = db.query(RealNameVerification).join(RealNameVerification.user)
        
        # 预加载关联数据
        query = query.options(
            joinedload(RealNameVerification.user),
            joinedload(RealNameVerification.user).joinedload(User.profile)
        )
        
        # 筛选
        if params.status:
            query = query.filter(RealNameVerification.status == params.status)
            
        if params.keyword:
            keyword = f"%{params.keyword}%"
            query = query.filter(
                (User.nickname.ilike(keyword)) | 
                (User.phone.ilike(keyword)) |
                (User.email.ilike(keyword))
            )

        total = query.count()
        
        # 排序：待处理优先，然后按时间倒序
        if params.status == 'pending':
            query = query.order_by(RealNameVerification.created_at.asc())
        else:
            query = query.order_by(RealNameVerification.created_at.desc())
            
        items = query.offset((params.page - 1) * params.page_size)\
                     .limit(params.page_size).all()
        
        return items, total

    def audit_verification(self, db: Session, verification_id: int, admin_id: int, action: str, reason: Optional[str] = None) -> Optional[RealNameVerification]:
        """
        审核实名认证
        """
        verification = db.query(RealNameVerification).filter(RealNameVerification.id == verification_id).first()
        if not verification:
            return None
            
        if action == 'approve':
            verification.status = 'approved'
            verification.reject_reason = None
            # 同步更新 UserProfile 中的状态（如果有对应字段，这里假设 RealNameVerification 是主数据源）
             # 也可以选择在这里同步写入 UserProfile 的 real_name 和 id_card_number，但逻辑上应该是在申请时就写入或者 approved 后写入
            # 这里我们假设申请时数据在 Profile 或专门的申请表里。
            # 根据模型，RealNameVerification 没有存 real_name, id_card_number, 这些在 UserProfile.
            # 因此我们需要确保前端提交申请时更新了 UserProfile，或者我们从哪里获取这些信息？
            # 仔细查看模型：User.real_name_verification 关联 RealNameVerification
            # UserProfile 也有 real_name, id_card_number.
            # 审核通过后，通常不需要额外操作，因为业务逻辑会检查 user.is_verified
            pass
            
        elif action == 'reject':
            verification.status = 'rejected'
            verification.reject_reason = reason
        
        verification.reviewed_by = admin_id
        verification.reviewed_at = datetime.now()
        
        db.add(verification)
        db.commit()
        db.refresh(verification)
        return verification
        
    def get_verification_detail(self, db: Session, verification_id: int) -> Optional[RealNameVerification]:
        return db.query(RealNameVerification).options(
            joinedload(RealNameVerification.user).joinedload(User.profile)
        ).filter(RealNameVerification.id == verification_id).first()

verification_service = VerificationService()
