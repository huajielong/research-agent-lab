const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const test = require('node:test');

function client(sample) {
  const elements = new Map();
  const element = id => {
    if (!elements.has(id)) elements.set(id, {
      innerHTML: '', textContent: '', value: '', style: {}, hidden: false, open: false,
      classList: {toggle(){}, remove(){}, add(){}}, addEventListener(){},
      setAttribute(){}, querySelectorAll(){return []}, append(){}, replaceChildren(){}, focus(){},
      showModal(){this.open=true}, close(){this.open=false},
    });
    return elements.get(id);
  };
  const sent = [];
  if (sample) element('demoData').textContent = JSON.stringify(sample);
  const context = vm.createContext({
    document: {getElementById: element, querySelectorAll:()=>[], addEventListener(){},
      body:{classList:{remove(){},toggle(){}}}, createElement:()=>element('created')},
    window: {addEventListener(){}}, location:{search:'',pathname:'/'},
    URLSearchParams, Headers, AbortSignal, setTimeout, clearTimeout, innerWidth:1440,
    sessionStorage:{getItem:()=>null,setItem(){},removeItem(){}},
    fetch:async (path,options)=>{sent.push({path, options}); return {ok:true,json:async()=>({auth_required:true,tasks:[],model:'Test'})}},
  });
  vm.runInContext(fs.readFileSync('static/workspace.js','utf8'),context);
  return {context,element,sent};
}

test('public example renders a report without requesting private APIs', () => {
  const {context,element,sent}=client({
    id:'demo', prompt:'示例研究', status:'done', report:'<p>示例报告</p>', markdownReport:'示例报告',
    steps:[{title:'审阅与修订',status:'done',substeps:[{content:'示例详情'}]}],
  });
  assert.equal(element('taskTitle').textContent,'示例研究');
  assert.equal(element('detailTitle').textContent,'审阅与修订');
  assert.equal(element('reportTab').disabled,false);
  assert.equal(vm.runInContext('hasMarkdown()',context),true);
  assert.deepEqual(sent,[]);
});

test('Markdown download writes Markdown bytes and skips a missing or duplicated HTML export', async () => {
  const {context, element} = client();
  const files = [];
  context.Blob = Blob;
  context.URL = {createObjectURL(blob) { files.push(blob); return 'blob:report'; }, revokeObjectURL(){}};
  context.document.body.append = () => {};
  const link = element('created');
  link.click = link.remove = () => {};
  vm.runInContext(`
    state.report = '<h1>架构</h1>';
    download('md');
    state.markdownReport = state.report;
    download('md');
    state.markdownReport = '# 架构\\n';
    download('md');
  `, context);
  assert.equal(files.length, 1);
  assert.equal(await files[0].text(), '# 架构\n');
  assert.match(link.download, /\.md$/);
});

test('research inputs and later drafting do not override the current timeline action', () => {
  const {context, element} = client();
  context.plan = [
    'Research agent: Use Tavily to perform a broad web search.',
    'Research agent: For each collected item, search on arXiv for matching preprints.',
    'Research agent: Rank and filter the combined Tavily and arXiv results, deduplicate by DOI.',
    'Research agent: Extract findings and organize a structured comparison matrix for later drafting.',
    'Writer agent: Draft a structured Chinese report from the comparison matrix.',
    'Editor agent: Review the draft before the final report.',
    'Writer agent: Generate the final comprehensive Markdown report.',
  ];
  vm.runInContext(`
    state.steps = plan.map(title => ({title, status:'pending', substeps:[]}));
    state.selected = 3;
    renderTask();
  `, context);
  const names = [...element('timeline').innerHTML.matchAll(/class="step-name">([^<]+)/g)].map(m => m[1]);
  assert.deepEqual(names, ['检索网页资料', '匹配学术论文', '筛选资料并去重', '整理对比矩阵',
    '撰写报告初稿', '审阅与修订', '生成最终报告']);
  assert.equal(element('detailTitle').textContent, names[3]);
});

test('Chinese model step title cannot create an HTML node',()=>{
  const {context,element}=client();
  vm.runInContext(`state.steps=[{title:'中文<img src=x onerror="alert(1)">',status:'pending',substeps:[]}];renderTask();`,context);
  assert.ok(!element('timeline').innerHTML.includes('<img'));
  assert.ok(element('timeline').innerHTML.includes('&lt;img'));
});

test('API helper sends workspace key without putting it in URL',async()=>{
  const {context,sent}=client();
  await vm.runInContext(`accessKey='unit-test-key'; api('/tasks');`,context);
  const request=sent.find(item=>item.path==='/tasks' && new Headers(item.options.headers).has('X-API-Key'));
  assert.equal(new Headers(request?.options.headers).get('X-API-Key'),'unit-test-key');
  assert.ok(!request.path.includes('unit-test-key'));
});

test('rendered HTML passes directly through the sanitizer without reparsing diagrams',()=>{
  const {context}=client();
  const payload='<p style="position:fixed!important;z-index:999999">Finding</p><img src=x onerror="alert(1)">\n<pre><code>模型层\n\n编排层\n    └─ Agent\n</code></pre>';
  const calls=[];
  const purifier={sanitize(html,options){calls.push({html,options});return '<p>Finding</p>';}};
  context.DOMPurify=context.window.DOMPurify=purifier;
  const result=vm.runInContext(`safeHtml(${JSON.stringify(payload)})`,context);
  assert.equal(result,'<p>Finding</p>');
  assert.equal(calls.length,1);
  assert.equal(calls[0].html,payload);
  assert.ok(calls[0].options.FORBID_ATTR.includes('style'));
  assert.ok(calls[0].options.FORBID_TAGS.includes('style'));
});

test('missing sanitizer falls back to escaped text instead of raw HTML',()=>{
  const {context}=client();
  const html=vm.runInContext(`safeHtml('<img src=x onerror="alert(1)"><style>body{display:none}</style>')`,context);
  assert.ok(!html.includes('<img'));
  assert.ok(!html.includes('<style'));
  assert.ok(html.includes('&lt;img'));
});

test('a cloud checkpoint submits exactly its current step and stops after navigation', async () => {
  const {context, sent} = client();
  context.fetch = async (path, options) => {
    sent.push({path, options});
    if (path === '/task_status/example') {
      return {ok:true, json:async()=>({revision:2, status:'running', result:{history:[]}})};
    }
    vm.runInContext('state.generation++',context);
    return {ok:true, json:async()=>({advanced:true})};
  };
  await vm.runInContext("pollTask('example',state.generation)", context);
  const posts = sent.filter(item=>item.options.method === 'POST');
  assert.deepEqual(posts.map(item=>item.path), ['/task_step/example/2']);
  assert.equal(vm.runInContext('state.timer',context),null);
  assert.ok(!sent.some(item=>item.path.includes('task_progress')));
});
