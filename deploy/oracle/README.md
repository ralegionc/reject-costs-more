# Deploying on Oracle Cloud Always Free

One free ARM server runs the whole stack with Docker Compose. Plan on about an hour the first time.

## 1. Create the account

Sign up at oracle.com/cloud/free. It asks for a credit card to verify your identity; Always Free resources do not charge it.

**Pick the home region carefully: it cannot be changed later, and Always Free servers only run there.** Choose
**Canada Southeast (Montreal)**. That keeps the crawler on a Quebec IP address, which matters because some sites only
show their banner to visitors from Quebec. Toronto is the fallback if Montreal keeps reporting no capacity.

Then do two things that keep it free and keep it running:

- **Upgrade to Pay As You Go** (Billing > Upgrade). It still costs $0 within the Always Free limits, but Oracle stops
  reclaiming servers that look idle. This one is idle most of the week, so without the upgrade it may be deleted.
- **Set a budget alert** at $1 (Billing > Budgets), so any accidental paid resource emails you at once.

## 2. Create the server

**Shortcut:** [../terraform/oracle](../terraform/oracle) creates everything in steps 2 and 3 with one command.
Create an API key (Profile > User settings > API keys), copy `terraform.tfvars.example` to `terraform.tfvars`, fill
it in, then `terraform init` and `terraform apply`. It prints the IP and the sslip.io address. Skip to step 4.

By hand instead: Compute > Instances > Create instance:

| Setting | Value |
|---|---|
| Image | Canonical Ubuntu 24.04 (the aarch64 build) |
| Shape | Ampere, VM.Standard.A1.Flex, 2 OCPUs and 12 GB memory (up to 4 and 24 are free) |
| Networking | Create a new VCN with a public subnet; assign a public IPv4 address |
| SSH keys | Upload your public key, or let Oracle generate a pair and download the private key |
| Boot volume | 100 GB (up to 200 GB is free) |
| Initialization script | Paste the contents of `cloud-init.yaml` from this folder |

"Out of capacity" errors are common for A1 in busy regions. Try again later, try another availability domain, or ask
for fewer OCPUs first and resize afterwards.

## 3. Open ports 80 and 443

Networking > Virtual cloud networks > your VCN > Security Lists > Default security list > Add ingress rules:

- Source `0.0.0.0/0`, TCP, destination port `80`
- Source `0.0.0.0/0`, TCP, destination port `443`

(Oracle has two firewalls: this one, and the server's own iptables, which `cloud-init.yaml` already opens.)

## 4. Pick an address

No domain needed: [sslip.io](https://sslip.io) turns your IP into one. If the public IP is `140.238.12.34`, the address
is `140-238-12-34.sslip.io`, and Caddy will get a free HTTPS certificate for it automatically. A real domain works the
same way: point an A record at the IP and use the domain instead.

## 5. Copy the app and start it

From PowerShell on your PC, in `D:\Useful\Github Uploads`:

```powershell
tar --exclude=.venv --exclude=node_modules --exclude=data --exclude=dist -czf rcm.tgz reject-costs-more
scp -i path\to\key rcm.tgz ubuntu@YOUR_IP:~
ssh -i path\to\key ubuntu@YOUR_IP
```

Once the repository is on GitHub, `git clone` on the server replaces the copy step.

On the server:

```bash
tar -xzf rcm.tgz && cd reject-costs-more
chmod +x deploy/backup.sh
cp .env.example .env
nano .env        # set POSTGRES_PASSWORD, ADMIN_TOKEN, SITE_ADDRESS, PUBLIC_URL (https://...), digest settings
docker compose up -d --build
docker compose logs -f worker
```

The first build takes a few minutes (Chromium alone is over 1 GB). As soon as the worker starts it loads the seed list
and begins the first weekly run, because none has run yet. You should see audits finish in the log within a minute,
and the first digest arrives when the run ends.

## 6. The weekly message

Pick one in `.env`, then `docker compose up -d` to apply:

- **Discord** (simplest): in a Discord server you own, Server settings > Integrations > Webhooks > New webhook, copy
  the URL into `DISCORD_WEBHOOK_URL`.
- **Email**: any SMTP account. With Gmail, turn on 2-step verification and create an app password; use
  `SMTP_HOST=smtp.gmail.com`, `SMTP_USER` your address, `SMTP_PASSWORD` the app password, `DIGEST_TO` where to send it.

Every digest is also saved in the `appdata` volume under `digests/`, so nothing is lost if a webhook breaks.

## 7. Optional extras

- **More sites:** set `SEED_LIST=quebec_sites.csv` in `.env` before the first start to load the Tranco-based list
  instead of the 40 hand-picked sites. (The seed is only read into an empty database.)
- **Sign in with GitHub** (lets visitors watch sites): github.com/settings/developers > New OAuth App, homepage
  `PUBLIC_URL`, callback `PUBLIC_URL/api/auth/callback`. Put the client ID and secret in `.env`, and set
  `SESSION_SECRET` to a long random string. Watch emails need the SMTP settings.
- **Monitoring:** `docker compose --profile monitoring up -d`, then from your PC
  `ssh -L 3000:localhost:3000 ubuntu@YOUR_IP` and open http://localhost:3000 (user `admin`, password
  `GRAFANA_PASSWORD`). The "Reject Costs More" dashboard is already set up.

## Everyday commands

```bash
docker compose ps                         # what is running
docker compose logs -f worker             # watch audits
docker compose up -d --build              # deploy after copying new code
docker compose exec db psql -U rcm rcm    # poke at the data
ls ~/backups                              # nightly database dumps
```
