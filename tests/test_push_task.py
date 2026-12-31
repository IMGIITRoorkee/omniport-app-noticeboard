"""
Tests for pushing a notice in the background

These load `tasks.py` on its own, with the Omniport modules it imports
replaced by stand-ins, so they run without Django and without Celery like the
rest of this suite. The stand-in for the task decorator leaves the function as
it is and gives it a `delay` that records what was queued.
"""

import importlib.util
import json
import pathlib
import sys
import types
import unittest
from unittest import mock

APP = pathlib.Path(__file__).resolve().parent.parent


def _task(**options):
    """
    Stand in for the decorator `celery_app.task`
    """

    def decorate(function):
        function.options = options
        function.delay = None
        return function

    return decorate


def _load_tasks_module():
    """
    Load tasks.py with its Omniport imports stubbed
    """

    stand_ins = {
        'omniport': types.ModuleType('omniport'),
        'omniport.celery': types.SimpleNamespace(
            celery_app=types.SimpleNamespace(task=_task),
        ),
        'noticeboard': types.ModuleType('noticeboard'),
        'noticeboard.models': types.SimpleNamespace(Notice=None),
        'noticeboard.utils': types.ModuleType('noticeboard.utils'),
        'noticeboard.utils.send_push_notification': types.SimpleNamespace(
            send_push_notification=None,
        ),
    }
    spec = importlib.util.spec_from_file_location(
        'noticeboard_tasks', APP / 'tasks.py'
    )
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, stand_ins):
        spec.loader.exec_module(module)
    return module


tasks = _load_tasks_module()


class PushNoticeTestCase(unittest.TestCase):
    def setUp(self):
        self.send = mock.Mock()
        self.notice_model = mock.Mock()
        for name, stand_in in (
            ('send_push_notification', self.send),
            ('Notice', self.notice_model),
        ):
            patch = mock.patch.object(tasks, name, stand_in)
            patch.start()
            self.addCleanup(patch.stop)

    def found(self, notice):
        self.notice_model.objects.filter.return_value.first.return_value = (
            notice
        )

    def test_the_notice_is_read_when_the_task_runs(self):
        category = object()
        self.found(types.SimpleNamespace(
            title='Hostel allotment list',
            banner=types.SimpleNamespace(category_node=category),
        ))

        tasks.push_notice(4211, [3])

        self.notice_model.objects.filter.assert_called_once_with(
            pk=4211, is_draft=False,
        )
        self.send.assert_called_once_with(
            template='Hostel allotment list',
            category=category,
            notice_id=4211,
            persons=[3],
        )

    def test_a_withdrawn_notice_is_not_pushed(self):
        """
        Deleted, or turned back into a draft, while the task was waiting
        """

        self.found(None)

        with self.assertLogs('noticeboard', level='INFO') as logs:
            tasks.push_notice(4211)

        self.send.assert_not_called()
        self.assertIn('#4211', logs.output[0])

    def test_it_is_never_retried(self):
        self.assertNotIn('autoretry_for', tasks.push_notice.options)


class QueueNoticePushTestCase(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(tasks.push_notice, 'delay')
        self.delay = patch.start()
        self.addCleanup(patch.stop)

    def test_only_ids_are_queued(self):
        self.assertTrue(tasks.queue_notice_push(4211, persons=[3, 5]))

        self.delay.assert_called_once_with(4211, [3, 5])
        # The broker carries JSON
        json.dumps(self.delay.call_args.args)

    def test_a_broker_that_is_down_does_not_fail_the_upload(self):
        self.delay.side_effect = OSError('connection refused')

        with self.assertLogs('noticeboard', level='ERROR') as logs:
            self.assertFalse(tasks.queue_notice_push(4211))

        self.assertIn('notice #4211', logs.output[0])


if __name__ == '__main__':
    unittest.main()
