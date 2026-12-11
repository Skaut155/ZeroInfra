import 'package:flutter_test/flutter_test.dart';
import 'package:zeroinfra/data/location/phone_location.dart';

void main() {
  final now = DateTime(2026, 12, 11, 12);

  PhoneFix fix({
    double lat = 41.38879,
    double lon = 2.11296,
    double accuracy = 10,
    Duration age = Duration.zero,
  }) => PhoneFix(
    latitude: lat,
    longitude: lon,
    accuracyMeters: accuracy,
    takenAt: now.subtract(age),
  );

  test('un fix preciso y reciente vale', () {
    expect(fix().isUsableAt(now), isTrue);
    expect(fix(accuracy: PhoneFix.maxAccuracyMeters).isUsableAt(now), isTrue);
    expect(fix(age: PhoneFix.maxAge).isUsableAt(now), isTrue);
  });

  test('se descartan imprecisos, antiguos, 0,0 y coordenadas imposibles', () {
    expect(fix(accuracy: 51).isUsableAt(now), isFalse);
    expect(fix(accuracy: -1).isUsableAt(now), isFalse);
    expect(fix(age: const Duration(minutes: 3)).isUsableAt(now), isFalse);
    expect(fix(lat: 0, lon: 0).isUsableAt(now), isFalse);
    expect(fix(lat: 91).isUsableAt(now), isFalse);
    expect(fix(lon: double.nan).isUsableAt(now), isFalse);
  });
}
