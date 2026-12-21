# Parche incremental ZeroInfra · Cristina · 7–11 de diciembre de 2026

Basado en el plan del equipo y en `PARA_CRISTINA.md` de Shiqi.

**Objetivo:** preparar las T-Beam, medir su comportamiento en saturación y documentar las pruebas; respetar los cambios MQTT/Flutter que ya ha hecho Shiqi.

## Qué añade al repositorio

- `hardware/PLAN_CRISTINA_DEMO.md`: instrucciones y tabla de resultados de la semana.
- `hardware/tools/configurar_placa_demo.py`: prepara por USB las T-Beam, con dry-run y `--apply` explícito; no se ejecuta al instalar el parche.
- `hardware/tools/saturacion_controlada.py`: genera tráfico controlado con el cliente Python de Meshtastic; no emite sin `--send` y registra CSV. Los SOS de prueba requieren confirmación de canal privado de laboratorio.
- `hardware/tools/analizar_monitor_emg.py`: extrae eventos de logs a CSV y resume promociones, duplicados y transmisiones.

No cambia `hardware/firmware-emergency`, `app/`, `backend/` ni el `README.md` principal. No sustituye ninguna función de Shiqi. No instala firmware ni cambia canales por sí mismo.

## Aplicación

Desde `~/UNI/Q7` tras descomprimir el ZIP:

```bash
python3 zeroinfra_cristina_7_11/apply_cristina_plan.py ZeroInfra --show-diff
python3 zeroinfra_cristina_7_11/apply_cristina_plan.py ZeroInfra --apply
```

El script detecta si ya está instalado y no sobrescribe archivos preexistentes con contenido diferente. No depende de una carpeta externa `overlay/`, para evitar el error que encontraste con otros parches.

## Configuración de cada placa

Identifica el puerto USB con `pio device list` y cierra antes el monitor serie o la conexión BLE con la placa si interfieren. Usa una versión de `meshtastic` CLI compatible con tu firmware.

```bash
cd ~/UNI/Q7/ZeroInfra

python3 hardware/tools/configurar_placa_demo.py --port /dev/ttyACM0 \
  --fixed-position --lat 41.00000 --lon 2.00000 --alt 100

# Inspecciona los comandos: si son correctos, añade --apply.
python3 hardware/tools/configurar_placa_demo.py --port /dev/ttyACM0 \
  --fixed-position --lat 41.00000 --lon 2.00000 --alt 100 --apply
```

Las coordenadas de este ejemplo son ficticias: cámbialas por la ubicación de prueba prevista para esa placa. El comando aplica un intervalo de telemetría de 300 segundos, desactiva MQTT/Wi-Fi en el nodo, configura posición fija y 32 bits de precisión en el canal 0. Si la placa se mueve durante las pruebas de campo, desactiva la posición fija:

```bash
python3 hardware/tools/configurar_placa_demo.py --port /dev/ttyACM0 --restore-gps --apply
```

La altitud en mensajes estándar se controla con `position.position_flags` y no se añade automáticamente a EMG1. Antes de modificar esos flags compruébalos en la placa.

## Prueba de carga

```bash
# Simular sin transmitir:
python3 hardware/tools/saturacion_controlada.py --port /dev/ttyACM0 --rate 2 --minutes 1

# Enviar tráfico de prueba normal (solo en un canal controlado):
python3 hardware/tools/saturacion_controlada.py --port /dev/ttyACM0 --rate 2 --minutes 1 --send

# Después, analizar un log guardado del nodo receptor:
python3 hardware/tools/analizar_monitor_emg.py monitor_B.log --csv resultado_B.csv
```

## Precauciones

- El temporizador de publicación a EMQX cada cinco minutos es de Flutter, no del firmware. El intervalo de telemetría LoRa no determina exactamente cuándo llega `LocalStats` al móvil.
- La configuración fija de GPS y precisión de 32 bits solo se recomienda en la demo con ubicaciones de prueba y canal adecuado.
- No registres credenciales MQTT en Git.
- El indicador `EMG_RELAY_PRIORITY` debe observarse en el nodo retransmisor para demostrar prioridad 110 por salto.
- Comprueba normativa de potencia y duty cycle regional antes de generar tráfico.
- El modo saturación produce mensajes reales solamente con `--send`, y los mensajes EMG1 de prueba requieren `--confirmed-lab`.

## Pruebas que he ejecutado

Las pruebas automáticas de instalación, reinstalación y comportamiento dry-run se incluyen en `tests/test_apply_cristina.py`. No se han realizado flasheos, pruebas Bluetooth ni envíos por radio desde este entorno.
