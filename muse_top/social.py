"""Social post drafting for Muse Top — stdlib only.

Drafts a LinkedIn / X / Facebook post from a topic and saves it as a
JSON draft under ``~/.muse-top/posts/``. It NEVER posts anything:
there is no posting code anywhere in this module — a draft stays a
draft until a human copies it into the platform and posts it by hand.

Platform rules (reused from the NZ AI Social Scheduler):
- LinkedIn: professional, <= 3000 characters, at most 5 hashtags.
- X: punchy, one idea only, <= 280 characters, at most 2 hashtags.
- Facebook: warm and conversational, <= 2000 characters, at most 3
  hashtags.

The post text is built from deterministic templates personalised
with the topic (and an optional link + hashtags). It is labelled as
template-built, not AI output.
"""
from __future__ import annotations

import json
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

# Platform rules: character limit, hashtag cap, voice hint.
PLATFORMS = {
    "linkedin": {
        "limit": 3000,
        "max_hashtags": 5,
        "voice": "professional, helpful, confident; short paragraphs; "
        "end with a question or a clear takeaway",
    },
    "x": {
        "limit": 280,
        "max_hashtags": 2,
        "voice": "punchy and direct; one idea only; no fluff; "
        "a hook in the first line",
    },
    "facebook": {
        "limit": 2000,
        "max_hashtags": 3,
        "voice": "warm and conversational, like talking to a friend; "
        "one short story or example",
    },
}

# "twitter" is the name most people still type; it means X.
PLATFORM_ALIASES = {"twitter": "x", "tweet": "x"}

VALID_TONES = {"professional", "friendly", "bold", "educational", "funny"}
DEFAULT_TONE = "professional"

# Words too small or too generic to become a hashtag on their own.
_STOPWORDS = {
    "and", "the", "for", "with", "your", "you", "how", "why", "what",
    "when", "from", "into", "that", "this", "are", "our", "use",
    "using", "make", "made", "get", "getting", "best", "top", "new",
}


def normalise_platform(raw: str) -> str | None:
    """Map a platform name (or alias) to its canonical key, or None."""
    name = (raw or "").strip().lower()
    if name in PLATFORMS:
        return name
    return PLATFORM_ALIASES.get(name)


def parse_hashtags(raw) -> list[str]:
    """Normalise hashtags into ``['#WordPress', ...]`` (no dupes).

    Accepts a string (comma/semicolon separated, with or without ``#``)
    or a list of strings. Tags keep only letters, digits and ``_``.
    """
    if raw is None:
        return []
    if isinstance(raw, str):
        pieces = raw.replace(";", ",").split(",")
    elif isinstance(raw, (list, tuple)):
        pieces = [str(part) for part in raw]
    else:
        return []
    tags: list[str] = []
    for piece in pieces:
        tag = piece.strip().lstrip("#").strip()
        if tag and re.fullmatch(r"[A-Za-z0-9_]+", tag):
            tag = "#" + tag
            if tag.lower() not in [t.lower() for t in tags]:
                tags.append(tag)
    return tags


def derive_hashtags(topic: str, cap: int) -> list[str]:
    """Hashtags from the topic itself: significant words, up to ``cap``."""
    tags: list[str] = []
    for word in re.split(r"[^A-Za-z0-9]+", topic or ""):
        # Two-letter acronyms (AI, SEO) are meaningful tags too.
        if len(word) < 3 and not (len(word) == 2 and word.isupper()):
            continue
        if word.lower() in _STOPWORDS:
            continue
        tag = "#" + word[:1].upper() + word[1:]
        if tag.lower() not in [t.lower() for t in tags]:
            tags.append(tag)
        if len(tags) >= cap:
            break
    return tags


def _fit(text: str, limit: int) -> str:
    """Trim ``text`` to ``limit`` chars, ending at a word boundary + '…'."""
    if len(text) <= limit:
        return text
    cut = text.rfind(" ", 0, limit - 1)
    if cut <= 0:
        cut = limit - 1
    return text[:cut].rstrip() + "…"


_HOOKS = {
    "professional": "Here's something worth knowing about {topic}.",
    "friendly": "Quick thought on {topic} — and it might help you too.",
    "bold": "{topic} — and most people are doing it wrong.",
    "educational": "Let's break down {topic} in plain language.",
    "funny": "{topic}… yes, we're going there.",
}


def _hook(topic: str, tone: str) -> str:
    template = _HOOKS.get(tone, _HOOKS[DEFAULT_TONE])
    return template.format(topic=topic)


def _body(topic: str, platform: str, tone: str) -> str:
    """The main post text (before link/hashtags), per platform + tone."""
    hook = _hook(topic, tone)
    if platform == "x":
        return (
            f"{hook}\n\n"
            "The short version: get the basics right, keep it simple, "
            "and measure what actually brings in enquiries."
        )
    if platform == "facebook":
        return "\n\n".join(
            [
                hook,
                "I see this come up with small businesses all the time: "
                f"everyone talks about {topic}, but very few do the simple "
                "things consistently — the things customers actually notice.",
                "What has worked best for you? Drop it in the comments — "
                "I read every one.",
            ]
        )
    # LinkedIn.
    return "\n\n".join(
        [
            hook,
            f"{topic} keeps coming up in my work with small businesses, "
            "and the pattern is always the same: the businesses that win "
            "are the ones that nail the fundamentals first — a fast "
            "website, clear messaging, and a way for customers to reach "
            "them instantly.",
            "The tools and trends change every year. The fundamentals "
            "don't. Get those right and everything else gets easier.",
            "What's the one fundamental your business nailed first — "
            "or the one you're still working on?",
        ]
    )


def build_post(
    topic: str,
    platform: str,
    tone: str = DEFAULT_TONE,
    link: str = "",
    hashtags=None,
) -> dict:
    """Build a platform-ready post from a topic.

    Returns ``{"platform", "topic", "tone", "text", "chars", "limit",
    "hashtags", "link"}``. Raises ``ValueError`` for an empty topic or
    an unknown platform. The text is built from deterministic
    templates — labelled template-built, not AI-written.
    """
    topic = (topic or "").strip()
    if not topic:
        raise ValueError("A post needs a topic.")
    key = normalise_platform(platform)
    if key is None:
        raise ValueError(
            f"Unknown platform '{platform}' — use linkedin, x or facebook."
        )
    rules = PLATFORMS[key]
    tone = (tone or DEFAULT_TONE).strip().lower()
    if tone not in VALID_TONES:
        tone = DEFAULT_TONE
    link = (link or "").strip()
    tags = parse_hashtags(hashtags)
    if not tags:
        tags = derive_hashtags(topic, rules["max_hashtags"])
    tags = tags[: rules["max_hashtags"]]

    body = _body(topic, key, tone)
    tail_parts: list[str] = []
    if link:
        tail_parts.append(link)
    if tags:
        tail_parts.append(" ".join(tags))
    tail = "\n\n".join(tail_parts)

    limit = rules["limit"]
    if tail:
        # The body must leave room for the link/hashtags (plus a blank line).
        body = _fit(body, limit - len(tail) - 2)
        text = body + "\n\n" + tail
    else:
        text = _fit(body, limit)
    return {
        "platform": key,
        "topic": topic,
        "tone": tone,
        "text": text,
        "chars": len(text),
        "limit": limit,
        "hashtags": tags,
        "link": link,
        "note": "Built from a template personalised with the topic "
        "(not AI-written). Draft only — not posted.",
    }


def _next_post_path(posts_dir: Path, when: datetime) -> Path:
    """A unique filename for a new post draft: timestamp + counter."""
    stamp = when.strftime("%Y%m%d-%H%M%S")
    for counter in range(1, 1000):
        candidate = posts_dir / f"post-draft-{stamp}-{counter:03d}.json"
        if not candidate.exists():
            return candidate
    raise OSError("too many post drafts created in one second")


def save_post_draft(
    posts_dir: Path, post: dict, when: datetime | None = None
) -> str:
    """Save a built post as a JSON draft. Returns a confirmation or error."""
    when = when or datetime.now(timezone.utc)
    posts_dir = Path(posts_dir)
    posts_dir.mkdir(parents=True, exist_ok=True)
    try:
        path = _next_post_path(posts_dir, when)
    except OSError as exc:
        return f"Error creating post draft: {exc}."
    draft = {
        "id": path.stem,
        "platform": post["platform"],
        "topic": post["topic"],
        "tone": post["tone"],
        "text": post["text"],
        "link": post.get("link", ""),
        "hashtags": post.get("hashtags", []),
        "created_at": when.isoformat(),
        "status": "draft",
        "note": "Draft only — not posted. Posting needs a human.",
    }
    payload = json.dumps(draft, indent=2, ensure_ascii=False)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(posts_dir), prefix=".post-draft-", suffix=".tmp"
    )
    try:
        with open(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        Path(tmp_name).replace(path)
    except OSError as exc:
        try:
            Path(tmp_name).unlink(missing_ok=True)
        except OSError:
            pass
        return f"Error saving post draft: {exc}."
    return (
        f"Post draft saved: {draft['id']} — {post['platform']} "
        f"({post['chars']}/{post['limit']} chars). Not posted."
    )


def list_posts(posts_dir: Path) -> str:
    """List saved post drafts, newest first. Returns a short summary."""
    posts_dir = Path(posts_dir)
    if not posts_dir.exists():
        return "No post drafts saved yet."
    drafts: list[dict] = []
    for path in posts_dir.glob("post-draft-*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if not isinstance(data, dict) or data.get("status") != "draft":
            continue
        drafts.append(data)
    if not drafts:
        return "No post drafts saved yet."
    drafts.sort(key=lambda d: str(d.get("created_at", "")), reverse=True)
    lines = [f"{len(drafts)} post draft(s):"]
    for draft in drafts:
        lines.append(
            f"- {draft.get('id', '?')} | {draft.get('platform', '?')} | "
            f"{draft.get('topic', '(no topic)')}"
        )
    return "\n".join(lines)


def draft_post(
    topic: str,
    platform: str,
    tone: str = DEFAULT_TONE,
    link: str = "",
    hashtags=None,
    posts_dir: Path | None = None,
) -> str:
    """Draft a social post from a topic and save it. Errors return text.

    Never posts anything — the draft is saved as JSON for a human to
    copy into the platform.
    """
    try:
        post = build_post(
            topic, platform, tone=tone, link=link, hashtags=hashtags
        )
    except ValueError as exc:
        return f"Error: {exc}"
    if posts_dir is None:
        posts_dir = Path.home() / ".muse-top" / "posts"
    saved = save_post_draft(posts_dir, post)
    if saved.startswith("Error:"):
        return saved
    return "\n".join(
        [
            f"{post['platform'].title()} post draft "
            f"({post['chars']}/{post['limit']} chars):",
            "",
            post["text"],
            "",
            "Built from a template personalised with the topic "
            "(not AI-written).",
            saved,
        ]
    )
