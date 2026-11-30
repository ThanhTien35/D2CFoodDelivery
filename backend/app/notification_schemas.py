"""Pydantic request/response schemas for notification device registration (never echoing raw tokens)."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class DeviceRegisterIn(BaseModel):
    installation_id: str = Field(..., min_length=3, max_length=128)
    registration_token: str = Field(..., min_length=12, max_length=512)
    principal_id: str = Field(..., min_length=2, max_length=64)
    principal_role: Literal["CUSTOMER", "MERCHANT"]
    platform: Literal["ANDROID"] = "ANDROID"
    binding_version: int = Field(..., ge=1, le=1_000_000_000)

    @field_validator("installation_id", "registration_token", "principal_id")
    @classmethod
    def _strip_non_empty(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("Value must not be blank")
        if any(c.isspace() for c in s):
            raise ValueError("Value must not contain whitespace")
        return s


class DeviceRegisterOut(BaseModel):
    registration_id: int
    installation_id: str
    principal_role: str
    binding_version: int
    active: bool
    updated_at: datetime


class DeviceUnregisterIn(BaseModel):
    installation_id: str = Field(..., min_length=3, max_length=128)
    principal_id: str | None = Field(default=None, min_length=2, max_length=64)
    principal_role: Literal["CUSTOMER", "MERCHANT"] | None = None
    binding_version: int | None = Field(default=None, ge=1, le=1_000_000_000)

    @field_validator("installation_id")
    @classmethod
    def _strip_install(cls, v: str) -> str:
        s = v.strip()
        if not s or any(c.isspace() for c in s):
            raise ValueError("installation_id must not be blank or contain whitespace")
        return s


class DeviceUnregisterOut(BaseModel):
    installation_id: str
    deactivated_count: int
    active: bool
    updated_at: datetime
