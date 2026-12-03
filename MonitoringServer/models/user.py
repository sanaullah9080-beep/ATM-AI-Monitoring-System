from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, text

from database import Base


class User(Base):
    __tablename__ = "users"

    user_id = Column(Integer, primary_key=True, autoincrement=True)
    full_name = Column(String(100), nullable=False)
    email = Column(String(150), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False)
    is_active = Column(Boolean, nullable=False, server_default=text("1"))
    created_at = Column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    branch_id = Column(
        Integer,
        ForeignKey(
            "branches.branch_id",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        nullable=True,
        index=True,
    )
