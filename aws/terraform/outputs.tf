output "cloud_target" {
  value = "aws"
}

output "aws_region" {
  value = local.region
}

output "aws_account_id" {
  value = local.account_id
}

output "aws_secrets_prefix" {
  value = "${local.name}-${random_string.suffix.result}"
}

output "aws_openrouter_secret_name" {
  value = aws_secretsmanager_secret.openrouter.name
}

output "aws_openrouter_secret_arn" {
  value = aws_secretsmanager_secret.openrouter.arn
}

output "aws_s3_knowledge_bucket" {
  value = aws_s3_bucket.knowledge.bucket
}

output "aws_opensearch_collection_arn" {
  value = aws_opensearchserverless_collection.kb.arn
}

output "aws_opensearch_collection_endpoint" {
  value = aws_opensearchserverless_collection.kb.collection_endpoint
}

output "aws_opensearch_collection_name" {
  value = aws_opensearchserverless_collection.kb.name
}

output "aws_bedrock_kb_role_arn" {
  value = aws_iam_role.bedrock_kb.arn
}

output "aws_agent_runtime_role_arn" {
  value = aws_iam_role.agent_runtime.arn
}

output "aws_kb_index_name" {
  value = "bedrock-knowledge-base-default-index"
}

output "helm_values_snippet" {
  value = {
    cloudTarget = "aws"
    aws = {
      region           = local.region
      secretsPrefix    = "${local.name}-${random_string.suffix.result}"
      knowledgeBucket  = aws_s3_bucket.knowledge.bucket
      aossCollection   = aws_opensearchserverless_collection.kb.name
      bedrockKbRoleArn = aws_iam_role.bedrock_kb.arn
      agentRuntimeRole = aws_iam_role.agent_runtime.arn
    }
  }
}
