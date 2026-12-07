# Setup: Gmail API access, read-only (one-time)

The pipeline reads the LinkedIn alert emails with the Gmail API and the **read-only** scope
`gmail.readonly`. It cannot send, change or delete emails. You create your own small "app" in Google Cloud.
It's free and only you use it.

## 1. Create a project and enable the Gmail API

1. Open <https://console.cloud.google.com/> and log in with the Google account that receives your LinkedIn job-alert emails.
2. Use the project picker at the top → **New project** → name it e.g. `Bewerbungen Bot` → **Create**, then select it.
3. **APIs & Services → Library** → search for **Gmail API** → **Enable**.

## 2. OAuth consent screen (Google Auth Platform)

1. **APIs & Services → OAuth consent screen** (or *Google Auth Platform*) → **Get started**.
2. App name `Bewerbungen Bot`, support email = your Gmail → Next.
3. Audience: **External** → Next. Contact email = your Gmail → Next → accept → **Create**.
   **Branding page:** fill in only app name and the two email addresses. Leave **logo, homepage, privacy policy,
   terms of service and authorised domains empty**. Uploading a logo forces a Google review, and a desktop app
   (login via `localhost`) needs no domain.
4. **Audience → Test users → Add users**: add your Gmail address.
5. **Audience → Publish app → In production.**
   Why: in *Testing* mode, Google expires the login every 7 days and you would have to re-authorise weekly.
   The app stays unverified; that only means you'll see a warning screen once (step 4 below). If Google says the
   app *needs verification*, you can still publish: unverified apps work for up to 100 users. If publishing is
   blocked entirely, stay in *Testing*. It still works, but `gmail-auth` must be repeated every 7 days.

## 3. Create the OAuth client

1. **Clients** (or *Credentials → Create credentials → OAuth client ID*).
2. Application type: **Desktop app**, name e.g. `bewerbungen-bot` → **Create**.
3. **Download JSON**.
4. Save the file as

   ```
   C:\Users\<you>\AppData\Local\BewerbungenBot\gmail_client_secret.json
   ```

   (The folder already exists; it also holds the bot Chrome profile.) **Do not put this file in the project folder.**

## 4. Authorise once

Tell Claude it's done, or run it yourself from WSL:

```bash
scripts/uv.sh run gmail-auth
```

Your default browser opens Google's consent page:
- "Google hasn't verified this app" → **Advanced → Go to Bewerbungen Bot (unsafe)**. It's your own app.
- Allow **"Read your email messages and settings"** (the read-only scope).

The token is saved to `C:\Users\<you>\AppData\Local\BewerbungenBot\gmail_token.json`, outside the repo. Later runs
refresh it automatically.

## Revoking access

<https://myaccount.google.com/permissions> → *Bewerbungen Bot* → **Remove access**. Also delete `gmail_token.json`.
