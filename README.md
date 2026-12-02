# Muse Top

A modular AI agent system, built piece by piece — one small step every day.
Think of it as a personal assistant agent: it talks to an LLM (Google Gemini),
remembers facts, and calls tools to get things done.

> Built by Nasir Naseer. Python 3.10+ standard library only — no pip installs.

## Status

Day 1 (2026-11-21): skeleton — CLI, config, agent loop, tool registry,
JSON memory, Gemini client with labelled mock fallback. See [ROADMAP.md](ROADMAP.md)
for what comes next, one piece at a time.

Day 2 (2026-11-21): `web_fetch` tool — fetch a URL, return its title +
readable text (stdlib urllib, 15s timeout, 512 KB cap, http(s) only).

Day 3 (2026-11-22): `read_file` / `write_file` tools — read and write
text files sandboxed to the agent workspace (`~/.muse-top/workspace`,
tune with `MUSE_TOP_WORKSPACE`); absolute paths, `..` escapes and
symlinks pointing outside are refused, 64 KB read cap.

Day 4 (2026-11-23): conversation history — the last 10 turns are saved
to `~/.muse-top/history.json` (tune with `MUSE_TOP_MAX_HISTORY`) and
loaded on start, so the agent remembers the conversation across
restarts; `/history` shows the recent conversation.

Day 5 (2026-11-24): email drafts — `draft_email` builds an email draft
(to/subject/body, optional cc/bcc), validates every address, and saves
it as JSON in `~/.muse-top/drafts/` (tune with `MUSE_TOP_DRAFTS_DIR`);
`list_drafts` lists saved drafts, newest first, and `/drafts` shows
them in the chat. Drafts are never sent — there is no SMTP code at
all; sending needs a human. Also fixed: `Config.from_env()` used to
point data/workspace/drafts at the current directory when the env vars
were unset (`Path("")` is truthy); now they correctly fall back to
`~/.muse-top`.

Day 6 (2026-11-25): scheduler — `schedule` schedules a task (a message
for the agent) for later (`tomorrow 14:00`, `in 30 minutes`,
`2026-11-26 14:00`); tasks live in `~/.muse-top/schedule.json` (tune
with `MUSE_TOP_SCHEDULE_PATH`); `list_tasks` lists pending tasks
(soonest first), `cancel_task` cancels one by id, and `/tasks` shows
them in the chat. `python -m muse_top run --once` runs every task whose
time has come, feeds each to the agent as a chat message, and marks it
done so it never runs twice.

Day 7 (2026-11-26): lead scoring — `score_leads` scores a leads CSV in
the workspace 0–100 with grades A–D (email quality, phone, website,
company size, industry fit, source, budget, TCPA consent), reusing the
NZ AI Lead Scorer rule logic; leads without consent are scored but
flagged DO-NOT-CONTACT and excluded from the ranked outreach list.
Each top lead gets a one-line outreach angle, clearly labelled mock
(not model output). At most 500 rows are scored per call (tune with
`MUSE_TOP_LEAD_MAX_ROWS`); the CSV is read through the same workspace
sandbox as `read_file`.

Day 8 (2026-11-27): SEO audit — `audit_seo` fetches a URL and audits
its on-page SEO (title, meta description, H1, heading order, image
alt, canonical, Open Graph/Twitter tags, JSON-LD schema, content
length, links, readability, target keyword), reusing the NZ AI SEO
Auditor rule logic, into a 0–100 score with grade A–F plus short
rule-based fixes (deterministic templates, not AI output). Fetches
use the same http(s)-only, timeout + size-cap rules as `web_fetch`
(tune with `MUSE_TOP_WEB_TIMEOUT` / `MUSE_TOP_WEB_MAX_BYTES`); live
smoke test: example.com scores 42/100 (Grade D).

Day 9 (2026-11-28): outreach drafting — `draft_outreach` drafts a
personalised outreach email for one prospect in a leads CSV (picked
by 1-based row number or email) and saves it as a draft via
`draft_email` — never sends. The mail is built from deterministic
templates personalised with the prospect's own fields (name, company,
industry, website, lead score) and follows the standing outreach
rules: no call CTA (reply to the email or WhatsApp
`wa.me/923339845505`), the experience line (15+ years, 50+ websites,
30 built/launched in the last 12 months), the prospect's problem and
how web + local SEO + AI automation solve it, no prices. Three
subject-line options are offered; the first is used for the draft.
TCPA consent gate: a no-consent prospect is DO-NOT-CONTACT and no
draft is built. Sender name / WhatsApp are configurable
(`MUSE_TOP_SENDER_NAME` / `MUSE_TOP_WHATSAPP`); live smoke test:
Acme Dental 100/100 (A) and Joe Plumbing 60/100 (B) drafted, the
no-consent row refused.

Day 10 (2026-11-29): social drafting — `draft_post` drafts a
LinkedIn, X or Facebook post from a topic and saves it as a JSON draft
in `~/.muse-top/posts/` (tune with `MUSE_TOP_POSTS_DIR`) — never posts;
`list_posts` lists saved post drafts, newest first, and `/posts` shows
them in the chat. Platform rules reused from the NZ AI Social
Scheduler: X <= 280 chars (2 hashtags), LinkedIn <= 3000 (5),
Facebook <= 2000 (3); "twitter" is accepted as an alias for X. The
text is built from deterministic templates personalised with the topic
(5 tones: professional, friendly, bold, educational, funny), with an
optional link and hashtags — supplied or derived from the topic words
(including 2-letter acronyms like AI/SEO) — and a long X post is
trimmed at a word boundary so it always fits. Live smoke test:
LinkedIn draft 643/3000 chars and X draft 195/280 chars saved and
listed, unknown platform refused with no file created.

Day 11 (2026-11-30): daily briefing — `daily_briefing` summarises
the day in one place: overdue tasks, tasks due later today, tasks
already done today, the next few coming up, remembered facts, the
last few things said in the conversation, and how many email/social
drafts are waiting for a human to review. It is read-only — it never
runs a task, sends anything, or changes a file. Available as the
`daily_briefing` tool, the `/briefing` chat command, and
`python -m muse_top briefing`. Live smoke test: 1 overdue, 1 due
today, 1 coming up, 2 facts, 1 recent message, 1 email + 1 post
draft all shown correctly.

Day 12 (2026-12-01): approval gate — tools that change persistent
state (`remember_fact`, `write_file`, `schedule`, `cancel_task`) are
marked "needs approval" and the registry asks an approver before
running one; with no approver the call is denied and the tool never
runs. In the chat the agent asks on the console (`y` to allow, anything
else denies, Ctrl-D denies); `python -m muse_top --yes` (or
`MUSE_TOP_AUTO_APPROVE=1`) auto-approves, for scripted runs like
`run --once`. A failing approver denies too — a broken approver never
lets a gated tool through. Draft tools (`draft_email`,
`draft_outreach`, `draft_post`) stay ungated on purpose: they only
create reviewable drafts and never send or post. Gated tools are
marked "(needs approval)" in `/tools` and in the prompt the LLM sees.
Live smoke test: gated `write_file` blocked with no approver (no file
created), ran with the auto-approver, and was denied by a console
`n` answer.

Day 13 (2026-12-02): tool-call logging — every tool call the
registry runs is appended as one JSON object per line to
`~/.muse-top/calls.log` (tune with `MUSE_TOP_CALLS_LOG_PATH`):
timestamp, tool name, arguments, outcome (`ok` / `error` /
`denied` / `unknown_tool`), truncated result, and duration in ms.
Denied, unknown and errored calls are logged too, so the log shows
what the agent tried, not just what succeeded. Logging never raises
and never breaks a tool call; long argument values and results are
truncated, and the log rotates at 1 MiB keeping one `calls.log.1`
backup. `CallLog.recent(n)` reads the last n entries back. Live
smoke test: 5 calls logged — `get_current_time` ok,
`remember_fact` ok, unknown tool, `recall_fact` ok, gated
`write_file` denied with no approver.

## Quick start

```bash
# 1. Get a free Gemini API key: https://aistudio.google.com/apikey
export NZ_GEMINI_API_KEY="your-key-here"

# 2. Run the agent
python -m muse_top
```

Without a key the agent still runs in clearly labelled **mock mode** — it
answers from local rules and tools, and every mock reply says so.

## How it works

```
you ──▶ CLI (muse_top/cli.py) ──▶ Agent (muse_top/agent.py)
                                          │  builds a prompt from memory + tools
                                          ▼
                                   LLM (muse_top/llm.py) ── Gemini API
                                          │  may answer: CALL tool_name {"arg": ...}
                                          ▼
                                   Tool registry (muse_top/tools.py)
                                          │  executes the tool, result goes back
                                          ▼
                                   final answer to you
```

- **Memory** (`muse_top/memory.py`): facts saved as JSON in `~/.muse-top/memory.json`.
  The agent can remember things (`remember_fact`) and recall them later.
- **History** (`muse_top/history.py`): the last 10 turns saved as JSON in
  `~/.muse-top/history.json` (tune with `MUSE_TOP_MAX_HISTORY`), loaded
  on start and included in every prompt; corrupt files start empty.
- **Tools** (`muse_top/tools.py`): a registry. Each tool has a name,
  description and a Python function. New tools are one `@registry.tool(...)`
  away — see the built-ins (`get_current_time`, `remember_fact`, `recall_fact`).
- **Approval gate** (`muse_top/approval.py`): tools that change
  persistent state (`remember_fact`, `write_file`, `schedule`,
  `cancel_task`) are marked `needs_approval` and only run when an
  approver says yes. In the chat the agent asks on the console;
  `--yes` (or `MUSE_TOP_AUTO_APPROVE=1`) auto-approves for scripted
  runs. With no approver a gated tool is denied and never runs; a
  failing approver denies too. Draft tools stay ungated — they only
  create reviewable drafts and never send or post.
- **Tool-call log** (`muse_top/call_log.py`): every tool call the
  registry runs is appended as one JSON object per line to
  `~/.muse-top/calls.log` (tune with `MUSE_TOP_CALLS_LOG_PATH`) —
  timestamp, tool, arguments, outcome (`ok` / `error` / `denied` /
  `unknown_tool`), truncated result, duration in ms. Logging never
  raises and never breaks a tool call; the log rotates at 1 MiB
  keeping one `calls.log.1` backup; `CallLog.recent(n)` reads the
  last n entries back.
- **Web fetch** (`muse_top/web.py`): `web_fetch` downloads a page and
  returns its title + readable text — http(s) only, 15s timeout, 512 KB
  cap (tune with `MUSE_TOP_WEB_TIMEOUT` / `MUSE_TOP_WEB_MAX_BYTES`).
- **File tools** (`muse_top/files.py`): `read_file` / `write_file` work
  only inside the workspace folder (`~/.muse-top/workspace`, tune with
  `MUSE_TOP_WORKSPACE`); absolute paths, `..` escapes and symlinks
  pointing outside are refused, reads cap at 64 KB
  (`MUSE_TOP_FILE_MAX_BYTES`).
- **Email drafts** (`muse_top/email_draft.py`): `draft_email` builds a
  draft (to/subject/body, optional cc/bcc), validates every address,
  and saves it as JSON in `~/.muse-top/drafts/` (tune with
  `MUSE_TOP_DRAFTS_DIR`); `list_drafts` lists them newest first.
  Drafts are never sent — there is no SMTP code anywhere; sending
  needs a human's approval.
- **Scheduler** (`muse_top/schedule.py`): `schedule` schedules a task
  (a message for the agent) for later — `tomorrow 14:00`,
  `in 30 minutes`, `2026-11-26 14:00` — stored in
  `~/.muse-top/schedule.json` (tune with `MUSE_TOP_SCHEDULE_PATH`);
  `list_tasks` lists pending tasks soonest first, `cancel_task`
  cancels one by id. `python -m muse_top run --once` executes every
  due task (each runs as a chat message) and marks it done so it never
  runs twice; a corrupt schedule file starts empty.
- **Lead scoring** (`muse_top/leads.py`): `score_leads` scores a leads
  CSV in the workspace 0–100 with grades A–D — email quality, phone,
  website, company size, industry fit, source, budget, TCPA consent —
  reusing the NZ AI Lead Scorer rule logic; leads without consent are
  scored but flagged DO-NOT-CONTACT and excluded from the ranked list.
  Each top lead gets a one-line outreach angle, clearly labelled mock.
  At most 500 rows per call (tune with `MUSE_TOP_LEAD_MAX_ROWS`); the
  CSV is read through the same workspace sandbox as `read_file`.
- **SEO audit** (`muse_top/seo.py`): `audit_seo` fetches a URL and
  audits its on-page SEO — title, meta description, H1, heading
  order, image alt, canonical, Open Graph/Twitter tags, JSON-LD
  schema, content length, links, readability, target keyword —
  reusing the NZ AI SEO Auditor rule logic, into a 0–100 score with
  grade A–F plus rule-based fixes (deterministic, not AI output).
  Fetches use the same http(s)-only, timeout + size-cap rules as
  `web_fetch` (`MUSE_TOP_WEB_TIMEOUT` / `MUSE_TOP_WEB_MAX_BYTES`).
- **Outreach drafting** (`muse_top/outreach.py`): `draft_outreach`
  drafts a personalised outreach email for one prospect in a leads
  CSV (by 1-based row number or email) and saves it as a draft —
  never sends. Built from deterministic templates personalised with
  the prospect's own fields, following the standing outreach rules:
  no call CTA (reply or WhatsApp), the experience line (15+ years,
  50+ websites, 30 built/launched in 12 months), the prospect's
  problem and how web + local SEO + AI automation solve it, no
  prices; three subject options, first one used. TCPA consent gate:
  no-consent prospects are DO-NOT-CONTACT — no draft is built.
  Sender name / WhatsApp via `MUSE_TOP_SENDER_NAME` /
  `MUSE_TOP_WHATSAPP`.
- **Social drafting** (`muse_top/social.py`): `draft_post` drafts a
  LinkedIn, X or Facebook post from a topic and saves it as a JSON
  draft in `~/.muse-top/posts/` (tune with `MUSE_TOP_POSTS_DIR`);
  `list_posts` lists them newest first. Never posts — there is no
  posting code anywhere; a draft stays a draft until a human posts it
  by hand. Platform rules (X 280 / LinkedIn 3000 / Facebook 2000
  chars, hashtag caps 2/5/3) reused from the NZ AI Social Scheduler;
  text is template-built from the topic, tone and optional link /
  hashtags, labelled not-AI-written.
- **Daily briefing** (`muse_top/briefing.py`): `daily_briefing`
  summarises the day — overdue tasks, tasks due later today, tasks
  already done today, the next few coming up, remembered facts, the
  last few user messages, and how many email/social drafts are
  waiting for review. Read-only: it never runs a task, sends
  anything, or changes a file. `python -m muse_top briefing` or
  `/briefing` in the chat; the agent can also call it as a tool.
- **Config** (`muse_top/config.py`): everything from environment variables.
  Never put an API key in code.

## Commands (inside the chat)

| Command   | What it does              |
|-----------|---------------------------|
| `/help`   | show commands             |
| `/tools`  | list registered tools     |
| `/memory` | list remembered facts     |
| `/history`| show recent conversation  |
| `/drafts` | list saved email drafts   |
| `/posts`  | list saved social post drafts |
| `/tasks`  | list scheduled tasks      |
| `/briefing`| show today's daily briefing |
| `/exit`   | quit                      |

## Tests

```bash
python -m unittest discover -s tests -v
```

## Roadmap

See [ROADMAP.md](ROADMAP.md) — one item per day, in order.
