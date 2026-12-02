# Muse Top — Roadmap

One item per day, in order. Small, focused, working. Mark each done with its date.

## Milestone 1 — Core (done: skeleton)
- [x] 2026-11-21 — Day 1: skeleton — CLI, config, agent loop, tool registry, JSON memory, Gemini client with labelled mock fallback, tests.
- [x] 2026-11-21 — Day 2: `web_fetch` tool — fetch a URL, return title + text (stdlib urllib, timeout + size cap).
- [x] 2026-11-22 — Day 3: `read_file` / `write_file` tools — sandboxed to a workspace folder.
- [x] 2026-11-23 — Day 4: conversation history in memory — last N turns saved, loaded on start.
- [x] 2026-11-24 — Day 5: `draft_email` draft tool — builds an email draft (to/subject/body, cc/bcc), validates addresses, saves JSON to `~/.muse-top/drafts/`; never sends (no SMTP code at all) — sending needs a human. Also `list_drafts` tool + `/drafts` CLI command. Bonus fix: `Config.from_env()` `Path("")`-is-truthy bug — unset env vars silently pointed data/workspace/drafts at the current directory instead of `~/.muse-top`.
- [x] 2026-11-25 — Day 6: scheduler — `schedule` tool + a `muse-top run --once` mode that executes due tasks.
- [x] 2026-11-26 — Day 7: lead tools — `score_leads` tool scores a leads CSV in the workspace 0-100 (grades A-D, TCPA consent flag; no-consent leads are DO-NOT-CONTACT and excluded from the ranked list), reusing the NZ AI Lead Scorer rule logic, with a labelled mock outreach angle per top lead.

## Milestone 2 — Real assistant jobs
- [x] 2026-11-27 — Day 8: SEO tools — `audit_seo` tool audits a URL's on-page SEO (title, meta, H1, headings, alt, canonical, OG/Twitter, JSON-LD, content, links, readability, keyword) into a 0-100 score + grade A-F with rule-based fixes, reusing the NZ AI SEO Auditor logic.
- [x] 2026-11-28 — Day 9: Outreach tools — `draft_outreach` tool drafts a personalised outreach email from a prospect row in a leads CSV (by row number or email), 3 subject options, saved as a draft via `draft_email` — never sends. Follows the standing outreach rules (no call CTA — reply or WhatsApp wa.me/923339845505; experience line 15+ yrs / 50+ sites / 30 in last 12 months; problem + web/local SEO/AI solution; no prices) and the TCPA consent gate (no-consent = DO-NOT-CONTACT, no draft).
- [x] 2026-11-29 — Day 10: Social tools — `draft_post` tool drafts a LinkedIn/X/Facebook post from a topic (platform limits enforced: X 280 / LinkedIn 3000 / Facebook 2000 chars, hashtag caps 2/5/3, reusing the NZ AI Social Scheduler rules) and saves it as a JSON draft in `~/.muse-top/posts/` — never posts. `list_posts` lists saved post drafts, `/posts` in the CLI. Template-built, labelled not-AI-written.
- [x] 2026-11-30 — Day 11: Daily briefing — `daily_briefing` tool + `python -m muse_top briefing` + `/briefing` CLI command summarises overdue/due-today/done-today tasks, coming-up tasks, remembered facts, recent conversation and drafts waiting for review. Read-only — runs nothing, sends nothing.

## Milestone 3 — Hardening
- [x] 2026-12-01 — Day 12: Approval gate — tools marked "needs approval" ask before running.
- [x] 2026-12-02 — Day 13: Tool-call logging — every tool call logged to `~/.muse-top/calls.log` (new `muse_top/call_log.py`: one JSON object per line — timestamp, tool, args, outcome ok/error/denied/unknown_tool, truncated result, duration_ms; registry logs every path incl. denied/unknown/error; logging never raises; 1 MiB rotation keeps one `calls.log.1` backup; `Config.calls_log_path` via `MUSE_TOP_CALLS_LOG_PATH`; `CallLog.recent(n)` reads the last n entries).
- [ ] Config file support (`~/.muse-top/config.json`) alongside env vars.
- [ ] Packaging: `pip install -e .` via pyproject.toml.
