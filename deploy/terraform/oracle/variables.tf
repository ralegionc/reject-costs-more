variable "region" {
  description = "Your home region. Montreal is ca-montreal-1, Toronto is ca-toronto-1."
  type        = string
  default     = "ca-montreal-1"
}

variable "tenancy_ocid" { type = string }
variable "user_ocid" { type = string }
variable "api_key_fingerprint" { type = string }
variable "api_private_key_path" { type = string }

variable "ssh_public_key_path" {
  description = "Public half of the SSH key you will log in with."
  type        = string
}

variable "ssh_allowed_cidr" {
  description = "Who may SSH in, e.g. your home IP as 203.0.113.7/32."
  type        = string
}

variable "availability_domain_index" {
  description = "Try 1 or 2 if the first availability domain reports no A1 capacity."
  type        = number
  default     = 0
}

variable "ocpus" {
  type    = number
  default = 2
  validation {
    condition     = var.ocpus >= 1 && var.ocpus <= 4
    error_message = "Always Free covers 1 to 4 OCPUs."
  }
}

variable "memory_gb" {
  type    = number
  default = 12
  validation {
    condition     = var.memory_gb >= 6 && var.memory_gb <= 24
    error_message = "Always Free covers up to 24 GB; under 6 GB is too little for Chromium plus Postgres."
  }
}

variable "boot_volume_gb" {
  type    = number
  default = 100
  validation {
    condition     = var.boot_volume_gb >= 50 && var.boot_volume_gb <= 200
    error_message = "Always Free covers 200 GB of block storage in total."
  }
}
