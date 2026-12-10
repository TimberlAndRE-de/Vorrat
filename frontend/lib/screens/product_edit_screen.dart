import '../widgets/unsaved_changes.dart';
import '../util/numeric_input.dart';
import '../widgets/private_image.dart';
import 'package:flutter/material.dart';
import '../widgets/conflict_review.dart';
import 'package:provider/provider.dart';
import 'package:qr_flutter/qr_flutter.dart';

import '../api/client.dart';
import '../l10n/app_localizations.dart';
import '../models/models.dart';
import '../widgets/named_entity_field.dart';
import '../widgets/prompt_validated.dart';
import '../widgets/quantity_unit_field.dart';

class ProductEditScreen extends StatefulWidget {
  final Product product;

  const ProductEditScreen({super.key, required this.product});

  @override
  State<ProductEditScreen> createState() => _ProductEditScreenState();
}

class _ProductEditScreenState extends State<ProductEditScreen> {
  late final TextEditingController _nameController;
  final _categoryFieldKey = GlobalKey<NamedEntityFieldState<Category>>();
  final _locationFieldKey = GlobalKey<NamedEntityFieldState<Location>>();
  int? _categoryId;
  String? _categoryUuid;
  String? _categoryName;
  late String _quantityUnit;
  late final TextEditingController _bestBeforeDaysController;
  late final TextEditingController _openShelfLifeDaysController;
  late final TextEditingController _lowStockThresholdController;
  late final TextEditingController _targetStockLevelController;
  late final TextEditingController _expiringSoonDaysController;
  late final TextEditingController _defaultConsumeAmountController;
  late bool _doesNotSpoil;
  int? _selectedLocationId;
  String? _selectedLocationUuid;
  String? _imageUrl;
  bool _saving = false;
  bool _dirty=false;
  bool _showNumberErrors=false;
  late Product _expectedProduct;
  bool _refreshingFromOff = false;
  late String? _barcode;
  bool _generatingQrLabel = false;
  late List<String> _extraBarcodes;
  late final TextEditingController _newBarcodeController;
  bool _barcodeBusy = false;

  /// A synthetic `VORRAT-<id>` label (#105) has no manufacturer entry on
  /// Open Food Facts to refresh from -- only offer that action for a real
  /// scanned barcode.
  bool get _hasRealBarcode => _barcode != null && !_barcode!.startsWith('VORRAT-');

  @override
  void initState() {
    super.initState();
    final p = widget.product;
    _expectedProduct=p;
    _nameController = TextEditingController(text: p.name);
    _categoryId = p.categoryId;
    _categoryUuid = p.categoryUuid;
    _categoryName = p.categoryName;
    _quantityUnit = p.quantityUnit;
    _barcode = p.barcode;
    _bestBeforeDaysController = TextEditingController(
      text: p.defaultBestBeforeDays == null ? '' : '${p.defaultBestBeforeDays}',
    );
    _openShelfLifeDaysController = TextEditingController(
      text: p.defaultOpenShelfLifeDays == null ? '' : '${p.defaultOpenShelfLifeDays}',
    );
    _lowStockThresholdController = TextEditingController(
      text: p.lowStockThreshold == null ? '' : editableNumber(p.lowStockThreshold!),
    );
    _targetStockLevelController = TextEditingController(
      text: p.targetStockLevel == null ? '' : editableNumber(p.targetStockLevel!),
    );
    _expiringSoonDaysController = TextEditingController(
      text: p.expiringSoonDays == null ? '' : '${p.expiringSoonDays}',
    );
    _defaultConsumeAmountController = TextEditingController(
      text: p.defaultConsumeAmount == null ? '' : editableNumber(p.defaultConsumeAmount!),
    );
    _doesNotSpoil = p.doesNotSpoil;
    _selectedLocationId = p.defaultLocationId;
    _selectedLocationUuid = p.defaultLocationUuid;
    _imageUrl = p.imageUrl;
    _extraBarcodes = List<String>.from(p.extraBarcodes);
    _newBarcodeController = TextEditingController();
    for(final controller in [_nameController,_bestBeforeDaysController,_openShelfLifeDaysController,_lowStockThresholdController,_targetStockLevelController,_expiringSoonDaysController,_defaultConsumeAmountController]){controller.addListener((){if(mounted)setState(()=>_dirty=true);});}
  }

  @override
  void dispose() {
    _nameController.dispose();
    _bestBeforeDaysController.dispose();
    _openShelfLifeDaysController.dispose();
    _lowStockThresholdController.dispose();
    _targetStockLevelController.dispose();
    _expiringSoonDaysController.dispose();
    _defaultConsumeAmountController.dispose();
    _newBarcodeController.dispose();
    super.dispose();
  }

  /// Everything both [_save] and [_duplicate] write. Name and image are the
  /// caller's business: the copy takes a new name and no photo.
  Map<String, dynamic> _payload() => {
        'category_id': _categoryId,
        'category_uuid': _categoryUuid,
        'quantity_unit': _quantityUnit.isEmpty ? 'pcs' : _quantityUnit,
        'default_location_id': _selectedLocationId,
        'default_location_uuid': _selectedLocationUuid,
        'default_best_before_days':
            _doesNotSpoil ? null : parseWholeInput(_bestBeforeDaysController.text),
        'default_open_shelf_life_days': parseWholeInput(_openShelfLifeDaysController.text),
        'low_stock_threshold': parseDecimalInput(_lowStockThresholdController.text),
        'target_stock_level': parseDecimalInput(_targetStockLevelController.text),
        'default_consume_amount': parseDecimalInput(_defaultConsumeAmountController.text),
        'does_not_spoil': _doesNotSpoil,
        'expiring_soon_days': parseWholeInput(_expiringSoonDaysController.text),
      };

  /// Creates a second product carrying every default of this one -- unit,
  /// location, shelf lives, thresholds -- under a new name, then opens it for
  /// editing (#334). Ten sorts of yoghurt otherwise means typing the same
  /// nine fields ten times. Name, barcode and photo are deliberately not
  /// copied: those are what actually differ between the copies.
  Future<void> _duplicate() async {
    if(_saving)return;
    final numberL10n=AppLocalizations.of(context)!;
    setState(()=>_showNumberErrors=true);
    if(decimalInputError(_lowStockThresholdController.text,numberL10n,optional:true)!=null || decimalInputError(_targetStockLevelController.text,numberL10n,optional:true)!=null || decimalInputError(_defaultConsumeAmountController.text,numberL10n,optional:true)!=null || (!_doesNotSpoil && wholeInputError(_bestBeforeDaysController.text,numberL10n,optional:true,allowZero:true)!=null) || wholeInputError(_openShelfLifeDaysController.text,numberL10n,optional:true,allowZero:true)!=null || wholeInputError(_expiringSoonDaysController.text,numberL10n,optional:true)!=null)return;

    final l10n = AppLocalizations.of(context)!;
    final name = await promptValidated<String>(
      context,
      title: l10n.duplicateProductActionTitle,
      actionLabel: l10n.duplicateProductActionTitle,
      initialText: l10n.duplicateProductCopyName(_nameController.text),
      labelText: l10n.nameLabel,
      parse: (text) => text.trim().isEmpty ? null : text.trim(),
      invalidMessage: l10n.nameRequired,
    );
    if (name == null || !mounted) return;
    setState(() => _saving = true);
    final api = context.read<ApiClient>();
    try {
      final created = await api.createProduct({'name': name, ..._payload()});
      if (!mounted) return;
      // Replace rather than stack: going "back" from the copy should land on
      // wherever the original was opened from, not on the original's form.
      await Navigator.of(context).pushReplacement(
        MaterialPageRoute(builder: (_) => ProductEditScreen(product: created)),
      );
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(l10n.couldNotSave(apiFailureReason(e, l10n)))));
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Future<void> _save() async {
    if(_saving)return;
    final numberL10n=AppLocalizations.of(context)!;
    setState(()=>_showNumberErrors=true);
    if(decimalInputError(_lowStockThresholdController.text,numberL10n,optional:true)!=null || decimalInputError(_targetStockLevelController.text,numberL10n,optional:true)!=null || decimalInputError(_defaultConsumeAmountController.text,numberL10n,optional:true)!=null || (!_doesNotSpoil && wholeInputError(_bestBeforeDaysController.text,numberL10n,optional:true,allowZero:true)!=null) || wholeInputError(_openShelfLifeDaysController.text,numberL10n,optional:true,allowZero:true)!=null || wholeInputError(_expiringSoonDaysController.text,numberL10n,optional:true)!=null)return;

    setState(() => _saving = true);
    // Force-resolve whatever's currently typed first -- tapping Save right
    // after typing a brand-new category would otherwise race the field's
    // own async create-category call.
    await _categoryFieldKey.currentState?.resolve();
    if (!mounted) return;
    await _locationFieldKey.currentState?.resolve();
    if (!mounted) return;
    final api = context.read<ApiClient>();
    try {
      await api.updateProduct(widget.product.id, {
        'name': _nameController.text,
        ..._payload(),
        if (_imageUrl != widget.product.imageUrl) 'image_url': _imageUrl,
      },expected:_expectedProduct);
      if (!mounted) return;
      setState(()=>_dirty=false);
      await WidgetsBinding.instance.endOfFrame;
      if(!mounted)return;
      Navigator.of(context).pop(true);
    } catch (e) {
      if(mounted){
        final reviewed=await reviewConflict<Product>(context,e,()=>api.getProduct(_expectedProduct.id),
          (row)=>row.productUuid==_expectedProduct.productUuid && row.quantityUnit==_expectedProduct.quantityUnit,
          (row)=>'${row.name}\n${row.quantityUnit}\n${row.lowStockThreshold ?? ""}\n${row.targetStockLevel ?? ""}');
        if(reviewed!=null && mounted)setState(()=>_expectedProduct=reviewed);
      }
      if (mounted) {
        final l10n = AppLocalizations.of(context)!;
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(l10n.couldNotSave(apiFailureReason(e, l10n)))));
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Future<void> _refreshFromOff() async {
    setState(() => _refreshingFromOff = true);
    final api = context.read<ApiClient>();
    try {
      final data = await api.refreshProductFromOff(widget.product.id,expected:_expectedProduct);
      if (!mounted) return;
      final offCategory = data['category'] as String?;
      if (offCategory != null) {
        // Matches/creates the category the same way typing it in and
        // blurring would (#72/#73); updates _categoryId/_categoryName via
        // the field's own onChanged callback.
        _categoryFieldKey.currentState?.setText(offCategory);
        await _categoryFieldKey.currentState?.resolve();
        if (!mounted) return;
      }
      setState(() {
        _nameController.text = data['name'] as String? ?? _nameController.text;
        _imageUrl = data['image_url'] as String? ?? _imageUrl;
      });
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(SnackBar(content: Text(AppLocalizations.of(context)!.fetchedFromOff)));
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(AppLocalizations.of(context)!.couldNotRefresh('$e'))));
      }
    } finally {
      if (mounted) setState(() => _refreshingFromOff = false);
    }
  }

  /// Barcode-less products (bulk items, homemade jars) get a synthetic
  /// `VORRAT-<id>` code written to the normal barcode field via the
  /// existing PATCH endpoint (#105) -- id-derived, so it can never collide
  /// with another product's barcode, and every existing scan flow
  /// (add/open/consume/discard) picks it up unchanged since it's just
  /// another value in that column.
  Future<void> _generateQrLabel() async {
    setState(() => _generatingQrLabel = true);
    final api = context.read<ApiClient>();
    try {
      final updated = await api.updateProduct(widget.product.id, {
        'barcode': 'VORRAT-${widget.product.id}',
      },expected:_expectedProduct);
      if (!mounted) return;
      setState(() { _barcode = updated.barcode; _expectedProduct=updated; });
      await _showQrLabelDialog();
    } catch (e) {
      if (mounted) {
        final l10n = AppLocalizations.of(context)!;
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(l10n.couldNotSave(apiFailureReason(e, l10n)))));
      }
    } finally {
      if (mounted) setState(() => _generatingQrLabel = false);
    }
  }

  Future<void> _showQrLabelDialog() async {
    final l10n = AppLocalizations.of(context)!;
    final barcode = _barcode;
    if (barcode == null) return;
    await showDialog<void>(
      context: context,
      builder: (context) => AlertDialog(
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            // White background regardless of theme -- a QR rendered in the
            // app's dark-mode colors would otherwise have too little
            // contrast for a camera to reliably scan it off a screen.
            Container(
              color: Colors.white,
              padding: const EdgeInsets.all(12),
              child: QrImageView(data: barcode, size: 240, backgroundColor: Colors.white),
            ),
            const SizedBox(height: 12),
            Text(widget.product.name, style: Theme.of(context).textTheme.titleMedium),
          ],
        ),
        actions: [
          FilledButton(onPressed: () => Navigator.pop(context), child: Text(l10n.closeButton)),
        ],
      ),
    );
  }

  /// Adds whatever's currently typed in [_newBarcodeController] as an
  /// alternate/extra scannable code for this product (#208) -- e.g. a
  /// different pack size or a regional/reprinted barcode -- so scanning it
  /// later resolves to this product instead of offering to create a
  /// duplicate.
  Future<void> _addExtraBarcode() async {
    final code = _newBarcodeController.text.trim();
    if (code.isEmpty) return;
    setState(() => _barcodeBusy = true);
    final api = context.read<ApiClient>();
    try {
      final updated = await api.addProductBarcode(widget.product.id, code,expected:_expectedProduct);
      if (!mounted) return;
      setState(() {
        _extraBarcodes = updated.extraBarcodes;
        _expectedProduct=updated;
        _newBarcodeController.clear();
      });
    } catch (e) {
      if (mounted) {
        final l10n = AppLocalizations.of(context)!;
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(l10n.couldNotSave(apiFailureReason(e, l10n)))));
      }
    } finally {
      if (mounted) setState(() => _barcodeBusy = false);
    }
  }

  Future<void> _removeExtraBarcode(String code) async {
    setState(() => _barcodeBusy = true);
    final api = context.read<ApiClient>();
    try {
      final updated = await api.removeProductBarcode(widget.product.id, code,expected:_expectedProduct);
      if (!mounted) return;
      setState(() { _extraBarcodes = updated.extraBarcodes; _expectedProduct=updated; });
    } catch (e) {
      if (mounted) {
        final l10n = AppLocalizations.of(context)!;
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(l10n.couldNotSave(apiFailureReason(e, l10n)))));
      }
    } finally {
      if (mounted) setState(() => _barcodeBusy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return UnsavedChanges(isDirty:()=>_dirty,child:Scaffold(
      appBar: AppBar(
        title: Text(l10n.editProductTitle),
        actions: [
          IconButton(
            icon: const Icon(Icons.copy_all_outlined),
            tooltip: l10n.duplicateProductActionTitle,
            onPressed: _saving ? null : _duplicate,
          ),
          IconButton(
            icon: _generatingQrLabel
                ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                : const Icon(Icons.qr_code),
            tooltip: _barcode == null ? l10n.generateQrLabelTooltip : l10n.showQrLabelTooltip,
            onPressed: _generatingQrLabel
                ? null
                : (_barcode == null ? _generateQrLabel : _showQrLabelDialog),
          ),
          if (_hasRealBarcode)
            IconButton(
              icon: _refreshingFromOff
                  ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.refresh),
              tooltip: l10n.refreshFromOffTooltip,
              onPressed: _refreshingFromOff ? null : _refreshFromOff,
            ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          if (_imageUrl != null) ...[
            Center(
              child: PrivateImage(
                context.read<ApiClient>().resolveImageUrl(_imageUrl!),
                height: 120,
                errorBuilder: (_, _, _) => const SizedBox(),
              ),
            ),
            const SizedBox(height: 12),
          ],
          if (_barcode != null) ...[
            Text(l10n.barcodeLabel(_barcode!)),
            const SizedBox(height: 12),
          ],
          TextField(
            controller: _nameController,
            decoration: InputDecoration(labelText: l10n.nameLabel),
          ),
          const SizedBox(height: 12),
          Text(l10n.extraBarcodesLabel, style: Theme.of(context).textTheme.labelLarge),
          Text(l10n.extraBarcodesHint, style: Theme.of(context).textTheme.bodySmall),
          const SizedBox(height: 8),
          if (_extraBarcodes.isNotEmpty)
            Wrap(
              spacing: 8,
              runSpacing: 4,
              children: [
                for (final code in _extraBarcodes)
                  Chip(
                    label: Text(code),
                    onDeleted: _barcodeBusy ? null : () => _removeExtraBarcode(code),
                    deleteButtonTooltipMessage: l10n.removeBarcodeTooltip,
                  ),
              ],
            ),
          const SizedBox(height: 8),
          Row(
            crossAxisAlignment: CrossAxisAlignment.center,
            children: [
              Expanded(
                child: TextField(
                  controller: _newBarcodeController,
                  decoration: InputDecoration(labelText: l10n.addBarcodeTooltip),
                  onSubmitted: (_) {
                    if (!_barcodeBusy) _addExtraBarcode();
                  },
                ),
              ),
              IconButton(
                icon: const Icon(Icons.add),
                tooltip: l10n.addBarcodeTooltip,
                onPressed: _barcodeBusy ? null : _addExtraBarcode,
              ),
            ],
          ),
          const SizedBox(height: 12),
          NamedEntityField<Category>(
            key: _categoryFieldKey,
            initialName: _categoryName,
            initialId: _categoryId,
            initialUuid: _categoryUuid,
            label: l10n.categoryLabel,
            clearTooltip: l10n.clearCategoryTooltip,
            load: (api) => api.listCategories(),
            create: (api, name) => api.createCategory(name),
            errorMessage: (e) => l10n.couldNotAddCategory('$e'),
            onChanged: (category) => setState(() { _dirty=true;
              _categoryId = category?.id;
              _categoryUuid = category?.categoryUuid;
              _categoryName = category?.name;
            }),
          ),
          const SizedBox(height: 12),
          QuantityUnitField(
            value: _quantityUnit,
            label: l10n.quantityUnitLabel,
            onChanged: (value) => setState((){_dirty=true;_quantityUnit=value;}),
          ),
          const SizedBox(height: 12),
          // Same inline-create field as the category above (#338):
          // a dropdown made the form a dead end whenever the location
          // you wanted didn't exist yet.
          NamedEntityField<Location>(
            key: _locationFieldKey,
            initialId: _selectedLocationId,
            initialUuid: _selectedLocationUuid,
            label: l10n.defaultLocationLabel,
            clearTooltip: l10n.clearLocationTooltip,
            load: (api) => api.listLocations(),
            create: (api, name) => api.createLocation(name),
            errorMessage: (e) => l10n.couldNotAddLocation('$e'),
            onChanged: (location) => setState(() { _dirty=true;_selectedLocationId = location?.id; _selectedLocationUuid = location?.locationUuid; }),
          ),
          const SizedBox(height: 12),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: Text(l10n.doesNotSpoilLabel),
            subtitle: Text(l10n.doesNotSpoilHint),
            value: _doesNotSpoil,
            onChanged: (value) => setState((){_dirty=true;_doesNotSpoil=value;}),
          ),
          const SizedBox(height: 12),
          TextField(
            controller: _expiringSoonDaysController,
                  onChanged:(_){if(_showNumberErrors)setState((){});},
            decoration: InputDecoration(
                  errorMaxLines:3,
                  errorText:_showNumberErrors ? wholeInputError(_expiringSoonDaysController.text,l10n,optional:true):null,
              labelText: l10n.expiringSoonDaysOverrideLabel,
              hintText: l10n.expiringSoonDaysOverrideHint,
            ),
            keyboardType: TextInputType.number,
          ),
          const SizedBox(height: 12),
          TextField(
            controller: _bestBeforeDaysController,
                  onChanged:(_){if(_showNumberErrors)setState((){});},
            enabled: !_doesNotSpoil,
            decoration: InputDecoration(
                  errorMaxLines:3,
                  errorText:_showNumberErrors ? wholeInputError(_bestBeforeDaysController.text,l10n,optional:true,allowZero:true):null,
              labelText: l10n.defaultBestBeforeDaysLabel,
              hintText: l10n.defaultBestBeforeDaysHint,
            ),
            keyboardType: TextInputType.number,
          ),
          const SizedBox(height: 12),
          TextField(
            controller: _openShelfLifeDaysController,
                  onChanged:(_){if(_showNumberErrors)setState((){});},
            decoration: InputDecoration(
                  errorMaxLines:3,
                  errorText:_showNumberErrors ? wholeInputError(_openShelfLifeDaysController.text,l10n,optional:true,allowZero:true):null,
              labelText: l10n.openShelfLifeLabel,
              hintText: l10n.openShelfLifeHint,
            ),
            keyboardType: TextInputType.number,
          ),
          const SizedBox(height: 12),
          TextField(
            controller: _lowStockThresholdController,
                  onChanged:(_){if(_showNumberErrors)setState((){});},
            decoration: InputDecoration(
                  errorMaxLines:3,
                  errorText:_showNumberErrors ? decimalInputError(_lowStockThresholdController.text,l10n,optional:true):null,
              labelText: l10n.lowStockThresholdLabel,
              hintText: l10n.lowStockThresholdHint,
            ),
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
          ),
          const SizedBox(height: 12),
          TextField(
            controller: _targetStockLevelController,
                  onChanged:(_){if(_showNumberErrors)setState((){});},
            decoration: InputDecoration(
                  errorMaxLines:3,
                  errorText:_showNumberErrors ? decimalInputError(_targetStockLevelController.text,l10n,optional:true):null,
              labelText: l10n.targetStockLevelLabel,
              hintText: l10n.targetStockLevelHint,
            ),
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
          ),
          const SizedBox(height: 12),
          TextField(
            controller: _defaultConsumeAmountController,
                  onChanged:(_){if(_showNumberErrors)setState((){});},
            decoration: InputDecoration(
                  errorMaxLines:3,
                  errorText:_showNumberErrors ? decimalInputError(_defaultConsumeAmountController.text,l10n,optional:true):null,
              labelText: l10n.defaultConsumeAmountLabel,
              hintText: l10n.defaultConsumeAmountHint,
            ),
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
          ),
          const SizedBox(height: 24),
          FilledButton(
            onPressed: _saving ? null : _save,
            child: _saving
                ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                : Text(l10n.saveButton),
          ),
        ],
      ),
    ));
  }
}
