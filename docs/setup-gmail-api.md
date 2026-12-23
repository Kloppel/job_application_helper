# Gmail API setup (read-only, once)

`collect-alerts` reads the LinkedIn job-alert emails through the Gmail API with the scope
`https://www.googleapis.com/auth/gmail.readonly`. It never sends, changes or deletes mail.

1. Open https://console.cloud.google.com/, create a project (e.g. `bewerbungen-bot`).
2. *APIs & Services → Library*: enable the **Gmail API**.
3. *APIs & Services → OAuth consent screen*: user type **External**, app name of your choice, add your Gmail address
   as a **test user**. The app stays in **"Testing"** (owner decision, 2026-12-23): the refresh token then expires 7
   days after `gmail-auth`, so run `uv run gmail-auth` again every 7 days. `gmail-check`, the first stage of every
   run, warns from day 6 ("Gmail-Login läuft bald ab" in the notification) and reports an expired token as
   `needs_owner` ("Gmail-Login nötig"). "In production" would stop the expiry (one "unverified app" warning), but is
   not used.
4. *APIs & Services → Credentials → Create credentials → OAuth client ID*: application type **Desktop app**.
   Download the JSON.
5. Save it at the path of `[gmail] client_secret` in `config/settings.toml`, by default:

   ```bash
   mkdir -p ~/Library/Application\ Support/BewerbungenBot
   mv ~/Downloads/client_secret_*.json ~/Library/Application\ Support/BewerbungenBot/gmail_client_secret.json
   ```
6. Run `uv run gmail-auth`. A browser window opens; log in with the Gmail account that receives the alerts and allow
   read access. The token is stored at `[gmail] token`
   (`~/Library/Application Support/BewerbungenBot/gmail_token.json`), outside the repository.

Both files are credentials: never copy them into the repository, never print or log them.
