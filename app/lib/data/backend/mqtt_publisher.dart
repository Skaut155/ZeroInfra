import 'dart:async';
import 'dart:math';

import 'package:flutter/foundation.dart' show debugPrint;
import 'package:mqtt_client/mqtt_client.dart';
import 'package:mqtt_client/mqtt_server_client.dart';

/// Lo que necesita `BackendReporter` de un cliente MQTT. Separado de la
/// librería para poder probar el reportador con un publicador falso.
abstract class MqttPublisher {
  /// true mientras hay conexión con el broker.
  bool get isConnected;
  /// Emite cada cambio de [isConnected].
  Stream<bool> get connectedStream;
  /// Empieza a conectar y reintenta hasta lograrlo o hasta [dispose].
  void start();
  /// Publica [payload] (texto UTF-8) en [topic]. Devuelve false si no se ha
  /// podido entregar al cliente MQTT (sin conexión o error).
  bool publish(String topic, String payload);
  Future<void> dispose();
}

/// [MqttPublisher] real sobre el paquete `mqtt_client` (MQTT 3.1.1, TCP).
///
/// Si no hay red al arrancar, reintenta cada [retryDelay]; una vez conectado,
/// la reconexión tras un corte la hace la propia librería (`autoReconnect`).
class MqttClientPublisher implements MqttPublisher {
  MqttClientPublisher({
    required String host,
    required int port,
    String username = '',
    String password = '',
    this.retryDelay = const Duration(seconds: 30),
  })  : _username = username.isEmpty ? null : username,
        _password = password.isEmpty ? null : password,
        _client = MqttServerClient.withPort(host, _newClientId(), port) {
    _client
      ..logging(on: false)
      ..keepAlivePeriod = 60
      ..autoReconnect = true
      ..onConnected = (() => _setConnected(true))
      ..onAutoReconnected = (() => _setConnected(true))
      ..onAutoReconnect = (() => _setConnected(false))
      ..onDisconnected = (() => _setConnected(false));
  }

  final Duration retryDelay;
  final String? _username;
  final String? _password;
  final MqttServerClient _client;
  final _connectedController = StreamController<bool>.broadcast();
  bool _connected = false;
  bool _started = false;
  bool _disposed = false;

  // Un id distinto por instalación evita que dos móviles se echen del broker.
  static String _newClientId() =>
      'zeroinfra-app-${Random().nextInt(1 << 32).toRadixString(16)}';

  @override
  bool get isConnected => _connected;

  @override
  Stream<bool> get connectedStream => _connectedController.stream;

  @override
  void start() {
    if (_started) return;
    _started = true;
    unawaited(_connectLoop());
  }

  Future<void> _connectLoop() async {
    while (!_disposed && !_connected) {
      try {
        await _client.connect(_username, _password);
      } catch (e) {
        debugPrint('MQTT: no se pudo conectar con el broker: $e');
        _client.disconnect();
      }
      if (_client.connectionStatus?.state == MqttConnectionState.connected) {
        _setConnected(true);
        return;
      }
      await Future<void>.delayed(retryDelay);
    }
  }

  @override
  bool publish(String topic, String payload) {
    if (!_connected) return false;
    try {
      final builder = MqttClientPayloadBuilder()..addUTF8String(payload);
      _client.publishMessage(topic, MqttQos.atLeastOnce, builder.payload!);
      return true;
    } catch (e) {
      debugPrint('MQTT: error al publicar en $topic: $e');
      return false;
    }
  }

  void _setConnected(bool value) {
    if (_connected == value || _connectedController.isClosed) return;
    _connected = value;
    _connectedController.add(value);
  }

  @override
  Future<void> dispose() async {
    _disposed = true;
    _client.autoReconnect = false;
    _client.disconnect();
    await _connectedController.close();
  }
}
