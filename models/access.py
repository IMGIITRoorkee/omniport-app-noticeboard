from django.conf import settings
from django.db import models


class NoticeAccess(models.Model):
    """
    One read of the full text of an audited notice, kept so that an account
    which copies notices out of the noticeboard can be found afterwards

    Only notices of the banners in AUDITED_BANNER_SLUGS are recorded. The
    notice is kept as a plain id and a snapshot of its title, so the record
    survives the notice moving to ExpiredNotice or being deleted.
    """

    user = models.ForeignKey(
        to=settings.AUTH_USER_MODEL,
        related_name='noticeboard_accesses',
        on_delete=models.SET_NULL,
        null=True,
    )
    username = models.CharField(
        max_length=150,
    )

    notice_id = models.BigIntegerField()
    notice_title = models.CharField(
        max_length=255,
    )
    notice_created = models.DateTimeField(
        null=True,
    )
    is_expired = models.BooleanField(
        default=False,
    )

    ip_address = models.GenericIPAddressField(
        null=True,
    )
    user_agent = models.CharField(
        max_length=512,
        blank=True,
    )
    # 'session' for the website, 'jwt' for the mobile app and API tokens
    auth_method = models.CharField(
        max_length=32,
        blank=True,
    )
    # Browsers send these on requests from the noticeboard page, while
    # scripts usually leave them out
    referer = models.CharField(
        max_length=512,
        blank=True,
    )
    sec_fetch_site = models.CharField(
        max_length=32,
        blank=True,
    )

    datetime_accessed = models.DateTimeField(
        auto_now_add=True,
        db_index=True,
    )

    class Meta:
        """
        Meta class for NoticeAccess
        """

        indexes = [
            models.Index(fields=['user', 'datetime_accessed']),
            models.Index(fields=['notice_id']),
        ]

    def __str__(self):
        """
        Return the string representation of the model
        :return: the string representation of the model
        """

        return (
            f'{self.username} read #{self.notice_id} '
            f'at {self.datetime_accessed}'
        )
