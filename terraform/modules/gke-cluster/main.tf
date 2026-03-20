/**
 * GKE Cluster Module — Workload Identity, node pool management, Cloud NAT
 * Demonstrates: GCP Kubernetes cluster management, multi-cloud platform engineering
 */

terraform {
  required_version = ">= 1.5.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
  }
}

resource "google_container_cluster" "platform" {
  name     = var.cluster_name
  location = var.region
  project  = var.project_id

  remove_default_node_pool = true
  initial_node_count       = 1

  # Workload Identity — enables IRSA-equivalent for GCP
  workload_identity_config {
    workload_pool = "${var.project_id}.svc.id.goog"
  }

  # Private cluster for security
  private_cluster_config {
    enable_private_nodes    = true
    enable_private_endpoint = false
    master_ipv4_cidr_block  = var.master_ipv4_cidr
  }

  ip_allocation_policy {
    cluster_secondary_range_name  = "pods"
    services_secondary_range_name = "services"
  }

  network    = var.network
  subnetwork = var.subnetwork

  # Enable Kubernetes RBAC
  enable_legacy_abac = false

  maintenance_policy {
    daily_maintenance_window {
      start_time = "03:00"
    }
  }

  release_channel {
    channel = "REGULAR"
  }

  logging_config {
    enable_components = ["SYSTEM_COMPONENTS", "WORKLOADS"]
  }

  monitoring_config {
    enable_components = ["SYSTEM_COMPONENTS"]
    managed_prometheus { enabled = true }
  }
}

# --- Node Pool with Workload Identity ---
resource "google_container_node_pool" "platform" {
  for_each = var.node_pools

  name       = each.key
  cluster    = google_container_cluster.platform.name
  location   = var.region
  project    = var.project_id
  node_count = each.value.node_count

  node_config {
    machine_type    = each.value.machine_type
    disk_size_gb    = each.value.disk_size_gb
    disk_type       = "pd-ssd"
    image_type      = "COS_CONTAINERD"
    service_account = google_service_account.node_pool.email
    oauth_scopes    = ["https://www.googleapis.com/auth/cloud-platform"]

    # Workload Identity binding
    workload_metadata_config {
      mode = "GKE_METADATA"
    }

    shielded_instance_config {
      enable_secure_boot          = true
      enable_integrity_monitoring = true
    }

    labels = merge(each.value.labels, { cluster = var.cluster_name })
  }

  management {
    auto_repair  = true
    auto_upgrade = true
  }

  autoscaling {
    min_node_count = each.value.min_count
    max_node_count = each.value.max_count
  }
}

# --- Service Account for Node Pool ---
resource "google_service_account" "node_pool" {
  account_id   = "${var.cluster_name}-node-pool"
  display_name = "Node Pool SA for ${var.cluster_name}"
  project      = var.project_id
}

resource "google_project_iam_member" "node_pool_log_writer" {
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = "serviceAccount:${google_service_account.node_pool.email}"
}

resource "google_project_iam_member" "node_pool_metric_writer" {
  project = var.project_id
  role    = "roles/monitoring.metricWriter"
  member  = "serviceAccount:${google_service_account.node_pool.email}"
}

output "cluster_name"     { value = google_container_cluster.platform.name }
output "cluster_endpoint" { value = google_container_cluster.platform.endpoint }
output "node_sa_email"    { value = google_service_account.node_pool.email }
