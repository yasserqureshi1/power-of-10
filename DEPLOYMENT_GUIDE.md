# Swansea Harriers Rankings - Deployment & Access Guide

## 🚀 Deployment on Render

### 1. Create Render Account
1. Go to https://render.com
2. Sign up with GitHub
3. Authorize Render to access your `SwanseaHarrierPO10` repository

### 2. Create PostgreSQL Database
1. Dashboard → New → PostgreSQL
2. Name: `swansea-harriers-db`
3. Plan: Free tier (for testing)
4. Click "Create Database"
5. **Copy the Internal Database URL** (starts with `postgresql://...`)

### 3. Create Web Service
1. Dashboard → New → Web Service
2. Connect repository: `SwanseaHarrierPO10`
3. Settings:
   - **Name**: `swansea-harriers-rankings`
   - **Region**: Choose closest to UK
   - **Branch**: `Initial-architechture`
   - **Root Directory**: `swansea_harriers_project`
   - **Runtime**: Python 3
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `gunicorn run:app`

### 4. Environment Variables
Add these in the "Environment" tab:

```bash
DATABASE_URL=<paste your PostgreSQL Internal URL from step 2>
ACCESS_TOKEN=<generate a strong random token>
ADMIN_TOKEN=<generate a different strong random token>
ACTIVE_YEARS=5
RECENT_MONTHS=24
```

**Generate tokens:**
```powershell
# On your local machine
[guid]::NewGuid().ToString()  # Run twice for 2 different tokens
```

### 5. Deploy
- Click "Create Web Service"
- Render will build and deploy (takes 5-10 minutes)
- Your app will be at: `https://swansea-harriers-rankings.onrender.com`

---

## 🔐 Access Control

### Token Types

**ACCESS_TOKEN** (give to users):
- Allows viewing the rankings dashboard
- Users enter this on the landing page
- Or you can share URL: `https://your-app.onrender.com/rankings?token=YOUR_ACCESS_TOKEN`

**ADMIN_TOKEN** (keep secret):
- Only for you!
- Used to manually trigger data refresh
- Call: `POST https://your-app.onrender.com/admin/refresh?token=YOUR_ADMIN_TOKEN`

### How Users Access

**Option 1: Landing Page (Recommended)**
1. User visits: `https://your-app.onrender.com`
2. Sees preview screenshot and features
3. Enters ACCESS_TOKEN
4. Clicks "Access Dashboard"
5. Token stored in session, they see rankings

**Option 2: Direct Link**
Share this with trusted users:
```
https://your-app.onrender.com/rankings?token=YOUR_ACCESS_TOKEN
```

### Request Form
The landing page has a "Request Access" button that emails you:
- Update email in `templates/landing.html` line 147
- Change `clubsecretary@swanseaharriers.org.uk` to your email

---

## 🔄 Update Workflow

### Automatic Updates (Recommended)
**Data updates automatically every Tuesday at 2 AM UK time**
- Configured in `render.yaml`
- Scrapes Power of 10
- No manual action needed

### Manual Updates

**Trigger scraper from anywhere:**
```powershell
curl -X POST "https://your-app.onrender.com/admin/refresh?token=YOUR_ADMIN_TOKEN"
```

**Deploy code changes:**
```bash
# 1. Make changes locally
git add .
git commit -m "Your change description"
git push origin Initial-architechture

# 2. Render auto-deploys (5-10 min)
# Watch progress in Render dashboard
```

---

## 📸 Add Screenshot

To show preview on landing page:

1. Visit your live app and take a screenshot
2. Save as `static/images/screenshot.png`
3. Commit and push:
```bash
git add static/images/screenshot.png
git commit -m "Add dashboard screenshot"
git push
```

---

## 👥 Sharing Access

### For Most Users (Simple)
1. Give them: `https://your-app.onrender.com`
2. They enter the ACCESS_TOKEN
3. Done!

### For One Trusted Person
1. Give them: `https://your-app.onrender.com/rankings?token=YOUR_ACCESS_TOKEN`
2. They bookmark it
3. No token entry needed

### Security Note
- ACCESS_TOKEN is like a password - don't post publicly
- Anyone with the token can view rankings
- To revoke access: change the token in Render environment variables

---

## 💰 Cost

**Free Tier:**
- PostgreSQL: 1 GB storage (plenty for this app)
- Web Service: 750 hours/month (enough for 24/7)
- Sleeps after 15 min inactivity (30 sec wake-up on first request)

**Paid ($7/month):**
- No sleep
- Instant response
- Custom domain support

---

## 🐛 Troubleshooting

**App shows "Application Error":**
- Check Render logs: Dashboard → Your Service → Logs
- Look for Python errors

**Data not updating:**
- Check cron job logs in Render
- Manually trigger: `curl -X POST https://your-app/admin/refresh?token=ADMIN_TOKEN`

**Token not working:**
- Make sure no extra spaces when copying
- Check it matches Render environment variables

---

## 📝 Quick Reference

**Your URLs:**
- Landing: `https://your-app.onrender.com`
- Rankings: `https://your-app.onrender.com/rankings`
- Manual Refresh: `POST https://your-app.onrender.com/admin/refresh`

**Your Tokens:**
- ACCESS_TOKEN: (write yours here after generating)
- ADMIN_TOKEN: (write yours here, keep secret!)
