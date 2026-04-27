"""
Locust traffic simulation for onlab-app.

Usage (interactive UI):
    locust -f locustfile.py --host http://localhost:8000

Usage (headless, 50 users, 2 min):
    locust -f locustfile.py --headless -u 50 -r 5 -t 2m --host http://localhost:8000

Usage (against in-cluster service via port-forward):
    kubectl port-forward svc/onlab-app 8000:8000 -n onlab
    locust -f locustfile.py --headless -u 100 -r 10 -t 5m --host http://localhost:8000
"""

import random
from locust import HttpUser, between, task


class FastAPIUser(HttpUser):
    """Simulates a mixed read/write workload typical of a web API."""

    wait_time = between(0.1, 1.0)

    _seeded_ids = list(range(1, 21))

    def _random_existing_id(self) -> int:
        return random.choice(self._seeded_ids)

    @task(10)
    def list_items(self):
        """High-frequency paginated list — simulates dashboard polling."""
        offset = random.randint(0, 15)
        self.client.get(f"/items?limit=5&offset={offset}", name="/items (list)")

    @task(8)
    def get_item(self):
        """Fetch a single item — simulates detail-page loads."""
        item_id = self._random_existing_id()
        self.client.get(f"/items/{item_id}", name="/items/{id}")

    @task(2)
    def create_item(self):
        """Create a new item — simulates user-submitted forms."""
        payload = {
            "name": f"locust-item-{random.randint(1000, 9999)}",
            "description": "Created by Locust load test",
            "price": round(random.uniform(0.5, 200.0), 2),
            "in_stock": random.choice([True, False]),
        }
        with self.client.post("/items", json=payload, name="/items (create)", catch_response=True) as resp:
            if resp.status_code == 201:
                resp.success()
            else:
                resp.failure(f"Unexpected status: {resp.status_code}")

    @task(1)
    def update_item(self):
        """Update an item's price — simulates inventory management."""
        item_id = self._random_existing_id()
        payload = {"price": round(random.uniform(0.5, 200.0), 2), "in_stock": random.choice([True, False])}
        self.client.put(f"/items/{item_id}", json=payload, name="/items/{id} (update)")

    @task(1)
    def health_check(self):
        """Simulate external health monitoring pings."""
        self.client.get("/healthz", name="/healthz")
