import 'package:flutter_test/flutter_test.dart';
import 'package:vorrat/util/upload_image.dart';

void main() {
  test('raster bytes choose MIME independently of untrusted names', () {
    expect(uploadImageType([255, 216, 255, 1]).toString(), 'image/jpeg');
    expect(
      uploadImageType([137, 80, 78, 71, 13, 10, 26, 10]).toString(),
      'image/png',
    );
    expect(
      uploadImageType([82, 73, 70, 70, 0, 0, 0, 0, 87, 69, 66, 80]).toString(),
      'image/webp',
    );
    expect(uploadImageType([71, 73, 70, 56, 57, 97]).toString(), 'image/gif');
  });
  for (final bytes in [
    <int>[],
    [137, 80],
    [0, 0, 0, 24, 102, 116, 121, 112, 104, 101, 105, 99],
    [60, 115, 118, 103, 62],
  ]) {
    test(
      'unknown/truncated/HEIC/SVG is rejected before upload $bytes',
      () => expect(
        () => uploadImageType(bytes),
        throwsA(isA<UnsupportedImageFormat>()),
      ),
    );
  }
}
