import 'unsaved_changes.dart';
import '../navigation.dart';
import '../util/upload_image.dart';
import 'expiry_date_field.dart';
import '../util/numeric_input.dart';
import 'private_image.dart';
import 'conflict_review.dart';
import 'dart:typed_data';
import '../screens/batch_photos_screen.dart';
import 'date_assistance.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../api/client.dart';
import '../l10n/app_localizations.dart';
import '../models/models.dart';
import '../state/stock_provider.dart';

/// Inline "add a batch" form for a product that's already known, shown as a
/// modal bottom sheet over the scan screen (#98) so unloading a grocery haul
/// in Add mode doesn't require a full-screen round trip per item the way
/// ProductDetailScreen does. Deliberately a stripped-down subset of that
/// screen's fields -- no name/category/quantity-unit, since those belong to
/// the Product, not this stock entry, and the product already exists.
class AddBatchSheet extends StatefulWidget {
  final Product product;

  /// When set, the sheet edits this existing batch (PATCH) instead of adding
  /// a new one -- same fields, prefilled. Without it, fixing a mistyped date
  /// or amount meant delete-and-re-add, and delete writes a `spoiled`
  /// consumption-log row, so data-entry corrections showed up as food waste
  /// that never happened (#319).
  final StockItem? entry;

  /// Prefills the amount when the caller already knows it -- e.g. ticking a
  /// shopping-list item off carries the amount that was on the list (#323).
  final double? initialAmount;
  final Uint8List? scanFrame;
  final List<Map<String,dynamic>> dateCandidates;
  final String? lot;

  const AddBatchSheet({super.key, required this.product, this.entry, this.initialAmount, this.scanFrame, this.dateCandidates=const [],this.lot});

  /// Returns true once a batch was actually added/saved, or null if the sheet
  /// was cancelled/dismissed without saving.
  static Future<bool?> show(
    BuildContext context,
    Product product, {
    StockItem? entry,
    double? initialAmount,
    Uint8List? scanFrame,
    List<Map<String,dynamic>> dateCandidates=const [],
    String? lot,
  }) {
    return showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      builder: (context) => Padding(
        padding: EdgeInsets.only(bottom: MediaQuery.of(context).viewInsets.bottom),
        child: AddBatchSheet(product: product, entry: entry, initialAmount: initialAmount, scanFrame: scanFrame, dateCandidates:dateCandidates,lot:lot),
      ),
    );
  }

  @override
  State<AddBatchSheet> createState() => _AddBatchSheetState();
}

class _AddBatchSheetState extends State<AddBatchSheet> {
  late final TextEditingController _amountController;
  late final TextEditingController _priceController;
  List<Location> _locations = [];
  int? _selectedLocationId;
  String? _selectedLocationUuid;
  DateTime? _bestBeforeDate;
  final _dateFieldKey=GlobalKey<ExpiryDateFieldState>();
  bool _loadingLocations = true;
  bool _saving = false;
  bool _dirty=false;
  bool _showNumberErrors=false;
  StockItem? _expectedEntry;
  late Product _expectedProduct;
  DateSelection? _assisted;
  PendingBatchPhoto? _ocrPhoto;
  late String _dateKind;

  @override
  void initState() {
    super.initState();
    final entry = _expectedEntry=widget.entry;
    _expectedProduct=widget.product;
    _dateKind=widget.entry?.expiryKind ?? 'best_before';
    _amountController = TextEditingController(
      text: editableNumber(entry?.amount ?? widget.initialAmount ?? 1),
    );
    _priceController = TextEditingController(text: entry?.price == null ? '' : editableNumber(entry!.price!));
    _selectedLocationId = entry != null ? entry.locationId : widget.product.defaultLocationId;
    _selectedLocationUuid = entry != null ? entry.locationUuid : widget.product.defaultLocationUuid;
    if (entry != null) {
      _bestBeforeDate = entry.bestBeforeDate;
    } else {
      final defaultDays = widget.product.defaultBestBeforeDays;
      if (defaultDays != null && !widget.product.doesNotSpoil) {
        _bestBeforeDate = DateTime.now().add(Duration(days: defaultDays));
      }
    }
    for(final controller in [_amountController,_priceController]){controller.addListener((){if(mounted)setState(()=>_dirty=true);});}
    _loadLocations();
  }

  @override
  void dispose() {
    _amountController.dispose();
    _priceController.dispose();
    super.dispose();
  }

  Future<void> _loadLocations() async {
    try {
      final locations = await context.read<ApiClient>().listLocations();
      if (!mounted) return;
      setState(() {
        _locations = locations;
        _loadingLocations = false;
      });
    } catch (e) {
      // Don't leave the dropdown spinning forever on an unhandled error --
      // location is optional on a stock entry, so degrade to an empty
      // dropdown (saving without one is fine) and say what happened.
      if (!mounted) return;
      setState(() => _loadingLocations = false);
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(AppLocalizations.of(context)!.couldNotLoadLocations('$e'))),
      );
    }
  }

  Future<void> _pickBestBeforeDate() async {
    final picked = await showDatePicker(
      context: context,
      initialDate: _bestBeforeDate ?? DateTime.now(),
      firstDate: DateTime(1,1,1),
      lastDate: DateTime(9999,12,31),
    );
    if (picked != null) _dateFieldKey.currentState?.setDate(picked);
    if (picked != null) setState(() { _dirty=true;_assisted=null; _bestBeforeDate = picked; });
  }

  void _setBestBeforeOffset(int days) {
    _assisted=null;
    setState(() { _dirty=true;_bestBeforeDate = DateTime.now().add(Duration(days: days));_dateFieldKey.currentState?.setDate(_bestBeforeDate);});
  }

  void _stepAmount(double delta) {
    final current = parseDecimalInput(_amountController.text);
    if(current==null)return;
    final next = current + delta;
    if (next <= 0) return;
    _amountController.text = editableNumber(next);
  }

  Future<void> _save() async {
    if(!(_dateFieldKey.currentState?.validate() ?? true))return;
    if(_saving)return;
    final numberL10n=AppLocalizations.of(context)!;
    setState(()=>_showNumberErrors=true);
    if(decimalInputError(_amountController.text,numberL10n)!=null || decimalInputError(_priceController.text,numberL10n,optional:true,allowZero:true)!=null)return;

    final l10n = AppLocalizations.of(context)!;
    final amount = parseDecimalInput(_amountController.text)!;
    final price = parseDecimalInput(_priceController.text);
    setState(() => _saving = true);
    final api = context.read<ApiClient>();
    final entry = _expectedEntry;
    try {
      final payload = {
        'location_id': _selectedLocationId,
        'location_uuid': _selectedLocationUuid,
        'amount': amount,
        'best_before_date':
            _bestBeforeDate?.toIso8601String().split('T').first,
        'expiry_kind':_assisted?.kind ?? _dateKind,
        'price': price,
      };
      if (entry == null) {
        final values = {'product_id': widget.product.id,'product_uuid':_expectedProduct.productUuid,'product_revision':_expectedProduct.revision, ...payload, if(_assisted!=null) 'expiry_kind':_assisted!.kind};
        final batch = widget.scanFrame == null && _ocrPhoto==null ? null : await api.addStockWithId(values);
        if (widget.scanFrame == null && _ocrPhoto==null) await api.addStock(values);

        _dirty=false;
      if (mounted && (widget.scanFrame != null || _ocrPhoto!=null)) {
          await pushAppScreen(context, BatchPhotosScreen(stockId: batch!['id'] as int, productId: widget.product.id, batchUuid: batch['batch_uuid'] as String, productUuid: batch['product_uuid'] as String, initialPurpose:_ocrPhoto==null?'scan':'expiry',scanFrame: _ocrPhoto==null?widget.initialPurpose:'expiry',scanFrame:Uint8List.fromList(_ocrPhoto!.bytes)));
        }
      } else {
        if(_assisted!=null && entry.batchUuid!=null) {
          await api.confirmExpiry(entry.id,entry.batchUuid!,previousDate:entry.bestBeforeDate?.toIso8601String().split('T').first,
            previousKind:entry.expiryKind,date:_assisted!.date.toIso8601String().split('T').first,kind:_assisted!.kind,source:_assisted!.source,updates:payload,revision:entry.revision);
        } else { await api.updateStock(entry.id, payload,expected:entry); }
      }
      _dirty=false;
      if(entry!=null && _ocrPhoto!=null && mounted){await pushAppScreen(context, BatchPhotosScreen(stockId:entry.id,productId:entry.productId,batchUuid:entry.batchUuid,productUuid:entry.productUuid,initialPurpose:'expiry',scanFrame:Uint8List.fromList(_ocrPhoto!.bytes)));_ocrPhoto=null;}
      if (!mounted) return;
      await context.read<StockProvider>().refresh();
      if (!mounted) return;
      setState(()=>_dirty=false);
      await WidgetsBinding.instance.endOfFrame;
      if(!mounted)return;
      Navigator.of(context).pop(true);
    } catch (e) {
      if(mounted && entry!=null){
        final reviewed=await reviewConflict<StockItem>(context,e,() async {
          final rows=await api.listStock();return rows.where((row)=>row.id==entry.id).firstOrNull;
        },(row)=>row.batchUuid==entry.batchUuid && row.productUuid==entry.productUuid && row.quantityUnit==entry.quantityUnit,
        (row)=>'${row.productName}\n${l10n.amountFieldLabel}: ${row.amount} ${row.quantityUnit}\n${row.bestBeforeDate ?? ""}\n${row.locationName ?? ""}\n${row.price ?? ""}');
        if(reviewed!=null && mounted)setState(()=>_expectedEntry=reviewed);
      } else if(mounted){
        final reviewed=await reviewConflict<Product>(context,e,()=>api.getProduct(_expectedProduct.id),
          (row)=>row.productUuid==_expectedProduct.productUuid && row.quantityUnit==_expectedProduct.quantityUnit,
          (row)=>'${row.name}\n${row.quantityUnit}');
        if(reviewed!=null && mounted)setState(()=>_expectedProduct=reviewed);
      }
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(l10n.couldNotSave(apiFailureReason(e, l10n)))));
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return UnsavedChanges(isDirty:()=>_dirty,child:SafeArea(
      child: ConstrainedBox(
        constraints:BoxConstraints(maxHeight:MediaQuery.sizeOf(context).height-MediaQuery.viewInsetsOf(context).bottom-MediaQuery.paddingOf(context).vertical),
        child:SingleChildScrollView(
          padding: const EdgeInsets.all(16),
          child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                if (widget.product.imageUrl != null) ...[
                  ClipRRect(
                    borderRadius: BorderRadius.circular(4),
                    child: PrivateImage(
                      context.read<ApiClient>().resolveImageUrl(widget.product.imageUrl!),
                      width: 48,
                      height: 48,
                      fit: BoxFit.cover,
                      errorBuilder: (_, _, _) => const SizedBox(width: 48, height: 48),
                    ),
                  ),
                  const SizedBox(width: 12),
                ],
                Expanded(
                  child: Text(widget.product.name, style: Theme.of(context).textTheme.titleLarge),
                ),
              ],
            ),
            const SizedBox(height: 16),
            Text(l10n.amountFieldLabel, style: Theme.of(context).textTheme.labelMedium),
            const SizedBox(height: 4),
            Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                IconButton.outlined(
                  tooltip: l10n.decreaseAmountTooltip,
                  onPressed: () => _stepAmount(-1),
                  icon: const Icon(Icons.remove),
                ),
                Expanded(
                  child: TextField(
                    controller: _amountController,
                  onChanged:(_){if(_showNumberErrors)setState((){});},
                    autofocus: true,
                    textAlign: TextAlign.center,
                    decoration: InputDecoration(isDense: true,errorMaxLines:3,errorText:_showNumberErrors ? decimalInputError(_amountController.text,l10n):null),
                    keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  ),
                ),
                IconButton.outlined(
                  tooltip: l10n.increaseAmountTooltip,
                  onPressed: () => _stepAmount(1),
                  icon: const Icon(Icons.add),
                ),
              ],
            ),
            const SizedBox(height: 16),
            TextField(
              controller: _priceController,
                  onChanged:(_){if(_showNumberErrors)setState((){});},
              // The code in the label is what makes it unambiguous what's
              // being asked for (#324) -- the field itself stays a plain
              // number, since that's what the API stores.
              decoration: InputDecoration(
                  errorMaxLines:3,
                  errorText:_showNumberErrors ? decimalInputError(_priceController.text,l10n,optional:true,allowZero:true):null,
                labelText: l10n.priceFieldLabelWithCurrency(context.read<StockProvider>().currency),
                isDense: true,
              ),
              keyboardType: const TextInputType.numberWithOptions(decimal: true),
            ),
            const SizedBox(height: 16),
            Text(l10n.locationLabel, style: Theme.of(context).textTheme.labelMedium),
            const SizedBox(height: 4),
            _loadingLocations
                ? const Padding(
                    padding: EdgeInsets.symmetric(vertical: 12),
                    child: Center(child: CircularProgressIndicator()),
                  )
                : Wrap(
                    spacing: 8,
                    children: [
                      for (final location in _locations)
                        ChoiceChip(
                          label: Text(location.name),
                          selected: _selectedLocationId == location.id,
                          onSelected: (_) => setState(() { _dirty=true;_selectedLocationId = location.id; _selectedLocationUuid = location.locationUuid; }),
                        ),
                    ],
                  ),
            const SizedBox(height: 16),
            if (widget.product.doesNotSpoil)
              Text(l10n.doesNotSpoilStockHint, style: Theme.of(context).textTheme.bodySmall)
            else ...[
              Text(dateKindLabel(l10n,_assisted?.kind ?? _dateKind), style: Theme.of(context).textTheme.labelMedium),
              if(widget.lot!=null)Text('${l10n.smartLot}: ${widget.lot}'),
              ExpiryDateField(key:_dateFieldKey,onEdited:()=>setState(()=>_dirty=true),value:_bestBeforeDate,onChanged:(date)=>setState((){_dirty=true;_assisted=null;_bestBeforeDate=date;})),
              DateAssistance(key:ValueKey(widget.entry?.batchUuid??'new:${widget.product.productUuid??widget.product.id}'),value:_bestBeforeDate,onPhoto:(photo)=>_ocrPhoto=photo,initialCandidates:widget.dateCandidates,onSelected:(selection)=>setState((){_dirty=true;_assisted=selection;_dateKind=selection.kind;_bestBeforeDate=selection.date;})),
              DateKindField(value:_dateKind,onChanged:(value)=>setState((){_assisted=null;_dateKind=value;})),
              const SizedBox(height: 4),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  for (final days in [3, 7, 14, 30])
                    ActionChip(
                      label: Text(l10n.inDaysChipLabel(days)),
                      onPressed: () => _setBestBeforeOffset(days),
                    ),
                  ActionChip(
                    avatar: const Icon(Icons.calendar_today, size: 16),
                    label: Text(
                      _bestBeforeDate == null
                          ? l10n.pickDateLabel
                          : _bestBeforeDate!.toIso8601String().split('T').first,
                    ),
                    onPressed: _pickBestBeforeDate,
                  ),
                ],
              ),
            ],
            const SizedBox(height: 16),
            Row(
              children: [
                Expanded(
                  child: TextButton(
                    onPressed: _saving ? null : () => Navigator.of(context).pop(),
                    child: Text(l10n.cancelButton),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: FilledButton(
                    onPressed: _saving ? null : _save,
                    child: _saving
                        ? const SizedBox(
                            width: 16,
                            height: 16,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : Text(widget.entry == null ? l10n.addButton : l10n.saveButton),
                  ),
                ),
              ],
            ),
          ],
        ),
        ),
      ),
    ));
  }
}
