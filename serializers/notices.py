from rest_framework import serializers
from omniport.utils import switcher
from formula_one.serializers.base import ModelSerializer
from categories.models import UserSubscription

from noticeboard.models import Notice, ExpiredNotice, Banner
from noticeboard.serializers import BannerSerializer
from noticeboard.utils.notices import get_notice_user

AvatarSerializer = switcher.load_serializer('kernel', 'Person', 'Avatar')


class NoticeSerializer(ModelSerializer):
    """
    Serializer for Notice object creation
    """

    banner = serializers.PrimaryKeyRelatedField(
        queryset=Banner.objects,
    )

    class Meta:
        model = Notice
        exclude = ['uploader']


class NoticeDetailSerializer(ModelSerializer):
    """
    Serializer for Notice object
    """

    banner = BannerSerializer(
        read_only=True, fields=['id', 'name', 'category_node']
    )
    uploader = AvatarSerializer(read_only=True, fields=['id', 'full_name'])
    read = serializers.SerializerMethodField('is_read')
    starred = serializers.SerializerMethodField('is_starred')

    class Meta:
        model = Notice
        fields = ('id', 'title', 'datetime_modified', 'content',
                  'is_draft', 'is_edited', 'is_important', 'is_public',
                  'banner', 'read', 'starred', 'uploader', 'expiry_date')

    def is_read(self, obj):
        notice_user = get_notice_user(self.context['request'].person)

        if notice_user is None:
            return False

        return notice_user.read_notices.filter(id=obj.id).exists()

    def is_starred(self, obj):
        notice_user = get_notice_user(self.context['request'].person)

        if notice_user is None:
            return False

        return notice_user.starred_notices.filter(id=obj.id).exists()


class NoticeListSerializer(NoticeDetailSerializer):
    """
    Serializer for Notice object in list form
    """

    class Meta:
        model = Notice
        exclude = ['content']

    def _marked_ids(self, relation):
        """
        Ids of the notices being serialized that the person has marked
        :param relation: 'read_notices' or 'starred_notices'
        :return: a set of notice ids, looked up once per page
        """

        if not hasattr(self, '_marked'):
            self._marked = {}

        if relation not in self._marked:
            notice_user = get_notice_user(self.context['request'].person)
            page = self.parent.instance if self.parent else [self.instance]
            self._marked[relation] = set() if notice_user is None else set(
                getattr(notice_user, relation).filter(
                    id__in=[notice.id for notice in page],
                ).values_list('id', flat=True)
            )

        return self._marked[relation]

    def is_read(self, obj):
        return obj.id in self._marked_ids('read_notices')

    def is_starred(self, obj):
        return obj.id in self._marked_ids('starred_notices')


class ExpiredNoticeDetailSerializer(ModelSerializer):
    """
    Serializer for Expired Notice object
    """

    banner = BannerSerializer(
        read_only=True, fields=['id', 'name', 'category_node']
    )
    uploader = AvatarSerializer(read_only=True, fields=['id', 'full_name'])
    id = serializers.IntegerField(source="notice_id")

    class Meta:
        model = ExpiredNotice
        fields = ('id', 'title', 'banner',
                  'is_important', 'datetime_modified', 'content', 'uploader')


class ExpiredNoticeListSerializer(ExpiredNoticeDetailSerializer):
    """
    Serializer for Expired Notice object in list form
    """

    class Meta:
        model = Notice
        exclude = ['content']
