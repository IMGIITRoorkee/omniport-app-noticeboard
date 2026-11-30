from django.contrib import admin
from omniport.admin.site import omnipotence

from noticeboard.models import *

# Register all models

omnipotence.register(Notice)
omnipotence.register(ExpiredNotice)
omnipotence.register(NoticeUser)
omnipotence.register(Permission)
omnipotence.register(Banner)


class NoticeAccessAdmin(admin.ModelAdmin):
    """
    Audit log of reads of audited notices, for tracing accounts that copy
    them out of the noticeboard. Records are read-only.
    """

    list_display = (
        'datetime_accessed', 'username', 'notice_id', 'notice_title',
        'ip_address', 'auth_method', 'sec_fetch_site', 'user_agent',
    )
    list_filter = ('auth_method', 'is_expired', 'datetime_accessed')
    search_fields = ('username', 'notice_title', 'ip_address', 'user_agent')
    date_hierarchy = 'datetime_accessed'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


omnipotence.register(NoticeAccess, NoticeAccessAdmin)
