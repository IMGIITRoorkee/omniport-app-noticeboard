import logging

from django.contrib.postgres.search import SearchVector
from django.db.models import Case, When
from rest_framework import viewsets
from rest_framework import status
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from noticeboard.utils.notices import (
    exclude_read_notices, get_drafted_notices, has_super_upload_right
)
from noticeboard.utils.access import record_notice_access
from noticeboard.utils.get_recipients import get_recipients
from noticeboard.utils.send_email import send_email
from noticeboard.utils.send_push_notification import send_push_notification
from noticeboard.serializers.notices import *
from noticeboard.models import *
from categories.models import Category
from noticeboard.permissions import IsUploader, isPublicInternet
from noticeboard.pagination import NoticesPageNumberPagination
from noticeboard.throttling import NOTICEBOARD_THROTTLE_CLASSES
from noticeboard.utils.filters import postgres_search
from noticeboard.utils.search import (
    ElasticsearchUnavailable, get_ranked_notice_ids
)

logger = logging.getLogger('noticeboard')


class NoticeViewSet(viewsets.ModelViewSet):
    """
    This view handles the drafted and the current notices

    This view takes the GET Params:
    1. 'class': Notice class corresponding to drafts
    2. 'keyword': Search keyword
    """

    permission_classes = [IsAuthenticated, IsUploader, isPublicInternet]
    pagination_class = NoticesPageNumberPagination
    throttle_classes = NOTICEBOARD_THROTTLE_CLASSES
    http_method_names = ['get', 'post', 'put', 'delete']

    def get_queryset(self):

        notice_class = self.request.query_params.get('class', None)
        keyword = self.request.query_params.get('keyword', None)
        sort_mode = self.request.query_params.get('sort', 'date')
        important_only = self.request.query_params.get('important', False)
        unread_only = self.request.query_params.get('unread', False)

        queryset = Notice.objects.none()

        if self.action == 'create':
            queryset = Notice.objects.all()

        elif self.action == 'list':
            """
            List of notices will not contain the drafts
            """

            if notice_class == 'draft':
                queryset = get_drafted_notices(self.request)

            elif notice_class == 'institute_notices':
                category_node = Category.objects.get(slug='noticeboard__authorities__pic')
                banner_object = Banner.objects.get(category_node=category_node)
                queryset = Notice.objects.filter(
                    is_draft=False
                ).exclude(banner=banner_object).order_by('-datetime_modified')

            elif keyword:
                normalized_sort_mode = (sort_mode or 'date').strip().lower()
                sort_by_relevance = normalized_sort_mode == 'relevance'

                try:
                    notice_id_list = get_ranked_notice_ids(
                        keyword,
                        sort_by_relevance=sort_by_relevance,
                    )
                except ElasticsearchUnavailable as exc:
                    logger.warning(
                        'Elasticsearch unavailable for notice search, falling '
                        'back to PostgreSQL full-text search: %s',
                        exc,
                        exc_info=True,
                    )
                    queryset = postgres_search(
                        Notice.objects.all(),
                        keyword,
                        normalized_sort_mode,
                    )
                else:
                    queryset = Notice.objects.filter(id__in=notice_id_list)

                    if notice_id_list and sort_by_relevance:
                        queryset = queryset.order_by(Case(*[
                            When(id=pk, then=pos)
                            for pos, pk in enumerate(notice_id_list)
                        ]))
                    else:
                        queryset = queryset.order_by('-datetime_modified')

            else:
                queryset = Notice.objects.filter(
                    is_draft=False
                ).order_by('-datetime_modified')

        elif self.action in ['retrieve', 'update', 'destroy']:
            """
            The users would be able to view the draft if they are authenticated
            """

            drafted_notices = get_drafted_notices(self.request)
            all_notices = Notice.objects.filter(is_draft=False)
            queryset = (all_notices | drafted_notices).distinct()

        if important_only:
            """
            Send only important notices
            """
            queryset = queryset.filter(
                is_important=True
            )
        if unread_only:
            """
            Send only unread notices
            """
            queryset = exclude_read_notices(queryset, self.request.person)

        ip_address_rings = self.request.ip_address_rings
        if ('internet' in ip_address_rings) and (len(ip_address_rings) <= 1):
            queryset = queryset.filter(
                is_public=True
            )

        return queryset

    def get_serializer_class(self):
        """
        This function decides the serializer class according to the type of
        request
        :return: the serializer class
        """
        if self.action == 'list':
            return NoticeListSerializer
        elif self.action == 'retrieve':
            return NoticeDetailSerializer
        else:
            return NoticeSerializer

    def retrieve(self, request, *args, **kwargs):
        notice = self.get_object()
        serializer = self.get_serializer(notice)
        record_notice_access(request, notice)
        return Response(serializer.data)

    def create(self, *args, **kwargs):
        serializer = NoticeSerializer(data=self.request.data)

        if serializer.is_valid():
            person = self.request.person
            notice = serializer.save(uploader=person)
            category = notice.banner.category_node
            logger.info(f'Notice #{notice.id} uploaded successfully by '
                        f'{self.request.person}')
            super_upload_right = has_super_upload_right(person, notice.banner_id)
            is_send_notification = self.request.data.get('is_send_notification')
            send_notification_to_role = self.request.data.get('send_notification_to_role')
            persons = list()
            ignore_subscriptions = False
            mail_subject_text = f'{notice.banner.name}: {notice.title}'
            notification_template = f'{notice.uploader.full_name} uploaded a notice '\
                                    f'in {notice.banner.category_node.name}'
            if super_upload_right and is_send_notification and send_notification_to_role:
                persons = get_recipients(role=send_notification_to_role)
                ignore_subscriptions = True
            else:
                persons = None
                ignore_subscriptions = False
            send_email(
                subject_text=mail_subject_text,
                body_text=notice.content,
                persons=persons,
                has_custom_user_target=ignore_subscriptions,
                send_only_to_subscribed_targets=(not ignore_subscriptions),
                category=category,
                by=person.id,
                notice_id=notice.id,
            )
            send_push_notification(
                    template=notification_template,
                    persons=persons,
                    has_custom_user_target=ignore_subscriptions,
                    send_only_to_subscribed_targets=(not ignore_subscriptions),
                    category=category,
                    notice_id=notice.id,
            )

            return Response(serializer.data, status=status.HTTP_201_CREATED)
        logger.warning(f'Request to upload notice denied for '
                       f'{self.request.person}')
        return Response(status=status.HTTP_400_BAD_REQUEST)

    def update(self, request, *args, **kwargs):
        notice = self.get_object()
        serializer = NoticeSerializer(notice, data=self.request.data)

        if serializer.is_valid():
            person = self.request.person
            notice = serializer.save(uploader=person)
            category = notice.banner.category_node
            # Remove this notice from all users' read notices set
            notice.read_notice_set.clear()
            logger.info(f'Notice #{notice.id} updated successfully by '
                        f'{self.request.person}')
            super_upload_right = has_super_upload_right(person, notice.banner_id)
            is_send_notification = self.request.data.get('is_send_notification')
            send_notification_to_role = self.request.data.get('send_notification_to_role')
            persons = list()
            ignore_subscriptions = False
            mail_subject_text = f'[Updated] {notice.banner.name}: {notice.title}'
            notification_template = f'{notice.uploader.full_name} updated the notice '\
                                    f'#{notice.id} in {notice.banner.category_node.name}'
            if super_upload_right and is_send_notification and send_notification_to_role:
                persons = get_recipients(role=send_notification_to_role)
                ignore_subscriptions = True
            else:
                persons = None
                ignore_subscriptions = False
            send_email(
                subject_text=mail_subject_text,
                body_text=notice.content,
                persons=persons,
                has_custom_user_target=ignore_subscriptions,
                send_only_to_subscribed_targets=(not ignore_subscriptions),
                category=category,
                by=person.id,
                notice_id=notice.id,
            )
            send_push_notification(
                    template=notification_template,
                    persons=persons,
                    has_custom_user_target=ignore_subscriptions,
                    send_only_to_subscribed_targets=(not ignore_subscriptions),
                    category=category,
                    notice_id=notice.id,
            )

            return Response(serializer.data, status=status.HTTP_200_OK)
        logger.warning(f'Request to update notice #{notice.id} denied for '
                       f'{self.request.person}')
        return Response(status=status.HTTP_400_BAD_REQUEST)

    def destroy(self, request, *args, **kwargs):
        # Intentionally no-op override to avoid parent-side effects.
        notice = self.get_object()

        self.perform_destroy(notice)

        return Response(status=status.HTTP_204_NO_CONTENT)


class ExpiredNoticeViewSet(viewsets.ModelViewSet):
    """
    This view handles the expired notices

    This view takes the GET Params:
    1. 'keyword': Search keyword
    """

    lookup_field = 'notice_id'
    permission_classes = [IsAuthenticated, IsUploader, isPublicInternet]
    throttle_classes = NOTICEBOARD_THROTTLE_CLASSES
    http_method_names = ['get', 'delete']

    def get_queryset(self):
        keyword = self.request.query_params.get('keyword', None)

        if keyword:
            search_vector = SearchVector('title', 'content')
            queryset = ExpiredNotice.objects.annotate(
                search=search_vector
            ).filter(search=keyword).filter(is_draft=False)
        else:
            queryset = ExpiredNotice.objects.filter(
                is_draft=False
            ).order_by('datetime_modified')

        ip_address_rings = self.request.ip_address_rings
        if ('internet' in ip_address_rings) and (len(ip_address_rings) <= 1):
            queryset = queryset.filter(
                is_public=True
            )

        return queryset

    def get_serializer_class(self):
        """
        This function decides the serializer class according to the type of
        request
        :return: the serializer class
        """
        if self.action == 'list':
            return ExpiredNoticeListSerializer
        elif self.action == 'retrieve':
            return ExpiredNoticeDetailSerializer

    def retrieve(self, request, *args, **kwargs):
        notice = self.get_object()
        serializer = self.get_serializer(notice)
        record_notice_access(request, notice, is_expired=True)
        return Response(serializer.data)
