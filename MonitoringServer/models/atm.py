

from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, text
from database import Base


class ATM(Base):
    __tablename__ = "atms"

    atm_id = Column(Integer, primary_key=True, autoincrement=True)

    branch_id = Column(
        Integer,
        ForeignKey("branches.branch_id"),
        nullable=True
    )

    atm_code = Column(String(30), unique=True, nullable=False)

    operational_status = Column(
        String(20),
        nullable=False,
        server_default=text("'OFFLINE'")
    )

    last_seen_at = Column(DateTime, nullable=True)

    created_at = Column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP")
    )
