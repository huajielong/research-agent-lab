import { createHash, randomBytes } from 'node:crypto';
import { getStore } from '@netlify/blobs';
import { advance, model, newTask } from '../lib/research.mjs';

export const config = {
  path: ['/api', '/config', '/tasks', '/tasks/:id', '/generate_report',
    '/task_status/:id', '/task_progress/:id', '/task_step/:id/:revision'],
  rateLimit: { action: 'rate_limit', aggregateBy: 'ip', windowSize: 60, windowLimit: 120 }
};

const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/;
const cookie = '__Host-research';
const maxPrompt = 4000;
const response = (data, status = 200, headers = {}) =>
  Response.json(data, { status, headers: {'Cache-Control': 'private, no-store', ...headers} });
const fail = (status, detail) => response({detail}, status);
const missing = () => fail(404, '未找到该研究记录。');
const summary = ({id, created_at, status, prompt}) => ({id, created_at, status, prompt});

async function remove(store, prefix, ids) {
  if (!Array.isArray(ids) || !ids.length || ids.length > 200 ||
      ids.some(id => typeof id !== 'string' || !uuid.test(id))) return fail(400, '未选择有效记录。');
  const keys = [...new Set(ids)].map(id => prefix + id);
  const tasks = await Promise.all(keys.map(key => store.get(key, {type:'json'})));
  if (tasks.some(task => !task)) return missing();
  if (tasks.some(task => task.status === 'running')) return fail(409, '研究运行中，暂时无法删除。');
  await Promise.all(keys.map(key => store.delete(key)));
  return response({deleted:keys.length});
}

export async function handle(req, store, run = advance) {
  const { origin, pathname } = new URL(req.url);
  const [, route, id, revision] = pathname.split('/');
  const method = req.method;
  if (method !== 'GET' && ((req.headers.has('origin') && req.headers.get('origin') !== origin)
      || req.headers.get('sec-fetch-site') === 'cross-site')) return fail(403, '禁止跨站请求。');

  const token = req.headers.get('cookie')?.match(/(?:^|;\s*)__Host-research=([\w-]{43})(?:;|$)/)?.[1];
  if (method === 'GET' && ['/config', '/api'].includes(pathname)) {
    const session = token || randomBytes(32).toString('base64url');
    return response(route === 'api' ? {status:'ok', auth_required:false}
      : {model:model(), max_prompt_chars:maxPrompt}, 200, {
      'Set-Cookie': cookie + '=' + session + '; Secure; HttpOnly; SameSite=Lax; Path=/; Max-Age=2592000'
    });
  }
  if (!token) return fail(401, '请允许浏览器保存 Cookie，刷新后重试。');
  const prefix = createHash('sha256').update(token).digest('hex') + '/';
  if (method === 'POST' && (pathname === '/generate_report' || pathname === '/tasks/delete')) {
    if (!req.headers.get('content-type')?.startsWith('application/json')) return fail(415, '需要 JSON 请求。');
    const body = await req.json().catch(() => null);
    if (route === 'generate_report') {
      const prompt = typeof body?.prompt === 'string' ? body.prompt.trim() : '';
      if (!prompt || prompt.length > maxPrompt) return fail(400, '请输入 1 至 4000 个字符。');
      const task = newTask(prompt);
      await store.setJSON(prefix + task.id, task, {onlyIfNew:true});
      return response({task_id:task.id});
    }
    return remove(store, prefix, body?.task_ids);
  }
  if (method === 'DELETE' && route === 'tasks') return remove(store, prefix, [id]);

  if (method === 'GET' && pathname === '/tasks') {
    const {blobs} = await store.list({prefix});
    const tasks = [];
    for (let i = 0; i < blobs.length; i += 10) {
      const rows = await Promise.all(blobs.slice(i, i+10).map(b => store.get(b.key, {type:'json'})));
      tasks.push(...rows.filter(Boolean).map(summary));
    }
    return response({tasks:tasks.sort((a,b) => b.created_at.localeCompare(a.created_at))});
  }

  if (!uuid.test(id)) return missing();
  const key = prefix + id;
  const entry = await store.getWithMetadata(key, {type:'json'});
  if (!entry) return missing();
  const task = entry.data;
  if (method === 'GET' && route === 'task_status') {
    return response({...summary(task), revision:task.revision, result:task.result});
  }
  if (method === 'GET' && route === 'task_progress') {
    return response({status:task.status, steps:task.result.history});
  }
  if (method === 'POST' && route === 'task_step') {
    if (task.status !== 'running' || revision !== String(task.revision) || task.lease > Date.now()) {
      return response({advanced:false});
    }
    // An expired claim can be retried after an interrupted function invocation.
    task.lease = Date.now() + 65000;
    const claim = await store.setJSON(key, task, {onlyIfMatch:entry.etag});
    if (!claim.modified) return response({advanced:false});
    await run(task);
    delete task.lease;
    const write = await store.setJSON(key, task, {onlyIfMatch:claim.etag});
    return response({advanced:write.modified});
  }
  return missing();
}

export default async function workspace(req) {
  try {
    return await handle(req, getStore({ name:'research-tasks', consistency:'strong' }));
  } catch (err) {
    console.error('Workspace error', err.name, err.status);
    return fail(503, '云端读写暂时不可用，请稍后重试。');
  }
}
