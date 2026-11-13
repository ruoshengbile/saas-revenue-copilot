#!/usr/bin/env python3
"""Bearer-token authentication and per-user data-access policies."""

from __future__ import annotations

import hmac
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_POLICY_PATH = PROJECT_ROOT / "catalog" / "access_policy.yaml"


class AuthError(RuntimeError):
    """Raised when authentication or authorization fails."""

    def __init__(self, message: str, *, status_code: int = 401) -> None:
        """Store the authentication failure and HTTP-compatible status code."""
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class AccessPolicy:
    """Data-access limits applied to one authenticated user."""

    allowed_tables: frozenset[str] | None = None
    allowed_sources: frozenset[str] | None = None
    denied_columns: dict[str, frozenset[str]] = field(default_factory=dict)
    allowed_regions: frozenset[str] | None = None
    is_admin: bool = False
    can_manage_memory: bool = True

    @classmethod
    def from_dict(cls, value: dict[str, Any] | None) -> "AccessPolicy":
        """Build a policy from YAML-compatible values."""

        data = value or {}
        allowed_tables = data.get("allowed_tables")
        if allowed_tables is None or "*" in allowed_tables or data.get("is_admin"):
            tables: frozenset[str] | None = None
        else:
            tables = frozenset(str(item) for item in allowed_tables)
        denied = {
            str(table): frozenset(str(column) for column in columns)
            for table, columns in (data.get("denied_columns") or {}).items()
        }
        regions = data.get("allowed_regions")
        allowed_sources = data.get("allowed_sources")
        return cls(
            allowed_tables=tables,
            allowed_sources=(
                frozenset(str(source) for source in allowed_sources)
                if allowed_sources is not None
                else None
            ),
            denied_columns=denied,
            allowed_regions=(
                frozenset(str(region) for region in regions)
                if regions is not None
                else None
            ),
            is_admin=bool(data.get("is_admin", False)),
            can_manage_memory=bool(data.get("can_manage_memory", True)),
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize the policy for graph state and tests."""

        return {
            "allowed_tables": (
                sorted(self.allowed_tables)
                if self.allowed_tables is not None
                else None
            ),
            "allowed_sources": (
                sorted(self.allowed_sources)
                if self.allowed_sources is not None
                else None
            ),
            "denied_columns": {
                table: sorted(columns)
                for table, columns in self.denied_columns.items()
            },
            "allowed_regions": (
                sorted(self.allowed_regions)
                if self.allowed_regions is not None
                else None
            ),
            "is_admin": self.is_admin,
            "can_manage_memory": self.can_manage_memory,
        }


@dataclass(frozen=True)
class AuthUser:
    """Authenticated identity plus its effective data policy."""

    user_id: str
    policy: AccessPolicy


class AuthManager:
    """Resolve bearer tokens to users and enforce identity boundaries."""

    def __init__(
        self,
        *,
        enabled: bool,
        tokens: dict[str, str] | None = None,
        policies: dict[str, AccessPolicy] | None = None,
        default_user: str = "default",
    ) -> None:
        """Initialize token mappings, policies and the authentication mode."""
        self.enabled = enabled
        self.tokens = dict(tokens or {})
        self.policies = dict(policies or {})
        self.default_user = default_user

    @classmethod
    def from_env(cls, policy_path: Path | None = None) -> "AuthManager":
        """Load authentication settings and a YAML policy file from environment."""

        enabled = os.getenv("SAAS_AUTH_ENABLED", "false").lower() in {
            "1",
            "true",
            "yes",
        }
        raw_tokens = os.getenv("SAAS_AUTH_TOKENS", "{}")
        try:
            tokens = json.loads(raw_tokens)
        except json.JSONDecodeError as error:
            raise ValueError("SAAS_AUTH_TOKENS must be a JSON object") from error
        if not isinstance(tokens, dict):
            raise ValueError("SAAS_AUTH_TOKENS must be a JSON object")

        path = policy_path or Path(
            os.getenv("SAAS_POLICY_FILE", str(DEFAULT_POLICY_PATH))
        )
        policies: dict[str, AccessPolicy] = {}
        if path.exists():
            payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            policies = {
                str(user_id): AccessPolicy.from_dict(policy)
                for user_id, policy in (payload.get("users") or {}).items()
            }
        return cls(
            enabled=enabled,
            tokens={str(token): str(user) for token, user in tokens.items()},
            policies=policies,
        )

    def _policy_for(self, user_id: str) -> AccessPolicy:
        """Return the configured policy or a deny-all fallback."""
        return self.policies.get(
            user_id,
            AccessPolicy() if not self.enabled else AccessPolicy(
                allowed_tables=frozenset(),
                can_manage_memory=False,
            ),
        )

    def authenticate(
        self,
        authorization: str | None,
        *,
        fallback_user_id: str | None = None,
    ) -> AuthUser:
        """Resolve a bearer token and return the authenticated user."""

        if not self.enabled:
            user_id = fallback_user_id or self.default_user
            policy = self.policies.get(user_id, AccessPolicy())
            return AuthUser(user_id=user_id, policy=policy)
        if not authorization or not authorization.lower().startswith("bearer "):
            raise AuthError("missing bearer token")
        token = authorization.split(" ", 1)[1].strip()
        user_id = next(
            (
                candidate_user
                for candidate_token, candidate_user in self.tokens.items()
                if hmac.compare_digest(token, candidate_token)
            ),
            None,
        )
        if user_id is None:
            raise AuthError("invalid bearer token")
        return AuthUser(user_id=user_id, policy=self._policy_for(user_id))

    def require_user(
        self,
        authenticated: AuthUser,
        requested_user_id: str,
    ) -> None:
        """Reject requests that act on another user's memory or identity."""

        if (
            self.enabled
            and not authenticated.policy.is_admin
            and requested_user_id != authenticated.user_id
        ):
            raise AuthError("user scope mismatch", status_code=403)
