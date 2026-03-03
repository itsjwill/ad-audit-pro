"""
Audit History Store — Persistent audit tracking with trend analysis.

Stores every audit result in SQLite so you can track score
progression, identify regressions, and show clients improvement.

Usage:
    from tools.audit_store import AuditStore

    store = AuditStore()
    store.save_audit("google", 82, "B", checks=[...], account_id="123-456-7890")
    trends = store.get_trends("google", account_id="123-456-7890")
    print(trends["score_history"])
"""

import json
import logging
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

DEFAULT_DB = Path.home() / ".claude" / "skills" / "ads" / "data" / "audit_history.db"


class AuditStore:
    """Persistent audit history with trend analysis."""

    def __init__(self, db_path: str = None):
        self.db_path = Path(db_path) if db_path else DEFAULT_DB
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path), timeout=30)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self._init_tables()

    def _init_tables(self):
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS audits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                platform TEXT NOT NULL,
                account_id TEXT,
                account_name TEXT,
                score REAL NOT NULL,
                grade TEXT NOT NULL,
                checks_json TEXT,
                category_scores_json TEXT,
                quick_wins_json TEXT,
                critical_issues_json TEXT,
                metadata_json TEXT
            );

            CREATE TABLE IF NOT EXISTS check_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                audit_id INTEGER NOT NULL,
                check_id TEXT NOT NULL,
                check_name TEXT NOT NULL,
                category TEXT NOT NULL,
                severity TEXT NOT NULL,
                result TEXT NOT NULL,
                finding TEXT,
                recommendation TEXT,
                FOREIGN KEY (audit_id) REFERENCES audits(id)
            );

            CREATE TABLE IF NOT EXISTS creative_scores (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                account_id TEXT,
                platform TEXT NOT NULL,
                image_path TEXT,
                overall_score REAL,
                grade TEXT,
                scores_json TEXT,
                improvements_json TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_audits_platform
                ON audits(platform, account_id, timestamp);
            CREATE INDEX IF NOT EXISTS idx_checks_audit
                ON check_results(audit_id);
        """)
        self.conn.commit()

    def save_audit(
        self,
        platform: str,
        score: float,
        grade: str,
        checks: list[dict] = None,
        category_scores: dict = None,
        quick_wins: list[dict] = None,
        critical_issues: list[dict] = None,
        account_id: str = None,
        account_name: str = None,
        metadata: dict = None,
    ) -> int:
        """
        Save an audit result. Returns the audit ID.
        """
        cursor = self.conn.execute(
            """
            INSERT INTO audits
                (timestamp, platform, account_id, account_name, score, grade,
                 checks_json, category_scores_json, quick_wins_json,
                 critical_issues_json, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                datetime.now().isoformat(),
                platform,
                account_id,
                account_name,
                score,
                grade,
                json.dumps(checks) if checks else None,
                json.dumps(category_scores) if category_scores else None,
                json.dumps(quick_wins) if quick_wins else None,
                json.dumps(critical_issues) if critical_issues else None,
                json.dumps(metadata) if metadata else None,
            ),
        )
        audit_id = cursor.lastrowid

        # Save individual check results
        if checks:
            for check in checks:
                self.conn.execute(
                    """
                    INSERT INTO check_results
                        (audit_id, check_id, check_name, category,
                         severity, result, finding, recommendation)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        audit_id,
                        check.get("id", ""),
                        check.get("name", ""),
                        check.get("category", ""),
                        check.get("severity", "medium"),
                        check.get("result", "N/A"),
                        check.get("finding", ""),
                        check.get("recommendation", ""),
                    ),
                )

        self.conn.commit()
        logger.info(
            "Saved %s audit: score=%s grade=%s (id=%d)",
            platform, score, grade, audit_id,
        )
        return audit_id

    def save_creative_score(
        self,
        platform: str,
        overall_score: float,
        grade: str,
        scores: dict,
        improvements: list[str],
        image_path: str = None,
        account_id: str = None,
    ):
        """Save a creative scoring result."""
        self.conn.execute(
            """
            INSERT INTO creative_scores
                (timestamp, account_id, platform, image_path,
                 overall_score, grade, scores_json, improvements_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                datetime.now().isoformat(),
                account_id,
                platform,
                image_path,
                overall_score,
                grade,
                json.dumps(scores),
                json.dumps(improvements),
            ),
        )
        self.conn.commit()

    def get_trends(
        self,
        platform: str,
        account_id: str = None,
        days: int = 90,
    ) -> dict:
        """
        Get audit score trends over time.

        Returns score history, improved/degraded checks, and summary.
        """
        since = (datetime.now() - timedelta(days=days)).isoformat()

        query = """
            SELECT id, timestamp, score, grade, category_scores_json,
                   quick_wins_json, critical_issues_json
            FROM audits
            WHERE platform = ? AND timestamp >= ?
        """
        params = [platform, since]

        if account_id:
            query += " AND account_id = ?"
            params.append(account_id)

        query += " ORDER BY timestamp ASC"

        rows = self.conn.execute(query, params).fetchall()

        if not rows:
            return {"score_history": [], "message": "No audit history found."}

        score_history = []
        for row in rows:
            score_history.append({
                "audit_id": row[0],
                "date": row[1][:10],
                "score": row[2],
                "grade": row[3],
                "category_scores": json.loads(row[4]) if row[4] else {},
            })

        # Compare first vs last audit
        improved = []
        degraded = []
        stalled = []

        if len(rows) >= 2:
            first_id, last_id = rows[0][0], rows[-1][0]
            first_checks = self._get_check_results(first_id)
            last_checks = self._get_check_results(last_id)

            first_map = {c["check_id"]: c["result"] for c in first_checks}
            last_map = {c["check_id"]: c["result"] for c in last_checks}

            for check_id, last_result in last_map.items():
                first_result = first_map.get(check_id)
                if not first_result:
                    continue
                if _result_rank(last_result) > _result_rank(first_result):
                    improved.append(check_id)
                elif _result_rank(last_result) < _result_rank(first_result):
                    degraded.append(check_id)
                elif last_result == first_result and last_result != "PASS":
                    stalled.append(check_id)

        return {
            "platform": platform,
            "period_days": days,
            "audit_count": len(rows),
            "score_history": score_history,
            "current_score": rows[-1][2],
            "current_grade": rows[-1][3],
            "score_change": rows[-1][2] - rows[0][2] if len(rows) >= 2 else 0,
            "improved_checks": improved,
            "degraded_checks": degraded,
            "stalled_checks": stalled,
        }

    def _get_check_results(self, audit_id: int) -> list[dict]:
        rows = self.conn.execute(
            """
            SELECT check_id, check_name, category, severity, result,
                   finding, recommendation
            FROM check_results WHERE audit_id = ?
            """,
            (audit_id,),
        ).fetchall()

        return [
            {
                "check_id": r[0],
                "check_name": r[1],
                "category": r[2],
                "severity": r[3],
                "result": r[4],
                "finding": r[5],
                "recommendation": r[6],
            }
            for r in rows
        ]

    def get_latest_audit(self, platform: str, account_id: str = None) -> Optional[dict]:
        """Get the most recent audit for a platform."""
        query = "SELECT * FROM audits WHERE platform = ?"
        params = [platform]
        if account_id:
            query += " AND account_id = ?"
            params.append(account_id)
        query += " ORDER BY timestamp DESC LIMIT 1"

        row = self.conn.execute(query, params).fetchone()
        if not row:
            return None

        return {
            "id": row[0],
            "timestamp": row[1],
            "platform": row[2],
            "account_id": row[3],
            "account_name": row[4],
            "score": row[5],
            "grade": row[6],
            "checks": json.loads(row[7]) if row[7] else [],
            "category_scores": json.loads(row[8]) if row[8] else {},
            "quick_wins": json.loads(row[9]) if row[9] else [],
            "critical_issues": json.loads(row[10]) if row[10] else [],
        }

    def get_all_accounts(self) -> list[dict]:
        """List all audited accounts."""
        rows = self.conn.execute("""
            SELECT DISTINCT platform, account_id, account_name,
                   MAX(score) as best_score, MIN(score) as worst_score,
                   COUNT(*) as audit_count, MAX(timestamp) as last_audit
            FROM audits
            GROUP BY platform, account_id
            ORDER BY last_audit DESC
        """).fetchall()

        return [
            {
                "platform": r[0],
                "account_id": r[1],
                "account_name": r[2],
                "best_score": r[3],
                "worst_score": r[4],
                "audit_count": r[5],
                "last_audit": r[6],
            }
            for r in rows
        ]

    def generate_trend_report(
        self,
        platform: str,
        account_id: str = None,
        days: int = 90,
    ) -> str:
        """Generate a markdown trend report."""
        trends = self.get_trends(platform, account_id, days)

        if not trends["score_history"]:
            return f"No audit history found for {platform}."

        lines = [
            f"# {platform.title()} Ads — Audit Trend Report",
            f"*Period: Last {days} days | Audits: {trends['audit_count']}*\n",
            "## Score Progression\n",
            "| Date | Score | Grade |",
            "|------|-------|-------|",
        ]

        for entry in trends["score_history"]:
            lines.append(
                f"| {entry['date']} | {entry['score']:.0f} | {entry['grade']} |"
            )

        change = trends["score_change"]
        direction = "improved" if change > 0 else "declined" if change < 0 else "unchanged"
        lines.append(f"\n**Net change: {change:+.0f} points ({direction})**\n")

        if trends["improved_checks"]:
            lines.append("## Improved Checks\n")
            for check in trends["improved_checks"]:
                lines.append(f"- {check}")

        if trends["degraded_checks"]:
            lines.append("\n## Degraded Checks (Action Needed)\n")
            for check in trends["degraded_checks"]:
                lines.append(f"- {check}")

        if trends["stalled_checks"]:
            lines.append(f"\n## Stalled ({len(trends['stalled_checks'])} checks unchanged)\n")
            for check in trends["stalled_checks"][:10]:
                lines.append(f"- {check}")

        return "\n".join(lines)

    def close(self):
        self.conn.close()


def _result_rank(result: str) -> int:
    """Convert PASS/WARNING/FAIL to numeric rank for comparison."""
    return {"FAIL": 0, "WARNING": 1, "PASS": 2, "N/A": -1}.get(result, -1)


# ──────────────────────────────────────────────────────────────
# Standalone usage
# ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    store = AuditStore()

    if len(sys.argv) > 1 and sys.argv[1] == "trends":
        platform = sys.argv[2] if len(sys.argv) > 2 else "google"
        print(store.generate_trend_report(platform))
    elif len(sys.argv) > 1 and sys.argv[1] == "accounts":
        accounts = store.get_all_accounts()
        for a in accounts:
            print(f"{a['platform']:10} | {a['account_id'] or 'N/A':20} | "
                  f"Score: {a['best_score']:.0f} | Audits: {a['audit_count']}")
    else:
        print("Usage:")
        print("  python audit_store.py trends [platform]  — Show score trends")
        print("  python audit_store.py accounts            — List all accounts")
