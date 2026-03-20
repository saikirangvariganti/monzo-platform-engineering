"""
Structure validation tests for monzo-platform-engineering POC.
Validates: required files exist, no credentials leaked, YAML/HCL balanced braces.
"""

import os
import re
import glob
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# --- Required file existence ---

REQUIRED_FILES = [
    "README.md",
    "requirements.txt",
    ".gitignore",
    "scripts/platform_cli.py",
    "argocd/apps/platform-services.yaml",
    "envoy/config/platform-proxy.yaml",
    "monitoring/prometheus/platform-alerts.yaml",
    "terraform/modules/eks-cluster/main.tf",
    "terraform/modules/eks-cluster/variables.tf",
    "terraform/modules/gke-cluster/main.tf",
    "terraform/modules/gke-cluster/variables.tf",
]


@pytest.mark.parametrize("rel_path", REQUIRED_FILES)
def test_required_file_exists(rel_path):
    full = os.path.join(ROOT, rel_path)
    assert os.path.isfile(full), f"Missing required file: {rel_path}"


# --- No secrets / credentials leaked ---

CREDENTIAL_PATTERNS = [
    r'(?i)(password|passwd|secret|api_key|apikey|access_token)\s*=\s*["\'][^"\']{6,}["\']',
    r'(?i)aws_secret_access_key\s*=\s*["\'][^"\']+["\']',
    r'(?i)AKIA[0-9A-Z]{16}',        # AWS Access Key ID
    r'(?i)ghp_[0-9a-zA-Z]{36}',     # GitHub PAT
    r'(?i)-----BEGIN RSA PRIVATE KEY-----',
]

SOURCE_EXTENSIONS = {".py", ".tf", ".yaml", ".yml", ".json", ".sh"}


def _all_source_files():
    files = []
    for ext in SOURCE_EXTENSIONS:
        files.extend(glob.glob(os.path.join(ROOT, "**", f"*{ext}"), recursive=True))
    return files


@pytest.mark.parametrize("filepath", _all_source_files())
def test_no_credentials_in_source(filepath):
    with open(filepath, encoding="utf-8", errors="ignore") as f:
        content = f.read()
    for pattern in CREDENTIAL_PATTERNS:
        matches = re.findall(pattern, content)
        assert not matches, (
            f"Potential credential found in {os.path.relpath(filepath, ROOT)}: "
            f"pattern='{pattern}', matches={matches}"
        )


# --- YAML files are non-empty and have valid structure markers ---

YAML_FILES = [
    "argocd/apps/platform-services.yaml",
    "envoy/config/platform-proxy.yaml",
    "monitoring/prometheus/platform-alerts.yaml",
]


@pytest.mark.parametrize("rel_path", YAML_FILES)
def test_yaml_non_empty(rel_path):
    full = os.path.join(ROOT, rel_path)
    with open(full, encoding="utf-8") as f:
        content = f.read()
    assert len(content.strip()) > 100, f"YAML file appears empty or too short: {rel_path}"


@pytest.mark.parametrize("rel_path", YAML_FILES)
def test_yaml_has_apiversion(rel_path):
    full = os.path.join(ROOT, rel_path)
    with open(full, encoding="utf-8") as f:
        content = f.read()
    assert "apiVersion:" in content, f"YAML missing apiVersion: {rel_path}"


# --- Terraform files have balanced braces ---

TF_FILES = glob.glob(os.path.join(ROOT, "terraform", "**", "*.tf"), recursive=True)


@pytest.mark.parametrize("filepath", TF_FILES)
def test_terraform_balanced_braces(filepath):
    with open(filepath, encoding="utf-8") as f:
        content = f.read()
    # Remove string literals to avoid false positives
    content_no_strings = re.sub(r'"[^"]*"', '""', content)
    open_count = content_no_strings.count("{")
    close_count = content_no_strings.count("}")
    assert open_count == close_count, (
        f"Unbalanced braces in {os.path.relpath(filepath, ROOT)}: "
        f"open={open_count}, close={close_count}"
    )


# --- Python CLI: basic import check ---

def test_platform_cli_imports():
    """Verify the CLI script has no syntax errors by importing it."""
    import importlib.util
    cli_path = os.path.join(ROOT, "scripts", "platform_cli.py")
    spec = importlib.util.spec_from_file_location("platform_cli", cli_path)
    module = importlib.util.module_from_spec(spec)
    # Should not raise
    spec.loader.exec_module(module)
    assert hasattr(module, "build_parser"), "platform_cli missing build_parser()"
    assert hasattr(module, "main"), "platform_cli missing main()"


def test_platform_cli_namespace_quota_manifest():
    """NamespaceQuota.to_k8s_manifest() generates a valid ResourceQuota."""
    import importlib.util
    cli_path = os.path.join(ROOT, "scripts", "platform_cli.py")
    spec = importlib.util.spec_from_file_location("platform_cli", cli_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    quota = module.NamespaceQuota(
        team="payments",
        namespace="payments-staging",
        cpu_request="2",
        cpu_limit="8",
        memory_request="4Gi",
        memory_limit="16Gi",
        max_pods=100,
    )
    manifest = quota.to_k8s_manifest()
    assert manifest["kind"] == "ResourceQuota"
    assert manifest["metadata"]["namespace"] == "payments-staging"
    assert manifest["spec"]["hard"]["pods"] == "100"


def test_platform_cli_parser_namespace():
    """CLI parser accepts namespace create subcommand."""
    import importlib.util
    cli_path = os.path.join(ROOT, "scripts", "platform_cli.py")
    spec = importlib.util.spec_from_file_location("platform_cli", cli_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    parser = module.build_parser()
    args = parser.parse_args([
        "namespace", "create", "payments-staging",
        "--team", "payments", "--env", "staging", "--dry-run"
    ])
    assert args.name == "payments-staging"
    assert args.team == "payments"
    assert args.dry_run is True


# --- README sanity ---

def test_readme_has_required_sections():
    readme_path = os.path.join(ROOT, "README.md")
    with open(readme_path, encoding="utf-8") as f:
        content = f.read()
    for section in ["Architecture", "Quick Start", "platform-cli"]:
        assert section in content, f"README missing section: {section}"
