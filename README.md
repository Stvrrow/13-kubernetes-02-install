# Домашнее задание к занятию «Установка Kubernetes»

### Цель задания

Установить кластер K8s.

-----

### Задание 1. Установить кластер k8s с 1 master node

1. Подготовка работы кластера из 5 нод: 1 мастер и 4 рабочие ноды.
2. В качестве CRI — containerd.
3. Запуск etcd производить на мастере.
4. Способ установки выбрать самостоятельно.

**Решение:**

Развернул кластер Kubernetes **v1.34.13** из пяти отдельных ВМ Ubuntu **20.04.6 LTS**. Для установки использовал **kubeadm**, в качестве CRI — **containerd 1.7.24**, для сети Pod — **Flannel v0.28.11**.

| ВМ | Роль | IP-адрес | vCPU | ОЗУ | Диск |
|---|---|---|---:|---:|---:|
| master-1 | control plane, etcd | 192.168.32.10 | 2 | 3 ГиБ | 20 ГиБ |
| worker-1 | worker | 192.168.32.11 | 2 | 2 ГиБ | 20 ГиБ |
| worker-2 | worker | 192.168.32.12 | 2 | 2 ГиБ | 20 ГиБ |
| worker-3 | worker | 192.168.32.13 | 2 | 2 ГиБ | 20 ГиБ |
| worker-4 | worker | 192.168.32.14 | 2 | 2 ГиБ | 20 ГиБ |

Создал ВМ с аппаратным ускорением QEMU/KVM из официального cloud-образа Ubuntu 20.04. Проверил SHA256 образа. Через cloud-init задал имена, статические IP-адреса и доступ по SSH. Сеть ВМ объединил мостом `nk32br0` с адресом `192.168.32.1/24`; выход в интернет организовал через NAT хоста. Конфигурации сохранил в [create-vms.py](infra/create-vms.py) и [network.sh](infra/network.sh).

**Подготовка узлов и установка**

На всех пяти ВМ выполнил [prepare-node.sh](infra/prepare-node.sh): отключил swap, загрузил модули `overlay` и `br_netfilter`, включил IP forwarding и обработку трафика моста через iptables. Установил containerd и задал `SystemdCgroup = true`. Установил kubelet, kubeadm, kubectl версии `1.34.13` и cri-tools; версии пакетов Kubernetes зафиксировал через `apt-mark hold`. Для kubelet указал IP соответствующей ВМ и драйвер cgroups `systemd`.

Проверил ОС, ядро, используемый runtime, активность containerd, настройку cgroups и отсутствие swap на каждом узле:

```bash
kubectl get nodes -o custom-columns=NAME:.metadata.name,OS:.status.nodeInfo.osImage,KERNEL:.status.nodeInfo.kernelVersion,RUNTIME:.status.nodeInfo.containerRuntimeVersion
```

На всех ВМ работали Ubuntu 20.04.6 LTS, ядро `5.4.0-216-generic` и `containerd://1.7.24`. Служба containerd имела состояние `active`, проверка `swapon --noheadings` не вывела активных разделов swap.

![ОС и containerd на пяти ВМ](img/03-runtime.png)

На `master-1` применил [конфигурацию kubeadm](infra/kubeadm-init.yaml):

```bash
sudo kubeadm init --config /tmp/kubeadm-init.yaml
```

API server получил адрес `192.168.32.10:6443`, подсеть Pod — `10.244.0.0/16`, подсеть Service — `10.96.0.0/12`. В конфигурации `etcd.local` задал каталог `/var/lib/etcd` на master. Подготовку ВМ, инициализацию master и присоединение worker выполнил через [provision.py](infra/provision.py).

Установил Flannel из сохранённого [манифеста](manifests/kube-flannel.yaml). Четыре рабочие ноды присоединил через `kubeadm join` с CRI socket `unix:///run/containerd/containerd.sock`. Узлам назначил метку роли `worker`. Дождался готовности всех пяти нод:

```bash
kubectl wait --for=condition=Ready nodes --all --timeout=180s
kubectl get nodes -o wide
kubectl cluster-info
kubectl get --raw=/readyz
```

Все ноды перешли в состояние **Ready**, API server вернул `ok`. Единственный узел control plane — `master-1`, остальные четыре — worker.

![Пять готовых узлов Kubernetes](img/01-nodes.png)

Проверил системные компоненты:

```bash
kubectl get pods -n kube-system -o wide
kubectl get daemonsets -n kube-system
kubectl get daemonsets -n kube-flannel
kubectl get pods -n kube-flannel -o wide
```

API server, scheduler, controller manager и etcd работали на master. CoreDNS запустился в двух репликах. DaemonSet kube-proxy и DaemonSet Flannel имели по пять готовых экземпляров — по одному на каждой ноде.

![Системные Pod и сеть Flannel](img/02-system.png)

**etcd на master**

Проверил размещение etcd:

```bash
kubectl -n kube-system get pods -l component=etcd -o wide
```

В кластере присутствовал один Pod `etcd-master-1` на узле `master-1`. Через `etcdctl` внутри этого Pod выполнил `member list --write-out=table` и `endpoint health` с TLS-сертификатами из `/etc/kubernetes/pki/etcd`. Список участников содержал только `master-1`, endpoint `https://127.0.0.1:2379` вернул **is healthy**. В `/etc/kubernetes/manifests` на master находились статические манифесты etcd и трёх компонентов control plane. Сохранил фактический [манифест etcd](manifests/etcd.yaml).

![Единственный участник etcd на master и проверка здоровья](img/04-etcd.png)

**Проверка работы приложений и сети**

Применил [манифест тестового приложения](manifests/test-app.yaml):

```bash
kubectl apply -f manifests/test-app.yaml
kubectl -n homework-32 rollout status deployment/web --timeout=180s
kubectl -n homework-32 get deployment,pods,service -o wide
```

В namespace `homework-32` запустил Deployment `web` с четырьмя репликами nginx и обязательной `podAntiAffinity` по hostname. Получил по одному готовому Pod на каждом worker; Deployment показал **4/4**. Создал Service `web` с NodePort `30080` и клиентский Pod busybox на `worker-1`.

Из клиента проверил DNS и HTTP-доступ через Service:

```bash
kubectl -n homework-32 exec client -- nslookup web.homework-32.svc.cluster.local
kubectl -n homework-32 exec client -- sh -c 'wget -qO- http://web.homework-32.svc.cluster.local/ | head -6'
```

DNS вернул ClusterIP Service `10.99.162.41`, HTTP-запрос получил страницу **Welcome to nginx!**.

![Четыре реплики приложения, DNS и HTTP через Service](img/05-application.png)

Из того же клиента последовательно обратился по IP ко всем четырём Pod nginx: `10.244.3.2`, `10.244.5.2`, `10.244.1.2`, `10.244.4.2`. Все запросы вернули страницу nginx, в том числе запросы к Pod на других узлах.

С хоста проверил NodePort `30080` на каждом worker: `192.168.32.11`, `192.168.32.12`, `192.168.32.13`, `192.168.32.14`. Во всех четырёх случаях получил **HTTP 200**.

![Межузловой трафик Pod и HTTP 200 через NodePort](img/06-network.png)
