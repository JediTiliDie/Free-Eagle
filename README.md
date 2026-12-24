# Free Eagle

A zero-cost personal giveaway discovery bot. It runs every six hours using GitHub Actions and sends new screened listings to a Discord webhook.

## What it screens for

- U.S. eligibility language
- Explicit no-purchase/free-entry language
- A future closing date
- No obvious purchase-required wording or prize-claim fees
- Duplicate URLs are stored in SQLite

**Important:** Automated text screening is not a legal or factual guarantee. Review the official rules yourself before entering. A promotion can change or close after the scan. The bot deliberately rejects listings when it cannot find clear evidence; this reduces false positives but will miss some legitimate giveaways.

## Free setup

1. Create a Discord channel for giveaway alerts.
2. In Discord, open **Edit Channel → Integrations → Webhooks → New Webhook**. Copy its URL. Keep it private.
3. Create a GitHub account if you do not already have one.
4. Create a **public** GitHub repository named `free-eagle`.
5. Upload the contents of this project, preserving `.github/workflows/scan.yml`.
6. In the repository, open **Settings → Secrets and variables → Actions → New repository secret**.
   - Name: `DISCORD_WEBHOOK_URL`
   - Value: the Discord webhook URL
7. Open **Actions**, enable workflows, and run **Free Eagle** once with **Run workflow**.
8. Confirm a Discord message arrives. The workflow will then run every six hours.

## Why the repository is public

GitHub-hosted standard runners are free for public repositories. Do not put the Discord webhook, passwords, API keys, or personal data in source files. Only the webhook belongs in GitHub Secrets.

## Important implementation notes

- GitHub scheduled workflows run in UTC and can start a little later during busy periods.
- The SQLite history is committed to the repository to prevent repeat alerts.
- Reddit public RSS feeds can change, throttle, or become unavailable. This version does not bypass login, blocks, rate limits, or access controls.
- Google News RSS provides discovery, not a guarantee that the publisher is the contest sponsor. The bot inspects the linked page and requires rule-language evidence.
- The date parser intentionally accepts only recognizable dates in common formats. Some valid promotions will be missed and some unusual rule formats may need parser improvements.
- For best reliability, prioritize the official sponsor rules page when entering.

## Local test

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
export DISCORD_WEBHOOK_URL="YOUR_PRIVATE_WEBHOOK_URL"
python main.py
```

## Cost

The software, public-repository Actions execution, SQLite, and Discord webhook are designed to cost $0. GitHub may change its terms or limits; check its current billing documentation. Do not enable paid runners or paid third-party APIs.
