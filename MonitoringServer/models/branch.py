
from sqlalchemy import Column, Integer, String, DateTime
from sqlalchemy.sql import func

from database import Base


class Branch(Base):

    __tablename__ = "branches"

    branch_id = Column(
        Integer,
        primary_key=True,
        autoincrement=True
    )

    branch_code = Column(
        String(20),
        unique=True,
        nullable=False
    )

    branch_name = Column(
        String(100),
        nullable=False
    )

    city = Column(
        String(60),
        nullable=False
    )

    address = Column(
        String(255),
        nullable=True
    )

    created_at = Column(
        DateTime,
        nullable=False,
        server_default=func.current_timestamp()
    )
