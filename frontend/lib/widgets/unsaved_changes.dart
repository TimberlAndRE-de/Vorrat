import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../navigation.dart';
import '../l10n/app_localizations.dart';
import '../util/unsaved_platform.dart';

class UnsavedChanges extends StatefulWidget {
  final bool Function() isDirty;
  final Widget child;
  const UnsavedChanges({super.key, required this.isDirty, required this.child});
  @override
  State<UnsavedChanges> createState() => _UnsavedChangesState();
}

class _UnsavedChangesState extends State<UnsavedChanges> {
  AppNavigation? navigation;
  bool _allow = false, _asking = false;
  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    navigation = context.read<AppNavigation?>();
    navigation?.guards[this] = _confirm;
    registerUnsaved(this, widget.isDirty);
  }

  @override
  void dispose() {
    navigation?.guards.remove(this);
    unregisterUnsaved(this);
    super.dispose();
  }

  Future<bool> _confirm() async {
    if (_allow || !widget.isDirty()) return true;
    if (_asking) return false;
    _asking = true;
    final l10n = AppLocalizations.of(context)!;
    final discard = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(l10n.unsavedTitle),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: Text(l10n.keepEditing),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: Text(l10n.discardChanges),
          ),
        ],
      ),
    );
    _asking = false;
    return discard == true;
  }

  @override
  Widget build(BuildContext context) => PopScope<Object?>(
    canPop: _allow || !widget.isDirty(),
    onPopInvokedWithResult: (didPop, result) async {
      if (didPop || !await _confirm() || !mounted) return;
      setState(() => _allow = true);
      await WidgetsBinding.instance.endOfFrame;
      if (context.mounted) Navigator.pop(context, result);
    },
    child: widget.child,
  );
}
