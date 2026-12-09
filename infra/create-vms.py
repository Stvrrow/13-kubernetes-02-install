#!/usr/bin/env python3
"""Пять KVM-ВМ с cloud-init, отдельной сетью и отдельным SSH-ключом."""
from pathlib import Path
import os
import subprocess

base = Path(__file__).resolve().parents[1]
local = base / '.local'
image = local / 'images/focal-server-cloudimg-amd64.img'
key = local / 'ssh/id_ed25519'
key.parent.mkdir(parents=True, exist_ok=True)
if not key.exists():
    subprocess.run(['ssh-keygen', '-t', 'ed25519', '-N', '', '-C', 'netology-k8s-32', '-f', str(key)], check=True)
public = key.with_suffix('.pub').read_text().strip()
hosts = [('master-1', 10, 3072)] + [(f'worker-{i}', 10+i, 2048) for i in range(1, 5)]
for name, suffix, memory in hosts:
    directory = local / 'vms' / name
    directory.mkdir(parents=True, exist_ok=True)
    disk = directory / 'disk.qcow2'
    if not disk.exists():
        subprocess.run(['qemu-img', 'create', '-f', 'qcow2', '-F', 'qcow2', '-b', str(image), str(disk), '20G'], check=True)
    user_data = directory / 'user-data'
    user_data.write_text(f'''#cloud-config
hostname: {name}
manage_etc_hosts: true
users:
  - default
  - name: ubuntu
    groups: [sudo]
    shell: /bin/bash
    sudo: ALL=(ALL) NOPASSWD:ALL
    lock_passwd: true
    ssh_authorized_keys:
      - {public}
ssh_pwauth: false
disable_root: true
package_update: false
write_files:
  - path: /etc/hosts
    append: true
    content: |
      192.168.32.10 master-1
      192.168.32.11 worker-1
      192.168.32.12 worker-2
      192.168.32.13 worker-3
      192.168.32.14 worker-4
''')
    (directory/'meta-data').write_text(f'instance-id: netology32-{name}\nlocal-hostname: {name}\n')
    network = directory / 'network-config'
    network.write_text(f'''version: 2
ethernets:
  ens3:
    match:
      macaddress: "52:54:00:32:00:{suffix:02x}"
    set-name: ens3
    addresses: [192.168.32.{suffix}/24]
    gateway4: 192.168.32.1
    nameservers:
      addresses: [1.1.1.1, 8.8.8.8]
''')
    seed = directory/'seed.iso'
    subprocess.run(['cloud-localds', '--network-config', str(network), str(seed), str(user_data), str(directory/'meta-data')], check=True)
    pidfile = directory/'qemu.pid'
    if pidfile.exists() and Path('/proc/'+pidfile.read_text().strip()).exists():
        print(f'{name}: already running')
        continue
    subprocess.run([
        'qemu-system-x86_64', '-name', 'netology32-'+name,
        '-enable-kvm', '-cpu', 'host', '-smp', '2', '-m', str(memory),
        '-drive', f'file={disk},if=virtio,format=qcow2,cache=writeback',
        '-drive', f'file={seed},media=cdrom,readonly=on',
        '-netdev', f'tap,id=net0,ifname=nk32tap{suffix},script=no,downscript=no',
        '-device', f'virtio-net-pci,netdev=net0,mac=52:54:00:32:00:{suffix:02x}',
        '-display', 'none', '-serial', f'file:{directory}/serial.log',
        '-monitor', f'unix:{directory}/monitor.sock,server,nowait',
        '-daemonize', '-pidfile', str(pidfile),
    ], check=True)
    print(f'{name}: 192.168.32.{suffix}, 2 vCPU, {memory} MiB, 20 GiB')
