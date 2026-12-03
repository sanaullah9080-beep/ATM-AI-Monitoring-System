from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, text

from database import Base


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        Index("atm_id", "atm_id"),
        Index("component_id", "component_id"),
    )

    incident_id = Column(Integer, primary_key=True, autoincrement=True)
    atm_id = Column(
        Integer,
        ForeignKey("atms.atm_id"),
        nullable=False,
    )
    component_id = Column(
        Integer,
        ForeignKey("components.component_id"),
        nullable=True,
    )
    incident_type = Column(String(100), nullable=False)
    severity = Column(
        String(20),
        nullable=False,
        server_default=text("'MEDIUM'"),
    )
    status = Column(
        String(20),
        nullable=False,
        server_default=text("'OPEN'"),
    )
    detected_at = Column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    resolved_at = Column(DateTime, nullable=True)
