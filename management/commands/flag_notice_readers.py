from collections import defaultdict
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from noticeboard.models import ExpiredNotice, Notice, NoticeAccess
from noticeboard.utils.access import AUDITED_BANNER_SLUGS

# Most distinct notices one account opened within this many seconds. People
# open notices one at a time; a script fetches a batch in a burst.
BURST_SECONDS = 60


def looks_scripted(access):
    """
    Whether a read looks like it came from a script rather than the website
    or the mobile app. Browsers send a 'Mozilla/' user agent, and on requests
    from the noticeboard page also a Sec-Fetch-Site header; the Flutter app
    sends a 'Dart/' user agent
    :param access: a NoticeAccess
    :return: True when the read looks scripted
    """

    agent = access.user_agent
    if 'Dart/' in agent:
        return False
    if 'Mozilla/' not in agent:
        return True
    return access.auth_method == 'session' and not access.sec_fetch_site


def largest_burst(times):
    """
    The most reads that fall within any BURST_SECONDS window
    :param times: the sorted datetimes of one account's reads of distinct
    notices
    :return: the size of the largest burst
    """

    best, start = 0, 0
    for end, moment in enumerate(times):
        while (moment - times[start]).total_seconds() > BURST_SECONDS:
            start += 1
        best = max(best, end - start + 1)
    return best


class Command(BaseCommand):
    help = (
        'Rank the accounts that read audited notices (Placement & Internship '
        'Cell by default) by how much their reading looks like scraping'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--days', type=int, default=7,
            help='How many days back to look (default 7)',
        )
        parser.add_argument(
            '--min-notices', type=int, default=10,
            help='Skip accounts that read fewer distinct notices (default 10)',
        )
        parser.add_argument(
            '--limit', type=int, default=30,
            help='How many accounts to list (default 30)',
        )
        parser.add_argument(
            '--prune-days', type=int, default=None,
            help='Also delete access records older than this many days',
        )

    def handle(self, *args, **options):
        now = timezone.now()
        since = now - timedelta(days=options['days'])

        posted = self._posted_notice_ids(since)
        accesses = NoticeAccess.objects.filter(
            datetime_accessed__gte=since,
        ).order_by('datetime_accessed')

        by_user = defaultdict(list)
        for access in accesses.iterator():
            by_user[access.username].append(access)

        rows = []
        for username, reads in by_user.items():
            first_reads = {}
            for access in reads:
                first_reads.setdefault(access.notice_id, access)
            distinct = len(first_reads)
            if distinct < options['min_notices']:
                continue

            coverage = (
                len(posted & first_reads.keys()) / len(posted)
                if posted else 0.0
            )
            burst = largest_burst(sorted(
                access.datetime_accessed for access in first_reads.values()
            ))
            scripted = sum(looks_scripted(access) for access in reads)
            scripted_share = scripted / len(reads)
            addresses = {access.ip_address for access in reads}

            flags = []
            if coverage >= 0.5:
                flags.append('reads most shortlists')
            if burst >= 10:
                flags.append(f'{burst} notices in {BURST_SECONDS}s')
            if scripted_share > 0:
                flags.append('script-like client')
            rows.append((
                len(flags), coverage, distinct, username, len(reads),
                burst, scripted_share, len(addresses), flags,
            ))

        rows.sort(reverse=True, key=lambda row: row[:3])

        self.stdout.write(
            f'Audited notices posted in the last {options["days"]} days: '
            f'{len(posted)}; accounts that read at least '
            f'{options["min_notices"]}: {len(rows)}'
        )
        header = (
            f'{"account":<24} {"notices":>7} {"reads":>6} {"coverage":>8} '
            f'{"burst":>5} {"scripted":>8} {"IPs":>4}  flags'
        )
        self.stdout.write(header)
        for (_, coverage, distinct, username, total, burst, scripted_share,
             address_count, flags) in rows[:options['limit']]:
            self.stdout.write(
                f'{username:<24} {distinct:>7} {total:>6} {coverage:>8.0%} '
                f'{burst:>5} {scripted_share:>8.0%} {address_count:>4}  '
                f'{", ".join(flags)}'
            )

        if options['prune_days'] is not None:
            cutoff = now - timedelta(days=options['prune_days'])
            deleted, _ = NoticeAccess.objects.filter(
                datetime_accessed__lt=cutoff,
            ).delete()
            self.stdout.write(f'Deleted {deleted} records older than {cutoff}')

    @staticmethod
    def _posted_notice_ids(since):
        """
        The ids of the audited notices posted since the given moment, current
        and expired alike
        :param since: the start of the window
        :return: a set of notice ids
        """

        current = Notice.objects.filter(
            banner__category_node__slug__in=AUDITED_BANNER_SLUGS,
            datetime_created__gte=since,
            is_draft=False,
        ).values_list('id', flat=True)
        expired = ExpiredNotice.objects.filter(
            banner__category_node__slug__in=AUDITED_BANNER_SLUGS,
            notice_created_on__gte=since,
            is_draft=False,
        ).values_list('notice_id', flat=True)
        return set(current) | set(expired)
