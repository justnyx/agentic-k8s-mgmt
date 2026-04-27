from kubernetes import client, config

def _apps_v1():
    try:
        config.load_incluster_config()   # running inside the cluster
    except config.ConfigException:
        config.load_kube_config()        # local dev
    return client.AppsV1Api()

def get_current_replicas(deployment: str, namespace: str = "onlab") -> dict:
    """Return the current ready and desired replica count for a deployment."""
    api = _apps_v1()
    d = api.read_namespaced_deployment(deployment, namespace)
    return {
        "desired": d.spec.replicas,
        "ready":   d.status.ready_replicas or 0,
    }

def scale_deployment(deployment: str, replicas: int, namespace: str = "onlab") -> dict:
    """Scale a Kubernetes deployment to the specified replica count."""
    api = _apps_v1()
    api.patch_namespaced_deployment_scale(
        deployment, namespace,
        {"spec": {"replicas": replicas}}
    )
    return {"deployment": deployment, "new_replicas": replicas, "status": "ok"}
