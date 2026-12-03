import os

bind = "0.0.0.0:8000"
workers = int(os.getenv("WEB_CONCURRENCY", "2"))
threads = int(os.getenv("GUNICORN_THREADS", "4"))
worker_class = "gthread"           # চ্যাট LLM-এর অপেক্ষা করে (I/O): thread-এ সামলানো ভালো
timeout = int(os.getenv("GUNICORN_TIMEOUT", "120"))
graceful_timeout = 30
max_requests = 1000                # মেমরি-ফাঁসের বিরুদ্ধে নিয়মিত worker বদল
max_requests_jitter = 100
accesslog = "-"
errorlog = "-"