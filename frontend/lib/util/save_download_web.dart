// ignore_for_file: deprecated_member_use, avoid_web_libraries_in_flutter
import 'dart:html' as html;
import 'dart:typed_data';

Future<void> saveDownload(Uint8List bytes, String name) async {
  final url = html.Url.createObjectUrlFromBlob(html.Blob([bytes]));
  html.AnchorElement(href: url)
    ..download = name
    ..click();
  // Give the browser time to consume the blob before releasing it.
  Future<void>.delayed(
    const Duration(seconds: 30),
    () => html.Url.revokeObjectUrl(url),
  );
}
