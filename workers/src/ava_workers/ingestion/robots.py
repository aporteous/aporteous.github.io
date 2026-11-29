"""robots.txt policy (Protego supports wildcards, Allow precedence, Crawl-delay, Sitemap)."""

from __future__ import annotations

from protego import Protego

# User agents of crawlers/fetchers used by the platforms we measure.
AI_USER_AGENTS: tuple[str, ...] = (
    "GPTBot",
    "OAI-SearchBot",
    "ChatGPT-User",
    "ClaudeBot",
    "Claude-User",
    "Claude-SearchBot",
    "PerplexityBot",
    "Perplexity-User",
    "Google-Extended",
)


class RobotsPolicy:
    def __init__(self, text: str | None, token: str) -> None:
        self.found = bool(text and text.strip())
        self.token = token
        self._parser = Protego.parse(text or "")

    def allowed(self, url: str) -> bool:
        return bool(self._parser.can_fetch(url, self.token))

    def crawl_delay(self) -> float | None:
        delay = self._parser.crawl_delay(self.token)
        return float(delay) if delay is not None else None

    @property
    def sitemaps(self) -> list[str]:
        return list(self._parser.sitemaps)

    def ai_agents_allowed(self, url: str) -> dict[str, bool]:
        return {ua: bool(self._parser.can_fetch(url, ua)) for ua in AI_USER_AGENTS}
