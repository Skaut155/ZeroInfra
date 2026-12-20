# Definiciones Protobuf (Meshtastic)

## 1. Origen y Versión
- **Versión de referencia:** los `.proto` se tomaron cuando las placas llevaban Meshtastic 2.7.26. Las placas usan ahora el firmware del proyecto (Meshtastic 2.8.2 con los parches de `hardware/`), y la app funciona con él para los mensajes que utiliza. Si se actualiza el firmware, conviene copiar de nuevo los `.proto` de esa versión y regenerar el código.
- **Origen:** Repositorio oficial de Meshtastic ([`meshtastic/protobufs`](https://github.com/meshtastic/protobufs)), sincronizado con el submódulo del firmware.
- **Licencia:** GPL-3.0, la misma que el repositorio original. El código generado en `app/lib/generated/` deriva de estos ficheros.

---

## 2. Descripción de los Ficheros `.proto` Incluidos
Los esquemas se encuentran en la carpeta `protos/meshtastic/` y se dividen en los siguientes componentes clave:

- **`mesh.proto`**: El núcleo de la estructura de datos. Define los paquetes principales de intercambio (`ToRadio`, `FromRadio`, `MeshPacket`), además de estructuras esenciales como información de nodos (`NodeInfo`, `MyNodeInfo`), datos de usuario (`User`) y coordenadas geográficas (`Position`).
- **`portnums.proto`**: Define los números de puerto (`PortNum`) que actúan como identificadores de tipo de aplicación o servicio dentro de los paquetes de la malla (por ejemplo, texto, telemetría, posición, etc.).
- **`config.proto`**: Contiene las configuraciones globales del dispositivo y de los módulos de radio (como parámetros de LoRa, Bluetooth, Wi-Fi, pantalla o energía).
- **`module_config.proto`**: Especifica la configuración de los módulos adicionales instalados en el nodo (como MQTT, Serial, External Notification o capacidades de ATAK).
- **`telemetry.proto`**: Estructuras encargadas de empaquetar las métricas de los sensores del nodo (batería, temperatura, humedad, voltajes, etc.).
- **`channel.proto`**: Define los canales de radio, claves de cifrado y ajustes de los canales de comunicación de la malla.
- **`device_ui.proto`**: Parámetros relacionados con la interfaz de usuario en la pantalla integrada de la placa.
- **`xmodem.proto`**: Protocolo de transferencia de ficheros por lotes utilizado para tareas de mantenimiento o actualización del firmware.
- **`field_metadata.proto`** y **`atak.proto`**: Dependencias auxiliares requeridas por los esquemas de configuración y metadatos en las versiones recientes de firmware.

---

## 3. Preparación del Entorno y Cómo Regenerar el Código

### Requisitos previos
Para compilar los ficheros `.proto` a clases de Dart, necesitas tener instalado en el sistema el compilador `protobuf-compiler` y el plugin de Dart (`protoc_plugin`, en la versión indicada en la sección 4).

```bash
sudo apt install protobuf-compiler
dart pub global activate protoc_plugin 25.1.0
```

El código Dart para la aplicación móvil se genera automáticamente ejecutando el script en la raíz del proyecto:
```bash
protoc --proto_path=protos --dart_out=app/lib/generated protos/meshtastic/mesh.proto protos/meshtastic/portnums.proto protos/meshtastic/telemetry.proto protos/meshtastic/config.proto protos/meshtastic/module_config.proto protos/meshtastic/channel.proto protos/meshtastic/device_ui.proto protos/meshtastic/xmodem.proto protos/meshtastic/field_metadata.proto protos/meshtastic/atak.proto
```
*(El código Dart generado en `/app/lib/generated/`).*

Si al ejecutar comandos de Dart/Flutter obtienes un error indicando que no se encuentra el comando `protoc-gen-dart`, asegúrate de añadir la ruta del caché de pub a las variables de entorno de tu terminal (`PATH`):

```bash
export PATH="$PATH":"$HOME/.pub-cache/bin"
```

---

## 4. Versiones

- El código de `app/lib/generated/` está generado con **`protoc_plugin` 25.1.0**.
- Ese código exige **`package:protobuf` 6.1.0 o superior**. Por eso `app/pubspec.yaml` usa `protobuf: ^6.1.0`.
- Si se regenera con otra versión del plugin, hay que ajustar esa dependencia de `pubspec.yaml` a la versión de `protobuf` que pida el plugin.

Para instalar exactamente esa versión del plugin:

```bash
dart pub global activate protoc_plugin 25.1.0
```
