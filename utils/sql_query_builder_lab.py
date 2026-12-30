"""Safe parameterized SQL SELECT query builder for practice exercises."""
from __future__ import annotations

from typing import Dict, List


def build_select_query(
    table: str,
    columns: List[str] | None = None,
    filters: Dict[str, object] | None = None,
    limit: int = 50,
) -> Dict[str, object]:
    cols = ", ".join(columns) if columns else "*"
    params: List[object] = []
    clauses: List[str] = []
    for k, v in (filters or {}).items():
        clauses.append(f"{k} = ?")
        params.append(v)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"SELECT {cols} FROM {table}{where} LIMIT {max(1, min(500, limit))};"
    return {"sql": sql, "params": params}
