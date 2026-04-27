from prometheus_client import Counter, Histogram
from prometheus_fastapi_instrumentator import Instrumentator

items_created_total = Counter(
    "app_items_created_total",
    "Total number of items created",
)

items_deleted_total = Counter(
    "app_items_deleted_total",  
    "Total number of items deleted",
)

item_processing_duration = Histogram(
    "app_item_processing_duration_seconds",
    "Time spent processing item write operations",
    buckets=[0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0],
)


def create_instrumentator() -> Instrumentator:
    """Return a configured prometheus-fastapi-instrumentator instance."""
    return Instrumentator(
        should_group_status_codes=False,
        should_ignore_untemplated=True,
        should_respect_env_var=False,
        should_instrument_requests_inprogress=True,
        excluded_handlers=["/metrics", "/healthz", "/readyz"],
        inprogress_name="app_http_requests_inprogress",
        inprogress_labels=True,
    )
