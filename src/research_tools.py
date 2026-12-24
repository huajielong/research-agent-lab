import ipaddress
import socket
from urllib.parse import urljoin, urlparse
from typing import List, Dict
import requests
import xml.etree.ElementTree as ET
from typing import List, Dict, Optional
import os, re, tempfile
import requests
from pdfminer.high_level import extract_text

session = requests.Session()
session.headers.update(
    {"User-Agent": "LF-ADP-Agent/1.0 (mailto:your.email@example.com)"}
)

## -----

from typing import List, Dict, Optional
import os, re, time, tempfile
import requests
import xml.etree.ElementTree as ET

# ----- 带重试与请求头的会话 -----
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from typing import List, Dict, Optional
import os, re, time
import requests
import xml.etree.ElementTree as ET
from io import BytesIO


from typing import List, Dict, Optional
import os, re, time
import requests
import xml.etree.ElementTree as ET
from io import BytesIO

# ----- 带重试与请求头的会话 -----
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


ON_VERCEL = os.getenv("VERCEL") == "1"
USE_CROSSREF = ON_VERCEL and not os.getenv("TAVILY_API_KEY")


def _build_session(
    user_agent: str = "LF-ADP-Agent/1.0 (mailto:your.email@example.com)",
) -> requests.Session:
    s = requests.Session()
    s.headers.update(
        {
            "User-Agent": user_agent,
            "Accept": "*/*",
            "Accept-Encoding": "gzip, deflate",
            "Connection": "keep-alive",
        }
    )
    retry = Retry(
        total=0 if ON_VERCEL else 5,
        connect=5,
        read=5,
        backoff_factor=0.6,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["GET", "HEAD"]),
        raise_on_redirect=False,
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry, pool_connections=10, pool_maxsize=20)
    s.mount("https://", adapter)
    s.mount("http://", adapter)
    return s


session = _build_session()


# ----- 工具函数 -----
def ensure_pdf_url(abs_or_pdf_url: str) -> str:
    url = abs_or_pdf_url.strip().replace("http://", "https://")
    if "/pdf/" in url and url.endswith(".pdf"):
        return url
    url = url.replace("/abs/", "/pdf/")
    if not url.endswith(".pdf"):
        url += ".pdf"
    return url


def _safe_filename(name: str) -> str:
    import re

    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name)
    if not name.lower().endswith(".pdf"):
        name += ".pdf"
    return name


def clean_text(s: str) -> str:
    s = re.sub(r"-\n", "", s)  # "transfor-\nmers" -> "transformers"
    s = re.sub(r"\r\n|\r", "\n", s)  # 统一换行符
    s = re.sub(r"[ \t]+", " ", s)  # 合并多余空格
    s = re.sub(r"\n{3,}", "\n\n", s)  # 连续空行最多保留一行
    return s.strip()


MAX_PDF_BYTES = 50 * 1024 * 1024

# arXiv 的 PDF 链接只应指向这些域名。限定域名后，攻击者无法用自己控制的
# DNS 名做 rebinding；_is_public_http_url 仍然作为公网 IP 的纵深防御。
ALLOWED_PDF_HOSTS = frozenset({"arxiv.org", "www.arxiv.org", "export.arxiv.org"})


def _is_allowed_pdf_url(url: str) -> bool:
    if not isinstance(url, str) or any(ord(c) < 33 or ord(c) == 127 for c in url) or "\\" in url:
        return False
    try:
        parsed = urlparse(url)
        if parsed.hostname not in ALLOWED_PDF_HOSTS or parsed.username is not None or parsed.password is not None:
            return False
        if parsed.scheme not in ("http", "https") or parsed.port not in (None, 443 if parsed.scheme == "https" else 80):
            return False
        return _is_public_http_url(url)
    except ValueError:
        return False


def _is_public_http_url(url: str) -> bool:
    """只允许 http(s) + 公网地址，阻止 file://、localhost、内网和元数据地址。

    这是 best-effort：DNS 解析与真正连接之间仍有 rebinding 窗口。
    """
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    try:
        infos = socket.getaddrinfo(parsed.hostname, None)
    except OSError:
        return False
    if not infos:
        return False
    for info in infos:
        try:
            address = ipaddress.ip_address(str(info[4][0]).split("%", 1)[0])
        except ValueError:
            return False
        if not address.is_global:
            return False
    return True


def _connected_peer_ip(response) -> str | None:
    """取实际连接的对端 IP；不同 urllib3 版本暴露位置不同，取不到就返回 None。"""
    raw = getattr(response, "raw", None)
    conn = getattr(raw, "_connection", None)
    sock = getattr(conn, "sock", None)
    if sock is None:
        fp = getattr(raw, "_fp", None)
        fp = getattr(fp, "fp", None)
        raw_sock = getattr(fp, "raw", None)
        sock = getattr(raw_sock, "_sock", None)
    if sock is None:
        return None
    try:
        return sock.getpeername()[0]
    except (OSError, AttributeError):
        return None


def _uses_proxy(url: str) -> bool:
    """经过代理时 peer 是代理地址，无法用它判断源站；域名白名单仍是主防线。"""
    if session.proxies:
        return True
    try:
        return bool(requests.utils.get_environ_proxies(url))
    except Exception:
        return False


def _get_public_response(pdf_url: str, timeout: int) -> requests.Response:
    """手动跟随重定向，每一跳都校验目标地址和实际连接的对端 IP。"""
    url = pdf_url
    for _ in range(5):
        if not _is_allowed_pdf_url(url):
            raise ValueError("PDF URL is not an allowed arXiv public http(s) URL")
        response = session.get(url, timeout=timeout, allow_redirects=False, stream=True)
        if not _uses_proxy(url):
            peer = _connected_peer_ip(response)
            if peer is None:
                response.close()
                raise ValueError("Cannot verify PDF connected peer")
            if peer is not None:
                try:
                    peer_ip = ipaddress.ip_address(peer.split("%", 1)[0])
                except ValueError:
                    response.close()
                    raise ValueError("PDF connected peer is not a valid IP")
                if not peer_ip.is_global:
                    response.close()
                    raise ValueError("PDF connected peer is not a public IP")
        if response.is_redirect:
            location = response.headers.get("location")
            response.close()
            if not location:
                raise ValueError("PDF redirect is missing a Location header")
            url = urljoin(url, location)
            continue
        return response
    raise ValueError("PDF URL redirected too many times")


def fetch_pdf_bytes(pdf_url: str, timeout: int = 90) -> bytes:
    response = _get_public_response(pdf_url, timeout)
    try:
        response.raise_for_status()
        if not _is_allowed_pdf_url(response.url):
            raise ValueError("PDF redirect target is not an allowed arXiv public http(s) URL")
        content = bytearray()
        for chunk in response.iter_content(chunk_size=64 * 1024):
            if not chunk:
                continue
            content.extend(chunk)
            if len(content) > MAX_PDF_BYTES:
                raise ValueError("PDF exceeds the size limit")
        return bytes(content)
    finally:
        response.close()


def pdf_bytes_to_text(pdf_bytes: bytes, max_pages: Optional[int] = None) -> str:
    # 1) PyMuPDF
    try:
        import fitz  # PyMuPDF

        out = []
        with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
            n = len(doc)
            limit = n if max_pages is None else min(max_pages, n)
            for i in range(limit):
                out.append(doc.load_page(i).get_text("text"))
        return "\n".join(out)
    except Exception:
        pass

    # 2) pdfminer.six
    try:
        from pdfminer.high_level import extract_text_to_fp

        buf_in = BytesIO(pdf_bytes)
        buf_out = BytesIO()
        extract_text_to_fp(buf_in, buf_out)
        return buf_out.getvalue().decode("utf-8", errors="ignore")
    except Exception as e:
        raise RuntimeError(f"PDF 文本抽取失败：{e}")


def maybe_save_pdf(pdf_bytes: bytes, dest_dir: str, filename: str) -> str:
    os.makedirs(dest_dir, exist_ok=True)
    path = os.path.join(dest_dir, _safe_filename(filename))
    with open(path, "wb") as f:
        f.write(pdf_bytes)
    return path


# ----- arXiv 检索 -----
from typing import List, Dict
import time, requests, xml.etree.ElementTree as ET
from io import BytesIO

# session = _build_session()
# ensure_pdf_url(), clean_text(), fetch_pdf_bytes(), pdf_bytes_to_text(), maybe_save_pdf()


def arxiv_search_tool(
    query: str,
    max_results: int = 3,
) -> List[Dict]:
    """
    在 arXiv 上检索，并返回把 `summary` 覆盖为 PDF 抽取文本（尽可能为全文）后的结果。
    """
    # ===== 内部开关 =====
    _INCLUDE_PDF = not ON_VERCEL
    _EXTRACT_TEXT = not ON_VERCEL
    _MAX_PAGES = 6
    _TEXT_CHARS = 5000
    _SAVE_FULL_TEXT = False
    _SLEEP_SECONDS = 1.0
    # ==========================

    api_url = (
        "https://export.arxiv.org/api/query"
        f"?search_query=all:{requests.utils.quote(query)}&start=0&max_results={max_results}"
    )

    out: List[Dict] = []
    try:
        resp = session.get(api_url, timeout=10 if ON_VERCEL else 60)
        resp.raise_for_status()
    except requests.exceptions.RequestException as e:
        return [{"error": "arXiv 搜索暂时不可用，请稍后重试。"}]

    try:
        root = ET.fromstring(resp.content)
        ns = {"atom": "http://www.w3.org/2005/Atom"}

        for entry in root.findall("atom:entry", ns):
            title = (
                entry.findtext("atom:title", default="", namespaces=ns) or ""
            ).strip()
            published = (
                entry.findtext("atom:published", default="", namespaces=ns) or ""
            )[:10]
            url_abs = entry.findtext("atom:id", default="", namespaces=ns) or ""
            # 原始摘要
            abstract_summary = (
                entry.findtext("atom:summary", default="", namespaces=ns) or ""
            ).strip()

            authors = []
            for a in entry.findall("atom:author", ns):
                nm = a.findtext("atom:name", default="", namespaces=ns)
                if nm:
                    authors.append(nm)

            link_pdf = None
            for link in entry.findall("atom:link", ns):
                if link.attrib.get("title") == "pdf":
                    link_pdf = link.attrib.get("href")
                    break
            if not link_pdf and url_abs:
                link_pdf = ensure_pdf_url(url_abs)

            item = {
                "title": title,
                "authors": authors,
                "published": published,
                "url": url_abs,
                "summary": abstract_summary,
                "link_pdf": link_pdf,
            }

            pdf_bytes = None
            if (_INCLUDE_PDF or _EXTRACT_TEXT) and link_pdf:
                try:
                    pdf_bytes = fetch_pdf_bytes(link_pdf, timeout=90)
                    time.sleep(_SLEEP_SECONDS)
                except Exception as e:
                    item["pdf_error"] = "PDF 下载失败，请稍后重试。"

            if _EXTRACT_TEXT and pdf_bytes:
                try:
                    text = pdf_bytes_to_text(pdf_bytes, max_pages=_MAX_PAGES)
                    text = clean_text(text) if text else ""
                    if text:
                        if _SAVE_FULL_TEXT:
                            item["summary"] = text
                        else:
                            item["summary"] = text[:_TEXT_CHARS]
                except Exception as e:
                    item["text_error"] = "PDF 文本抽取失败。"

            out.append(item)
        return out
    except ET.ParseError as e:
        return [{"error": "arXiv 返回了无法解析的结果，请稍后重试。"}]
    except Exception as e:
        return [{"error": "arXiv 搜索暂时不可用，请稍后重试。"}]


# ---- 工具定义 ----
arxiv_tool_def = {
    "type": "function",
    "function": {
        "name": "arxiv_search_tool",
        "description": "Searches arXiv and (internally) fetches PDFs to memory and extracts text.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search keywords."},
                "max_results": {"type": "integer", "default": 3},
            },
            "required": ["query"],
        },
    },
}


## -----


import os
from dotenv import load_dotenv
from tavily import TavilyClient

if not ON_VERCEL:
    load_dotenv()


def crossref_search_tool(query: str, max_results: int = 5) -> list[dict]:
    """Search scholarly publications by bibliographic query. Return titles, authors, dates and DOI links."""
    try:
        resp = requests.get('https://api.crossref.org/works',
                            params={'query.bibliographic': query, 'rows': max(1, min(8, max_results)),
                                    'select': 'title,author,published,container-title,DOI,URL'},
                            headers={'User-Agent': 'research-agent-lab/1.0 (https://github.com/huajielong/research-agent-lab)'},
                            timeout=10)
        resp.raise_for_status()
        return [{'title': (item.get('title') or [''])[0], 'url': item.get('URL'),
                 'DOI': item.get('DOI'), 'published': item.get('published'),
                 'authors': [a.get('family', '') for a in item.get('author', [])[:6]],
                 'venue': (item.get('container-title') or [''])[0]}
                for item in resp.json()['message']['items']]
    except (requests.RequestException, ValueError, TypeError, KeyError):
        return [{'error': 'Crossref 文献检索暂时不可用。'}]


def tavily_search_tool(
    query: str, max_results: int = 5, include_images: bool = False
) -> list[dict]:
    """
    使用 Tavily API 执行一次搜索。

    参数：
        query (str)：搜索查询词。
        max_results (int)：返回结果数量（默认 5）。
        include_images (bool)：是否包含图片结果。

    返回：
        List[dict]：包含 'title'、'content'、'url' 等键的字典列表。
    """
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        raise ValueError("环境变量中未找到 TAVILY_API_KEY。")

    try:
        client = TavilyClient(api_key, api_base_url=os.getenv("DLAI_TAVILY_BASE_URL"))
        response = client.search(
            query=query, max_results=max_results, include_images=include_images
        )

        results = []
        for r in response.get("results", []):
            results.append(
                {
                    "title": r.get("title", ""),
                    "content": r.get("content", ""),
                    "url": r.get("url", ""),
                }
            )

        if include_images:
            for img_url in response.get("images", []):
                results.append({"image_url": img_url})

        return results

    except Exception as e:
        return [{"error": "Tavily 搜索暂时不可用，请稍后重试。"}]


tavily_tool_def = {
    "type": "function",
    "function": {
        "name": "tavily_search_tool",
        "description": "Performs a general-purpose web search using the Tavily API.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search keywords for retrieving information from the web.",
                },
                "max_results": {
                    "type": "integer",
                    "description": "Maximum number of results to return.",
                    "default": 5,
                },
                "include_images": {
                    "type": "boolean",
                    "description": "Whether to include image results.",
                    "default": False,
                },
            },
            "required": ["query"],
        },
    },
}

## Wikipedia 检索工具

from typing import List, Dict
import wikipedia
import wikipedia.wikipedia as _wikipedia

# The package's public API_URL is only a copy; requests use the submodule global.
_wikipedia.API_URL = 'https://en.wikipedia.org/w/api.php'
_wikipedia.USER_AGENT = 'research-agent-lab/1.0 (local educational use)'


def wikipedia_search_tool(query: str, sentences: int = 5) -> List[Dict]:
    """
    在 Wikipedia 上检索给定查询的摘要。

    参数：
        query (str)：用于 Wikipedia 的搜索查询。
        sentences (int)：摘要包含的句子数量。

    返回：
        List[Dict]：仅含一个字典的列表，包含 title、summary 和 url。
    """
    try:
        page_title = wikipedia.search(query)[0]
        page = wikipedia.page(page_title)
        summary = wikipedia.summary(page_title, sentences=sentences)

        return [{"title": page.title, "summary": summary, "url": page.url}]
    except Exception as e:
        return [{"error": "Wikipedia 搜索暂时不可用，请稍后重试。"}]


# 工具定义
wikipedia_tool_def = {
    "type": "function",
    "function": {
        "name": "wikipedia_search_tool",
        "description": "Searches for a Wikipedia article summary by query string.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search keywords for the Wikipedia article.",
                },
                "sentences": {
                    "type": "integer",
                    "description": "Number of sentences in the summary.",
                    "default": 5,
                },
            },
            "required": ["query"],
        },
    },
}


# 工具映射
tool_mapping = {
    "tavily_search_tool": tavily_search_tool,
    "arxiv_search_tool": arxiv_search_tool,
    "wikipedia_search_tool": wikipedia_search_tool,
}
