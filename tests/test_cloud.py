"""Offline tests for the serverless, create-only checkpoint protocol."""
import importlib.util
import os
from pathlib import Path
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

with patch.dict(os.environ, APP_API_KEY='test-only'):
    from src import cloud, security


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

    def web_app(self, public):
        spec = importlib.util.spec_from_file_location('cloud_main', Path(__file__).parents[1] / 'main.py')
        module = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, VERCEL='1', PUBLIC_WORKSPACE=public, APP_API_KEY=security.APP_API_KEY):
            spec.loader.exec_module(module)
        module.planner_agent, module.executor_agent_step = self.plan, self.run
        security.rate_events.clear()
        return module.app

    def test_keyless_browser_can_run_resume_and_delete_only_its_own_reports(self):
        app = self.web_app('1')
        a = TestClient(app, base_url='https://testserver')
        b = TestClient(app, base_url='https://testserver')
        home = a.get('/')
        self.assertNotIn('id="accessDialog"', home.text)
        self.assertIn('data-mode="guest"', home.text)
        self.assertIn('id="accessDialog"', a.get('/?private=1').text)
        self.assertFalse(a.get('/api').json()['auth_required'])
        for flag in ('HttpOnly', 'Secure', 'SameSite=lax', 'Path=/'):
            self.assertIn(flag, home.headers['set-cookie'])
        self.assertEqual(a.get('/tasks').json()['tasks'], [])
        self.assertEqual(a.get('/task_status/' + self.id).status_code, 404)
        self.assertEqual(a.get('/config', headers={'X-API-Key': 'invalid'}).status_code, 401)
        owner = {'X-API-Key': security.APP_API_KEY}
        self.assertEqual(a.get('/tasks', headers=owner).json()['tasks'][0]['id'], self.id)
        self.assertEqual(a.post('/generate_report', json={'prompt': 'test'},
                                headers={'Sec-Fetch-Site': 'cross-site'}).status_code, 403)
        task = a.post('/generate_report', json={'prompt': 'test'}).json()['task_id']
        b.get('/')
        self.assertNotEqual(a.cookies[security.GUEST_COOKIE], b.cookies[security.GUEST_COOKIE])
        self.assertEqual(b.get('/tasks').json()['tasks'], [])
        self.assertEqual(b.post(f'/task_step/{task}/0').status_code, 404)
        self.plan.assert_not_called()
        for revision in range(3):
            self.assertTrue(a.post(f'/task_step/{task}/{revision}').json()['advanced'])
        a.get('/?task=' + task)
        self.assertEqual(a.get('/tasks').json()['tasks'][0]['id'], task)
        result = a.get('/task_status/' + task).json()
        self.assertEqual(result['status'], 'done')
        self.assertIn('**Finding**', result['result']['markdown_report'])
        for path in ('/task_status/', '/task_progress/'):
            self.assertEqual(b.get(path + task).status_code, 404)
        self.assertEqual(b.delete('/tasks/' + task).status_code, 404)
        self.assertEqual(b.post('/tasks/delete', json={'task_ids': [task]}).status_code, 404)
        self.assertEqual(a.delete('/tasks/' + task).status_code, 200)
        self.assertEqual(a.get('/tasks').json()['tasks'], [])
        self.assertEqual(cloud.list_tasks()[0]['id'], self.id)

    def test_guest_mode_is_opt_in_and_never_falls_back_to_private_storage(self):
        off = TestClient(self.web_app('0'), base_url='https://testserver')
        self.assertTrue(off.get('/api').json()['auth_required'])
        self.assertEqual(off.get('/tasks').status_code, 401)
        on = TestClient(self.web_app('1'), base_url='https://testserver')
        self.assertEqual(on.post('/generate_report', json={'prompt': 'test'}).status_code, 403)
        self.assertNotIn('set-cookie', on.get('/?demo=1').headers)
        on.cookies.set(security.GUEST_COOKIE, '../research-v1')
        self.assertEqual(on.get('/tasks').json()['tasks'], [])
