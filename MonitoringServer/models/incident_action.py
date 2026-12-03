from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, text

from database import Base


class IncidentAction(Base):
    __tablename__ = "incident_actions"
    __table_args__ = (Index("incident_id", "incident_id"),)

    action_id = Column(Integer, primary_key=True, autoincrement=True)
    incident_id = Column(
        Integer,
        ForeignKey("incidents.incident_id"),
        nullable=False,
    )
    action_description = Column(String(255), nullable=False)
    action_taken_by = Column(String(100), nullable=True)
    action_time = Column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
