#!/usr/bin/env bash
set -euo pipefail
exec 9>/run/netology32-prepare.lock
flock -w 300 9
export DEBIAN_FRONTEND=noninteractive
swapoff -a
sed -ri '/\sswap\s/s/^#?/#/' /etc/fstab
cat > /etc/modules-load.d/kubernetes.conf <<'EOF'
overlay
br_netfilter
EOF
modprobe overlay
modprobe br_netfilter
cat > /etc/sysctl.d/99-kubernetes.conf <<'EOF'
net.bridge.bridge-nf-call-iptables = 1
net.bridge.bridge-nf-call-ip6tables = 1
net.ipv4.ip_forward = 1
EOF
sysctl -p /etc/sysctl.d/99-kubernetes.conf >/dev/null
apt-get -o Acquire::Retries=3 -o Acquire::http::Timeout=30 update -qq
apt-get install -y --no-install-recommends ca-certificates curl gpg containerd conntrack socat ebtables ethtool ipset
mkdir -p /etc/containerd
containerd config default > /etc/containerd/config.toml
sed -i 's/SystemdCgroup = false/SystemdCgroup = true/' /etc/containerd/config.toml
systemctl enable --now containerd
systemctl restart containerd
mkdir -p /etc/apt/keyrings
curl -fsSL --retry 3 https://pkgs.k8s.io/core:/stable:/v1.34/deb/Release.key | gpg --dearmor --yes -o /etc/apt/keyrings/kubernetes-apt-keyring.gpg
echo 'deb [signed-by=/etc/apt/keyrings/kubernetes-apt-keyring.gpg] https://pkgs.k8s.io/core:/stable:/v1.34/deb/ /' > /etc/apt/sources.list.d/kubernetes.list
apt-get -o Acquire::Retries=3 -o Acquire::https::Timeout=30 update -qq
KUBE_VERSION=${KUBE_VERSION:-1.34.13-1.1}
apt-get install -y kubelet="$KUBE_VERSION" kubeadm="$KUBE_VERSION" kubectl="$KUBE_VERSION" cri-tools=1.34.0-1.1
apt-mark hold kubelet kubeadm kubectl
NODE_IP=$(ip -4 -o address show ens3 | awk '{print $4}' | cut -d/ -f1)
echo "KUBELET_EXTRA_ARGS=--node-ip=$NODE_IP" > /etc/default/kubelet
cat > /etc/crictl.yaml <<'EOF'
runtime-endpoint: unix:///run/containerd/containerd.sock
image-endpoint: unix:///run/containerd/containerd.sock
timeout: 30
debug: false
EOF
systemctl enable kubelet
printf '\nPREPARED: %s (%s)\n' "$(hostname)" "$NODE_IP"
containerd --version
kubeadm version -o short
