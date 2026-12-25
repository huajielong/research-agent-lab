"""Private, immutable checkpoints for Vercel. A POST owns at most one agent call."""
import json
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import HTTPException
from markdownify import markdownify
from vercel.blob import sync as blob

from src.errors import WORKFLOW_ERROR
from src.security import MAX_ACTIVE_TASKS, sanitize_html

ROOT = 'research-v1/'


def _prefix(task_id, root=ROOT):
    try:
        if str(UUID(task_id)) == task_id:
            return root + task_id + '/'
    except ValueError:
        pass
    raise HTTPException(404, '任务不存在')


def _put(path, data):
    blob.put_blob(path, json.dumps(data, ensure_ascii=False).encode(),
                  content_type='application/json', access='private')


def _read(path):
    return json.loads(blob.get_blob(path, access='private').body)


def _catalog(prefix):
    # Each snapshot has a distinct path, so stale cached reads cannot roll back a step.
    entries = {}
    for item in blob.query_blobs(prefix=prefix):
        _, task_id, name = item.pathname.rsplit('/', 2)
        entries.setdefault(task_id, {})[name] = item
    return entries


def _state(files):
    latest = max((name for name in files if name.endswith('.json')), default=None)
    if not latest:
        raise HTTPException(404, '任务不存在')
    number, status, _ = latest.split('.')
    claim = files.get(number + '.lock')
    if status == 'running':
        # A function cannot outlive its 300 s budget. Never re-bill a lost call.
        age = (datetime.now(timezone.utc) - (claim or files[latest]).uploaded_at).total_seconds()
        if age > (330 if claim else 86400):
            status = 'error'
    return int(number), status, latest


def _files(task_id, root):
    return _catalog(_prefix(task_id, root)).get(task_id, {})


def create_task(prompt, *, root=ROOT):
    if sum(_state(f)[1] == 'running' for f in _catalog(root).values()) >= MAX_ACTIVE_TASKS:
        raise HTTPException(429, '当前任务过多，请稍后重试')
    task_id = str(uuid4())
    _put(_prefix(task_id, root) + '00.running.json', {'prompt': prompt, 'plan': [], 'history': []})
    return {'task_id': task_id}


def list_tasks(*, root=ROOT):
    initial = '00.running.json'
    tasks = [(files[initial], task_id, _state(files)[1])
             for task_id, files in _catalog(root).items() if initial in files]
    tasks.sort(key=lambda row: row[0].uploaded_at, reverse=True)
    return [{'id': task_id, 'prompt': _read(first.pathname)['prompt'], 'status': state,
             'created_at': first.uploaded_at.isoformat()} for first, task_id, state in tasks[:50]]


def delete_tasks(ids, *, root=ROOT):
    paths = []
    for task_id in ids:
        files = _files(task_id, root)
        if _state(files)[1] == 'running':
            raise HTTPException(409, '研究正在运行，请等待结束后再删除')
        paths.extend(f.pathname for f in files.values())
    blob.delete_blob(paths)
    return ids


def status(task_id, *, root=ROOT):
    revision, state, name = _state(_files(task_id, root))
    data = _read(_prefix(task_id, root) + name)
    history = data['history']
    steps = []
    for i, title in enumerate(data['plan']):
        step = {'title': title, 'status': 'pending', 'description': '等待执行', 'substeps': []}
        if i < len(history):
            _, agent, output = history[i]
            step.update(status='done', description='已完成：' + title,
                        substeps=[{'title': '调用 ' + agent, 'content': sanitize_html(output)}])
        elif i == len(history):
            step.update(status=state, description=WORKFLOW_ERROR if state == 'error' else '正在执行：' + title)
        steps.append(step)
    result = {'history': steps}
    if state == 'done':
        report = steps[-1]['substeps'][0]['content']
        result.update(html_report=report, markdown_report=markdownify(report, heading_style='ATX').strip() + '\n')
    if state == 'error':
        result['error'] = WORKFLOW_ERROR
    return {'status': state, 'prompt': data['prompt'], 'revision': revision, 'result': result}


def advance(task_id, revision, planner, execute, *, root=ROOT):
    prefix = _prefix(task_id, root)
    files = _files(task_id, root)
    current, state, name = _state(files)
    lock = f'{revision:02d}.lock'
    if current != revision or state != 'running' or lock in files:
        return {'advanced': False}
    data = _read(prefix + name)
    try:
        # Create-only write arbitrates between tabs and concurrent function instances.
        _put(prefix + lock, {})
    except blob.BlobError:
        if lock in _files(task_id, root):
            return {'advanced': False}
        raise
    try:
        if not data['plan']:
            data['plan'] = planner(data['prompt'])
            if not data['plan']:
                raise ValueError('empty plan')
        else:
            history = data['history']
            step = execute(data['plan'][len(history)], history, data['prompt'])
            if not step[-1].strip() or step[-1].startswith('[模型错误：'):
                raise ValueError('empty or failed step')
            history.append(step)
            if len(history) == len(data['plan']):
                state = 'done'
    except Exception as exc:
        print('Cloud research step failed', revision, type(exc).__name__, getattr(exc, 'status_code', None))
        state = 'error'
    _put(prefix + f'{revision+1:02d}.{state}.json', data)
    return {'advanced': True}
