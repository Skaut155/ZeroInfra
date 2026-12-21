
import 'package:geolocator/geolocator.dart';

import '../../models/mesh_node.dart';

/// The selected SOS location. This is data for the EMG1 text, not an update to
/// Meshtastic's NodeDB: the phone must never impersonate a GNSS fix of the radio.
enum SosPositionSource { tbeam, phone }

class SosPosition {
  const SosPosition(this.latitude, this.longitude, this.source);

  final double latitude;
  final double longitude;
  final SosPositionSource source;
}

typedef PhoneSosPositionProvider = Future<SosPosition?> Function();

bool _validCoordinates(double latitude, double longitude) =>
    latitude.isFinite && longitude.isFinite &&
    latitude.abs() <= 90 && longitude.abs() <= 180;

/// Prefer the location known for the *connected* T-Beam. If absent or invalid,
/// request a current phone fix (only on a user-initiated SOS). If both fail,
/// return null: an emergency message must remain sendable without a GPS fix.
///
/// MeshNode.hasPosition does not yet include a fix timestamp; see README for
/// that limitation. Do not treat lastHeard as a location timestamp.
Future<SosPosition?> resolveSosPosition(
  MeshNode? ownNode, {
  PhoneSosPositionProvider? phonePositionProvider,
}) async {
  if (ownNode != null &&
      ownNode.hasPosition &&
      _validCoordinates(ownNode.latitude, ownNode.longitude)) {
    return SosPosition(
      ownNode.latitude,
      ownNode.longitude,
      SosPositionSource.tbeam,
    );
  }
  final provider = phonePositionProvider ?? _readPhoneSosPosition;
  try {
    final fallback = await provider();
    if (fallback == null ||
        !_validCoordinates(fallback.latitude, fallback.longitude)) {
      return null;
    }
    return SosPosition(
      fallback.latitude,
      fallback.longitude,
      SosPositionSource.phone,
    );
  } catch (_) {
    return null;
  }
}

Future<SosPosition?> _readPhoneSosPosition() async {
  if (!await Geolocator.isLocationServiceEnabled()) return null;

  var permission = await Geolocator.checkPermission();
  if (permission == LocationPermission.denied) {
    // Never block a user-initiated SOS indefinitely behind a permission dialog.
    permission = await Geolocator.requestPermission().timeout(
      const Duration(seconds: 8),
      onTimeout: () => LocationPermission.denied,
    );
  }
  if (permission == LocationPermission.denied ||
      permission == LocationPermission.deniedForever) {
    return null;
  }

  final position = await Geolocator.getCurrentPosition(
    locationSettings: const LocationSettings(
      accuracy: LocationAccuracy.high,
      timeLimit: Duration(seconds: 7),
    ),
  );
  if (!_validCoordinates(position.latitude, position.longitude)) return null;
  // Avoid accepting an unexpectedly cached old phone reading as "current".
  final age = DateTime.now().difference(position.timestamp).abs();
  if (age > const Duration(minutes: 2)) return null;

  return SosPosition(
    position.latitude,
    position.longitude,
    SosPositionSource.phone,
  );
}
