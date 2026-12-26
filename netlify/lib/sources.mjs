import { XMLParser } from 'fast-xml-parser';

const agent = 'ResearchAgentLab/1.0 (https://huajielong-research-agent.netlify.app/)';

async function request(url, options = {}) {
  const response = await fetch(url, {
    signal: AbortSignal.timeout(12000), redirect: 'error', ...options,
    headers: { 'User-Agent': agent, ...options.headers }
  });
  if (!response.ok) throw new Error('Search service unavailable');
  return response;
}

async function tavily(query) {
  const endpoint = new URL(process.env.DLAI_TAVILY_BASE_URL || 'https://api.tavily.com');
  if (endpoint.protocol !== 'https:') throw new Error('HTTPS required');
  endpoint.pathname = endpoint.pathname.replace(/\/(search)?$/, '') + '/search';
  const response = await request(endpoint, {
    method: 'POST',
    headers: { Authorization: 'Bearer ' + process.env.TAVILY_API_KEY, 'Content-Type': 'application/json' },
    body: JSON.stringify({ query, max_results: 5, search_depth: 'basic' })
  });
  return (await response.json()).results.map(r => [r.title, r.url, r.content]);
}

async function crossref(query) {
  const url = new URL('https://api.crossref.org/works');
  url.searchParams.set('query.bibliographic', query);
  url.searchParams.set('rows', '4');
  const data = await (await request(url)).json();
  return data.message.items.map(r => [r.title?.[0], r.URL, r.abstract || r['container-title']?.[0]]);
}

async function arxiv(query) {
  const url = new URL('https://export.arxiv.org/api/query');
  url.searchParams.set('search_query', 'all:' + query);
  url.searchParams.set('max_results', '4');
  const xml = await (await request(url)).text();
  const feed = new XMLParser({ processEntities: false }).parse(xml).feed;
  return [feed?.entry || []].flat().filter(e => /^https?:\/\/arxiv\.org\/abs\//.test(e.id))
    .map(e => [e.title, e.id.replace('http:', 'https:'), e.summary]);
}

async function wikipedia(query) {
  const url = new URL('https://en.wikipedia.org/w/api.php');
  url.search = new URLSearchParams({
    action: 'query', generator: 'search', gsrsearch: query, gsrlimit: '2',
    prop: 'extracts', exintro: '1', explaintext: '1', format: 'json'
  });
  const data = await (await request(url)).json();
  return Object.values(data.query?.pages || {}).map(r =>
    [r.title, 'https://en.wikipedia.org/?curid=' + r.pageid, r.extract]);
}

export const hasWeb = () => Boolean(process.env.TAVILY_API_KEY?.trim());

export async function search(task) {
  const { query, keywords, term } = task.plan;
  const jobs = [
    hasWeb() ? [['Tavily', tavily, query]] : [['Crossref', crossref, keywords]],
    [['arXiv', arxiv, keywords]],
    [['Wikipedia', wikipedia, term], ...(hasWeb() ? [['Crossref', crossref, keywords]] : [])]
  ][task.revision - 1];
  const results = await Promise.allSettled(jobs.map(([, run, q]) => run(q)));
  const lines = [];
  const clean = value => String(value || '').replace(/<[^>]*>/g, '').replace(/\s+/g, ' ').trim();
  for (const [i, result] of results.entries()) {
    const source = jobs[i][0];
    if (result.status === 'rejected') {
      lines.push(source + ' 暂时无法访问，本次未引用。');
      continue;
    }
    const start = lines.length;
    for (const [title, url, excerpt] of result.value) {
      if (!title || !/^https?:\/\/[^\s<>]+$/.test(url) || task.sources.some(s => s.url === url)) continue;
      const item = { source, title: clean(title).slice(0, 240), url, excerpt: clean(excerpt).slice(0, 850) };
      task.sources.push(item);
      lines.push(source + ' · ' + item.title + '\n\n' + item.excerpt);
    }
    if (lines.length === start) lines.push(source + ' 未找到新的匹配资料。');
  }
  return lines.join('\n\n');
}
