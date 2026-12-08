import 'dart:async';

import 'package:flutter/foundation.dart';

import '../data/backend/backend_reporter.dart';
import '../data/backend/mqtt_publisher.dart';
import '../data/mesh_repository.dart';

/// Estado del envío de datos al backend, para mostrarlo en la interfaz.
///
/// Sin publicador (backend desactivado o en los tests) [isEnabled] es false
/// y no se conecta a nada.
class BackendProvider extends ChangeNotifier {
  BackendProvider(MeshRepository repository, MqttPublisher? publisher)
      : _reporter = publisher == null
            ? null
            : BackendReporter(repository, publisher) {
    _reporter
      ?..onChange = notifyListeners
      ..start();
  }

  final BackendReporter? _reporter;

  /// false si la app se compiló sin backend (`MQTT_ENABLED=false`).
  bool get isEnabled => _reporter != null;
  /// true mientras hay conexión con el broker MQTT.
  bool get isConnected => _reporter?.isConnected ?? false;
  /// Mensajes guardados a la espera de conexión.
  int get pending => _reporter?.pending ?? 0;
  /// Última vez que se envió algo al backend; null si aún nunca.
  DateTime? get lastPublishedAt => _reporter?.lastPublishedAt;

  @override
  void dispose() {
    unawaited(_reporter?.dispose());
    super.dispose();
  }
}
