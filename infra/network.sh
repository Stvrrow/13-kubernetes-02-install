#!/usr/bin/env bash
set -euo pipefail
bridge=nk32br0
if ! ip link show "$bridge" >/dev/null 2>&1; then
  ip link add "$bridge" type bridge
  ip address add 192.168.32.1/24 dev "$bridge"
fi
ip link set "$bridge" up
sysctl -w net.ipv4.ip_forward=1
for i in 10 11 12 13 14; do
  tap="nk32tap$i"
  if ! ip link show "$tap" >/dev/null 2>&1; then
    ip tuntap add dev "$tap" mode tap user "${SUDO_USER:-strelnikovam}"
  fi
  ip link set "$tap" master "$bridge"
  ip link set "$tap" up
done
iptables -t nat -C POSTROUTING -s 192.168.32.0/24 ! -o "$bridge" -j MASQUERADE 2>/dev/null ||
  iptables -t nat -A POSTROUTING -s 192.168.32.0/24 ! -o "$bridge" -j MASQUERADE
iptables -C FORWARD -i "$bridge" -s 192.168.32.0/24 -j ACCEPT 2>/dev/null ||
  iptables -I FORWARD 1 -i "$bridge" -s 192.168.32.0/24 -j ACCEPT
iptables -C FORWARD -o "$bridge" -d 192.168.32.0/24 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT 2>/dev/null ||
  iptables -I FORWARD 1 -o "$bridge" -d 192.168.32.0/24 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
