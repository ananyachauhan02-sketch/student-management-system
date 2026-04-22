# Deployment Guide

This project is a Flask website with contact form, SMTP email, and admin panel.

## 1) Local Run

```bash
pip install -r requirements.txt
python app.py
```

Create a `.env` file (copy from `.env.example`) and set:

- `FLASK_SECRET_KEY`
- `ADMIN_USERNAME`
- `ADMIN_PASSWORD`
- `MAIL_SERVER`
- `MAIL_PORT`
- `MAIL_USE_TLS`
- `MAIL_USE_SSL`
- `MAIL_USERNAME`
- `MAIL_PASSWORD`
- `MAIL_DEFAULT_SENDER`
- `CONTACT_RECEIVER_EMAIL`
- `DATABASE_PATH` (optional, defaults to `messages.db`)

## 2) Deploy on Render

1. Push code to GitHub.
2. Create a new **Web Service** on Render.
3. Set:
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `gunicorn app:app`
4. Add all env vars from `.env.example` plus:
   - `FLASK_SECRET_KEY`
   - `ADMIN_USERNAME`
   - `ADMIN_PASSWORD`
5. (Recommended) attach a persistent disk and set `DATABASE_PATH` to that disk path.

## 3) Deploy on Railway

1. Create a new project and connect your GitHub repo.
2. Add environment variables from `.env.example`.
3. Set start command to:
   - `gunicorn app:app`
4. Add a persistent volume and map `DATABASE_PATH` there.

## 4) VPS (Ubuntu + Nginx + Gunicorn)

1. Install Python and Nginx.
2. Create virtual environment and install requirements.
3. Run with:
   - `gunicorn app:app --bind 127.0.0.1:8000`
4. Configure Nginx reverse proxy to `127.0.0.1:8000`.
5. Use `systemd` service for auto restart.

## 5) Security Checklist

- Change default admin credentials immediately.
- Set a long random `FLASK_SECRET_KEY`.
- Use app passwords for SMTP (not your primary account password).
- Keep `.env` private and never commit it.
- Use HTTPS in production.
