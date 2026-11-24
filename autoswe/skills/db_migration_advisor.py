"""Database Modeling, Indexing & Migration Advisory Skill."""
import re
from typing import List, Dict, Any
from pydantic import BaseModel

class MigrationCheckResult(BaseModel):
    has_primary_key: bool
    missing_indexes: List[str]
    potential_sql_injection: bool
    recommendations: List[str]

class DBMigrationAdvisor:
    """Software Engineering Skill: Database & Data Modeling Specialist."""

    @classmethod
    def analyze_sql_schema(cls, schema_text: str) -> MigrationCheckResult:
        has_pk = bool(re.search(r"PRIMARY\s+KEY", schema_text, re.IGNORECASE))
        missing_indexes = []
        recs = []

        # Foreign keys check
        fk_matches = re.findall(r"FOREIGN\s+KEY\s*\((.*?)\)", schema_text, re.IGNORECASE)
        for fk in fk_matches:
            col = fk.strip(" `\"")
            if not re.search(rf"INDEX.*?\({col}\)", schema_text, re.IGNORECASE):
                missing_indexes.append(col)
                recs.append(f"Add non-clustered index on foreign key column '{col}' to prevent table scans.")

        has_concat_sql = bool(re.search(r"SELECT.*?\+.*?FROM", schema_text, re.IGNORECASE) or 
                             re.search(r"f[\"'].*?SELECT.*?\{.*?\}", schema_text, re.IGNORECASE))

        if not has_pk:
            recs.append("Every table must have an explicit clustered primary key (e.g. UUIDv7 or BIGINT IDENTITY).")

        return MigrationCheckResult(
            has_primary_key=has_pk,
            missing_indexes=missing_indexes,
            potential_sql_injection=has_concat_sql,
            recommendations=recs
        )
