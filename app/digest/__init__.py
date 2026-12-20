"""Fundamentals digest: what is new for the companies someone follows, sent as a summary by e-mail, Slack, Discord or
Telegram, daily, twice daily or weekly. No AI: every line is a row of a source table, chosen by fixed rules.

    python -m app.digest run [--max-minutes 10]     # worker job: confirmation mails, due digests, clean-up
    python -m app.digest preview <subscription id> [--format text|html|slack|discord|telegram]

What a digest holds (app/digest/content.py), each only what is new since the last digest sent to that subscription:
new filings and reports, restatements (a later report changes figures of an earlier one; amended reports), insider
transactions (open-market purchases and sales), holding changes (voting-rights notifications, 13D/13G, 13F quarters,
new N-PORT fund reports), guidance changes (raised, lowered, new), regulation items that apply to a followed company,
consensus revisions, important news stories (app.news_scoring importance) and price moves without news
(app.price_moves silent divergences).

Rules borrowed as ideas from alerting products, implemented here on our own: one digest per slot of the cadence
(cooldown: never two within 20 h daily, 10 h twice daily, 6 days weekly), each event once per subscription
(digest_sent_events, also across sections), a size limit under the 102 KB at which Gmail clips a message (90 KB by
default, fewer items rather than a cut message), a signed unsubscribe link in every message (List-Unsubscribe with
one-click POST in e-mail) and double opt-in for e-mail (nothing but the confirmation mail is sent before the click).

Settings (environment): DIGEST_SECRET (signs links; falls back to API_KEY_PEPPER / ADMIN_TOKEN), DIGEST_API_URL (public
API address for the links in messages), OPENCOMPANYFACTS_WEB (web app address), DIGEST_SMTP_HOST / _PORT / _USER /
_PASSWORD / _FROM / _TLS (e-mail; off while DIGEST_SMTP_HOST is unset), DIGEST_TELEGRAM_BOT_TOKEN (Telegram; off while
unset), DIGEST_ANY_WEBHOOK_HOST=1 (allow Slack-compatible webhooks outside hooks.slack.com / discord.com, e.g. a
self-hosted Mattermost), DIGEST_MAX_BYTES (size limit of one message, default 90000).
"""
