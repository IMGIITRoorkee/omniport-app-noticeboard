import ipaddress
import logging

from noticeboard.models import NoticeAccess

logger = logging.getLogger('noticeboard')

# Banners whose notices are audited on every read of their full text.
# Placement & Internship Cell notices carry interview shortlists with
# students' names and enrolment numbers, and have been scraped before.
AUDITED_BANNER_SLUGS = (
    'noticeboard__authorities__pic',
)


def _authentication_method(request):
    """
    Name how the request was authenticated: 'session' for the website, 'jwt'
    for the mobile app and API tokens, or the authenticator's class name
    :param request: the DRF request being served
    :return: a short label
    """

    authenticator = getattr(request, 'successful_authenticator', None)
    if authenticator is None:
        return ''

    name = type(authenticator).__name__
    if name == 'SessionAuthentication':
        return 'session'
    if name.startswith('JWT'):
        return 'jwt'
    return name[:32]


def _ip_address(request):
    """
    Return the source IP the IP ring middleware worked out, or None when it
    is not a valid address
    :param request: the DRF request being served
    :return: the address, or None
    """

    address = getattr(request, 'source_ip_address', None)
    try:
        return str(ipaddress.ip_address(address))
    except ValueError:
        return None


def record_notice_access(request, notice, is_expired=False):
    """
    Record that the requesting user read the full text of the given notice,
    when the notice belongs to an audited banner. Never raises: a failure to
    record is logged and the read goes ahead
    :param request: the DRF request being served
    :param notice: the Notice or ExpiredNotice that was read
    :param is_expired: whether the notice is an ExpiredNotice
    """

    try:
        if notice.banner.category_node.slug not in AUDITED_BANNER_SLUGS:
            return

        user = request.user
        meta = request.META
        if is_expired:
            notice_id = notice.notice_id
            notice_created = notice.notice_created_on
        else:
            notice_id = notice.id
            notice_created = notice.datetime_created

        NoticeAccess.objects.create(
            user=user,
            username=user.username,
            notice_id=notice_id,
            notice_title=notice.title[:255],
            notice_created=notice_created,
            is_expired=is_expired,
            ip_address=_ip_address(request),
            user_agent=meta.get('HTTP_USER_AGENT', '')[:512],
            auth_method=_authentication_method(request),
            referer=meta.get('HTTP_REFERER', '')[:512],
            sec_fetch_site=meta.get('HTTP_SEC_FETCH_SITE', '')[:32],
        )
    except Exception:
        logger.exception(
            f'Could not record a read of notice {getattr(notice, "pk", "?")}'
        )
