from sqlalchemy.orm import Session, joinedload
from app.models.payment import Package
from typing import List

class PaymentService:
    def get_public_packages(self, db: Session) -> List[Package]:
        """
        获取公开展示的套餐列表及其权益
        """
        return db.query(Package).options(
            joinedload(Package.features)
        ).filter(Package.is_active == True).order_by(Package.id.asc()).all()

payment_service = PaymentService()
