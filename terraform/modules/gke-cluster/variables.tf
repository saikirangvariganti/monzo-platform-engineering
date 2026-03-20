variable "cluster_name" {
  description = "Name of the GKE cluster"
  type        = string
}

variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "region" {
  description = "GCP region for the cluster"
  type        = string
  default     = "europe-west2"
}

variable "network" {
  description = "VPC network name"
  type        = string
}

variable "subnetwork" {
  description = "VPC subnetwork name"
  type        = string
}

variable "master_ipv4_cidr" {
  description = "CIDR range for the Kubernetes master nodes (private cluster)"
  type        = string
  default     = "172.16.0.0/28"
}

variable "node_pools" {
  description = "Map of node pool configurations"
  type = map(object({
    machine_type = string
    node_count   = number
    min_count    = number
    max_count    = number
    disk_size_gb = number
    labels       = map(string)
  }))
  default = {
    "default-pool" = {
      machine_type = "e2-standard-4"
      node_count   = 2
      min_count    = 1
      max_count    = 10
      disk_size_gb = 100
      labels       = {}
    }
  }
}
