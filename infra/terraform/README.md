# Terraform: temporary AUTOforYOU server (AWS EC2)

> Nothing is created right now: the server was deleted on 2026-11-17. The production server is planned on Hetzner (`docs/LAUNCH_CHECKLIST.md`).

## What gets created
- EC2 `m7i-flex.large`, Ubuntu 24.04 (fresh Canonical AMI), root gp3 40 GB, encryption, IMDSv2.
- Security group `autoforyou-web-tf` (default VPC): 80/443 from anywhere, 22 only from `ssh_cidr`.
- Elastic IP attached to the instance.
- Key pair `autoforyou-ec2` must already exist in AWS (Terraform does not create it).
- Docker, deployment and secrets are not part of Terraform (no user_data).

## Commands
```
cd infra/terraform
copy terraform.tfvars.example terraform.tfvars   # enter your own ssh_cidr
terraform init
terraform plan
terraform apply
terraform destroy
```
Your IP: `curl https://checkip.amazonaws.com` (in tfvars — `1.2.3.4/32`).

## State
State is local (`terraform.tfstate`), not in git. It holds only the IP and ids, so losing it is not a disaster, but without it `destroy` would have to be done by hand in the console/CLI. `.terraform.lock.hcl` is committed.

## After apply
Follow `docs/DEPLOY_EC2_CHECKLIST.md`. The `.env` is located at `C:\Users\kirit\.ssh\autoforyou-ec2.env`:
update `DOMAIN`, `SITE_URL`, `ALLOWED_HOSTS` in it to the new address from the output `sslip_domain`.
After `destroy` and a new `apply` the IP will be different, so the sslip domain will be too.
