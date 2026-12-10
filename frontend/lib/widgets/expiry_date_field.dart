import 'package:flutter/material.dart';
import '../l10n/app_localizations.dart';
import '../util/expiry_date_input.dart';

class ExpiryDateField extends StatefulWidget {
  final DateTime? value;
  final ValueChanged<DateTime?> onChanged;
  final VoidCallback? onEdited;
  const ExpiryDateField({
    super.key,
    required this.value,
    required this.onChanged,
    this.onEdited,
  });
  @override
  State<ExpiryDateField> createState() => ExpiryDateFieldState();
}

class ExpiryDateFieldState extends State<ExpiryDateField> {
  late final TextEditingController controller;
  final field = GlobalKey<FormFieldState<String>>();
  DateTime? _emitted;
  @override
  void initState() {
    super.initState();
    _emitted = widget.value;
    controller = TextEditingController(
      text: widget.value == null ? '' : displayExpiryDate(widget.value!),
    );
  }

  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  void setDate(DateTime? date) {
    setState(() {
      _emitted = date;
      controller.text = date == null ? '' : displayExpiryDate(date);
    });
    field.currentState?.didChange(controller.text);
  }

  @override
  void didUpdateWidget(ExpiryDateField oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.value != _emitted) setDate(widget.value);
  }

  bool validate() => field.currentState?.validate() ?? true;
  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final parsed = parseExpiryDate(controller.text);
    return TextFormField(
      key: field,
      controller: controller,
      keyboardType: const TextInputType.numberWithOptions(decimal: true),
      autovalidateMode: AutovalidateMode.onUserInteraction,
      decoration: InputDecoration(
        labelText: l10n.fastExpiryDate,
        hintText: '31027 / 03.10.2027 / 2027-10-03',
        helperText: parsed.date == null
            ? l10n.fastDateYearPolicy
            : displayExpiryDate(parsed.date!),
        helperMaxLines: 2,
        suffixIcon: IconButton(
          tooltip: l10n.clearDateTooltip,
          icon: const Icon(Icons.clear),
          onPressed: () {
            setDate(null);
            widget.onChanged(null);
          },
        ),
      ),
      validator: (text) {
        if (text == null || text.trim().isEmpty) return null;
        final result = parseExpiryDate(text);
        return result.date != null
            ? null
            : result.ambiguous
            ? l10n.fastDateAmbiguous
            : l10n.fastDateInvalid;
      },
      onChanged: (text) {
        widget.onEdited?.call();
        final result = parseExpiryDate(text);
        setState(() {});
        if (text.trim().isEmpty || result.date != null) {
          _emitted = result.date;
          widget.onChanged(result.date);
        }
      },
    );
  }
}
