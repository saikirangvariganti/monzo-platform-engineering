variable "cluster_name"           { type = string }
variable "kubernetes_version"     { type = string; default = "1.29" }
variable "private_subnet_ids"     { type = list(string) }
variable "enable_public_endpoint" { type = bool; default = false }
variable "karpenter_version"      { type = string; default = "v0.35.0" }
variable "common_tags"            { type = map(string); default = {} }

variable "node_groups" {
  type = map(object({
    ami_type       = string
    instance_types = list(string)
    capacity_type  = string
    desired_size   = number
    max_size       = number
    min_size       = number
    labels         = map(string)
    taint_key      = string
    taint_value    = string
    taint_effect   = string
  }))
  default = {
    "system" = {
      ami_type       = "AL2_x86_64"
      instance_types = ["m6i.large", "m6a.large"]
      capacity_type  = "ON_DEMAND"
      desired_size   = 2
      max_size       = 4
      min_size       = 2
      labels         = { "node-role" = "system" }
      taint_key      = "CriticalAddonsOnly"
      taint_value    = "true"
      taint_effect   = "NO_SCHEDULE"
    }
  }
}
