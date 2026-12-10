variable "prefix" {
  type        = string
  description = "Short name prefix for AWS resources"
  default     = "agentctx"
}

variable "region" {
  type        = string
  description = "AWS region"
  default     = "us-east-1"
}

variable "tags" {
  type = map(string)
  default = {
    project = "agent-context"
    managed = "terraform"
  }
}
