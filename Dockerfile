FROM python:3.15-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# আগে শুধু requirements: কোড বদলালে এই (ধীর) স্তর cache থেকে আসে
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# non-root user
RUN useradd --create-home --uid 10001 app && chown -R app:app /app
USER app

# শুধু build-এর জন্য ছদ্ম কী (asli secret image-এ ঢোকে না)
RUN DJANGO_SECRET_KEY=build-time-only-value-0123456789-abcdefghijklmnop \
    python manage.py collectstatic --noinput

EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "-c", "gunicorn.conf.py"]