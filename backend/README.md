---
title: KrishiSaarthi Backend
emoji: 🌾
colorFrom: green
colorTo: emerald
sdk: docker
app_port: 7860
pinned: false
---

# KrishiSaarthi Backend API

Django REST + PyTorch + Transformers + Gemini AI backend for **KrishiSaarthi**.

## Required Hugging Face Space Secrets & Variables

- `DEBUG`: `False`
- `DJANGO_SECRET_KEY`: Random 50+ char string
- `FERNET_KEY`: 32-byte URL-safe base64 key (or passphrase hashed automatically)
- `GEMINI_API_KEY`: Your Google Gemini API key
- `GEMINI_MODEL`: `gemini-3.5-flash`
- `FRONTEND_URL`: Your deployed Vercel URL (e.g. `https://krishi-saarthi.vercel.app`)
- `CORS_ORIGIN_REGEX`: `^https://.*\.vercel\.app$`
- `DATABASE_URL` *(optional)*: PostgreSQL connection string (Neon / Supabase / Render) for persistent storage across Space restarts.
