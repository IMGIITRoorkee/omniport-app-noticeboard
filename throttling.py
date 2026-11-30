import logging

from rest_framework.settings import api_settings
from rest_framework.throttling import SimpleRateThrottle

logger = logging.getLogger('noticeboard')


class NoticeboardRateThrottle(SimpleRateThrottle):
    """
    One shared budget for reading the noticeboard, counted per signed-in user
    and per IP address for anonymous callers, so that paging through the whole
    board in bulk gets cut off while ordinary browsing never comes near it

    The rate is read from the 'noticeboard' key of DEFAULT_THROTTLE_RATES and
    falls back to DEFAULT_RATE, so the app works before the key is configured
    """

    scope = 'noticeboard'
    DEFAULT_RATE = '600/hour'

    def get_rate(self):
        return self.THROTTLE_RATES.get(self.scope, self.DEFAULT_RATE)

    def get_cache_key(self, request, view):
        if request.user and request.user.is_authenticated:
            ident = request.user.pk
        else:
            ident = self.get_ident(request)

        return self.cache_format % {'scope': self.scope, 'ident': ident}

    def allow_request(self, request, view):
        allowed = super().allow_request(request, view)
        # Log a caller once per window, not on every refused request, so a
        # scraper hammering the API cannot flood the logs
        if not allowed and self.cache.add(
            f'{self.key}_logged', True, self.duration
        ):
            user = request.user
            who = (
                user.username if user and user.is_authenticated
                else 'anonymous'
            )
            logger.warning(
                f'Noticeboard rate limit hit by {who} from '
                f'{self.get_ident(request)} on {request.path}'
            )
        return allowed


# The project-wide throttles still apply on top of the noticeboard budget
NOTICEBOARD_THROTTLE_CLASSES = [
    *api_settings.DEFAULT_THROTTLE_CLASSES,
    NoticeboardRateThrottle,
]
