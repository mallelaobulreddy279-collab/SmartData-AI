# SmartData AI
Developed by Obul Reddy: https://mallela-obul-reddy.vercel.app

## Run
    pip install -r requirements.txt
    cp .env.example .env      # Windows: copy .env.example .env
    uvicorn main:app --env-file .env
Open http://127.0.0.1:8000. Put your Gemini key in .env for the AI Copilot.

Try it with sample_sales.csv (made-up demo data).

## Limits
Local demo build: sessions last 24 hours, failed logins are limited (reset on restart), no password reset. Forecast is a linear trend.

## Tests
    pip install -r requirements-dev.txt
    python -m pytest
