import logging

from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.search import (
    SearchQuery, SearchRank, SearchVector
)
from django.db.models import F, Func, IntegerField, Value

from noticeboard.utils.search import (
    ElasticsearchUnavailable,
    MAX_FILTERED_SEARCH_RESULTS,
    get_ranked_notice_ids,
)

logger = logging.getLogger('noticeboard')


def order_by_ids(queryset, ids):
    """
    Order a queryset by the position of each id in the given list
    :param queryset: the queryset to order
    :param ids: the ids, in the order wanted
    :return: the ordered queryset
    """

    # One array parameter; a Case with a When per id is slow for broad searches
    return queryset.order_by(Func(
        Value(ids, output_field=ArrayField(IntegerField())),
        F('id'),
        function='array_position',
        output_field=IntegerField(),
    ))


def postgres_search(queryset, keyword, sort_mode):
    """
    Search a queryset using PostgreSQL full-text search
    :param queryset: the queryset to search within
    :param keyword: the search keyword
    :param sort_mode: either 'relevance' or 'date'
    :return: the matching queryset, ordered
    """

    # The same normalisation the Elasticsearch path applies, so the fallback
    # answers an underscored query the way the primary search would.
    keyword = keyword.replace('_', ' ')

    search_vector = (
        SearchVector('title', weight='A')
        + SearchVector('content', weight='B')
    )

    queryset = queryset.annotate(
        search=search_vector,
    ).filter(
        search=keyword,
    ).filter(
        is_draft=False,
    )

    if sort_mode == 'relevance':
        return queryset.annotate(
            rank=SearchRank(search_vector, SearchQuery(keyword)),
        ).order_by('-rank', '-datetime_modified')
    return queryset.order_by('-datetime_modified')


def filter_search(data, queryset):
    """
    Check if a search is applied in a filtered result
    """

    # Drafts are unpublished, so they are excluded here, once, ahead of the
    # branching. An earlier version applied this per branch and a later
    # rewrite kept it only on the keyword path, which handed drafts to any
    # caller who left the keyword out. One exclusion covers every return.
    queryset = queryset.filter(is_draft=False)

    keyword = data.get('keyword')
    if not keyword:
        return queryset.order_by('-datetime_modified')

    sort_mode = (data.get('sort') or 'date').strip().lower()

    try:
        notice_id_list = get_ranked_notice_ids(
            keyword,
            size=MAX_FILTERED_SEARCH_RESULTS,
            sort_by_relevance=sort_mode == 'relevance',
        )
    except ElasticsearchUnavailable as exc:
        logger.warning(
            'Elasticsearch unavailable for filtered notice search, falling '
            'back to PostgreSQL full-text search: %s',
            exc,
            exc_info=True,
        )
        return postgres_search(queryset, keyword, sort_mode)

    if not notice_id_list:
        return queryset.none()

    queryset = queryset.filter(id__in=notice_id_list)

    if sort_mode == 'relevance':
        return order_by_ids(queryset, notice_id_list)
    return queryset.order_by('-datetime_modified')
