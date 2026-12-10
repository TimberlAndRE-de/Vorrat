import 'dart:typed_data';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../api/client.dart';

/// Use the same credentialed client as API requests on every platform. External
/// product images use a separate credential-free request in ApiClient.
class PrivateImage extends StatefulWidget {
  final String url;
  final double? width;
  final double? height;
  final BoxFit? fit;
  final ImageErrorWidgetBuilder? errorBuilder;
  const PrivateImage(
    this.url, {
    super.key,
    this.width,
    this.height,
    this.fit,
    this.errorBuilder,
  });
  @override
  State<PrivateImage> createState() => _PrivateImageState();
}

class _PrivateImageState extends State<PrivateImage> {
  Future<Uint8List>? _bytes;
  ApiClient? _api;
  int? _identity;
  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final api = context.watch<ApiClient>();
    if (_api != api || _identity!=api.identityVersion) {
      _identity=api.identityVersion;
      _api = api;
      _bytes = api.loadImage(widget.url);
    }
  }

  @override
  void didUpdateWidget(PrivateImage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.url != widget.url) _bytes = _api!.loadImage(widget.url);
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<Uint8List>(
    future: _bytes,
    builder: (context, result) {
      if (result.hasError) {
        return widget.errorBuilder?.call(context, result.error!, null) ??
            const SizedBox();
      }
      if (!result.hasData) {
        return SizedBox(width: widget.width, height: widget.height);
      }
      return Image.memory(
        result.data!,
        width: widget.width,
        height: widget.height,
        fit: widget.fit,
        cacheWidth:widget.width?.isFinite==true?(widget.width!*MediaQuery.devicePixelRatioOf(context)).ceil():null,
        errorBuilder: widget.errorBuilder,
      );
    },
  );
}
