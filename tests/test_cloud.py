"""Offline tests for the serverless, create-only checkpoint protocol."""
import os
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi import HTTPException

with patch.dict(os.environ, APP_API_KEY='test-only'):
    from src import cloud


class CloudTests(unittest.TestCase):
    def setUp(self):
        self.store = {}
        self.time = datetime.now(timezone.utc)

        def put(path, body, *, access, content_type):
            self.assertEqual(access, 'private')
            if path in self.store:
                raise cloud.blob.BlobError('conflict')
            self.store[path] = SimpleNamespace(body=body, pathname=path, uploaded_at=self.time)

        def read(path, *, access):
            self.assertEqual(access, 'private')
            return self.store[path]

        self.patch = patch.multiple(cloud.blob, put_blob=put, get_blob=read,
                                    query_blobs=lambda prefix: [v for k,v in self.store.items() if k.startswith(prefix)],
                                    delete_blob=lambda paths: [self.store.pop(p) for p in paths])
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.plan = Mock(return_value=['Research agent: Search', 'Writer agent: Write'])
        self.run = Mock(side_effect=lambda name, history, prompt: (name, 'agent', '# Report\n\n**Finding**'))
        self.id = cloud.create_task('测试主题')['task_id']

    def advance(self, revision):
        return cloud.advance(self.id, revision, self.plan, self.run)['advanced']

    def test_resume_and_repeated_posts(self):
        self.assertEqual(cloud.status(self.id)['revision'], 0)
        self.assertTrue(self.advance(0))
        self.assertFalse(self.advance(0))
        self.assertTrue(self.advance(1))
        current = cloud.status(self.id)
        self.assertEqual([s['status'] for s in current['result']['history']], ['done', 'running'])
        self.assertTrue(self.advance(current['revision']))
        self.assertFalse(self.advance(3))
        self.assertEqual(self.run.call_count, 2)
        self.assertEqual(cloud.list_tasks()[0]['status'], 'done')
        result = cloud.status(self.id)['result']
        self.assertIn('<strong>Finding</strong>', result['html_report'])
        self.assertIn('**Finding**', result['markdown_report'])
        self.assertEqual(cloud.delete_tasks([self.id]), [self.id])
        self.assertEqual(cloud.list_tasks(), [])

    def test_interrupted_invocation_does_not_restart_or_stay_locked(self):
        self.time -= timedelta(minutes=6)
        cloud._put(cloud._prefix(self.id) + '00.lock', {})
        self.assertFalse(self.advance(0))
        self.plan.assert_not_called()
        self.assertEqual(cloud.status(self.id)['status'], 'error')
        cloud.delete_tasks([self.id])

    def test_bad_id_and_running_delete(self):
        for bad in ('../data', 'bad', self.id.upper()):
            with self.assertRaises(HTTPException):
                cloud.status(bad)
        with self.assertRaises(HTTPException) as error:
            cloud.delete_tasks([self.id])
        self.assertEqual(error.exception.status_code, 409)

    def test_provider_errors_stay_private(self):
        self.plan.side_effect = ValueError('secret-provider-message')
        self.advance(0)
        self.assertNotIn('secret-provider-message', str(cloud.status(self.id)))
        self.assertEqual(cloud.status(self.id)['status'], 'error')
