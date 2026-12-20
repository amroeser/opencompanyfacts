"""Load test for the Open Company Facts API.

20 requests per second spread over five key endpoints (constant_throughput keeps the rate fixed):
  .venv/bin/locust -f tools/load/locustfile.py --headless -u 20 -r 20 -t 60s --host http://127.0.0.1:8765 \
      --csv --only-summary
Set OPENCOMPANYFACTS_API_KEY to run as a keyed client (sent in the X-API-Key header, never in the URL).
Run from a trusted address in dev, or with a key, so the anonymous limit (120/min) does not cap the test.
"""
import os

from locust import HttpUser, constant_throughput, task

KEY = os.environ.get("OPENCOMPANYFACTS_API_KEY")


class ApiUser(HttpUser):
    wait_time = constant_throughput(1)  # 1 request/s per user -> 20 users = 20 rps

    def on_start(self):
        if KEY:
            self.client.headers["X-API-Key"] = KEY

    @task
    def stats(self):
        self.client.get("/v1/stats", name="/v1/stats")

    @task
    def autocomplete(self):
        self.client.get("/v1/companies/autocomplete?q=sie", name="/v1/companies/autocomplete")

    @task
    def company(self):
        self.client.get("/v1/companies/asml-holding-n-v", name="/v1/companies/{key}")

    @task
    def filings(self):
        self.client.get("/v1/filings?limit=25", name="/v1/filings")

    @task
    def search(self):
        self.client.get("/v1/search?q=revenue", name="/v1/search")
