#!/usr/bin/env python3
"""Validate security-critical production configuration."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Mapping


def validate_production_environment(
    environment: Mapping[str, str] | None = None,
) -> list[str]:
    """Return blocking configuration problems for production mode."""

    env = dict(os.environ if environment is None else environment)
    if env.get("SAAS_ENV", "development").lower() != "production":
        return []
    problems: list[str] = []
    if env.get("SAAS_AUTH_ENABLED", "false").lower() not in {
        "1",
        "true",
        "yes",
    }:
        problems.append("SAAS_AUTH_ENABLED must be true in production")

    try:
        tokens = json.loads(env.get("SAAS_AUTH_TOKENS", "{}"))
    except json.JSONDecodeError:
        tokens = {}
        problems.append("SAAS_AUTH_TOKENS must be valid JSON")
    if not isinstance(tokens, dict) or not tokens:
        problems.append("SAAS_AUTH_TOKENS must contain at least one token")
    elif any(len(str(token)) < 16 for token in tokens):
        problems.append("production bearer tokens must contain at least 16 characters")

    policy = Path(env.get("SAAS_POLICY_FILE", "catalog/access_policy.yaml"))
    if not policy.exists():
        problems.append(f"access policy file does not exist: {policy}")
    data_sources = Path(
        env.get("SAAS_DATA_SOURCES_FILE", "catalog/data_sources.yaml")
    )
    if not data_sources.exists():
        problems.append(f"data source registry file does not exist: {data_sources}")
    mcp_config = env.get("SAAS_MCP_CONFIG_FILE")
    if mcp_config and not Path(mcp_config).exists():
        problems.append(f"MCP configuration file does not exist: {mcp_config}")
    if not Path(env.get("SAAS_CHECKPOINT_DB", "data/checkpoints.sqlite")).parent.exists():
        problems.append("checkpoint directory does not exist")
    if env.get("DEEPSEEK_API_KEY", "").strip() == "":
        problems.append("DEEPSEEK_API_KEY is required")
    return problems
