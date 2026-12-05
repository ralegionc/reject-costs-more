output "public_ip" {
  value = oci_core_instance.rcm.public_ip
}

output "site_address" {
  description = "Put this in SITE_ADDRESS and PUBLIC_URL (with https://) in .env."
  value       = "${replace(oci_core_instance.rcm.public_ip, ".", "-")}.sslip.io"
}

output "ssh" {
  value = "ssh ubuntu@${oci_core_instance.rcm.public_ip}"
}
