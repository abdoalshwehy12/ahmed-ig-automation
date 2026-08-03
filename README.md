# IG Comment → DM Automation

Automatically replies to Instagram comments that contain a tracked keyword, and
sends the commenter a DM — the same pattern used for CTA-keyword lead
segmentation, fully automated instead of manual.

Multiple campaigns can reuse the same keyword across different posts; matching
is always scoped to a specific `(post_id, keyword)` pair.

---

## 1. Instagram / Facebook API Setup (do this first)

This is the part people usually get stuck on. Follow it in order.

### Step 1 — Convert your Instagram account to Business or Creator
Graph API access requires this.
1. Open the Instagram app → Profile → ☰ menu → **Settings and privacy** → **Account type and tools**.
2. Choose **Switch to professional account** → pick **Business** (recommended for this use case) or **Creator**.
3. Link it to a Facebook Page when prompted (create one if you don't have one — it can be unpublished/private).

### Step 2 — Create a Facebook Developer App
1. Go to [developers.facebook.com](https://developers.facebook.com) → **My Apps** → **Create App**.
2. Choose the **Business** app type.
3. Name it (e.g. "Ahmed Elshewihy IG Automation") and create it.

### Step 3 — Add the Instagram Graph API product
1. In your new app's dashboard, find **Add Product** → add **Instagram Graph API**.
2. Also add the **Webhooks** product (needed for Step 5).
3. Under **App Settings → Basic**, copy the **App Secret** — you'll need it for `FACEBOOK_APP_SECRET` in `.env`.

### Step 4 — Add permissions
Under **App Review → Permissions and Features**, request/add:
- `instagram_manage_comments`
- `instagram_manage_messages`
- `instagram_basic`
- `pages_show_list` and `pages_read_engagement` (needed to resolve your Page ↔ IG Business Account link)

While your app is in **Development Mode**, these work automatically for accounts added as testers/admins on the app (i.e. you). To use it for other people's accounts later, you'll need to submit for **App Review** with a screencast showing the use case.

### Step 5 — Generate a long-lived User Access Token
1. Go to **Graph API Explorer** ([developers.facebook.com/tools/explorer](https://developers.facebook.com/tools/explorer)).
2. Select your app, click **Generate Access Token**, and grant the permissions from Step 4 when prompted.
3. This gives you a **short-lived token (~1 hour)**. Exchange it for a long-lived one (~60 days):
   ```
   GET https://graph.facebook.com/v21.0/oauth/access_token
     ?grant_type=fb_exchange_token
     &client_id={app-id}
     &client_secret={app-secret}
     &fb_exchange_token={short-lived-token}
   ```
4. Paste the resulting token into the dashboard at **Settings** (or into `.env` as `INSTAGRAM_ACCESS_TOKEN` for local dev).

**Refreshing before it expires (every ~60 days):** call the same
`fb_exchange_token` endpoint again using the *current* long-lived token as
`fb_exchange_token` — Meta will return a fresh 60-day token as long as the
current one hasn't expired yet. There's no fully automated refresh in this
project (Meta doesn't support silent refresh past expiry); set a calendar
reminder for day 50 and repeat this step, or promote to a System User token
on a Meta Business Account if you want longer-lived credentials.

### Step 6 — Configure the Webhook
1. In your app dashboard → **Webhooks** → **Instagram** → **Subscribe to this object**.
2. Callback URL: `https://YOUR_DEPLOYED_DOMAIN/webhook/instagram`
3. Verify Token: any string you choose — put the same value in `.env` as `WEBHOOK_VERIFY_TOKEN`.
4. Subscribe to the **`comments`** field.
5. Click **Verify and Save** — this app's `GET /webhook/instagram` endpoint handles the verification handshake automatically.

> Note: the webhook URL must be publicly reachable over HTTPS. Deploy first (Section 4), then come back and set the callback URL.

### Step 7 — Find a Post ID (via Graph API Explorer)
1. In Graph API Explorer, with your token selected, run:
   ```
   GET /me/media
   ```
   (or `GET /{ig-business-account-id}/media` if using a Page-scoped token)
2. This returns a list of your recent posts with their `id` field — that's the Post ID to paste into a Campaign in the dashboard.

---

## 2. ⚠️ Important Limitation — DM Sending

Instagram's Graph API only allows a business to DM a user if **one of these** is true:
- The user has messaged your business account within the last **24 hours** ("standard messaging window"), or
- Your app has been approved for **Instagram Messaging – Human Agent** / **Advanced Access** on `instagram_manage_messages` after App Review.

**In practice for this tool:** a first-time commenter who has never DM'd the
account will likely NOT receive the automated DM until your app passes App
Review, because commenting alone does not open the 24-hour window in all
cases (Meta's comment-to-DM entry point requires the `ig_comment` referral
tag, which this API layer sends automatically — but delivery still depends
on your app's approval status).

**To apply for approval:** Developer App → App Review → Permissions and
Features → `instagram_manage_messages` → **Request Advanced Access**. You'll
need to submit a short screen recording showing: a user commenting the
keyword → your app replying → your app DMing them. Approval typically takes
a few business days.

Until approved, comment replies (public) work reliably; DMs may silently
fail for users outside the messaging window — check the logs (`send_dm`
logs every Graph API response).

---

## 3. Project Structure

```
/
├── main.py              # FastAPI app entry point
├── instagram.py         # Instagram Graph API client (reply, DM, post fetch)
├── models.py             # SQLAlchemy models (Config, Campaign, ProcessedComment)
├── database.py           # DB session setup
├── routes/
│   ├── webhook.py         # Webhook verification + comment event handling
│   ├── dashboard.py       # Dashboard HTML routes
│   └── api.py             # REST API for campaigns/config
├── static/                # CSS + JS
├── templates/             # Jinja2 HTML templates
├── .env.example
├── Dockerfile
├── railway.toml
├── render.yaml
├── requirements.txt
└── README.md
```

---

## 4. Running Locally

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env            # then fill in FACEBOOK_APP_SECRET and WEBHOOK_VERIFY_TOKEN

uvicorn main:app --reload
```

Open `http://localhost:8000/dashboard` → go to **Settings** → paste your
Instagram credentials (from Step 5 above) → go to **Campaigns** → create your
first campaign.

For the webhook to actually receive events locally, expose your local server
with a tunnel (e.g. `ngrok http 8000`) and use the `ngrok` HTTPS URL as the
callback in Step 6.

---

## 5. Deployment

### Docker (any host)
```bash
docker build -t ig-automation .
docker run -p 8000:8000 --env-file .env ig-automation
```

### Railway
1. Push this repo to GitHub, then **New Project → Deploy from GitHub** on [railway.app](https://railway.app).
2. Railway auto-detects `railway.toml` and builds via the Dockerfile.
3. Add the four env vars from `.env.example` under **Variables**.
4. Once deployed, copy the public URL and use it as your webhook callback (Step 6).

### Render
1. Push to GitHub, then **New → Blueprint** on [render.com](https://render.com), pointing at this repo (`render.yaml` is auto-detected).
2. Fill in the env vars when prompted.
3. Use the resulting `onrender.com` URL as your webhook callback.

---

## 6. How It Works (data flow)

1. Someone comments a tracked keyword on a tracked post.
2. Meta sends a `POST /webhook/instagram` event.
3. The app validates the `X-Hub-Signature-256` header against `FACEBOOK_APP_SECRET`.
4. It checks `ProcessedComment` for the comment ID — if already handled, it stops (dedup).
5. It looks up active `Campaign`s for that `post_id`, and checks whether any
   tracked keyword appears in the comment text (case-insensitive, partial match).
6. On a match, it picks **one random variant** from the campaign's reply list
   and DM list, calls the Graph API to post the reply and send the DM, then
   records the comment as processed.
7. All Graph API calls retry on rate-limit errors (exponential backoff, 4 attempts).

---

## 7. Constraints followed

- Only the official Instagram Graph API is used — no Selenium, no
  unofficial libraries like `instagrapi`.
- `/health` returns `{"status": "ok"}` for platform health checks.
- Webhook signature validation runs on every incoming request.
- Credentials are never exposed to the frontend (masked in the Settings API response).
