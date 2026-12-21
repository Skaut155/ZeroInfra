# Infraestructura del backend

Las máquinas, el clúster y el cortafuegos sobre los que se ejecuta el backend. Los servicios (EMQX, mqtt2prometheus, alerts-exporter, Prometheus y Grafana), cómo desplegarlos y cómo comprobar que funcionan están en [`backend/README.md`](../backend/README.md).

## Máquinas

Dos máquinas virtuales de la FIB con Ubuntu 24.04, 4 CPU y 16 GB de memoria cada una:

| Nodo | Rol en k3s | IP interna | SSH desde internet | SSH con la VPN |
|---|---|---|---|---|
| cyborg | servidor (plano de control) | 172.16.4.37 | `ssh -p 40379 alumne@nattech.fib.upc.edu` | puerto 22037 |
| asterix | agente | 172.16.4.33 | `ssh -p 40339 alumne@nattech.fib.upc.edu` | puerto 22033 |

Las dos admiten clave pública y contraseña. Como el SSH es accesible desde internet, conviene desactivar la contraseña (`PasswordAuthentication no` en `/etc/ssh/sshd_config`) cuando todo el equipo use clave. `sudo` pide la contraseña del usuario `alumne`.

## Kubernetes

Se usa k3s v1.36, con la opción `service-node-port-range` en `8080-8089`. Solo esos puertos se pueden publicar hacia fuera:

| Puerto del nodo | Servicio | Acceso público |
|---|---|---|
| 8085 | EMQX (MQTT) | `nattech.fib.upc.edu:40375` |
| 8086 | Grafana | solo desde la red de la FIB (por ejemplo `http://172.16.4.37:8086`) |

Los volúmenes usan `local-path`: cada uno vive en el disco de un nodo, así que si ese nodo cae, el servicio que lo usa no puede arrancar en el otro.

### Acceso con kubectl

La API de Kubernetes no es pública: se llega con un túnel SSH. Hace falta el fichero `~/.kube/config`, que no está en el repositorio.

```bash
ssh -N -L 6443:127.0.0.1:6443 -p 40379 alumne@nattech.fib.upc.edu   # dejarlo abierto
kubectl get nodes
```

Con la VPN de FortiClient conectada también vale `ssh -N -L 6443:127.0.0.1:6443 -p 22037 alumne@nattech.fib.upc.edu`.

[Freelens](https://freelens.app/), un IDE de Kubernetes de código abierto, sirve para ver el estado del clúster con el mismo `~/.kube/config` y el túnel abierto.

## Cortafuegos

Las máquinas comparten red con otras de la FIB, así que cada una tiene un cortafuegos con nftables. Los dos nodos usan el mismo fichero, `/etc/nftables.conf`:

```
#!/usr/sbin/nft -f

# Replace only our own table, so the k3s rules are never touched
table inet firewall
delete table inet firewall

table inet firewall {
    # Cluster nodes
    set trusted_ipv4 {
        type ipv4_addr
        elements = { 172.16.4.37, 172.16.4.33 }
    }

    chain input {
        type filter hook input priority filter; policy accept;

        # Only filter what arrives from outside (loopback, cni0 and
        # flannel.1 are accepted here)
        iifname != "eth0" accept

        ct state established,related accept
        ct state invalid drop
        ip saddr @trusted_ipv4 accept
        tcp dport { 22, 8080-8089 } accept

        # Everything else arriving on eth0
        drop
    }
}
```

### Qué filtra

Solo el tráfico que entra por `eth0`, la interfaz externa. Por `eth0` se acepta:

- todo lo que viene de los dos nodos, incluido el túnel por el que viaja el tráfico de los pods entre nodos;
- el puerto 22 (SSH) y los puertos 8080-8089, desde cualquier origen;
- las respuestas a conexiones ya abiertas.

Todo lo demás se descarta. El loopback y las interfaces de los pods (`cni0` dentro del nodo y `flannel.1` entre nodos) nunca se filtran. Si se filtran, los pods no pueden llegar a su propio nodo y cae el DNS interno del clúster: es lo que pasó tras reiniciar cyborg.

Estas reglas no filtran los NodePorts. Kubernetes redirige ese tráfico a los pods antes de que llegue a la cadena `input`, así que lo único que limita los puertos publicados es el rango de k3s.

### Cambiar las reglas

Un nodo cada vez, con una segunda sesión SSH abierta por si algo falla:

```bash
sudo cp /etc/nftables.conf /etc/nftables.conf.bak
sudo nano /etc/nftables.conf
sudo nft -c -f /etc/nftables.conf && sudo nft -f /etc/nftables.conf
```

`nft -c` comprueba la sintaxis sin aplicar nada, y `nft -f` carga las reglas al momento. Antes de pasar al otro nodo, comprueba que una conexión SSH nueva funciona y que los pods siguen bien (`kubectl get pods -A`). El fichero se vuelve a cargar al reiniciar.

Con k3s en marcha:

- **No uses `systemctl restart nftables` ni `stop`.** Al parar, el servicio borra todas las reglas, también las que necesita k3s.
- **No pongas `flush ruleset` en el fichero** ni lo generes con `nft list ruleset > /etc/nftables.conf`, porque guardaría también las reglas de k3s. El fichero solo debe tocar su propia tabla, `inet firewall`.

ufw también está activo en los nodos, pero no cambia nada: en nftables un paquete se descarta si cualquier tabla lo descarta, así que ufw no puede abrir lo que bloquea `inet firewall`.

## Credenciales

Ninguna contraseña está en el repositorio:

| Qué | Dónde |
|---|---|
| Clave SSH de los nodos | `~/.ssh/id_ed25519` de cada miembro del equipo |
| Acceso a Kubernetes | `~/.kube/config` |
| Usuarios MQTT | secretos `default/emqx-mqtt-users`, `monitoring/mqtt-credentials` y `monitoring/alerts-exporter-mqtt` ([EMQX](../backend/yaml-files/emqx/README.md#authentication)) |
| Administrador de Grafana | secreto `monitoring/grafana-admin` ([Grafana](../backend/yaml-files/grafana/README.md#admin-user)) |
