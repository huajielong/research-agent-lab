import { test } from 'node:test';
import assert from 'node:assert/strict';
import { handle } from '../functions/workspace.mjs';
import { advance, generate, newTask } from '../lib/research.mjs';

test('retry a truncated review within one function deadline', async () => {
  const limits = [];
  const create = async ({max_tokens}) => {
    limits.push(max_tokens);
    const done = limits.length > 1;
    return {choices:[{finish_reason:done ? 'stop' : 'length', message:{content:done ? '完整审阅' : ''}}]};
  };
  const task = {...newTask('test'), revision:5};
  assert.equal(await generate(task, {chat:{completions:{create}}}), '完整审阅');
  assert.equal(limits[1], limits[0] * 2);
});

function storage() {
  const rows = new Map();
  let rev = 0;
  return {
    async setJSON(key, data, {onlyIfMatch, onlyIfNew}) {
      const row = rows.get(key);
      if ((onlyIfNew && row) || (onlyIfMatch && row?.etag !== onlyIfMatch)) return {modified:false};
      const etag = String(++rev);
      rows.set(key, {data:structuredClone(data), etag});
      return {modified:true, etag};
    },
    async getWithMetadata(key) { return structuredClone(rows.get(key)); },
    async get(key) { return rows.get(key)?.data; },
    async delete(key) { rows.delete(key); },
    async list({prefix}) {
      return {blobs:[...rows.keys()].filter(k => k.startsWith(prefix)).map(key => ({key}))};
    }
  };
}
const plan = JSON.stringify({query:'RAG', keywords:'retrieval augmented generation', term:'RAG', focus:'检索'});
const answer = async t => t.revision ? '# 报告\n\n结论 [1] <script>alert(1)</script>' : plan;
const lookup = async t => {
  if (!t.sources.length) t.sources.push({source:'arXiv', title:'Paper', url:'https://arxiv.org/abs/2005.11401'});
  return '检索完成';
};

test('two guest sessions, concurrent step, resume, export and delete', async () => {
  const store = storage();
  let calls = 0;
  const run = t => { calls++; return advance(t, answer, lookup); };
  async function visit() {
    const r = await handle(new Request('https://test/config'), store);
    const cookie = r.headers.get('set-cookie').split(';')[0];
    return (path, body, origin='https://test') => handle(new Request('https://test' + path, {
      headers:{cookie, origin, 'Content-Type':'application/json'}, method:body ? 'POST' : 'GET',
      body:JSON.stringify(body)
    }), store, run);
  }
  const a = await visit(), b = await visit();
  assert.equal((await a('/generate_report', {prompt:'a'}, 'https://other')).status, 403);
  const {task_id:id} = await (await a('/generate_report', {prompt:'测试'})).json();
  const status = '/task_status/' + id;
  assert.equal((await b(status)).status, 404);
  assert.deepEqual((await (await b('/tasks')).json()).tasks, []);
  const del = {task_ids:[id]};
  assert.equal((await a('/tasks/delete', del)).status, 409);
  const step = '/task_step/' + id + '/';
  await Promise.all([a(step + 0, {}), a(step + 0, {})]);
  for (let i=1; i<7; i++) await a(step+i, {});
  assert.equal(calls, 7);
  const task = await (await a(status)).json();
  assert.equal(task.status, 'done');
  assert.match(task.result.markdown_report, /https:\/\/arxiv.org/);
  assert.doesNotMatch(task.result.html_report, /<script>/);
  assert.equal((await b('/tasks/delete', del)).status, 404);
  assert.equal((await a('/tasks/delete', del)).status, 200);
  assert.equal((await a(status)).status, 404);
});

test('no fabricated report after empty search', async () => {
  const task = newTask('test');
  for (let i=0; i<5; i++) await advance(task, answer, async () => 'empty');
  assert.equal(task.status, 'error');
  assert.match(task.result.error, /未检索到/);
  assert.equal(task.result.html_report, undefined);
});
