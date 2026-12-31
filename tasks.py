import logging

from omniport.celery import celery_app

from noticeboard.models import Notice
from noticeboard.utils.send_push_notification import send_push_notification

logger = logging.getLogger('noticeboard')


# Not retried: a push that failed halfway has already reached some people, and
# a retry would reach them again. The pushes to FCM that this starts are tasks
# of their own in the notifications service, which are retried.
@celery_app.task(queue='notifications', ignore_result=True)
def push_notice(notice_id, persons=None):
    """
    Push a newly published notice
    :param notice_id: id of the notice
    :param persons: ids of persons who replace the subscribers
    """

    notice = Notice.objects.filter(pk=notice_id, is_draft=False).first()
    if notice is None:
        logger.info(f'Notice #{notice_id} was withdrawn before its push')
        return

    send_push_notification(
        template=notice.title,
        category=notice.banner.category_node,
        notice_id=notice_id,
        persons=persons,
    )


def queue_notice_push(notice_id, persons=None):
    """
    Push a notice in the background, so that the uploader does not wait while
    the phones of every follower are looked up
    :param notice_id: id of the notice
    :param persons: ids of persons who replace the subscribers
    :return: whether the push was queued
    """

    # The notice is saved and its emails are queued by now, so a broker that
    # is down must not turn the upload into an error that the uploader retries
    try:
        push_notice.delay(notice_id, persons)
    except Exception:
        logger.exception(f'Could not queue the push of notice #{notice_id}')
        return False

    return True
