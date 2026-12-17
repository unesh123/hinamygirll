from sqlalchemy import BigInteger, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from ..persistence.orm import Base


class RunHead(Base):
    __tablename__ = "run_heads"
    run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("agent_runs.run_id"), primary_key=True
    )
    parent_run_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    seq: Mapped[int] = mapped_column(Integer, default=0)
    last_hash: Mapped[str] = mapped_column(String(64), default="GENESIS")
    budget_json: Mapped[str] = mapped_column(Text, default="{}")
    steps_used: Mapped[int] = mapped_column(Integer, default=0)
    cost_microusd: Mapped[int] = mapped_column(BigInteger, default=0)
    started_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class EventRow(Base):
    __tablename__ = "run_events"
    __table_args__ = (UniqueConstraint("run_id", "seq", name="uq_run_events_sequence"),)
    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), ForeignKey("agent_runs.run_id"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    data_json: Mapped[str] = mapped_column(Text)


class RunValue(Base):
    __tablename__ = "run_values"
    __table_args__ = (UniqueConstraint("namespace", "key", name="uq_run_value_key"),)
    id: Mapped[str] = mapped_column(String(256), primary_key=True)
    namespace: Mapped[str] = mapped_column(String(64))
    key: Mapped[str] = mapped_column(String(160))
    run_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    data_json: Mapped[str] = mapped_column(Text)


class EffectRow(Base):
    __tablename__ = "run_effects"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), ForeignKey("agent_runs.run_id"), index=True)
    digest: Mapped[str] = mapped_column(String(64))
    tool: Mapped[str] = mapped_column(String(100))
    arguments_json: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default="reserved")
    result_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    worker: Mapped[str | None] = mapped_column(String(64), nullable=True)


TABLES = [RunHead.__table__, EventRow.__table__, RunValue.__table__, EffectRow.__table__]
