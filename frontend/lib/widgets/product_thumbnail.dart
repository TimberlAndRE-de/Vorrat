import 'package:flutter/material.dart';
import 'private_image.dart';
import '../util/status.dart';

/// Master imagery only. User photos never populate this slot.
class ProductThumbnail extends StatelessWidget {
  final String? url;
  final double size;
  final String? status;
  const ProductThumbnail(this.url, {super.key, this.size = 48, this.status});
  String _thumbnailUrl(String url) {
    final uri = Uri.tryParse(url);
    return uri != null && uri.path.startsWith('/uploads/') && uri.query.isEmpty
        ? uri.replace(query: 'thumbnail=1').toString()
        : url;
  }

  @override
  Widget build(BuildContext context) {
    final placeholder = ColoredBox(
      color: Theme.of(context).colorScheme.surfaceContainerHighest,
      child: Center(child: Icon(Icons.inventory_2_outlined, size: size / 2)),
    );
    return SizedBox(
      width: size,
      height: size,
      child: Stack(
        children: [
          Positioned.fill(
            child: ClipRRect(
              borderRadius: BorderRadius.circular(6),
              child: url == null || url!.isEmpty
                  ? placeholder
                  : PrivateImage(
                      _thumbnailUrl(url!),
                      width: size,
                      height: size,
                      fit: BoxFit.contain,
                      errorBuilder: (_, _, _) => placeholder,
                    ),
            ),
          ),
          if (status != null)
            Positioned(right: 0, bottom: 0, child: statusDot(context, status!)),
        ],
      ),
    );
  }
}
