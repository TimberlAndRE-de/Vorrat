import '../widgets/unsaved_changes.dart';
import '../navigation.dart';
import '../util/upload_image.dart';
import 'dart:typed_data';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import 'package:file_selector/file_selector.dart';
import 'package:provider/provider.dart';
import '../api/client.dart';
import '../l10n/app_localizations.dart';
import '../widgets/private_image.dart';
import '../widgets/date_assistance.dart';

/// A batch is selected explicitly. No product-level photo attachment exists.
class BatchPhotosScreen extends StatefulWidget {
  final int stockId, productId;
  final Uint8List? scanFrame;
  final String initialPurpose;
  final String? batchUuid;
  final String? productUuid;
  final Future<XFile?> Function(ImageSource?)? picker;
  const BatchPhotosScreen({
    super.key,
    required this.stockId,
    required this.productId,
    this.scanFrame,
    this.initialPurpose='scan',
    this.batchUuid,
    this.productUuid,
    this.picker,
  });
  @override
  State<BatchPhotosScreen> createState() => _BatchPhotosScreenState();
}

class _BatchPhotosScreenState extends State<BatchPhotosScreen> {
  List<Map<String, dynamic>> _photos = [], _legacy = [];
  bool _loading = true, _busy = false, _failed = false, _unsupported=false;
  double _progress = 0;
  late final int _identity;
  Uint8List? _pending;
  String _filename = 'photo.jpg', _purpose = 'general';
  final _caption = TextEditingController();
  bool get _current =>
      mounted && context.read<ApiClient>().identityVersion == _identity;
  @override
  void initState() {
    super.initState();
    _identity = context.read<ApiClient>().identityVersion;
    _pending = widget.scanFrame;
    if (_pending != null) _purpose = widget.initialPurpose;
    _caption.addListener((){if(mounted)setState((){});});
    _load();
  }

  @override
  void dispose() {
    _pending = null;
    _caption.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _failed = false;
    });
    final api = context.read<ApiClient>();
    try {
      final photos = await api.batchPhotos(widget.stockId, owner: widget.batchUuid);
      final legacy = await api.legacyPhotos(widget.productId, owner: widget.productUuid);
      if (_current) {
        setState(() {
          _photos = photos;
          _legacy = legacy;
        });
      }
    } catch (_) {
      if (_current) setState(() => _failed = true);
    } finally {
      if (_current) setState(() => _loading = false);
    }
  }

  Future<void> _pick(ImageSource? source) async {
    try {
      final XFile? file = widget.picker != null
          ? await widget.picker!(source)
          : source == null
          ? await openFile(
              acceptedTypeGroups: [
                const XTypeGroup(
                  label: 'Images',
                  extensions: ['jpg', 'jpeg', 'png', 'webp', 'gif'],
                ),
              ],
            )
          : await ImagePicker().pickImage(source: source);
      if (file == null || !_current) return;
      if (await file.length() > 10 * 1024 * 1024) throw StateError('size');
      final bytes = await file.readAsBytes();
      uploadImageType(bytes);
      if (_current) {
        setState(() {
          _pending = bytes;
          _filename = file.name;
          _failed = false;
        });
      }
    } catch (error) {
      if (_current) setState(() {_failed=true;_unsupported=error is UnsupportedImageFormat;});
    }
  }

  Future<void> _upload() async {
    final bytes = _pending;
    if (bytes == null || !_current || _busy) return;
    setState(() {
      _busy = true;
      _progress = 0;
      _failed = false;
    });
    try {
      await context.read<ApiClient>().uploadBatchPhoto(
        widget.stockId,
        bytes: bytes,
        filename: _filename,
        caption: _caption.text,
        purpose: _purpose,
        owner: widget.batchUuid,
        onProgress: (progress) {
          if (_current) setState(() => _progress = progress);
        },
      );
      if (_current) {
        setState(() => _pending = null);
        _caption.clear();
        await _load();
      }
    } catch (_) {
      // Reconcile after an uncertain response. Never automatically repeat a
      // non-idempotent upload; the user can inspect the refreshed collection.
      if (_current) {
        await _load();
        if (_current) setState(() => _failed = true);
      }
    } finally {
      if (_current) setState(() => _busy = false);
    }
  }

  Future<void> _remove(Map<String, dynamic> photo) async {
    final l10n = AppLocalizations.of(context)!;
    final confirm = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(l10n.photoDeleteConfirm),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: Text(l10n.cancelButton),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: Text(l10n.removeButton),
          ),
        ],
      ),
    );
    if (!mounted || confirm != true || !_current) return;
    setState(() => _busy = true);
    try {
      await context.read<ApiClient>().deleteBatchPhoto(
        widget.stockId,
        photo['id'] as String,
        owner: widget.batchUuid,
      );
      await _load();
    } catch (_) {
      if (_current) setState(() => _failed = true);
    } finally {
      if (_current) setState(() => _busy = false);
    }
  }

  Future<void> _assign(String id) async {
    setState(() => _busy = true);
    try {
      await context.read<ApiClient>().assignLegacyPhoto(widget.stockId, id, owner: widget.batchUuid);
      await _load();
    } catch (_) {
      if (_current) setState(() => _failed = true);
    } finally {
      if (_current) setState(() => _busy = false);
    }
  }

  Future<void> _recognize(Map<String,dynamic> photo) async {
    if(!_current || _busy || widget.batchUuid==null) return;
    setState((){_busy=true;_failed=false;});
    try {
      final api=context.read<ApiClient>();
      final result=await api.ocrPhoto(widget.stockId,photo['id'] as String,widget.batchUuid!);
      if(!mounted || !_current || result['batch_uuid']!=widget.batchUuid) return;
      final selected=await chooseDate(context,(result['candidates'] as List).cast<Map<String,dynamic>>(),previousDate:result['previous_date'] as String?);
      if(!_current || selected==null) return;
      await api.confirmExpiry(widget.stockId,widget.batchUuid!,previousDate:result['previous_date'] as String?,previousKind:result['previous_kind'] as String,
        date:selected.date.toIso8601String().split('T').first,kind:selected.kind,source:'ocr',revision:result['revision'] as int?);
    } catch(_) {if(_current)setState(()=>_failed=true);}
    finally {if(_current)setState(()=>_busy=false);}
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return UnsavedChanges(isDirty:()=>_pending!=null || _caption.text.isNotEmpty,child:Scaffold(
      appBar: AppBar(title: Text('${l10n.batchPhotos} · ${widget.stockId}')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Text(l10n.batchPhotosHint),
          if(_unsupported)Text(l10n.ocrUnsupported),
          if (_loading) const LinearProgressIndicator(),
          if (_failed) ...[
            Text(l10n.photoFailure),
            TextButton(
              onPressed: _busy ? null : _load,
              child: Text(l10n.authRetry),
            ),
          ],
          Wrap(
            spacing: 8,
            children: [
              OutlinedButton.icon(
                onPressed: _busy ? null : () => _pick(ImageSource.camera),
                icon: const Icon(Icons.camera_alt),
                label: Text(l10n.takePhotoTooltip),
              ),
              OutlinedButton.icon(
                onPressed: _busy ? null : () => _pick(ImageSource.gallery),
                icon: const Icon(Icons.photo_library),
                label: Text(l10n.choosePhotoTooltip),
              ),
              OutlinedButton.icon(
                onPressed: _busy ? null : () => _pick(null),
                icon: const Icon(Icons.upload_file),
                label: Text(l10n.photoFile),
              ),
            ],
          ),
          if (_pending != null) ...[
            Image.memory(
              _pending!,
              cacheWidth: 512,
              height: 180,
              errorBuilder: (_, _, _) => const Icon(Icons.broken_image),
            ),
            TextField(
              controller: _caption,
              maxLength: 200,
              decoration: InputDecoration(labelText: l10n.photoCaption),
            ),
            DropdownButton<String>(
              value: _purpose,
              isExpanded: true,
              items: [
                DropdownMenuItem(
                  value: 'general',
                  child: Text(l10n.photoGeneral),
                ),
                DropdownMenuItem(
                  value: 'expiry',
                  child: Text(l10n.photoExpiry),
                ),
                DropdownMenuItem(value: 'scan', child: Text(l10n.photoScan)),
              ],
              onChanged: _busy
                  ? null
                  : (value) => setState(() => _purpose = value!),
            ),
            if (_busy) LinearProgressIndicator(value: _progress),
            FilledButton(
              onPressed: _busy ? null : _upload,
              child: Text(l10n.photoAttach),
            ),
            TextButton(
              onPressed: _busy ? null : () => setState(() => _pending = null),
              child: Text(l10n.cancelButton),
            ),
          ],
          if (!_loading && _photos.isEmpty)
            Padding(
              padding: const EdgeInsets.all(16),
              child: Text(l10n.photosEmpty),
            ),
          for (final photo in _photos)
            Card(
              child: Column(
                children: [
                  InkWell(
                    key: ValueKey('view-photo-${photo['id']}'),
                    onTap: () {
                      pushAppScreen(context, Scaffold(
                            appBar: AppBar(title: Text(l10n.batchPhotos)),
                            body: Center(
                              child: InteractiveViewer(
                                minScale: 0.5,
                                maxScale: 6,
                                child: PrivateImage(
                                  photo['url'] as String,
                                  fit: BoxFit.contain,
                                ),
                              ),
                            ),
                          ));
                    },
                    child: Semantics(
                      label: l10n.photoZoom,
                      button: true,
                      child: ColoredBox(color: Colors.transparent, child: SizedBox(width: double.infinity, height: 180, child: PrivateImage(
                        photo['thumbnail_url'] as String,
                        height: 180,
                        fit: BoxFit.contain,
                      ))),
                    ),
                  ),
                  ListTile(
                    title: Text(
                      (photo['caption'] as String?)?.isNotEmpty == true
                          ? photo['caption'] as String
                          : l10n.photoGeneral,
                    ),
                    subtitle: Text(
                      photo['purpose'] == 'expiry'
                          ? l10n.photoExpiry
                          : photo['purpose'] == 'scan'
                          ? l10n.photoScan
                          : l10n.photoGeneral,
                    ),
                    trailing: IconButton(
                      tooltip: l10n.removeButton,
                      onPressed: _busy ? null : () => _remove(photo),
                      icon: const Icon(Icons.delete_outline),
                    ),
                  ),
                  if(widget.batchUuid!=null) TextButton.icon(onPressed:_busy?null:()=>_recognize(photo),icon:const Icon(Icons.document_scanner),label:Text(l10n.smartReadLabel)),
                ],
              ),
            ),
          if (_legacy.isNotEmpty)
            ExpansionTile(
              title: Text(l10n.legacyPhotos),
              children: [
                Text(l10n.legacyPhotosHint),
                for (final image in _legacy)
                  if (image['available'] == true)
                    ListTile(
                      leading: PrivateImage(
                        image['url'] as String,
                        width: 56,
                        height: 56,
                      ),
                      title: Text(image['product_name'] as String),
                      trailing: TextButton(
                        onPressed: _busy
                            ? null
                            : () => _assign(image['id'] as String),
                        child: Text(l10n.photoAssign),
                      ),
                    ),
              ],
            ),
        ],
      ),
    ));
  }
}
