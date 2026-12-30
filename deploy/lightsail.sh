#!/bin/sh
# Sets up the public demo on a small Ubuntu 24.04 server (Amazon Lightsail): installs the app from the
# public repository and keeps it running on port 80, with sample data only.
# Runs by itself when the server first starts. Run it again, as root, to finish a setup that stopped or
# to update the app: every step can be repeated. A run sends all visitors back to the start of the demo.
set -eux  # plain sh: Lightsail may not run this with bash
export DEBIAN_FRONTEND=noninteractive
cd /  # the app's own user must be able to read the current folder

# 512 MB is plenty to run the app, but installing it needs some room.
if ! grep -q "^/swapfile " /etc/fstab; then
    fallocate -l 1G /swapfile
    chmod 600 /swapfile
    mkswap /swapfile
    swapon /swapfile
    echo "/swapfile none swap sw 0 0" >> /etc/fstab
fi

apt-get -o DPkg::Lock::Timeout=300 update
apt-get -o DPkg::Lock::Timeout=300 install -y git python3-venv
id demo || useradd --system --create-home --home-dir /srv/rift demo
if [ -d /srv/rift/app/.git ]; then
    sudo -u demo git -C /srv/rift/app pull --ff-only
else
    sudo -u demo git clone --depth 1 https://github.com/viraj-dhanushka/rift-tessera.git /srv/rift/app
fi
sudo -u demo python3 -m venv /srv/rift/venv
sudo -u demo /srv/rift/venv/bin/pip install --no-cache-dir --timeout 60 --retries 10 -e /srv/rift/app

# One worker only: visitors' drafts live in this process's memory.
# CloudFront reuses a quiet connection for 5 seconds. The app must not close it first, or a click can fail with a 502.
cat > /etc/systemd/system/rift.service <<'UNIT'
[Unit]
Description=Rift Tessera public demo
After=network-online.target
Wants=network-online.target

[Service]
User=demo
WorkingDirectory=/srv/rift/app
Environment=RIFT_DATA=sample RIFT_PUBLIC=1 PYTHONUNBUFFERED=1
ExecStart=/srv/rift/venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 80 --workers 1 --timeout-keep-alive 75 --no-server-header
AmbientCapabilities=CAP_NET_BIND_SERVICE
NoNewPrivileges=yes
ProtectSystem=full
PrivateTmp=yes
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable rift
systemctl restart rift
