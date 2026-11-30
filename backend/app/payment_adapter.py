"""Simulated payment adapter interface and durable local MockPaymentAdapter."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable, Protocol
import uuid
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from . import database as database_module
from .payment_models import SimulatedPaymentLedger


class RefundAdapterOutcome(str, Enum):
    SUCCEEDED = "SUCCEEDED"
    RETRYABLE_FAILURE = "RETRYABLE_FAILURE"
    PERMANENT_FAILURE = "PERMANENT_FAILURE"
    UNKNOWN_OUTCOME = "UNKNOWN_OUTCOME"


@dataclass(frozen=True)
class RefundAdapterResult:
    outcome: RefundAdapterOutcome
    provider_refund_id: str | None = None
    error_code: str | None = None


class PaymentAdapter(Protocol):
    def refund_simulated(self, idempotency_key: str, amount: int) -> RefundAdapterResult:
        ...

    def lookup_refund(self, idempotency_key: str) -> RefundAdapterResult | None:
        ...


class MockPaymentAdapter:
    """Deterministic simulated payment adapter backed by an independent SQLite ledger transaction."""

    def __init__(
        self,
        session_factory: sessionmaker[Session] | None = None,
        scripted_outcomes: list[RefundAdapterOutcome] | None = None,
        unknown_resolves_to: RefundAdapterOutcome | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._scripted = list(scripted_outcomes) if scripted_outcomes else []
        self._unknown_resolves_to = unknown_resolves_to

    def _get_session_factory(self) -> sessionmaker[Session]:
        return self._session_factory or database_module.SessionLocal

    def refund_simulated(self, idempotency_key: str, amount: int) -> RefundAdapterResult:
        sf = self._get_session_factory()
        with sf() as db:
            existing = db.scalar(
                select(SimulatedPaymentLedger).where(
                    SimulatedPaymentLedger.idempotency_key == idempotency_key
                )
            )
            if existing is not None and existing.outcome == RefundAdapterOutcome.SUCCEEDED.value:
                return RefundAdapterResult(
                    outcome=RefundAdapterOutcome.SUCCEEDED,
                    provider_refund_id=existing.provider_refund_id,
                    error_code=None,
                )

            next_outcome = (
                self._scripted.pop(0)
                if self._scripted
                else RefundAdapterOutcome.SUCCEEDED
            )
            provider_id = (
                f"sim_ref_{uuid.uuid5(uuid.NAMESPACE_URL, idempotency_key).hex[:16]}"
                if next_outcome == RefundAdapterOutcome.SUCCEEDED
                else None
            )
            err_code = None if next_outcome == RefundAdapterOutcome.SUCCEEDED else f"SIM_{next_outcome.value}"

            if next_outcome == RefundAdapterOutcome.UNKNOWN_OUTCOME and self._unknown_resolves_to == RefundAdapterOutcome.SUCCEEDED:
                # Simulates adapter-side execution succeeding while response to caller was lost
                persisted_outcome = RefundAdapterOutcome.SUCCEEDED.value
                persisted_pid = f"sim_ref_{uuid.uuid5(uuid.NAMESPACE_URL, idempotency_key).hex[:16]}"
                persisted_err = None
            else:
                persisted_outcome = next_outcome.value
                persisted_pid = provider_id
                persisted_err = err_code

            if existing is None:
                row = SimulatedPaymentLedger(
                    idempotency_key=idempotency_key,
                    operation_type="REFUND",
                    amount=amount,
                    outcome=persisted_outcome,
                    provider_refund_id=persisted_pid,
                    error_code=persisted_err,
                )
                db.add(row)
            else:
                existing.outcome = persisted_outcome
                existing.provider_refund_id = persisted_pid
                existing.error_code = persisted_err
            db.commit()

            return RefundAdapterResult(
                outcome=next_outcome,
                provider_refund_id=provider_id,
                error_code=err_code,
            )

    def lookup_refund(self, idempotency_key: str) -> RefundAdapterResult | None:
        sf = self._get_session_factory()
        with sf() as db:
            existing = db.scalar(
                select(SimulatedPaymentLedger).where(
                    SimulatedPaymentLedger.idempotency_key == idempotency_key
                )
            )
            if existing is None:
                return None
            return RefundAdapterResult(
                outcome=RefundAdapterOutcome(existing.outcome),
                provider_refund_id=existing.provider_refund_id,
                error_code=existing.error_code,
            )
