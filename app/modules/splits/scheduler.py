import logging

from app.core.database import get_connection
from app.modules.notifications.service import notify_split_completed
from app.modules.splits.service import SplitRunError, run_split
from app.modules.transfers.service import send_queued_transfers

logger = logging.getLogger(__name__)


def split_waiting_pay_ins() -> dict:
    """Splits every salary pay-in that has not been split yet, for users who
    have rules. Each pay-in runs in its own transaction, so one failure does
    not stop the others. Safe to run any number of times: a pay-in can only
    ever be split once."""
    with get_connection() as conn:
        waiting = conn.execute(
            "SELECT p.id, p.user_id FROM pay_ins p "
            "LEFT JOIN split_runs r ON r.pay_in_id = p.id "
            "WHERE r.id IS NULL "
            "AND EXISTS (SELECT 1 FROM split_rules s WHERE s.user_id = p.user_id) "
            "ORDER BY p.created_at"
        ).fetchall()

    done, failed = 0, 0
    for pay_in_id, user_id in waiting:
        try:
            with get_connection() as conn:
                run_id = run_split(conn, str(user_id), str(pay_in_id), "automatic")
            done += 1
            send_queued_transfers(run_id)
            notify_split_completed(str(user_id), run_id)
        except SplitRunError:
            pass  # e.g. split by someone else a moment ago
        except Exception:
            failed += 1
            logger.exception("Scheduled split failed for pay-in %s", pay_in_id)
    return {"waiting": len(waiting), "split": done, "failed": failed}
