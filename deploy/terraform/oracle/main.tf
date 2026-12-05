# Creates the Always Free server described in deploy/oracle/README.md: a network that allows
# SSH from your IP and web traffic from anywhere, and one Ampere A1 VM running cloud-init.

terraform {
  required_version = ">= 1.6"
  required_providers {
    oci = { source = "oracle/oci", version = "~> 6.0" }
  }
}

provider "oci" {
  region           = var.region
  tenancy_ocid     = var.tenancy_ocid
  user_ocid        = var.user_ocid
  fingerprint      = var.api_key_fingerprint
  private_key_path = var.api_private_key_path
}

data "oci_identity_availability_domains" "ads" {
  compartment_id = var.tenancy_ocid
}

# Newest Canonical Ubuntu 24.04 image built for ARM (aarch64) that fits the A1 shape.
data "oci_core_images" "ubuntu_arm" {
  compartment_id           = var.tenancy_ocid
  operating_system         = "Canonical Ubuntu"
  operating_system_version = "24.04"
  shape                    = "VM.Standard.A1.Flex"
  sort_by                  = "TIMECREATED"
  sort_order               = "DESC"
}

resource "oci_core_vcn" "rcm" {
  compartment_id = var.tenancy_ocid
  cidr_blocks    = ["10.0.0.0/16"]
  display_name   = "rcm-vcn"
  dns_label      = "rcm"
}

resource "oci_core_internet_gateway" "rcm" {
  compartment_id = var.tenancy_ocid
  vcn_id         = oci_core_vcn.rcm.id
  display_name   = "rcm-igw"
}

resource "oci_core_route_table" "rcm" {
  compartment_id = var.tenancy_ocid
  vcn_id         = oci_core_vcn.rcm.id
  display_name   = "rcm-routes"
  route_rules {
    destination       = "0.0.0.0/0"
    network_entity_id = oci_core_internet_gateway.rcm.id
  }
}

resource "oci_core_security_list" "rcm" {
  compartment_id = var.tenancy_ocid
  vcn_id         = oci_core_vcn.rcm.id
  display_name   = "rcm-firewall"

  egress_security_rules {
    destination = "0.0.0.0/0"
    protocol    = "all"
  }

  ingress_security_rules {
    description = "SSH from your own IP only"
    source      = var.ssh_allowed_cidr
    protocol    = "6"
    tcp_options {
      min = 22
      max = 22
    }
  }

  dynamic "ingress_security_rules" {
    for_each = [80, 443]
    content {
      description = "Web"
      source      = "0.0.0.0/0"
      protocol    = "6"
      tcp_options {
        min = ingress_security_rules.value
        max = ingress_security_rules.value
      }
    }
  }
}

resource "oci_core_subnet" "rcm" {
  compartment_id    = var.tenancy_ocid
  vcn_id            = oci_core_vcn.rcm.id
  cidr_block        = "10.0.1.0/24"
  display_name      = "rcm-public"
  dns_label         = "pub"
  route_table_id    = oci_core_route_table.rcm.id
  security_list_ids = [oci_core_security_list.rcm.id]
}

resource "oci_core_instance" "rcm" {
  compartment_id      = var.tenancy_ocid
  availability_domain = data.oci_identity_availability_domains.ads.availability_domains[var.availability_domain_index].name
  display_name        = "reject-costs-more"
  shape               = "VM.Standard.A1.Flex"

  # Always Free allows up to 4 OCPUs and 24 GB in total across A1 instances.
  shape_config {
    ocpus         = var.ocpus
    memory_in_gbs = var.memory_gb
  }

  source_details {
    source_type             = "image"
    source_id               = data.oci_core_images.ubuntu_arm.images[0].id
    boot_volume_size_in_gbs = var.boot_volume_gb
  }

  create_vnic_details {
    subnet_id        = oci_core_subnet.rcm.id
    assign_public_ip = true
  }

  metadata = {
    ssh_authorized_keys = file(var.ssh_public_key_path)
    user_data           = base64encode(file("${path.module}/../../oracle/cloud-init.yaml"))
  }

  lifecycle {
    ignore_changes = [source_details[0].source_id] # do not rebuild the server when a newer image appears
  }
}
