# ZeroInfra · corrección del monitor USB de métricas (v2)

## Qué se ha corregido

El monitor `zeroinfra_escuchar_metricas.py` original se detenía con:

```text
AttributeError: num_tx_dropped
```

La `LocalStats` **sí llegó** a través de USB, pero el script intentó acceder a un campo no disponible en el Protobuf de `meshtastic-python` instalado. El monitor corregido consulta los campos definidos en los descriptores Protobuf antes de leerlos. Los campos ausentes se **omiten**, sin inventar ceros. Muestra también el identificador de origen de cada muestra; durante la configuración inicial pueden aparecer métricas almacenadas de otros nodos. Incluye la opción `--local-only` para filtrar los identificados como remotos. El resultado `source_type=unspecified` no identifica inequívocamente el origen.

También se evita sobrescribir accidentalmente un CSV existente: utiliza otro nombre o `--append`.

**Este fix modifica únicamente una herramienta Python. No requiere recompilar ni flashear el firmware.** Tampoco modifica Flutter ni el backend.

## Cómo utilizarlo inmediatamente

Desde `~/UNI/Q7/ZeroInfra`, suponiendo que has descomprimido el ZIP dentro de `hardware/`:

```bash
source ~/meshtastic-test/bin/activate
cd ~/UNI/Q7/ZeroInfra
python3 hardware/zeroinfra_monitor_metricas_fix_v2/zeroinfra_escuchar_metricas.py \
  --port /dev/ttyACM0 --duration 1050 --local-only \
  --csv data/metricas_antes_v2.csv
```

Si **ya flasheaste** el cambio de `LocalStats` a cinco minutos, puedes utilizar `--duration 420` como primera prueba. Si **no** lo has flasheado, conserva `--duration 1050` para observar al menos un ciclo aproximado de 15 minutos. La muestra depende del instante en que se inició la placa, y puede demorarse. No mantengas `pio device monitor` ni `meshtastic --info` abiertos a la vez sobre el mismo USB.

El monitor imprime, entre otras líneas:

```text
Nodo conectado: !xxxxxxxx
Handshake Protobuf OK (config_complete_id).
... LocalStats: {"num_packets_rx": ..., "num_tx_relay": ..., "source_node": "!xxxxxxxx", "source_type": "local"}
```

El mensaje `LocalStats` es una muestra entregada al cliente **por la API local USB**. No prueba por sí mismo la conexión BLE con Flutter, ni una publicación MQTT; esos pasos deben comprobarse por separado. Puede contener campos ausentes respecto a un firmware más nuevo.

### Conservar el CSV anterior

Tu archivo `data/metricas_antes.csv` se iba escribiendo y vaciando a disco muestra por muestra, así que las filas de `DeviceMetrics` anteriores al fallo deberían seguir allí. Compruébalo antes de cualquier nuevo experimento:

```bash
wc -l data/metricas_antes.csv
head -n 3 data/metricas_antes.csv
```

No vuelvas a usar ese nombre sin `--append` o sin guardar una copia; el script v2 impide el borrado involuntario.

## Sustituir el script antiguo dentro de tu proyecto (opcional)

Si quieres seguir usando `hardware/zeroinfra_localstats_phone_patchkit/zeroinfra_escuchar_metricas.py`:

```bash
cd ~/UNI/Q7/ZeroInfra
python3 hardware/zeroinfra_monitor_metricas_fix_v2/instalar_fix.py \
  hardware/zeroinfra_localstats_phone_patchkit/zeroinfra_escuchar_metricas.py --show-diff

python3 hardware/zeroinfra_monitor_metricas_fix_v2/instalar_fix.py \
  hardware/zeroinfra_localstats_phone_patchkit/zeroinfra_escuchar_metricas.py --apply
```

`instalar_fix.py` hace un backup del script y se niega a sustituir archivos que no reconoce. Repite sobre `hardware/firmware-emergency/tools/zeroinfra_escuchar_metricas.py` si también lo instalaste allí.

## Comprobar el fix sin hardware

```bash
python3 hardware/zeroinfra_monitor_metricas_fix_v2/test_fix.py
```

No modifica el firmware, la radio ni la configuración de la placa.
