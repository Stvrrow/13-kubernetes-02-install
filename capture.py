#!/usr/bin/env python3
"""Проверки живого кластера с сохранением вывода для отчёта."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

base = Path(__file__).resolve().parent
sys.path.insert(0, str(base/'infra'))
import provision

kubectl = str(base.parent/'12-kubernetes-03-run-applications/bin/kubectl')
os.environ['KUBECONFIG'] = str(base/'.kubeconfig')
stage = sys.argv[1]
transcript = []


def execute(command, shown=None):
    prompt = '$ ' + (shown or shlex.join(['kubectl' if x==kubectl else x for x in command]))
    print(prompt,flush=True)
    result = subprocess.run(command, cwd=base, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=60)
    print(result.stdout,flush=True)
    transcript.append(prompt+'\n'+result.stdout)
    if result.returncode:
        raise SystemExit(result.returncode)
    return result.stdout


def k(*args):
    return execute([kubectl]+list(args))


def ssh(host, command):
    return execute(provision.SSH+['ubuntu@'+host, command], 'ssh ubuntu@'+host+' '+shlex.quote(command))


if stage=='01-nodes':
    k('get','nodes','-o','wide')
    k('cluster-info')
    k('get','--raw=/readyz')
elif stage=='02-system':
    k('get','pods','-n','kube-system','-o','wide')
    k('get','daemonsets','-n','kube-system')
    k('get','daemonsets','-n','kube-flannel')
    k('get','pods','-n','kube-flannel','-o','wide')
elif stage=='03-runtime':
    k('get','nodes','-o','custom-columns=NAME:.metadata.name,OS:.status.nodeInfo.osImage,KERNEL:.status.nodeInfo.kernelVersion,RUNTIME:.status.nodeInfo.containerRuntimeVersion')
    for _,host in provision.HOSTS:
        ssh(host, 'hostname; systemctl is-active containerd; grep SystemdCgroup /etc/containerd/config.toml; swapon --noheadings')
elif stage=='04-etcd':
    k('-n','kube-system','get','pods','-l','component=etcd','-o','wide')
    etcd_args=['-n','kube-system','exec','etcd-master-1','--','etcdctl',
               '--endpoints=https://127.0.0.1:2379',
               '--cacert=/etc/kubernetes/pki/etcd/ca.crt',
               '--cert=/etc/kubernetes/pki/etcd/healthcheck-client.crt',
               '--key=/etc/kubernetes/pki/etcd/healthcheck-client.key']
    k(*etcd_args,'member','list','--write-out=table')
    k(*etcd_args,'endpoint','health')
    ssh('192.168.32.10', 'ls -1 /etc/kubernetes/manifests')
elif stage=='05-application':
    k('-n','homework-32','get','deployment,pods,service','-o','wide')
    k('-n','homework-32','exec','client','--','nslookup','web.homework-32.svc.cluster.local')
    k('-n','homework-32','exec','client','--','sh','-c',
      'wget -qO- http://web.homework-32.svc.cluster.local/ | head -6')
elif stage=='06-network':
    result=subprocess.check_output([kubectl,'-n','homework-32','get','pods','-l','app=web','-o','json'],text=True)
    pods=sorted(json.loads(result)['items'],key=lambda x:x['spec']['nodeName'])
    if {p['spec']['nodeName'] for p in pods} != {f'worker-{i}' for i in range(1,5)}:
        raise SystemExit('Web pods are not distributed across four workers')
    for pod in pods:
        ip=pod['status']['podIP']
        k('-n','homework-32','exec','client','--','sh','-c',
          f'printf "{pod["spec"]["nodeName"]} {ip}: "; wget -qO- http://{ip}/ | grep "<title>"')
    for _,host in provision.HOSTS[1:]:
        execute(['curl','--noproxy','*','-fsS','-o','/dev/null','-w',f'{host}:30080 HTTP %{{http_code}}\n',f'http://{host}:30080/'])
else:
    raise SystemExit('Unknown stage')
(base/'evidence'/(stage+'.txt')).write_text('\n'.join(transcript))
