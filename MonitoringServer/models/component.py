from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, text

from database import Base


class Component(Base):
    __tablename__ = "components"

    component_id = Column(Integer, primary_key=True, autoincrement=True)
    component_name = Column(String(50), unique=True, nullable=False)


class ATMComponentStatus(Base):
    __tablename__ = "atm_component_status"

    atm_id = Column(
        Integer,
        ForeignKey("atms.atm_id"),
        primary_key=True,
    )
    component_id = Column(
        Integer,
        ForeignKey("components.component_id"),
        primary_key=True,
    )
    status = Column(String(30), nullable=False)
    last_updated = Column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        server_onupdate=text("CURRENT_TIMESTAMP"),
    )


class StatusHistory(Base):
    __tablename__ = "status_history"

    history_id = Column(Integer, primary_key=True, autoincrement=True)
    atm_id = Column(
        Integer,
        ForeignKey("atms.atm_id"),
        nullable=False,
    )
    component_id = Column(
        Integer,
        ForeignKey("components.component_id"),
        nullable=False,
    )
    status = Column(String(30), nullable=False)
    recorded_at = Column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
