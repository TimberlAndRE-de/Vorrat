import 'dart:math';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import 'package:provider/provider.dart';
import '../api/client.dart';
import '../l10n/app_localizations.dart';

class DateSelection {
  final DateTime date;
  final String kind, source;
  DateSelection(this.date, this.kind, this.source);
}

String dateKindLabel(AppLocalizations l10n, String kind) => switch (kind) {
  'best_before' => l10n.smartBestBefore,
  'use_by' => l10n.smartUseBy,
  'expiration' => l10n.smartExpiration,
  'production' => l10n.smartProduction,
  'lot' => l10n.smartLot,
  'opened_shelf_life' => l10n.smartOpenedShelfLife,
  _ => l10n.smartUnknown,
};

Future<DateSelection?> chooseDate(
  BuildContext context,
  List<Map<String, dynamic>> candidates, {
  String source = 'ocr',
  String? previousDate,
}) => showDialog<DateSelection>(
  context: context,
  builder: (_) => _DateCandidateDialog(candidates, source, previousDate),
);

class _DateCandidateDialog extends StatefulWidget {
  final List<Map<String, dynamic>> candidates;
  final String source;
  final String? previousDate;
  const _DateCandidateDialog(this.candidates, this.source, this.previousDate);
  @override
  State<_DateCandidateDialog> createState() => _DateCandidateDialogState();
}

class _DateCandidateDialogState extends State<_DateCandidateDialog> {
  final controller = TextEditingController();
  var kind = 'unknown';
  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  DateTime? valid() {
    final text = controller.text.trim();
    if (!RegExp(r'^\d{4}-\d{2}-\d{2}$').hasMatch(text)) return null;
    final parsed = DateTime.tryParse(text);
    return parsed != null && parsed.year>=1 && parsed.year<=9999 && parsed.toIso8601String().split('T').first == text
        ? parsed
        : null;
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return AlertDialog(
      title: Text(l10n.smartReviewDates),
      content: SizedBox(
        width: 460,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(l10n.smartConfirmationHint),
              if (widget.previousDate != null)
                Text('${l10n.smartPreviousDate}: ${widget.previousDate}'),
              if (widget.candidates.isEmpty) Text(l10n.smartNoDates),
              for (final item in widget.candidates)
                ListTile(
                  enabled: item['selectable'] != false,
                  title: Text(
                    '${item['date'] ?? '${item['year']}-${(item['month'] as int).toString().padLeft(2, '0')}'} · ${dateKindLabel(l10n, item['kind'] as String? ?? 'unknown')}',
                  ),
                  subtitle: Text(
                    item['precision'] == 'month'
                        ? l10n.smartMonthOnly
                        : item['ambiguous'] == true
                        ? l10n.smartAmbiguous
                        : item['raw'] as String? ?? '',
                  ),
                  onTap: item['selectable'] == false
                      ? null
                      : () => setState(() {
                          controller.text = item['date'] as String? ?? '';
                          kind =
                              {
                                'best_before',
                                'use_by',
                                'expiration',
                              }.contains(item['kind'])
                              ? item['kind'] as String
                              : 'unknown';
                        }),
                ),
              TextField(
                controller: controller,
                decoration: InputDecoration(labelText: l10n.smartIsoDate),
                onChanged: (_) => setState(() {}),
              ),
              DropdownButton<String>(
                value: kind,
                isExpanded: true,
                items: [
                  for (final value in [
                    'best_before',
                    'use_by',
                    'expiration',
                    'unknown',
                  ])
                    DropdownMenuItem(
                      value: value,
                      child: Text(dateKindLabel(l10n, value)),
                    ),
                ],
                onChanged: (value) => setState(() => kind = value!),
              ),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: Text(l10n.cancelButton),
        ),
        FilledButton(
          onPressed: valid() == null
              ? null
              : () => Navigator.pop(
                  context,
                  DateSelection(valid()!, kind, widget.source),
                ),
          child: Text(l10n.smartConfirmDate),
        ),
      ],
    );
  }
}

class DateAssistance extends StatefulWidget {
  final DateTime? value;
  final List<Map<String, dynamic>> initialCandidates;
  final ValueChanged<DateSelection> onSelected;
  final Future<XFile?> Function(ImageSource)? picker;
  const DateAssistance({
    super.key,
    required this.value,
    required this.onSelected,
    this.initialCandidates = const [],
    this.picker,
  });
  @override
  State<DateAssistance> createState() => _DateAssistanceState();
}

class _DateAssistanceState extends State<DateAssistance> {
  bool _busy = false, _failed = false;
  late final int _identity;
  int _generation = 0;
  final _draft = List.generate(
    16,
    (_) => Random.secure().nextInt(256).toRadixString(16).padLeft(2, '0'),
  ).join();
  @override
  void initState() {
    super.initState();
    _identity = context.read<ApiClient>().identityVersion;
  }

  bool get _current =>
      mounted && context.read<ApiClient>().identityVersion == _identity;
  Future<void> _review(
    List<Map<String, dynamic>> candidates,
    String source,
    DateTime? original,
  ) async {
    final selected = await chooseDate(
      context,
      candidates,
      source: source,
      previousDate: original?.toIso8601String().split('T').first,
    );
    if (!_current || widget.value != original) return;
    if (selected != null) widget.onSelected(selected);
  }

  Future<void> _capture(ImageSource source) async {
    if (_busy || !_current) return;
    final original = widget.value;
    final generation = ++_generation;
    setState(() {
      _busy = true;
      _failed = false;
    });
    try {
      final file = widget.picker == null
          ? await ImagePicker().pickImage(source: source)
          : await widget.picker!(source);
      if (file == null || !_current || generation != _generation) return;
      if (await file.length() > 10 * 1024 * 1024) throw StateError('size');
      final bytes = await file.readAsBytes();
      if (!mounted || !_current || generation != _generation) return;
      final result = await context.read<ApiClient>().ocrDraft(
        bytes,
        file.name,
        _draft,
      );
      if (!_current ||
          generation != _generation ||
          result['draft_uuid'] != _draft ||
          widget.value != original) {
        return;
      }
      await _review(
        (result['candidates'] as List).cast<Map<String, dynamic>>(),
        'ocr',
        original,
      );
    } catch (_) {
      if (_current && generation == _generation) setState(() => _failed = true);
    } finally {
      if (_current && generation == _generation) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Wrap(
          spacing: 8,
          children: [
            OutlinedButton.icon(
              onPressed: _busy ? null : () => _capture(ImageSource.camera),
              icon: const Icon(Icons.document_scanner),
              label: Text(l10n.smartReadLabel),
            ),
            TextButton(
              onPressed: _busy ? null : () => _capture(ImageSource.gallery),
              child: Text(l10n.choosePhotoTooltip),
            ),
            if (widget.initialCandidates.isNotEmpty)
              TextButton(
                onPressed: _busy
                    ? null
                    : () => _review(
                        widget.initialCandidates,
                        'gs1',
                        widget.value,
                      ),
                child: Text(l10n.smartGs1Candidates),
              ),
          ],
        ),
        if (_busy) ...[
          const LinearProgressIndicator(),
          Text(l10n.smartProcessing),
        ],
        if (_busy)
          TextButton(
            onPressed: () => setState(() {
              _generation++;
              _busy = false;
            }),
            child: Text(l10n.cancelButton),
          ),
        if (_failed) Text(l10n.smartOcrFailure),
      ],
    );
  }
}


class DateKindField extends StatelessWidget {
  final String value;
  final ValueChanged<String> onChanged;
  const DateKindField({super.key,required this.value,required this.onChanged});
  @override Widget build(BuildContext context){
    final l10n=AppLocalizations.of(context)!;
    return DropdownButtonFormField<String>(key:ValueKey(value),initialValue:value,isExpanded:true,
      decoration:InputDecoration(labelText:l10n.dateKindField),
      items:[for(final kind in ['best_before','use_by','expiration','unknown'])DropdownMenuItem(value:kind,child:Text(dateKindLabel(l10n,kind)))],
      onChanged:(value){if(value!=null)onChanged(value);});
  }
}
