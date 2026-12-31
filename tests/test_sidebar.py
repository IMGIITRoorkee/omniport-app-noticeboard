"""
Tests for the category tree that the sidebar loads
"""

import importlib.util
import pathlib
import types
import unittest
from unittest import mock

APP = pathlib.Path(__file__).resolve().parent.parent


class _Serializer:
    """
    Stand-in for the project serializers, showing only the slug or the name
    """

    def __init__(self, instance=None, fields=None, **kwargs):
        self.instance = instance

    @property
    def data(self):
        return {'name': self.instance.name}

    def to_representation(self, instance):
        return {'slug': instance.slug}


def _module(name, **attributes):
    module = types.ModuleType(name)
    vars(module).update(attributes)
    return module


class SidebarTestCase(unittest.TestCase):

    def setUp(self):
        self.banner_model = mock.MagicMock()
        stubs = [
            _module('formula_one'),
            _module('formula_one.serializers'),
            _module(
                'formula_one.serializers.base', ModelSerializer=_Serializer,
            ),
            _module('categories'),
            _module('categories.serializers', CategorySerializer=_Serializer),
            _module('noticeboard'),
            _module('noticeboard.models', Banner=self.banner_model),
        ]
        spec = importlib.util.spec_from_file_location(
            'noticeboard_sidebar', APP / 'serializers/filters.py',
        )
        self.filters = importlib.util.module_from_spec(spec)
        with mock.patch.dict(
            'sys.modules', {stub.__name__: stub for stub in stubs},
        ):
            spec.loader.exec_module(self.filters)

    def test_a_category_without_a_banner_is_left_out(self):
        hostel = types.SimpleNamespace(name='Hostel')
        ordered = self.banner_model.objects.filter.return_value\
            .select_related.return_value.order_by
        ordered.return_value = [hostel]
        category = types.SimpleNamespace(
            slug='bhawans',
            get_children=lambda: [
                types.SimpleNamespace(noticeboard_banner=hostel),
                types.SimpleNamespace(),
            ],
        )

        tree = self.filters.MainCategorySerializer().to_representation(category)

        self.assertEqual(tree, {
            'slug': 'bhawans',
            'banner': [
                {'name': 'Hostel', 'parent_category': {'slug': 'bhawans'}},
            ],
        })
        ordered.assert_called_once()


if __name__ == '__main__':
    unittest.main()
