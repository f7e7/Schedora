from locust import HttpUser, between, task


class ServiceHealthUser(HttpUser):
    wait_time = between(0.5, 1.5)

    @task(3)
    def live(self) -> None:
        self.client.get("/api/v1/health/live")

    @task
    def ready(self) -> None:
        self.client.get("/api/v1/health/ready")
