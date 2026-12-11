import 'package:geolocator/geolocator.dart';

/// Lectura del GPS del móvil.
class PhoneFix {
  const PhoneFix({
    required this.latitude,
    required this.longitude,
    required this.accuracyMeters,
    required this.takenAt,
  });

  /// Precisión mínima para usar el fix: con más error no mejora a la placa.
  static const double maxAccuracyMeters = 50;

  /// Antigüedad máxima: Android puede devolver una lectura guardada.
  static const Duration maxAge = Duration(minutes: 2);

  final double latitude;
  final double longitude;

  /// Radio de error en metros, según el sistema.
  final double accuracyMeters;

  /// Cuándo se tomó la lectura.
  final DateTime takenAt;

  /// Coordenadas válidas (0,0 es «sin posición» en Meshtastic), precisión
  /// suficiente y lectura reciente respecto a [now].
  bool isUsableAt(DateTime now) =>
      latitude.isFinite &&
      longitude.isFinite &&
      latitude.abs() <= 90 &&
      longitude.abs() <= 180 &&
      !(latitude == 0 && longitude == 0) &&
      accuracyMeters >= 0 &&
      accuracyMeters <= maxAccuracyMeters &&
      now.difference(takenAt).abs() <= maxAge;
}

/// Fuente del GPS del móvil. La usa `MeshtasticClient`; los tests le pasan
/// una falsa.
abstract class PhoneLocationSource {
  /// Lectura actual del GPS del móvil, o null si no hay (ubicación apagada,
  /// sin permiso o sin fix en [timeLimit]). Con [askPermission] puede mostrar
  /// el diálogo de permiso. No lanza excepciones.
  Future<PhoneFix?> currentFix({
    required Duration timeLimit,
    bool askPermission = true,
  });
}

/// [PhoneLocationSource] real, con el paquete geolocator. No necesita
/// Internet: sin datos el primer fix solo tarda más.
class GeolocatorPhoneLocation implements PhoneLocationSource {
  // El diálogo de permiso se muestra como mucho una vez por sesión, para no
  // insistir cada 5 minutos si el usuario lo rechazó.
  bool _permissionAsked = false;

  @override
  Future<PhoneFix?> currentFix({
    required Duration timeLimit,
    bool askPermission = true,
  }) async {
    try {
      if (!await Geolocator.isLocationServiceEnabled()) return null;
      var permission = await Geolocator.checkPermission();
      if (permission == LocationPermission.denied &&
          askPermission &&
          !_permissionAsked) {
        _permissionAsked = true;
        permission = await Geolocator.requestPermission();
      }
      if (permission != LocationPermission.whileInUse &&
          permission != LocationPermission.always) {
        return null;
      }
      final position = await Geolocator.getCurrentPosition(
        locationSettings: LocationSettings(
          accuracy: LocationAccuracy.high,
          timeLimit: timeLimit,
        ),
      );
      return PhoneFix(
        latitude: position.latitude,
        longitude: position.longitude,
        accuracyMeters: position.accuracy,
        takenAt: position.timestamp,
      );
    } catch (_) {
      // Sin fix a tiempo o error del sistema: la placa usa su propio GPS.
      return null;
    }
  }
}
