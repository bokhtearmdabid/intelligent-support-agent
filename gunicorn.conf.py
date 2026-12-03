import os

bind = "0.0.0.0:8000"
workers = int(os.getenv("WEB_CONCURRENCY", "2"))
threads = int(os.getenv("GUNICORN_THREADS", "4"))
worker_class = "gthread"           
timeout = int(os.getenv("GUNICORN_TIMEOUT", "120"))
graceful_timeout = 30
max_requests = 1000                
max_requests_jitter = 100
accesslog = "-"
errorlog = "-"