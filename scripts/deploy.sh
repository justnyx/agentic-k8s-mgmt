#!/usr/bin/env bash

set -euo pipefail

# ────────────────────────────────── config ───────────────────────────────────
CLUSTER_NAME="onlab"
APP_IMAGE="onlab-app:dev"
AGENT_IMAGE="onlab-agent:dev"
APP_NAMESPACE="onlab"
MONITORING_NAMESPACE="monitoring"
HELM_RELEASE="kube-prometheus-stack"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

# ─────────────────────────────────── utils ───────────────────────────────────
log()  { echo -e "\033[1;34m[deploy]\033[0m $*"; }
ok()   { echo -e "\033[1;32m[  ok  ]\033[0m $*"; }
warn() { echo -e "\033[1;33m[ warn ]\033[0m $*"; }
die()  { echo -e "\033[1;31m[ fail ]\033[0m $*" >&2; exit 1; }

check_deps() {
    log "Checking required tools..."
    local missing=()
    for cmd in kind kubectl helm docker; do
        command -v "$cmd" &>/dev/null || missing+=("$cmd")
    done
    [[ ${#missing[@]} -eq 0 ]] || die "Missing required tools: ${missing[*]}"
    ok "All tools present"
}

# ──────────────────────────────── step 1: kind ───────────────────────────────
create_cluster() {
    if kind get clusters 2>/dev/null | grep -q "^${CLUSTER_NAME}$"; then
        warn "Kind cluster '${CLUSTER_NAME}' already exists — skipping creation"
    else
        log "Creating kind cluster '${CLUSTER_NAME}'..."
        kind create cluster --config "${PROJECT_ROOT}/k8s/kind-config.yaml"
        ok "Cluster created"
    fi

    log "Setting kubectl context to kind-${CLUSTER_NAME}..."
    kubectl cluster-info --context "kind-${CLUSTER_NAME}" &>/dev/null \
        || die "Could not connect to kind-${CLUSTER_NAME}"
    ok "kubectl context ready"
}

# ──────────────────────── step 2: kube-prometheus-stack ──────────────────────
install_monitoring_stack() {
    log "Adding prometheus-community Helm repo..."
    helm repo add prometheus-community https://prometheus-community.github.io/helm-charts 2>/dev/null || true
    helm repo update

    if helm status "${HELM_RELEASE}" --namespace "${MONITORING_NAMESPACE}" &>/dev/null; then
        warn "Helm release '${HELM_RELEASE}' already installed — skipping"
    else
        log "Installing ${HELM_RELEASE} into namespace '${MONITORING_NAMESPACE}'..."
        helm install "${HELM_RELEASE}" prometheus-community/kube-prometheus-stack \
            --namespace "${MONITORING_NAMESPACE}" \
            --create-namespace \
            --set prometheus.prometheusSpec.serviceMonitorSelectorNilUsesHelmValues=false \
            --set prometheus.prometheusSpec.serviceMonitorSelector={} \
            --set prometheus.prometheusSpec.serviceMonitorNamespaceSelector={} \
            --timeout 5m \
            --wait
        ok "kube-prometheus-stack installed"
    fi

    log "Waiting for Prometheus pods to be ready..."
    kubectl rollout status deployment \
        "${HELM_RELEASE}-grafana" \
        --namespace "${MONITORING_NAMESPACE}" \
        --timeout=3m
    kubectl rollout status statefulset \
        "prometheus-${HELM_RELEASE}-prometheus" \
        --namespace "${MONITORING_NAMESPACE}" \
        --timeout=3m || true
    ok "Prometheus stack ready"

    log "Adding grafana Helm repo..."
    helm repo add grafana https://grafana.github.io/helm-charts 2>/dev/null || true
    helm repo update

    if helm status "loki" --namespace "${MONITORING_NAMESPACE}" &>/dev/null; then
        warn "Helm release 'loki' already installed — skipping"
    else
        log "Installing Loki into namespace '${MONITORING_NAMESPACE}'..."
        helm install "loki" grafana/loki \
            -f "${PROJECT_ROOT}/k8s/loki.yaml" \
            --namespace "${MONITORING_NAMESPACE}" \
            --timeout 5m \
            --wait
        ok "Loki installed"
    fi

    log "Waiting for Loki pods to be ready..."
    kubectl rollout status deployment \
        "loki-gateway" \
        --namespace "${MONITORING_NAMESPACE}" \
        --timeout=3m
    ok "Loki ready"

    log "Adding promtail Helm repo..."

    if helm status "promtail" --namespace "${MONITORING_NAMESPACE}" &>/dev/null; then
        warn "Helm release 'promtail' already installed — skipping"
    else
        log "Installing Promtail into namespace '${MONITORING_NAMESPACE}'..."
        helm install "promtail" grafana/promtail \
            --namespace "${MONITORING_NAMESPACE}" \
            --set config.clients[0].url=http://loki:3100/loki/api/v1/push \
            --timeout 5m \
            --wait
        ok "Promtail installed"
    fi

    log "Waiting for Promtail pods to be ready..."
    kubectl rollout status daemonset \
        "promtail" \
        --namespace "${MONITORING_NAMESPACE}" \
        --timeout=3m
    ok "Promtail ready"
}

# ──────────────────────── step 3: docker build + kind load ───────────────────
build_and_load_image() {
    log "Building Docker image '${APP_IMAGE}'..."
    docker build --tag "${APP_IMAGE}" "${PROJECT_ROOT}/app"
    ok "Image built"

    log "Loading image into kind cluster '${CLUSTER_NAME}'..."
    kind load docker-image "${APP_IMAGE}" --name "${CLUSTER_NAME}"
    ok "Image loaded into cluster"
}

# ───────────────────── step 3b: build + load agent image ─────────────────────
build_and_load_agent_image() {
    log "Building Docker image '${AGENT_IMAGE}'..."
    docker build \
        --tag "${AGENT_IMAGE}" \
        --file "${PROJECT_ROOT}/Dockerfile.agent" \
        "${PROJECT_ROOT}"
    ok "Agent image built"

    log "Loading agent image into kind cluster '${CLUSTER_NAME}'..."
    kind load docker-image "${AGENT_IMAGE}" --name "${CLUSTER_NAME}"
    ok "Agent image loaded into cluster"
}

# ──────────────────────────── step 4: apply manifests ────────────────────────
apply_manifests() {
    log "Applying Kubernetes manifests..."

    kubectl apply -f "${PROJECT_ROOT}/k8s/deployment.yaml"

    log "Waiting for Deployment rollout..."
    kubectl rollout status deployment/onlab-app \
        --namespace "${APP_NAMESPACE}" \
        --timeout=2m
    ok "Deployment ready"

    kubectl apply -f "${PROJECT_ROOT}/k8s/hpa.yaml"
    ok "HPA applied"

    kubectl apply -f "${PROJECT_ROOT}/k8s/servicemonitor.yaml"
    ok "ServiceMonitor applied"
}

# ─────────────────────────── step 5: deploy agent ────────────────────────────
apply_agent_manifests() {
    log "Applying agent RBAC..."
    kubectl apply -f "${PROJECT_ROOT}/k8s/agent-rbac.yaml"
    ok "Agent RBAC applied"

    # Create/update the Gemini API key Secret from the local .env file
    local env_file="${PROJECT_ROOT}/agent/.env"
    if [[ -f "${env_file}" ]]; then
        local api_key
        api_key=$(grep -E '^GEMINI_API_KEY=' "${env_file}" | cut -d= -f2- | tr -d '"'"'"'\n')
        if [[ -n "${api_key}" ]]; then
            kubectl create secret generic gemini-api-key \
                --namespace "${APP_NAMESPACE}" \
                --from-literal=GEMINI_API_KEY="${api_key}" \
                --dry-run=client -o yaml | kubectl apply -f -
            ok "Gemini API key secret applied"
        else
            warn "GEMINI_API_KEY not found in ${env_file} — applying placeholder secret"
            kubectl apply -f "${PROJECT_ROOT}/k8s/agent-secret.yaml"
        fi
    else
        warn "${env_file} not found — applying placeholder secret (edit k8s/agent-secret.yaml manually)"
        kubectl apply -f "${PROJECT_ROOT}/k8s/agent-secret.yaml"
    fi

    log "Applying agent CronJob..."
    kubectl apply -f "${PROJECT_ROOT}/k8s/agent-cronjob.yaml"
    ok "Agent CronJob applied (schedule: every 2 minutes)"
}

# ──────────────────────────────────── main ───────────────────────────────────
print_summary() {
    local grafana_pass
    grafana_pass=$(kubectl get secret \
        --namespace "${MONITORING_NAMESPACE}" \
        -l app.kubernetes.io/component=admin-secret \
        -o jsonpath="{.items[0].data.admin-password}" 2>/dev/null | base64 --decode 2>/dev/null || echo "N/A")

    echo ""
    echo -e "\033[1;32m╔══════════════════════════════════════════════════╗\033[0m"
    echo -e "\033[1;32m║          Deployment complete! 🚀                 ║\033[0m"
    echo -e "\033[1;32m╚══════════════════════════════════════════════════╝\033[0m"
    echo ""
    echo "  App namespace   : ${APP_NAMESPACE}"
    echo "  Monitoring namespace   : ${MONITORING_NAMESPACE}"
    echo ""
    echo "  Access the app (port-forward):"
    echo "    kubectl port-forward svc/onlab-app 8000:8000 -n ${APP_NAMESPACE}"
    echo "    → http://localhost:8000"
    echo "    → http://localhost:8000/docs"
    echo "    → http://localhost:8000/metrics"
    echo ""
    echo "  Access Grafana (port-forward):"
    echo "    kubectl port-forward svc/${HELM_RELEASE}-grafana 3000:80 -n ${MONITORING_NAMESPACE}"
    echo "    → http://localhost:3000  (admin / ${grafana_pass})"
    echo ""
    echo "  Run Locust traffic simulation:"
    echo "    pip install locust"
    echo "    locust -f ${PROJECT_ROOT}/app/locustfile.py --host http://localhost:8000"
    echo ""
}

main() {
    check_deps
    create_cluster
    install_monitoring_stack
    build_and_load_image
    build_and_load_agent_image
    apply_manifests
    apply_agent_manifests
    print_summary
}

main "$@"
