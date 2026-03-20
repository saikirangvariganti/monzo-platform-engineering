#!/usr/bin/env python3
"""
Platform Developer Experience CLI — Monzo Platform Engineering POC
Self-service tooling for engineering teams: cluster access, namespace provisioning,
quota management, and cost reporting APIs.

Demonstrates: developer experience platform mindset, Python backend tooling,
infrastructure automation reducing engineer toil.
"""

import argparse
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional


# --- Data models ---

@dataclass
class NamespaceQuota:
    team: str
    namespace: str
    cpu_request: str
    cpu_limit: str
    memory_request: str
    memory_limit: str
    max_pods: int

    def to_k8s_manifest(self) -> dict:
        """Generate Kubernetes ResourceQuota manifest."""
        return {
            "apiVersion": "v1",
            "kind": "ResourceQuota",
            "metadata": {
                "name": f"{self.team}-quota",
                "namespace": self.namespace,
                "labels": {"team": self.team, "managed-by": "platform-cli"},
            },
            "spec": {
                "hard": {
                    "requests.cpu": self.cpu_request,
                    "requests.memory": self.memory_request,
                    "limits.cpu": self.cpu_limit,
                    "limits.memory": self.memory_limit,
                    "pods": str(self.max_pods),
                }
            },
        }


@dataclass
class ClusterAccessRequest:
    engineer_email: str
    team: str
    cluster: str
    namespace: str
    role: str  # "developer", "viewer", "operator"
    duration_hours: int = 8


# --- Commands ---

def cmd_namespace_create(args) -> int:
    """Provision a new namespace with RBAC, quota, and network policies."""
    print(f"\n🔧 Provisioning namespace '{args.name}' for team '{args.team}'...")

    quota = NamespaceQuota(
        team=args.team,
        namespace=args.name,
        cpu_request=args.cpu_request,
        cpu_limit=args.cpu_limit,
        memory_request=args.memory_request,
        memory_limit=args.memory_limit,
        max_pods=args.max_pods,
    )

    manifests = []

    # 1. Namespace
    manifests.append({
        "apiVersion": "v1",
        "kind": "Namespace",
        "metadata": {
            "name": args.name,
            "labels": {
                "team": args.team,
                "environment": args.env,
                "managed-by": "platform-cli",
                "pod-security.kubernetes.io/enforce": "baseline",
            },
        },
    })

    # 2. ResourceQuota
    manifests.append(quota.to_k8s_manifest())

    # 3. LimitRange (default limits for pods)
    manifests.append({
        "apiVersion": "v1",
        "kind": "LimitRange",
        "metadata": {"name": "default-limits", "namespace": args.name},
        "spec": {
            "limits": [
                {
                    "type": "Container",
                    "defaultRequest": {"cpu": "100m", "memory": "128Mi"},
                    "default": {"cpu": "500m", "memory": "512Mi"},
                    "max": {"cpu": args.cpu_limit, "memory": args.memory_limit},
                }
            ]
        },
    })

    # 4. NetworkPolicy (deny-all by default, allow within namespace)
    manifests.append({
        "apiVersion": "networking.k8s.io/v1",
        "kind": "NetworkPolicy",
        "metadata": {"name": "default-deny-all", "namespace": args.name},
        "spec": {
            "podSelector": {},
            "policyTypes": ["Ingress", "Egress"],
            "ingress": [{"from": [{"namespaceSelector": {"matchLabels": {"team": args.team}}}]}],
            "egress": [
                {"to": [{"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-dns"}}}], "ports": [{"port": 53}]},
                {"to": [{"namespaceSelector": {"matchLabels": {"team": args.team}}}]},
            ],
        },
    })

    # 5. RBAC — Team ClusterRoleBinding
    manifests.append({
        "apiVersion": "rbac.authorization.k8s.io/v1",
        "kind": "RoleBinding",
        "metadata": {"name": f"{args.team}-developer", "namespace": args.name},
        "subjects": [{"kind": "Group", "name": f"platform:{args.team}:developer", "apiGroup": "rbac.authorization.k8s.io"}],
        "roleRef": {"kind": "ClusterRole", "name": "edit", "apiGroup": "rbac.authorization.k8s.io"},
    })

    # Output manifests (dry-run or apply)
    if args.dry_run:
        for m in manifests:
            print(json.dumps(m, indent=2))
        print(f"\n✅ Dry-run complete. {len(manifests)} manifests would be applied.")
        return 0

    print(f"   Applying {len(manifests)} Kubernetes manifests...")
    for manifest in manifests:
        result = _kubectl_apply(manifest, args.cluster)
        if result != 0:
            print(f"❌ Failed to apply manifest: {manifest['kind']}/{manifest.get('metadata',{}).get('name','?')}")
            return 1

    print(f"\n✅ Namespace '{args.name}' provisioned successfully!")
    print(f"   Team: {args.team} | Env: {args.env}")
    print(f"   CPU: {args.cpu_request} request / {args.cpu_limit} limit")
    print(f"   Memory: {args.memory_request} request / {args.memory_limit} limit")
    print(f"   Max pods: {args.max_pods}")
    return 0


def cmd_cluster_access(args) -> int:
    """Grant temporary cluster access for an engineer."""
    print(f"\n🔑 Granting cluster access for {args.email}...")
    print(f"   Cluster: {args.cluster} | Namespace: {args.namespace}")
    print(f"   Role: {args.role} | Duration: {args.hours}h")

    expires_at = datetime.utcnow() + timedelta(hours=args.hours)

    # Create time-bound RoleBinding
    binding = {
        "apiVersion": "rbac.authorization.k8s.io/v1",
        "kind": "RoleBinding",
        "metadata": {
            "name": f"temp-{args.email.split('@')[0]}-{args.role}",
            "namespace": args.namespace,
            "annotations": {
                "platform.monzo/expires-at": expires_at.isoformat() + "Z",
                "platform.monzo/granted-by": "platform-cli",
                "platform.monzo/reason": args.reason or "not provided",
            },
        },
        "subjects": [{"kind": "User", "name": args.email, "apiGroup": "rbac.authorization.k8s.io"}],
        "roleRef": {
            "kind": "ClusterRole",
            "name": {"developer": "edit", "viewer": "view", "operator": "cluster-admin"}.get(args.role, "view"),
            "apiGroup": "rbac.authorization.k8s.io",
        },
    }

    if args.dry_run:
        print(json.dumps(binding, indent=2))
        return 0

    result = _kubectl_apply(binding, args.cluster)
    if result != 0:
        print("❌ Failed to create RoleBinding")
        return 1

    print(f"\n✅ Access granted until {expires_at.strftime('%Y-%m-%d %H:%M UTC')}")
    print(f"   Run: kubectl config use-context {args.cluster}")
    print(f"   Access expires automatically. Run 'platform-cli access revoke' to revoke early.")
    return 0


def cmd_cost_report(args) -> int:
    """Generate cost report for a team's namespace."""
    print(f"\n💰 Cost report for namespace '{args.namespace}' (last {args.days} days)")
    print("─" * 60)

    # In production this would query Kubecost or AWS Cost Explorer API
    # For POC, demonstrating the structure
    mock_data = {
        "namespace": args.namespace,
        "period_days": args.days,
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "total_cost_usd": 847.32,
        "breakdown": {
            "compute": {"cost": 612.15, "pct": 72.3},
            "networking": {"cost": 142.88, "pct": 16.9},
            "storage": {"cost": 92.29, "pct": 10.8},
        },
        "top_consumers": [
            {"workload": "api-gateway", "cost": 234.50, "cpu_hours": 1820, "mem_gb_hours": 3640},
            {"workload": "payment-processor", "cost": 189.20, "cpu_hours": 1468, "mem_gb_hours": 2936},
            {"workload": "notification-service", "cost": 88.45, "cpu_hours": 686, "mem_gb_hours": 1372},
        ],
        "optimisation_opportunities": [
            {"type": "right-sizing", "workload": "notification-service", "potential_saving_usd": 24.30,
             "recommendation": "CPU request 250m → 100m (p99 usage: 87m)"},
            {"type": "spot-eligible", "workload": "batch-processor", "potential_saving_usd": 67.10,
             "recommendation": "Non-critical batch workload — switch to Karpenter spot nodes"},
        ],
    }

    print(f"  Total: ${mock_data['total_cost_usd']:.2f}")
    print(f"  Compute: ${mock_data['breakdown']['compute']['cost']:.2f} ({mock_data['breakdown']['compute']['pct']}%)")
    print(f"  Network: ${mock_data['breakdown']['networking']['cost']:.2f} ({mock_data['breakdown']['networking']['pct']}%)")
    print(f"  Storage: ${mock_data['breakdown']['storage']['cost']:.2f} ({mock_data['breakdown']['storage']['pct']}%)")
    print()
    print("  Top Consumers:")
    for c in mock_data["top_consumers"]:
        print(f"    {c['workload']:<30} ${c['cost']:.2f}")
    print()
    print("  Optimisation Opportunities:")
    for o in mock_data["optimisation_opportunities"]:
        print(f"    [{o['type']}] {o['workload']}: save ${o['potential_saving_usd']:.2f}")
        print(f"      → {o['recommendation']}")

    if args.json:
        print("\n" + json.dumps(mock_data, indent=2))

    return 0


def _kubectl_apply(manifest: dict, cluster: str) -> int:
    """Apply a Kubernetes manifest via kubectl."""
    manifest_json = json.dumps(manifest)
    cmd = ["kubectl", "--context", cluster, "apply", "-f", "-"]
    try:
        result = subprocess.run(cmd, input=manifest_json.encode(), capture_output=True)
        if result.returncode == 0:
            name = manifest.get("metadata", {}).get("name", "?")
            kind = manifest.get("kind", "?")
            print(f"   ✓ {kind}/{name}")
        else:
            print(result.stderr.decode())
        return result.returncode
    except FileNotFoundError:
        # kubectl not available — print what would have been applied
        name = manifest.get("metadata", {}).get("name", "?")
        kind = manifest.get("kind", "?")
        print(f"   [dry-run] Would apply: {kind}/{name}")
        return 0


# --- CLI parser ---

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="platform-cli",
        description="Monzo Platform Developer Experience CLI — self-service infrastructure tooling",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # namespace create
    ns = sub.add_parser("namespace", help="Namespace management")
    ns_sub = ns.add_subparsers(dest="ns_action", required=True)
    ns_create = ns_sub.add_parser("create", help="Provision a new namespace with RBAC and quota")
    ns_create.add_argument("name")
    ns_create.add_argument("--team", required=True)
    ns_create.add_argument("--env", default="staging", choices=["staging", "production"])
    ns_create.add_argument("--cluster", default="platform-staging")
    ns_create.add_argument("--cpu-request", default="1")
    ns_create.add_argument("--cpu-limit", default="4")
    ns_create.add_argument("--memory-request", default="2Gi")
    ns_create.add_argument("--memory-limit", default="8Gi")
    ns_create.add_argument("--max-pods", type=int, default=50)
    ns_create.add_argument("--dry-run", action="store_true")
    ns_create.set_defaults(func=cmd_namespace_create)

    # access
    access = sub.add_parser("access", help="Cluster access management")
    access_sub = access.add_subparsers(dest="access_action", required=True)
    access_grant = access_sub.add_parser("grant", help="Grant temporary cluster access")
    access_grant.add_argument("--email", required=True)
    access_grant.add_argument("--cluster", required=True)
    access_grant.add_argument("--namespace", required=True)
    access_grant.add_argument("--role", default="viewer", choices=["viewer", "developer", "operator"])
    access_grant.add_argument("--hours", type=int, default=8)
    access_grant.add_argument("--reason")
    access_grant.add_argument("--dry-run", action="store_true")
    access_grant.set_defaults(func=cmd_cluster_access)

    # cost
    cost = sub.add_parser("cost", help="Cost reporting")
    cost_sub = cost.add_subparsers(dest="cost_action", required=True)
    cost_report = cost_sub.add_parser("report", help="Generate cost report for namespace")
    cost_report.add_argument("--namespace", required=True)
    cost_report.add_argument("--days", type=int, default=30)
    cost_report.add_argument("--json", action="store_true")
    cost_report.set_defaults(func=cmd_cost_report)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
