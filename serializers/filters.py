from formula_one.serializers.base import ModelSerializer
from categories.serializers import CategorySerializer
from noticeboard.models import Banner


class BannerSerializer(ModelSerializer):
    """
    Serializer for Banner object
    """

    category_node = CategorySerializer(many=False, read_only=True)
    parent_category = CategorySerializer(many=False, read_only=True)

    class Meta:
        model = Banner
        fields = ('id', 'name', 'category_node', 'parent_category')


class MainCategorySerializer(CategorySerializer):
    """
    Serializer for MainCategory object
    """

    def to_representation(self, instance):
        """
        Overwrite the to_representation of CategorySerializer
        """

        category = super().to_representation(instance)
        banners = Banner.objects.filter(
            category_node__parent=instance,
        ).select_related('category_node').order_by('category_node__lft')

        # Every banner here has this category as its parent
        return {**category, 'banner': [
            {
                **BannerSerializer(
                    banner, fields=['id', 'name', 'category_node'],
                ).data,
                'parent_category': category,
            }
            for banner in banners
        ]}
