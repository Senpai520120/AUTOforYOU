variable "region" {
  description = "AWS region"
  type        = string
  default     = "eu-central-1"
}

variable "instance_type" {
  description = "Instance type"
  type        = string
  default     = "m7i-flex.large"
}

variable "key_name" {
  description = "Name of an existing key pair in AWS (do not create it)"
  type        = string
  default     = "autoforyou-ec2"
}

variable "root_volume_size" {
  description = "Root disk size, GB"
  type        = number
  default     = 40
}

variable "ssh_cidr" {
  description = "CIDR allowed to SSH (port 22), for example 1.2.3.4/32"
  type        = string

  validation {
    condition     = can(cidrhost(var.ssh_cidr, 0))
    error_message = "ssh_cidr must be a valid CIDR, for example 1.2.3.4/32."
  }
}
