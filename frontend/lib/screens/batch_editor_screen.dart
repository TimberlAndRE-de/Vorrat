import 'package:flutter/material.dart';
import '../models/models.dart';
import '../l10n/app_localizations.dart';
import '../widgets/add_batch_sheet.dart';

/// A restorable route for the existing editor, not a second editing implementation.
class BatchEditorScreen extends StatelessWidget {
  final Product product;
  final StockItem entry;
  const BatchEditorScreen({
    super.key,
    required this.product,
    required this.entry,
  });
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(AppLocalizations.of(context)!.editBatchTitle)),
    body: Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 700),
        child: AddBatchSheet(product: product, entry: entry),
      ),
    ),
  );
}
