#!/usr/bin/env python3
"""Подготовка узлов по SSH; режимы prepare, init, join."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import subprocess
import sys
import time

base = Path(__file__).resolve().parents[1]
local = base/'.local'
logs = local/'install-logs'
logs.mkdir(parents=True, exist_ok=True)
SSH = ['ssh', '-i', str(local/'ssh/id_ed25519'), '-o', 'IdentitiesOnly=yes',
       '-o', 'StrictHostKeyChecking=accept-new', '-o', f'UserKnownHostsFile={local}/ssh/known_hosts',
       '-o', 'ConnectTimeout=5', '-o', 'LogLevel=ERROR']
SCP = ['scp', '-i', str(local/'ssh/id_ed25519'), '-o', 'IdentitiesOnly=yes',
       '-o', 'StrictHostKeyChecking=accept-new', '-o', f'UserKnownHostsFile={local}/ssh/known_hosts',
       '-o', 'LogLevel=ERROR']
HOSTS = [('master-1','192.168.32.10')] + [(f'worker-{i}',f'192.168.32.{10+i}') for i in range(1,5)]


def run(host, command, **kwargs):
    return subprocess.run(SSH+['ubuntu@'+host, command], check=True, **kwargs)


def prepare(item):
    name, host = item
    for _ in range(90):
        result = subprocess.run(SSH+['ubuntu@'+host, 'true'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if result.returncode == 0:
            break
        time.sleep(2)
    else:
        raise RuntimeError(f'{name}: SSH unavailable')
    run(host, 'cloud-init status --wait', stdout=subprocess.DEVNULL)
    remote = '/tmp/netology32-prepare-' + str(time.time_ns()) + '.sh'
    subprocess.run(SCP+[str(base/'infra/prepare-node.sh'),f'ubuntu@{host}:{remote}'],check=True)
    log = logs/f'prepare-{name}.txt'
    with log.open('w') as stream:
        run(host, 'sudo bash '+remote+'; result=$?; rm '+remote+'; exit $result', stdout=stream, stderr=subprocess.STDOUT)
    print(name+': prepared', flush=True)


def initialize():
    host = HOSTS[0][1]
    subprocess.run(SCP+[str(base/'infra/kubeadm-init.yaml'),f'ubuntu@{host}:/tmp/kubeadm-init.yaml'],check=True)
    with (local/'kubeadm-init.log').open('w') as stream:
        run(host, 'sudo kubeadm init --config /tmp/kubeadm-init.yaml', stdout=stream, stderr=subprocess.STDOUT)
    config = run(host, 'sudo cat /etc/kubernetes/admin.conf', capture_output=True, text=True).stdout
    (base/'.kubeconfig').write_text(config)
    (base/'.kubeconfig').chmod(0o600)
    token = run(host, 'sudo kubeadm token create --ttl 2h --print-join-command', capture_output=True, text=True).stdout.strip()
    (local/'join.sh').write_text('#!/bin/bash\nset -e\n'+token+' --cri-socket unix:///run/containerd/containerd.sock\n')
    (local/'join.sh').chmod(0o600)
    print('master-1: kubeadm init completed; credentials saved privately', flush=True)


def join(item):
    name, host = item
    subprocess.run(SCP+[str(local/'join.sh'),f'ubuntu@{host}:/tmp/kubeadm-join.sh'],check=True)
    with (logs/f'join-{name}.txt').open('w') as stream:
        run(host, 'sudo bash /tmp/kubeadm-join.sh && rm /tmp/kubeadm-join.sh', stdout=stream, stderr=subprocess.STDOUT)
    print(name+': joined',flush=True)


if __name__ == '__main__':
    mode=sys.argv[1]
    if mode=='prepare':
        with ThreadPoolExecutor(max_workers=5) as pool:
            list(pool.map(prepare, HOSTS))
    elif mode=='init':
        initialize()
    elif mode=='join':
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(join, HOSTS[1:]))
    else:
        raise SystemExit('Unknown mode')
