output "public_ip" {
  description = "Server public Elastic IP"
  value       = aws_eip.server.public_ip
}

output "sslip_domain" {
  description = "sslip.io domain for this IP"
  value       = "${replace(aws_eip.server.public_ip, ".", "-")}.sslip.io"
}

output "ssh_command" {
  description = "SSH connection command (PowerShell)"
  value       = "C:\\Windows\\System32\\OpenSSH\\ssh.exe -i $env:USERPROFILE\\.ssh\\autoforyou-ec2.pem ubuntu@${aws_eip.server.public_ip}"
}

output "instance_id" {
  description = "Instance ID"
  value       = aws_instance.server.id
}
