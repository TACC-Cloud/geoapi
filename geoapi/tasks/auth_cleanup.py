from geoapi.celery_app import app
from geoapi.db import create_task_session
from geoapi.services.users import UserService
from geoapi.log import logging

logger = logging.getLogger(__name__)

# Stored Tapis tokens are cleared for users idle longer than this
IDLE_DAYS = 7


@app.task()
def clear_idle_users_tokens() -> int:
    """Remove stored Tapis tokens of users who have not used GeoAPI recently"""
    with create_task_session() as session:
        count = UserService.clear_idle_users_tokens(session, IDLE_DAYS)
    logger.info(
        f"Cleared stored tokens of {count} user(s) idle for more than {IDLE_DAYS} days"
    )
    return count
