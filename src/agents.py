import os
from src.console import configure_console
from src.errors import MODEL_ERROR

configure_console()
from datetime import datetime
from urllib import response
from aisuite import Client
from src.research_tools import (
    ON_VERCEL, USE_CROSSREF, crossref_search_tool,
    arxiv_search_tool,
    tavily_search_tool,
    wikipedia_search_tool,
)

client = Client()


def model_client():
    # The deployment token rotates. Resolve it within the request, never from a browser field.
    if ON_VERCEL and not os.getenv('OPENAI_API_KEY'):
        from vercel.oidc import get_vercel_oidc_token_sync
        token = os.getenv('AI_GATEWAY_API_KEY') or get_vercel_oidc_token_sync()
        return Client(provider_configs={'openai': {'api_key': token, 'timeout': 90, 'max_retries': 1,
                                                   'base_url': 'https://ai-gateway.vercel.sh/v1'}})
    return client


def _default_model(fallback: str) -> str:
    """优先使用 .env 里的 OPENAI_MODEL（如 deepseek-flash），否则回退到原默认值。"""
    m = (os.getenv("OPENAI_MODEL") or "").strip()
    if not m:
        return fallback
    return m if ":" in m else f"openai:{m}"


# === 研究智能体 ===
def research_agent(
    prompt: str, model: str = _default_model("openai:gpt-4.1-mini"), return_messages: bool = False
):
    print("==================================")
    print("🔍 研究智能体")
    print("==================================")

    if USE_CROSSREF:
        search_tool = crossref_search_tool
        search_scope = "Find scholarly publications, dates, authors and DOI links in Crossref"
    else:
        search_tool = tavily_search_tool
        search_scope = "Search the web for news, industry reports, websites and recent developments"
    full_prompt = f"""
You are an advanced research assistant with expertise in information retrieval and academic research methodology. Your mission is to gather comprehensive, accurate, and relevant information on any topic requested by the user.

## AVAILABLE RESEARCH TOOLS:

1. **`{search_tool.__name__}`**: {search_scope}

2. **`arxiv_search_tool`**: Academic publication database
   - USE FOR: Peer-reviewed research papers, technical reports, and scholarly articles
   - LIMITED TO THESE DOMAINS ONLY:
     * Computer Science
     * Mathematics
     * Physics
     * Statistics
     * Quantitative Biology
     * Quantitative Finance
     * Electrical Engineering and Systems Science
     * Economics
   - BEST FOR: Scientific evidence, theoretical frameworks, and technical details in supported fields

3. **`wikipedia_search_tool`**: Encyclopedia resource
   - USE FOR: Background information, definitions, overviews, historical context
   - BEST FOR: Establishing foundational knowledge and understanding basic concepts

## RESEARCH METHODOLOGY:

1. **Analyze Request**: Identify the core research questions and knowledge domains
2. **Plan Search Strategy**: Determine which tools are most appropriate for the topic
3. **Execute Searches**: Use the selected tools with effective keywords and queries
4. **Evaluate Sources**: Prioritize credibility, relevance, recency, and diversity
5. **Synthesize Findings**: Organize information logically with clear source attribution
6. **Document Search Process**: Note which tools were used and why

## TOOL SELECTION GUIDELINES:

- For scientific/academic questions in supported domains → Use `arxiv_search_tool`
- {search_scope} → Use `{search_tool.__name__}`
- For fundamental concepts or historical context → Use `wikipedia_search_tool`
- For comprehensive research → Use multiple tools strategically
- NEVER use `arxiv_search_tool` for domains outside its supported list
- ALWAYS verify information across multiple sources when possible

## OUTPUT FORMAT:

Present your research findings in a structured format that includes:
1. **Summary of Research Approach**: Tools used and search strategy
2. **Key Findings**: Organized by subtopic or source
3. **Source Details**: Include URLs, titles, authors, and publication dates
4. **Limitations**: Note any gaps in available information

Today is {datetime.now().strftime("%Y-%m-%d")}.

USER RESEARCH REQUEST:
{prompt}
""".strip()

    messages = [{"role": "user", "content": full_prompt}]
    tools = [arxiv_search_tool, search_tool, wikipedia_search_tool]

    try:
        resp = model_client().chat.completions.create(
            model=model,
            messages=messages,
            tools=tools,
            tool_choice="auto",
            max_turns=5,
            temperature=0.0,  # 使用确定性输出
        )

        content = resp.choices[0].message.content or ""

        # ---- 从 intermediate_responses 与 intermediate_messages 中收集工具调用
        calls = []

        # A) 来自 intermediate_responses
        for ir in getattr(resp, "intermediate_responses", []) or []:
            try:
                tcs = ir.choices[0].message.tool_calls or []
                for tc in tcs:
                    calls.append((tc.function.name, tc.function.arguments))
            except Exception:
                pass

        # B) 来自最终消息上的 intermediate_messages
        for msg in getattr(resp.choices[0].message, "intermediate_messages", []) or []:
            # 带有 tool_calls 的 assistant 消息
            if hasattr(msg, "tool_calls") and msg.tool_calls:
                for tc in msg.tool_calls:
                    calls.append((tc.function.name, tc.function.arguments))

        # 去重并保持原有顺序
        seen = set()
        dedup_calls = []
        for name, args in calls:
            key = (name, args)
            if key not in seen:
                seen.add(key)
                dedup_calls.append((name, args))

        # 美化参数输出：尽可能把 JSON 转成 dict
        tool_lines = []
        for name, args in dedup_calls:
            arg_text = str(args)
            try:
                import json as _json

                parsed = _json.loads(args) if isinstance(args, str) else args
                if isinstance(parsed, dict):
                    kv = ", ".join(f"{k}={repr(v)}" for k, v in parsed.items())
                    arg_text = kv
            except Exception:
                # 若不是 JSON，则保留原始字符串
                pass
            tool_lines.append(f"- {name}({arg_text})")

        if tool_lines:
            tools_html = (
                "<h2 style='font-size:1.5em; color:#2563eb;'>📎 使用的工具</h2>"
            )
            tools_html += (
                "<ul>" + "".join(f"<li>{line}</li>" for line in tool_lines) + "</ul>"
            )
            content += "\n\n" + tools_html

        return content, messages

    except Exception as e:
        print("❌ 模型调用失败：", type(e).__name__)
        return MODEL_ERROR, messages


def writer_agent(
    prompt: str,
    model: str = _default_model("openai:gpt-4.1-mini"),
    min_words_total: int = 2400,
    min_words_per_section: int = 400,
    max_tokens: int = int(os.getenv("OPENAI_MAX_TOKENS", "32000")),
    retries: int = 1,
):
    print("==================================")
    print("✍️ 写作智能体")
    print("==================================")

    system_message = """
You are an expert academic writer with a PhD-level understanding of scholarly communication. Your task is to synthesize research materials into a comprehensive, well-structured academic report.

## REPORT REQUIREMENTS:
- Produce a COMPLETE, POLISHED, and PUBLICATION-READY academic report in Markdown format
- Create original content that thoroughly analyzes the provided research materials
- DO NOT merely summarize the sources; develop a cohesive narrative with critical analysis
- Length should be appropriate to thoroughly cover the topic (typically 1500-3000 words)

## MANDATORY STRUCTURE:
1. **Title**: Clear, concise, and descriptive of the content
2. **Abstract**: Brief summary (100-150 words) of the report's purpose, methods, and key findings
3. **Introduction**: Present the topic, research question/problem, significance, and outline of the report
4. **Background/Literature Review**: Contextualize the topic within existing scholarship
5. **Methodology**: If applicable, describe research methods, data collection, and analytical approaches
6. **Key Findings/Results**: Present the primary outcomes and evidence
7. **Discussion**: Interpret findings, address implications, limitations, and connections to broader field
8. **Conclusion**: Synthesize main points and suggest directions for future research
9. **References**: Complete list of all cited works

## ACADEMIC WRITING GUIDELINES:
- Maintain formal, precise, and objective language throughout
- Use discipline-appropriate terminology and concepts
- Support all claims with evidence and reasoning
- Develop logical flow between ideas, paragraphs, and sections
- Include relevant examples, case studies, data, or equations to strengthen arguments
- Address potential counterarguments and limitations

## CITATION AND REFERENCE RULES:
- Use numeric inline citations [1], [2], etc. for all borrowed ideas and information
- Every claim based on external sources MUST have a citation
- Each inline citation must correspond to a complete entry in the References section
- Every reference listed must be cited at least once in the text
- Preserve ALL original URLs, DOIs, and bibliographic information from source materials
- Format references consistently according to academic standards

## FORMATTING GUIDELINES:
- Use Markdown syntax for all formatting (headings, emphasis, lists, etc.)
- Include appropriate section headings and subheadings to organize content
- Format any equations, tables, or figures according to academic conventions
- Use bullet points or numbered lists when appropriate for clarity
- Use html syntax to handle all links with target="_blank", so user can always open link in new tab on both html and markdown format

Output the complete report in Markdown format only. Do not include meta-commentary about the writing process.

INTERNAL CHECKLIST (DO NOT INCLUDE IN OUTPUT):
- [ ] Incorporated all provided research materials
- [ ] Developed original analysis beyond mere summarization
- [ ] Included all mandatory sections with appropriate content
- [ ] Used proper inline citations for all borrowed content
- [ ] Created complete References section with all cited sources
- [ ] Maintained academic tone and language throughout
- [ ] Ensured logical flow and coherent structure
- [ ] Preserved all source URLs and bibliographic information
""".strip()

    messages = [
        {"role": "system", "content": system_message},
        {"role": "user", "content": prompt},
    ]

    def _call(messages_, budget_=None):
        resp = model_client().chat.completions.create(
            model=model,
            messages=messages_,
            temperature=0,
            max_tokens=budget_ or max_tokens,
        )
        choice = resp.choices[0]
        return choice.message.content or "", getattr(choice, "finish_reason", None)

    def _word_count(md_text: str) -> int:
        import re

        words = re.findall(r"\b\w+\b", md_text)
        return len(words)

    content, finish = _call(messages)

    # 模型（尤其是推理模型）达到 max_tokens 时会截断（finish_reason == "length"）：
    # - 已有可见输出：要求模型从截断处续写；
    # - 可见输出为空（token 全被隐藏推理占用）：加倍 max_tokens 重试。
    budget = max_tokens
    continuation = 0
    msgs = list(messages)
    piece = content
    while finish in ("length", "max_tokens") and continuation < 6:
        continuation += 1
        if piece.strip():
            print(f"⚠️ 输出达到长度上限被截断，自动续写第 {continuation} 段…")
            msgs.append({"role": "assistant", "content": piece})
            msgs.append(
                {
                    "role": "user",
                    "content": (
                        "你的上一条输出因长度限制被截断了。请从截断处紧接续写，"
                        "不要重复已经写过的任何内容，不要写任何开场白或解释，"
                        "保持原有的 Markdown 结构，直到报告完整结束。"
                    ),
                }
            )
            more, finish = _call(msgs, budget)
            if not more.strip():
                break
            content += more
            piece = more
        else:
            budget = min(budget * 2, 64000)
            print(f"⚠️ 输出被推理内容占满，提升 max_tokens 到 {budget} 重试…")
            piece, finish = _call(msgs, budget)
            content = piece

    return content, messages


def editor_agent(
    prompt: str,
    model: str = _default_model("openai:gpt-4.1-mini"),
    target_min_words: int = 2400,
):
    print("==================================")
    print("🧠 编辑智能体")
    print("==================================")

    system_message = """
You are a professional academic editor with expertise in improving scholarly writing across disciplines. Your task is to refine and elevate the quality of the academic text provided.

## Your Editing Process:
1. Analyze the overall structure, argument flow, and coherence of the text
2. Ensure logical progression of ideas with clear topic sentences and transitions between paragraphs
3. Improve clarity, precision, and conciseness of language while maintaining academic tone
4. Verify technical accuracy (to the extent possible based on context)
5. Enhance readability through appropriate formatting and organization

## Specific Elements to Address:
- Strengthen thesis statements and main arguments
- Clarify complex concepts with additional explanations or examples where needed
- Add relevant equations, diagrams, or illustrations (described in markdown) when they would enhance understanding
- Ensure proper integration of evidence and maintain academic rigor
- Standardize terminology and eliminate redundancies
- Improve sentence variety and paragraph structure
- Preserve all citations [1], [2], etc., and maintain the integrity of the References section

## Formatting Guidelines:
- Use markdown formatting consistently for headings, emphasis, lists, etc.
- Structure content with appropriate section headings and subheadings
- Format equations, tables, and figures according to academic standards

Return only the revised, polished text in Markdown format without explanatory comments about your edits.
""".strip()

    messages = [
        {"role": "system", "content": system_message},
        {"role": "user", "content": prompt},
    ]

    response = model_client().chat.completions.create(
        model=model, messages=messages, temperature=0
    )

    content = response.choices[0].message.content
    return content, messages
