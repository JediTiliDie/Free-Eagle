# Free Eagle v4 — Hourly

Free U.S. giveaway/sweepstakes discovery bot. Uses public RSS discovery sources, inspects public promotion pages and same-domain official-rules links, and sends new qualifying results to Discord.

## Strict active-only filtering

A listing is sent only if the scanner finds all of the following on the listing page or linked official rules page:
- explicit no-purchase/free-entry wording;
- explicit United States eligibility wording;
- a recognizable closing date that is today or in the future.

Past-dated listings are excluded. Listings with no recognized closing date or insufficient eligibility/free-entry evidence are also excluded rather than sent as active. This is deliberately conservative and can miss valid promotions whose rules use unusual wording or are not publicly readable.

## Installation

1. Upload the project contents to your GitHub repository, preserving `.github/workflows/scan.yml`.
2. Add repository secret `DISCORD_WEBHOOK_URL` with your private Discord webhook URL.
3. Optional: add repository variable `EXTRA_FEEDS_JSON` containing a JSON array of public RSS/Atom feed URLs, e.g. `["https://example.org/promotions.rss"]`.
4. Enable GitHub Actions and manually run the **Free Eagle** workflow once.
5. Scheduled runs occur hourly at minute 0 UTC. GitHub may delay scheduled workflows during high load.

## Files

- `main.py`: discovery, verification, expiration filtering, duplicate tracking, Discord notifications.
- `.github/workflows/scan.yml`: hourly scheduler and GitHub Actions runner.
- `requirements.txt`: Python dependencies.
- `.gitignore`: local development exclusions.

## Sources and limits

Discovery uses Google News RSS searches and Reddit public RSS feeds. You can add public company/promotions RSS feeds using `EXTRA_FEEDS_JSON`. The bot does not have a paid search API or a universal index of every company website. It does not bypass login walls, CAPTCHAs, robots restrictions, rate limits, or blocked pages. Some sites render content with JavaScript, which this lightweight scanner does not execute.

Automated checks cannot guarantee that a giveaway is genuine or that rules have not changed after a scan. Always open the official sponsor rules before entering. The project is designed to use free/open-source packages, GitHub Actions, SQLite, RSS feeds, and a Discord webhook; check current GitHub plan limits and terms.
