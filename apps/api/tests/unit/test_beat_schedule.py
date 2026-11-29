"""Unit tests for Celery Beat schedule configuration."""

from celery.schedules import crontab

from app.workers.beat_schedule import (
    ALERT_EVAL_EVENING_IST_HOUR,
    ALERT_EVAL_EVENING_IST_MINUTE,
    ALERT_EVAL_EVENING_UTC_HOUR,
    ALERT_EVAL_EVENING_UTC_MINUTE,
    ALERT_EVAL_MORNING_IST_HOUR,
    ALERT_EVAL_MORNING_IST_MINUTE,
    ALERT_EVAL_MORNING_UTC_HOUR,
    ALERT_EVAL_MORNING_UTC_MINUTE,
    CELERY_BEAT_SCHEDULE,
    PURGE_TOKENS_HOUR_UTC,
    PURGE_TOKENS_MINUTE_UTC,
    SYNC_EVENING_HOUR_UTC,
    SYNC_EVENING_MINUTE_UTC,
    SYNC_MORNING_HOUR_UTC,
    SYNC_MORNING_MINUTE_UTC,
)


def test_beat_schedule_named_constants() -> None:
    # 21:30 Asia/Kolkata (IST) = 16:00 UTC
    assert SYNC_EVENING_HOUR_UTC == 16
    assert SYNC_EVENING_MINUTE_UTC == 0

    # 06:00 Asia/Kolkata (IST) = 00:30 UTC
    assert SYNC_MORNING_HOUR_UTC == 0
    assert SYNC_MORNING_MINUTE_UTC == 30

    # 03:30 Asia/Kolkata (IST) = 22:00 UTC
    assert PURGE_TOKENS_HOUR_UTC == 22
    assert PURGE_TOKENS_MINUTE_UTC == 0


def test_beat_schedule_entries() -> None:
    assert "sync-amfi-nav-evening" in CELERY_BEAT_SCHEDULE
    evening_entry = CELERY_BEAT_SCHEDULE["sync-amfi-nav-evening"]
    assert evening_entry["task"] == "sync_amfi_nav"
    evening_sched = evening_entry["schedule"]
    assert isinstance(evening_sched, crontab)
    assert 16 in evening_sched.hour
    assert 0 in evening_sched.minute

    assert "sync-amfi-nav-morning" in CELERY_BEAT_SCHEDULE
    morning_entry = CELERY_BEAT_SCHEDULE["sync-amfi-nav-morning"]
    assert morning_entry["task"] == "sync_amfi_nav"
    morning_sched = morning_entry["schedule"]
    assert isinstance(morning_sched, crontab)
    assert 0 in morning_sched.hour
    assert 30 in morning_sched.minute

    assert "purge-stale-document-uploads-daily" in CELERY_BEAT_SCHEDULE
    purge_entry = CELERY_BEAT_SCHEDULE["purge-stale-document-uploads-daily"]
    assert purge_entry["task"] == "purge_stale_document_uploads"
    purge_sched = purge_entry["schedule"]
    assert isinstance(purge_sched, crontab)

    # 07:15 IST = 01:45 UTC; 23:15 IST = 17:45 UTC
    assert (ALERT_EVAL_MORNING_IST_HOUR, ALERT_EVAL_MORNING_IST_MINUTE) == (7, 15)
    assert (ALERT_EVAL_MORNING_UTC_HOUR, ALERT_EVAL_MORNING_UTC_MINUTE) == (1, 45)
    assert (ALERT_EVAL_EVENING_IST_HOUR, ALERT_EVAL_EVENING_IST_MINUTE) == (23, 15)
    assert (ALERT_EVAL_EVENING_UTC_HOUR, ALERT_EVAL_EVENING_UTC_MINUTE) == (17, 45)

    assert "evaluate-alerts-morning" in CELERY_BEAT_SCHEDULE
    m_alert = CELERY_BEAT_SCHEDULE["evaluate-alerts-morning"]
    assert m_alert["task"] == "evaluate_alerts"
    m_sched = m_alert["schedule"]
    assert isinstance(m_sched, crontab)
    assert 1 in m_sched.hour and 45 in m_sched.minute

    assert "evaluate-alerts-evening" in CELERY_BEAT_SCHEDULE
    e_alert = CELERY_BEAT_SCHEDULE["evaluate-alerts-evening"]
    assert e_alert["task"] == "evaluate_alerts"
    e_sched = e_alert["schedule"]
    assert isinstance(e_sched, crontab)
    assert 17 in e_sched.hour and 45 in e_sched.minute
