import 'package:http/http.dart' as http;

/// Detect only supported raster signatures. The backend still fully decodes,
/// checks matching MIME, bounds dimensions/frames and strips metadata.
http.MediaType uploadImageType(List<int> bytes) {
  bool starts(List<int> signature) =>
      bytes.length >= signature.length &&
      List.generate(
        signature.length,
        (i) => bytes[i] == signature[i],
      ).every((v) => v);
  if (starts([137, 80, 78, 71, 13, 10, 26, 10])) {
    return http.MediaType('image', 'png');
  }
  if (starts([255, 216, 255])) return http.MediaType('image', 'jpeg');
  if (starts([82, 73, 70, 70]) &&
      bytes.length >= 12 &&
      bytes[8] == 87 &&
      bytes[9] == 69 &&
      bytes[10] == 66 &&
      bytes[11] == 80) {
    return http.MediaType('image', 'webp');
  }
  if (starts([71, 73, 70, 56, 55, 97]) || starts([71, 73, 70, 56, 57, 97])) {
    return http.MediaType('image', 'gif');
  }
  throw const UnsupportedImageFormat();
}

class UnsupportedImageFormat implements Exception {
  const UnsupportedImageFormat();
}

class PendingBatchPhoto {
  final List<int> bytes;
  final String filename;
  const PendingBatchPhoto(this.bytes, this.filename);
}
