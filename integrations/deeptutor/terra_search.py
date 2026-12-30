"""Route free search for the active Alan Terra turn, preserving the other profiles."""
from datetime import datetime, timezone
from functools import wraps
import ipaddress
import httpx


def install_terra_search():
    from deeptutor.services.llm.config import get_llm_config
    from deeptutor.services.search.providers.duckduckgo import DuckDuckGoProvider
    from deeptutor.services.search.types import Citation, SearchResult, WebSearchResponse

    default = DuckDuckGoProvider.search
    if getattr(default, "alan_scoped", False):
        return

    @wraps(default)
    def scoped(self, query, max_results=5, timeout=20, **kwargs):
        config = get_llm_config()
        root = httpx.URL(config.base_url or "")
        if not (config.model == "gpt-6.1-terra" and root.scheme == "http" and root.port == 18562
                and root.path.rstrip("/") == "/v1" and not root.userinfo and not root.query
                and not root.fragment and root.host and root.host.replace(".", "").isdigit()
                and ipaddress.ip_address(root.host).is_private):
            return default(self, query, max_results=max_results, timeout=timeout, **kwargs)
        r = httpx.post(root.copy_with(path="/v1/search"), json={"query": query},
                       headers={"Authorization": "Bearer " + config.get_api_key()},
                       timeout=49, trust_env=False, follow_redirects=False)
        data = r.raise_for_status().json()
        provider = "deepseek" if data.get("provider") == "deepseek" else "openai"
        label = "DeepSeek" if provider == "deepseek" else "OpenAI"
        docs = data["sources"][:max(1, min(int(max_results), 10))]
        answers, refs, results = [], [], []
        for n, doc in enumerate(docs, 1):
            title, url = doc["title"], doc["url"]
            answers.append(f"[{n}] {title} {url}")
            fields = dict(title=title, url=url, snippet="", source=f"{label} web search")
            refs.append(Citation(id=n, reference=f"[{n}]", **fields))
            results.append(SearchResult(**fields))
        return WebSearchResponse(query=query, provider=provider, model="deepseek-search" if provider == "deepseek" else config.model,
            timestamp=datetime.now(timezone.utc).isoformat(), metadata={"finish_reason": "stop"},
            answer="以下仅为检索线索，请用 web_fetch 核对原文。\n" + "\n".join(answers),
            citations=refs, search_results=results)

    scoped.alan_scoped = True
    DuckDuckGoProvider.search = scoped
