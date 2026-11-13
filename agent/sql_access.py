#!/usr/bin/env python3
"""AST-level SQL access checks for tables, columns and account regions."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlglot import exp, parse_one
from sqlglot.errors import ParseError


@dataclass(frozen=True)
class SQLAccessResult:
    """Normalized access result used by the SQL generation node."""

    allowed: bool
    reason: str
    tables: frozenset[str]
    columns: frozenset[str]


def _policy_value(policy: dict[str, Any] | None, key: str) -> Any:
    """Return one access-policy field or None."""
    return (policy or {}).get(key)


def _contains_region_column(node: exp.Expression) -> bool:
    """Return whether an AST subtree references a region column."""

    return any(
        isinstance(column, exp.Column)
        and column.name.casefold() == "region"
        for column in node.find_all(exp.Column)
    )


def _is_accounts_region(
    column: exp.Column,
    alias_to_table: dict[str, str],
    table_names: frozenset[str],
) -> bool:
    """Return whether a region column resolves specifically to accounts."""

    if column.name.casefold() != "region":
        return False
    table_ref = column.table.casefold()
    if table_ref:
        return alias_to_table.get(table_ref) == "accounts"
    return table_names == frozenset({"accounts"})


def validate_sql_access(
    sql: str,
    policy: dict[str, Any] | None,
) -> SQLAccessResult:
    """Validate one parsed SQL statement against a serialized access policy."""

    if not policy:
        return SQLAccessResult(True, "", frozenset(), frozenset())
    try:
        statement = parse_one(sql, read="sqlite")
    except ParseError as error:
        return SQLAccessResult(False, f"SQL AST parse failed: {error}", frozenset(), frozenset())
    if statement is None or not isinstance(statement, (exp.Select, exp.Union)):
        return SQLAccessResult(False, "SQL AST must be a SELECT query", frozenset(), frozenset())

    cte_names = {
        cte.alias_or_name.casefold() for cte in statement.find_all(exp.CTE)
    }
    table_nodes = [
        table
        for table in statement.find_all(exp.Table)
        if table.name.casefold() not in cte_names
    ]
    table_names = frozenset(table.name.casefold() for table in table_nodes)
    allowed_tables = _policy_value(policy, "allowed_tables")
    if allowed_tables is not None:
        unauthorized = table_names - {
            str(table).casefold() for table in allowed_tables
        }
        if unauthorized:
            return SQLAccessResult(
                False,
                f"tables are not permitted: {sorted(unauthorized)}",
                table_names,
                frozenset(),
            )

    alias_to_table = {
        table.alias_or_name.casefold(): table.name.casefold()
        for table in table_nodes
    }
    denied_by_table = {
        str(table).casefold(): {
            str(column).casefold() for column in columns
        }
        for table, columns in (_policy_value(policy, "denied_columns") or {}).items()
    }
    columns = frozenset(
        column.name.casefold() for column in statement.find_all(exp.Column)
    )
    for column in statement.find_all(exp.Column):
        column_name = column.name.casefold()
        table_ref = column.table.casefold()
        resolved_table = alias_to_table.get(table_ref, table_ref)
        candidate_tables = (
            {resolved_table}
            if resolved_table
            else table_names or set(alias_to_table.values())
        )
        if any(column_name in denied_by_table.get(table, set()) for table in candidate_tables):
            return SQLAccessResult(
                False,
                f"column is not permitted: {column.sql(dialect='sqlite')}",
                table_names,
                columns,
            )
    if any(denied_by_table.get(table) for table in table_names) and any(
        isinstance(item, exp.Star) for item in statement.find_all(exp.Star)
    ):
        return SQLAccessResult(
            False,
            "SELECT * is not permitted because the table has restricted columns",
            table_names,
            columns,
        )

    allowed_regions = _policy_value(policy, "allowed_regions")
    if allowed_regions is not None:
        for or_node in statement.find_all(exp.Or):
            if _contains_region_column(or_node) and (
                not _contains_region_column(or_node.this)
                or not _contains_region_column(or_node.expression)
            ):
                return SQLAccessResult(
                    False,
                    "region filters cannot be bypassed with an unrestricted OR branch",
                    table_names,
                    columns,
                )
        if "accounts" not in table_names:
            return SQLAccessResult(
                False,
                "row-restricted queries must join accounts for region filtering",
                table_names,
                columns,
            )
        regions: set[str] = set()
        found_region_filter = False
        for node in statement.find_all(exp.EQ):
            left, right = node.this, node.expression
            if isinstance(left, exp.Column) and _is_accounts_region(
                left,
                alias_to_table,
                table_names,
            ):
                if not isinstance(right, exp.Literal) or not right.is_string:
                    return SQLAccessResult(
                        False,
                        "region filter must use an allowed string literal",
                        table_names,
                        columns,
                    )
                regions.add(str(right.this))
                found_region_filter = True
        for node in statement.find_all(exp.In):
            column = node.this
            if isinstance(column, exp.Column) and _is_accounts_region(
                column,
                alias_to_table,
                table_names,
            ):
                for literal in node.expressions:
                    if not isinstance(literal, exp.Literal) or not literal.is_string:
                        return SQLAccessResult(
                            False,
                            "region IN filter must use string literals",
                            table_names,
                            columns,
                        )
                    regions.add(str(literal.this))
                found_region_filter = True
        permitted_regions = {str(region) for region in allowed_regions}
        if not found_region_filter:
            return SQLAccessResult(
                False,
                "row-restricted queries require an accounts.region filter",
                table_names,
                columns,
            )
        if not regions or not regions <= permitted_regions:
            return SQLAccessResult(
                False,
                f"regions are not permitted: {sorted(regions - permitted_regions)}",
                table_names,
                columns,
            )
        if re.search(r"\bregion\s*(?:!=|<>|NOT\s+IN)\b", sql, re.IGNORECASE):
            return SQLAccessResult(
                False,
                "negative region predicates are not permitted",
                table_names,
                columns,
            )
    return SQLAccessResult(True, "", table_names, columns)
