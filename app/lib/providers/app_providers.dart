import 'dart:async';

import 'package:flutter/widgets.dart';
import 'package:provider/provider.dart';

import '../core/constants/backend_config.dart';
import '../data/backend/mqtt_publisher.dart';
import '../data/ble/ble_mesh_transport.dart';
import '../data/fake/fake_mesh_repository.dart';
import '../data/location/phone_location.dart';
import '../data/mesh_repository.dart';
import '../data/meshtastic/meshtastic_client.dart';
import 'backend_provider.dart';
import 'chat_provider.dart';
import 'connection_provider.dart';
import 'nodes_provider.dart';
import 'sos_provider.dart';

/// flutter run --dart-define=FAKE_MESH=true  → malla simulada, sin placa.
const bool kUseFakeMesh = bool.fromEnvironment('FAKE_MESH');

/// Repositorio de la app: [FakeMeshRepository] con `FAKE_MESH=true` y, si
/// no, [MeshtasticClient] sobre Bluetooth real, que envía a la placa la
/// posición del GPS del móvil.
MeshRepository createMeshRepository() => kUseFakeMesh
    ? FakeMeshRepository()
    : MeshtasticClient(
        BleMeshTransport(),
        phoneLocation: GeolocatorPhoneLocation(),
      );

/// Publicador MQTT hacia el backend, o null si se compiló con
/// `MQTT_ENABLED=false`.
MqttPublisher? createBackendPublisher() => BackendConfig.enabled
    ? MqttClientPublisher(
        host: BackendConfig.host,
        port: BackendConfig.port,
        username: BackendConfig.username,
        password: BackendConfig.password,
      )
    : null;

/// Registra el [MeshRepository] y los providers por encima de [child].
///
/// Envuelve la app en `main.dart`; las vistas solo tienen que leerlos con
/// `context.watch` / `context.read`.
class AppProviders extends StatelessWidget {
  const AppProviders({
    super.key,
    required this.child,
    this.repository,
    this.publisher,
  });

  final Widget child;

  /// Solo para tests: sustituye al repositorio por defecto. Si se da, el
  /// backend queda desactivado salvo que se pase también [publisher].
  final MeshRepository? repository;

  /// Solo para tests: publicador MQTT falso.
  final MqttPublisher? publisher;

  @override
  Widget build(BuildContext context) {
    return MultiProvider(
      providers: [
        Provider<MeshRepository>(
          create: (_) => repository ?? createMeshRepository(),
          dispose: (_, repo) => unawaited(repo.dispose()),
        ),
        // lazy: false → escuchan desde el arranque; si se crearan al abrir
        // su pestaña se perderían los mensajes llegados antes.
        ChangeNotifierProvider(
          create: (c) => ConnectionProvider(c.read<MeshRepository>()),
          lazy: false,
        ),
        ChangeNotifierProvider(
          create: (c) => NodesProvider(c.read<MeshRepository>()),
          lazy: false,
        ),
        ChangeNotifierProvider(
          create: (c) => ChatProvider(c.read<MeshRepository>()),
          lazy: false,
        ),
        ChangeNotifierProvider(
          create: (c) => SosProvider(c.read<MeshRepository>()),
          lazy: false,
        ),
        ChangeNotifierProvider(
          create: (c) => BackendProvider(
            c.read<MeshRepository>(),
            publisher ?? (repository == null ? createBackendPublisher() : null),
          ),
          lazy: false,
        ),
      ],
      child: child,
    );
  }
}
