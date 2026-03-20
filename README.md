# Monzo Platform Engineering POC

A proof-of-concept demonstrating core Platform Engineering capabilities relevant to Monzo's Infrastructure Platform team: Kubernetes cluster provisioning, GitOps deployment, Envoy Proxy traffic management, observability stack, and a developer experience CLI.

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                    Platform Engineering Stack                    │
│                                                                 │
│  ┌─────────────┐  ┌─────────────┐  ┌──────────────────────┐    │
│  │   EKS/GKE   │  │   ArgoCD    │  │   Envoy Proxy Mesh   │    │
│  │  Terraform  │  │   GitOps    │  │  Traffic Management  │    │
│  │  Modules    │  │   Sync      │  │  mTLS + LB + CB      │    │
│  └─────────────┘  └─────────────┘  └──────────────────────┘    │
│                                                                 │
│  ┌─────────────────────────┐  ┌──────────────────────────────┐  │
│  │  Prometheus + Grafana   │  │   Developer Experience CLI   │  │
│  │  SLO Dashboards + Alerts│  │   Self-service infra access  │  │
│  └─────────────────────────┘  └──────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
```

## Components

### 1. Terraform Modules (`terraform/modules/`)
- **eks-cluster**: Production-grade EKS cluster with Karpenter autoscaling, IRSA, multi-AZ node groups
- **gke-cluster**: GKE cluster with Workload Identity, node pool management, and Cloud NAT
- **networking**: VPC, subnets, NAT gateways, security groups
- **iam**: IRSA roles, workload identity bindings, service account policies

### 2. ArgoCD GitOps (`argocd/`)
- **apps**: Individual ApplicationSet manifests for microservices
- **appsets**: ApplicationSet generators for multi-environment deployments

### 3. Envoy Proxy (`envoy/`)
- **config**: Route configurations, cluster definitions, listener configs
- **filters**: HTTP filters for mTLS, rate limiting, circuit breaking

### 4. Monitoring (`monitoring/`)
- **prometheus**: AlertManager rules, ServiceMonitor CRDs, recording rules
- **grafana**: Dashboard JSON for SLO tracking, platform health, cost reporting

### 5. Developer Experience CLI (`scripts/platform_cli.py`)
Self-service tooling for engineering teams: cluster access, namespace provisioning, cost reporting

### 6. Tests (`tests/`)
Structure validation, credential scanning, Kubernetes manifest linting

## Quick Start

```bash
# 1. Provision EKS cluster
cd terraform/modules/eks-cluster
terraform init && terraform plan

# 2. Deploy ArgoCD GitOps apps
kubectl apply -f argocd/apps/

# 3. Run developer CLI
python scripts/platform_cli.py --help

# 4. Run tests
python -m pytest tests/ -v
```

## Key Capabilities Demonstrated

- **Kubernetes cluster lifecycle**: Karpenter autoscaling, IRSA workload identity, multi-AZ HA
- **GitOps with ArgoCD**: Self-healing, drift detection, multi-environment deployment
- **Envoy Proxy**: East-west traffic, mTLS enforcement, circuit breaking, weighted load balancing
- **Observability**: SLO dashboards, error budget tracking, multi-channel alert routing
- **Developer experience**: Self-service CLI reducing toil for engineering teams
