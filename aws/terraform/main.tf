data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  name       = lower(replace(var.prefix, "_", ""))
  account_id = data.aws_caller_identity.current.account_id
  region     = data.aws_region.current.name
}

resource "random_string" "suffix" {
  length  = 4
  upper   = false
  special = false
}

# --- Secrets Manager (Azure Key Vault analogue) ---
resource "aws_secretsmanager_secret" "openrouter" {
  name                    = "${local.name}-${random_string.suffix.result}/OPENROUTER-API-KEY"
  recovery_window_in_days = 0
  tags                    = var.tags
}

resource "aws_secretsmanager_secret_version" "openrouter" {
  secret_id     = aws_secretsmanager_secret.openrouter.id
  secret_string = "replace-me"

  lifecycle {
    ignore_changes = [secret_string]
  }
}

# --- Knowledge corpus bucket (Bedrock KB data source) ---
resource "aws_s3_bucket" "knowledge" {
  bucket = "${local.name}-${random_string.suffix.result}-knowledge"
  tags   = var.tags
}

resource "aws_s3_bucket_public_access_block" "knowledge" {
  bucket                  = aws_s3_bucket.knowledge.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "knowledge" {
  bucket = aws_s3_bucket.knowledge.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# --- OpenSearch Serverless (vector store for Bedrock Knowledge Base) ---
resource "aws_opensearchserverless_security_policy" "kb_encryption" {
  name = "${local.name}${random_string.suffix.result}-enc"
  type = "encryption"
  policy = jsonencode({
    Rules = [{
      Resource     = ["collection/${local.name}-${random_string.suffix.result}-kb"]
      ResourceType = "collection"
    }]
    AWSOwnedKey = true
  })
}

resource "aws_opensearchserverless_security_policy" "kb_network" {
  name = "${local.name}${random_string.suffix.result}-net"
  type = "network"
  policy = jsonencode([{
    Rules = [
      {
        ResourceType = "collection"
        Resource     = ["collection/${local.name}-${random_string.suffix.result}-kb"]
      },
      {
        ResourceType = "dashboard"
        Resource     = ["collection/${local.name}-${random_string.suffix.result}-kb"]
      }
    ]
    AllowFromPublic = true
  }])
}

resource "aws_opensearchserverless_collection" "kb" {
  name = "${local.name}-${random_string.suffix.result}-kb"
  type = "VECTORSEARCH"
  tags = var.tags

  depends_on = [
    aws_opensearchserverless_security_policy.kb_encryption,
    aws_opensearchserverless_security_policy.kb_network,
  ]
}

# --- IAM for Bedrock KB + AgentCore Memory ---
data "aws_iam_policy_document" "bedrock_kb_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["bedrock.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_iam_role" "bedrock_kb" {
  name               = "${local.name}-${random_string.suffix.result}-bedrock-kb"
  assume_role_policy = data.aws_iam_policy_document.bedrock_kb_assume.json
  tags               = var.tags
}

data "aws_iam_policy_document" "bedrock_kb" {
  statement {
    sid    = "S3List"
    effect = "Allow"
    actions = [
      "s3:ListBucket",
      "s3:GetBucketLocation",
    ]
    resources = [aws_s3_bucket.knowledge.arn]
  }

  statement {
    sid       = "S3Get"
    effect    = "Allow"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.knowledge.arn}/*"]
  }

  statement {
    sid    = "AOSS"
    effect = "Allow"
    actions = [
      "aoss:APIAccessAll",
    ]
    resources = [aws_opensearchserverless_collection.kb.arn]
  }

  statement {
    sid    = "BedrockModels"
    effect = "Allow"
    actions = [
      "bedrock:InvokeModel",
      "bedrock:InvokeModelWithResponseStream",
    ]
    resources = [
      "arn:aws:bedrock:${local.region}::foundation-model/*",
      "arn:aws:bedrock:${local.region}:${local.account_id}:inference-profile/*",
    ]
  }
}

resource "aws_iam_role_policy" "bedrock_kb" {
  name   = "bedrock-kb-access"
  role   = aws_iam_role.bedrock_kb.id
  policy = data.aws_iam_policy_document.bedrock_kb.json
}

resource "aws_opensearchserverless_access_policy" "kb_data" {
  name = "${local.name}${random_string.suffix.result}-data"
  type = "data"
  policy = jsonencode([{
    Rules = [
      {
        ResourceType = "index"
        Resource     = ["index/${local.name}-${random_string.suffix.result}-kb/*"]
        Permission = [
          "aoss:CreateIndex",
          "aoss:DeleteIndex",
          "aoss:UpdateIndex",
          "aoss:DescribeIndex",
          "aoss:ReadDocument",
          "aoss:WriteDocument",
        ]
      },
      {
        ResourceType = "collection"
        Resource     = ["collection/${local.name}-${random_string.suffix.result}-kb"]
        Permission = [
          "aoss:CreateCollectionItems",
          "aoss:DeleteCollectionItems",
          "aoss:UpdateCollectionItems",
          "aoss:DescribeCollectionItems",
        ]
      }
    ]
    Principal = [
      aws_iam_role.bedrock_kb.arn,
      aws_iam_role.agent_runtime.arn,
      "arn:aws:iam::${local.account_id}:root",
    ]
  }])
  # agent_runtime is declared later; use depends_on once roles exist — see note below
  depends_on = [aws_opensearchserverless_collection.kb]
}

# Caller identity for AgentCore / Bedrock data-plane from local start scripts
data "aws_iam_policy_document" "agent_runtime_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${local.account_id}:root"]
    }
  }
}

resource "aws_iam_role" "agent_runtime" {
  name               = "${local.name}-${random_string.suffix.result}-agent-runtime"
  assume_role_policy = data.aws_iam_policy_document.agent_runtime_assume.json
  tags               = var.tags
}

data "aws_iam_policy_document" "agent_runtime" {
  statement {
    sid    = "Secrets"
    effect = "Allow"
    actions = [
      "secretsmanager:GetSecretValue",
      "secretsmanager:DescribeSecret",
    ]
    resources = [aws_secretsmanager_secret.openrouter.arn]
  }

  statement {
    sid    = "AgentCoreMemory"
    effect = "Allow"
    actions = [
      "bedrock-agentcore:*",
      "bedrock-agentcore-control:*",
    ]
    resources = ["*"]
  }

  statement {
    sid    = "BedrockKB"
    effect = "Allow"
    actions = [
      "bedrock:Retrieve",
      "bedrock:RetrieveAndGenerate",
      "bedrock:InvokeModel",
      "bedrock:GetKnowledgeBase",
      "bedrock:ListKnowledgeBases",
      "bedrock:CreateKnowledgeBase",
      "bedrock:CreateDataSource",
      "bedrock:StartIngestionJob",
      "bedrock:GetIngestionJob",
      "bedrock:ListDataSources",
      "bedrock:AssociateAgentKnowledgeBase",
    ]
    resources = ["*"]
  }

  statement {
    sid       = "PassKBRole"
    effect    = "Allow"
    actions   = ["iam:PassRole"]
    resources = [aws_iam_role.bedrock_kb.arn]
  }

  statement {
    sid    = "S3Knowledge"
    effect = "Allow"
    actions = [
      "s3:ListBucket",
      "s3:GetObject",
      "s3:PutObject",
      "s3:DeleteObject",
    ]
    resources = [
      aws_s3_bucket.knowledge.arn,
      "${aws_s3_bucket.knowledge.arn}/*",
    ]
  }

  statement {
    sid       = "AOSS"
    effect    = "Allow"
    actions   = ["aoss:*"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "agent_runtime" {
  name   = "agent-runtime-access"
  role   = aws_iam_role.agent_runtime.id
  policy = data.aws_iam_policy_document.agent_runtime.json
}
