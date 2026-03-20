/**
 * EKS Cluster Module — Production-grade with Karpenter, IRSA, and multi-AZ node groups
 * Demonstrates: Kubernetes cluster management at scale, Terraform IaC, developer platform patterns
 */

terraform {
  required_version = ">= 1.5.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 2.23"
    }
    helm = {
      source  = "hashicorp/helm"
      version = "~> 2.11"
    }
  }
}

# --- EKS Cluster ---
resource "aws_eks_cluster" "platform" {
  name     = var.cluster_name
  version  = var.kubernetes_version
  role_arn = aws_iam_role.eks_cluster.arn

  vpc_config {
    subnet_ids              = var.private_subnet_ids
    endpoint_private_access = true
    endpoint_public_access  = var.enable_public_endpoint
    security_group_ids      = [aws_security_group.cluster.id]
  }

  encryption_config {
    resources = ["secrets"]
    provider {
      key_arn = aws_kms_key.eks.arn
    }
  }

  enabled_cluster_log_types = ["api", "audit", "authenticator", "controllerManager", "scheduler"]

  tags = merge(var.common_tags, {
    Name = var.cluster_name
  })

  depends_on = [
    aws_iam_role_policy_attachment.eks_cluster_policy,
    aws_cloudwatch_log_group.eks,
  ]
}

# --- KMS key for secrets encryption ---
resource "aws_kms_key" "eks" {
  description             = "EKS cluster ${var.cluster_name} secrets encryption"
  deletion_window_in_days = 7
  enable_key_rotation     = true

  tags = var.common_tags
}

# --- CloudWatch log group ---
resource "aws_cloudwatch_log_group" "eks" {
  name              = "/aws/eks/${var.cluster_name}/cluster"
  retention_in_days = 30
  tags              = var.common_tags
}

# --- OIDC Provider (for IRSA — IAM Roles for Service Accounts) ---
data "tls_certificate" "eks" {
  url = aws_eks_cluster.platform.identity[0].oidc[0].issuer
}

resource "aws_iam_openid_connect_provider" "eks" {
  client_id_list  = ["sts.amazonaws.com"]
  thumbprint_list = [data.tls_certificate.eks.certificates[0].sha1_fingerprint]
  url             = aws_eks_cluster.platform.identity[0].oidc[0].issuer
  tags            = var.common_tags
}

# --- Managed Node Groups (multi-AZ) ---
resource "aws_eks_node_group" "platform" {
  for_each = var.node_groups

  cluster_name    = aws_eks_cluster.platform.name
  node_group_name = each.key
  node_role_arn   = aws_iam_role.eks_node.arn
  subnet_ids      = var.private_subnet_ids

  ami_type       = each.value.ami_type
  instance_types = each.value.instance_types
  capacity_type  = each.value.capacity_type

  scaling_config {
    desired_size = each.value.desired_size
    max_size     = each.value.max_size
    min_size     = each.value.min_size
  }

  update_config {
    max_unavailable_percentage = 33
  }

  labels = merge(each.value.labels, {
    "node-group" = each.key
    "cluster"    = var.cluster_name
  })

  taint {
    key    = each.value.taint_key
    value  = each.value.taint_value
    effect = each.value.taint_effect
  }

  tags = merge(var.common_tags, {
    "karpenter.sh/discovery" = var.cluster_name
  })

  lifecycle {
    ignore_changes = [scaling_config[0].desired_size]
  }

  depends_on = [
    aws_iam_role_policy_attachment.eks_node_policy,
    aws_iam_role_policy_attachment.eks_cni_policy,
    aws_iam_role_policy_attachment.eks_container_registry,
  ]
}

# --- Karpenter NodePool for dynamic autoscaling ---
resource "helm_release" "karpenter" {
  name             = "karpenter"
  namespace        = "kube-system"
  repository       = "oci://public.ecr.aws/karpenter"
  chart            = "karpenter"
  version          = var.karpenter_version
  create_namespace = false

  set {
    name  = "settings.clusterName"
    value = aws_eks_cluster.platform.name
  }

  set {
    name  = "settings.interruptionQueue"
    value = aws_sqs_queue.karpenter_interruption.name
  }

  set {
    name  = "serviceAccount.annotations.eks\\.amazonaws\\.com/role-arn"
    value = aws_iam_role.karpenter.arn
  }

  depends_on = [aws_eks_node_group.platform]
}

# --- Karpenter interruption SQS queue ---
resource "aws_sqs_queue" "karpenter_interruption" {
  name                      = "${var.cluster_name}-karpenter-interruption"
  message_retention_seconds = 300
  tags                      = var.common_tags
}

# --- Outputs ---
output "cluster_endpoint"          { value = aws_eks_cluster.platform.endpoint }
output "cluster_name"              { value = aws_eks_cluster.platform.name }
output "cluster_ca_certificate"    { value = aws_eks_cluster.platform.certificate_authority[0].data }
output "oidc_provider_arn"         { value = aws_iam_openid_connect_provider.eks.arn }
output "oidc_provider_url"         { value = aws_iam_openid_connect_provider.eks.url }
output "cluster_security_group_id" { value = aws_security_group.cluster.id }
