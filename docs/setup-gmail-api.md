# Gmail API setup (read-only, once)

`collect-alerts` reads the LinkedIn job-alert emails through the Gmail API with the scope
`https://www.googleapis.com/auth/gmail.readonly`. It never sends, changes or deletes mail.

1. Open https://console.cloud.google.com/, create a project (e.g. `bewerbungen-bot`).
2. *APIs & Services → Library*: enable the **Gmail API**.
3. *APIs & Services → OAuth consent screen*: user type **External**, app name of your choice, add your Gmail address
   as a **test user**. (In "Testing" mode the token expires after 7 days; then run `gmail-auth` again, or publish the
   app for your own use.)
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
