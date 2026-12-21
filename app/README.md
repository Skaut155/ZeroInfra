# Aplicación móvil ZeroInfra: entorno de desarrollo
 
Este documento describe cómo preparar el entorno, compilar y ejecutar la aplicación móvil. Los pasos se indican para Windows; en Linux son equivalentes salvo la instalación de Flutter y del SDK de Android. El montaje del sistema completo (placas, backend y aplicación) se describe en [`docs/SETUP.md`](../docs/SETUP.md).
 
## 1. Requisitos
 
Se necesitan las siguientes herramientas:
 
1. **Git:** [Descargar Git](https://git-scm.com/) (o `winget install --id Git.Git -e --source winget`).
2. **Flutter SDK (canal estable, 3.44 o posterior):** [Descargar Flutter SDK](https://docs.flutter.dev/get-started/install).
   * Descomprimir en una ruta sin permisos de administrador (por ejemplo, `C:\src\flutter`) y añadir `C:\src\flutter\bin` al `PATH`.
   * Comprobar la versión con `flutter --version`.
3. **Android Studio:** [Descargar Android Studio](https://developer.android.com/studio).
   * En **Settings** > **Languages & Frameworks** > **Android SDK** > **SDK Tools**, instalar:
     * **Android SDK Command-line Tools (latest)**
     * **Android SDK Platform-Tools**
     * **Android SDK Build-Tools**
4. **Editor (recomendado):** Visual Studio Code con las extensiones **Flutter** y **Dart**.
 
## 2. Puesta en marcha del proyecto
 
### 2.1. Clonar el repositorio
 
Desde una terminal (PowerShell o Git Bash):
 
```bash
git clone https://github.com/Skaut155/ZeroInfra.git
cd ZeroInfra/app
```
 
Todos los comandos `flutter` de este documento se ejecutan dentro de `app/`.
 
### 2.2. Descargar las dependencias
 
Instalación de los paquetes declarados en `pubspec.yaml`:
 
```bash
flutter pub get
```
 
### 2.3. Instalar el NDK de Android
 
La versión del NDK la determina Flutter (`ndkVersion = flutter.ndkVersion` en `android/app/build.gradle.kts`). Si no está instalada, la compilación falla con el error `Package ndk not found`, que indica la versión requerida.
 
* **Desde PowerShell** (sustituyendo `28.2.13676358` por la versión indicada en el error):
  ```powershell
  $sdkManager = (Get-ChildItem -Path "$env:LOCALAPPDATA\Android\Sdk\cmdline-tools" -Filter "sdkmanager.bat" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1).FullName
  & $sdkManager --install "ndk;28.2.13676358"
  ```
  Si el instalador solicita confirmación, se responde `y`.
* **Desde Android Studio:**
  1. **Tools** > **SDK Manager** (o **Settings** > **Languages & Frameworks** > **Android SDK**).
  2. Pestaña **SDK Tools**, opción **Show Package Details**.
  3. En **NDK (Side by side)**, seleccionar la versión indicada en el error y pulsar **Apply**.
 
### 2.4. Aceptar las licencias y validar el entorno
 
Comprobación del entorno:
 
```bash
flutter doctor --android-licenses
flutter doctor
```
 
**Flutter** y **Android toolchain** deben aparecer como correctos (`[✓]`).
 
## 3. Modos de ejecución
 
### 3.1. En un móvil Android con las placas
 
1. Activar las opciones de desarrollador del móvil (**Ajustes** > **Información del teléfono**, pulsar siete veces **Número de compilación**) y, dentro de ellas, la **Depuración por USB**.
2. Activar la **ubicación** del móvil. La aplicación la usa para enviar la posición del móvil a la placa y, en Android 11 o anterior, también para buscar placas por Bluetooth.
3. Conectar el móvil por USB, aceptar la depuración en su pantalla y comprobar que se reconoce:
   ```bash
   flutter devices
   ```
4. Ejecutar la aplicación:
   ```bash
   flutter run                                   # con el backend de la FIB
   flutter run --dart-define=MQTT_ENABLED=false  # sin backend
   ```
   El resto de opciones de compilación (otro broker, credenciales) se describen en [`docs/referencia/MQTT.md`](../docs/referencia/MQTT.md#opciones-de-compilación).
 
### 3.2. Sin placas, con una malla simulada
 
Los emuladores no disponen de Bluetooth, por lo que no pueden conectarse a las placas. Para trabajar con nodos, mensajes y alertas sin hardware, la aplicación incluye una malla simulada, utilizable en un emulador (iniciado desde el **Device Manager** de Android Studio) o en un móvil:
 
```bash
flutter run --dart-define=FAKE_MESH=true
```
 
## 4. Problemas frecuentes
 
* **`Package ndk not found` o fallo en `assembleDebug`:**
  Falta la versión del NDK indicada en el error (apartado 2.3). Debe existir su carpeta en `%LOCALAPPDATA%\Android\Sdk\ndk\`.
* **El comando `flutter` no se reconoce:**
  La carpeta `flutter\bin` no está en el `PATH`. Tras añadirla, hay que reiniciar la terminal.
* **`Expected to find project root` o no encuentra `pubspec.yaml`:**
  El comando se ha ejecutado fuera de `app/`.
* **La aplicación no detecta placas Meshtastic por Bluetooth:**
  Comprobar que el Bluetooth está activo y que se han concedido los permisos de «Dispositivos cercanos». Otros casos (PIN, Xiaomi, emparejamiento) se describen en [`docs/referencia/BLE.md`](../docs/referencia/BLE.md#problemas-frecuentes).
 
## 5. Flujo de trabajo en Git
 
1. Cada tarea se desarrolla en una rama propia:
   ```bash
   git checkout -b feature/nombre-de-la-tarea
   ```
2. Antes de subir cambios, el análisis estático y los tests deben pasar sin errores:
   ```bash
   flutter analyze
   flutter test
   ```
3. Los cambios se suben a la rama y se integran en `main` mediante una *pull request*:
   ```bash
   git push origin feature/nombre-de-la-tarea
   ```
 