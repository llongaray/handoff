#!/usr/bin/env bash
set -euo pipefail

# Instala Docker somente na distribuição WSL que executa este script.
# Não use este script em Ubuntu-22.04 nem no Docker Desktop.

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y ca-certificates curl git make openssl python3

install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc

. /etc/os-release
printf 'Types: deb\nURIs: https://download.docker.com/linux/ubuntu\nSuites: %s\nComponents: stable\nArchitectures: %s\nSigned-By: /etc/apt/keyrings/docker.asc\n' \
  "${UBUNTU_CODENAME:-$VERSION_CODENAME}" "$(dpkg --print-architecture)" \
  > /etc/apt/sources.list.d/docker.sources

apt-get update -qq
apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

# A distro ARAY-Vexa não é iniciada no boot do Windows. Habilitar o serviço aqui
# permite que o Engine e containers persistentes voltem quando o operador abrir a distro.
systemctl disable --now docker.service docker.socket containerd.service >/dev/null 2>&1 || true
systemctl start docker.service

engine_version="$(docker version --format '{{.Server.Version}}')"
dpkg --compare-versions "$engine_version" ge 26.0.0 || {
  echo 'Docker Engine <26; Vexa Compose não pode ser executado.' >&2
  exit 1
}
docker compose version --short
docker run --rm hello-world >/dev/null
echo "Docker Engine ${engine_version} validado na distro isolada."

systemctl stop docker.service
systemctl disable docker.socket containerd.service >/dev/null 2>&1 || true
systemctl enable docker.service >/dev/null
echo "Docker Engine ${engine_version} validado; daemon parado e habilitado apenas no boot de ARAY-Vexa."
