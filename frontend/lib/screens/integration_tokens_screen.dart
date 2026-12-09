import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../api/client.dart';
import '../l10n/app_localizations.dart';

class IntegrationTokensScreen extends StatefulWidget {
  const IntegrationTokensScreen({super.key});
  @override
  State<IntegrationTokensScreen> createState() =>
      _IntegrationTokensScreenState();
}

class _IntegrationTokensScreenState extends State<IntegrationTokensScreen> {
  List<Map<String, dynamic>> _tokens = [];
  bool _busy = false;
  String? _error;
  @override
  void initState() {
    super.initState();
    Future.microtask(_load);
  }

  Future<void> _run(Future<void> Function() action) async {
    if (!mounted || _busy) return;
    final l10n = AppLocalizations.of(context)!;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await action();
    } catch (error) {
      if (mounted) {
        setState(
          () => _error = error is ApiException
              ? error.reason(l10n)
              : l10n.authRequestFailed,
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _load() async {
    if (!mounted ||
        context.read<ApiClient>().currentUser?['is_admin'] != true) {
      return;
    }
    await _run(() async {
      _tokens = await context.read<ApiClient>().integrationTokens();
    });
  }

  Future<void> _create() async {
    final l10n = AppLocalizations.of(context)!;
    final name = TextEditingController();
    final days = TextEditingController(text: '90');
    final scopes = <String>{};
    final form = GlobalKey<FormState>();
    final labels = {
      'inventory:read': l10n.tokenInventory,
      'statistics:read': l10n.tokenStatistics,
      'expiry:read': l10n.tokenExpiry,
      'notifications:read':l10n.smartTokenRead,
      'notifications:ack':l10n.smartTokenAck,
    };
    String? scopeError;
    final accepted = await showDialog<bool>(
      context: context,
      builder: (context) => StatefulBuilder(
        builder: (context, update) => AlertDialog(
          title: Text(l10n.tokenCreate),
          content: SizedBox(
            width: 440,
            child: Form(
              key: form,
              child: SingleChildScrollView(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    TextFormField(
                      controller: name,
                      maxLength: 100,
                      decoration: InputDecoration(labelText: l10n.tokenName),
                      validator: (value) => value?.trim().isNotEmpty == true
                          ? null
                          : l10n.nameRequired,
                    ),
                    TextFormField(
                      controller: days,
                      keyboardType: TextInputType.number,
                      decoration: InputDecoration(labelText: l10n.tokenDays),
                      validator: (value) {
                        final n = int.tryParse(value ?? '');
                        return n != null && n >= 1 && n <= 366
                            ? null
                            : l10n.tokenInvalidExpiry;
                      },
                    ),
                    const SizedBox(height: 12),
                    Text(l10n.tokenScopes),
                    for (final entry in labels.entries)
                      CheckboxListTile(
                        value: scopes.contains(entry.key),
                        title: Text(entry.value),
                        onChanged: (value) => update(() {
                          if (value == true) {
                            scopes.add(entry.key);
                          } else {
                            scopes.remove(entry.key);
                          }
                        }),
                      ),
                    Text(l10n.tokenScopeHint),
                    if (scopeError != null)
                      Text(
                        scopeError!,
                        style: TextStyle(
                          color: Theme.of(context).colorScheme.error,
                        ),
                      ),
                  ],
                ),
              ),
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: Text(l10n.cancelButton),
            ),
            FilledButton(
              onPressed: () {
                final valid = form.currentState!.validate();
                if (scopes.isEmpty) {
                  update(() => scopeError = l10n.tokenInvalidScopes);
                  return;
                }
                if (valid) Navigator.pop(context, true);
              },
              child: Text(l10n.tokenCreate),
            ),
          ],
        ),
      ),
    );
    if (accepted == true && mounted) {
      final api = context.read<ApiClient>();
      Map<String, dynamic>? created;
      await _run(() async {
        created = await api.createIntegrationToken(
          name.text.trim(),
          scopes.toList(),
          DateTime.now().add(Duration(days: int.parse(days.text))),
        );
      });
      final secret = created?['secret'] as String?;
      if (secret != null && mounted) {
        await showDialog<void>(
          context: context,
          barrierDismissible: false,
          builder: (context) => AlertDialog(
            title: Text(l10n.tokenSecretOnce),
            content: SelectableText(secret),
            actions: [
              FilledButton(
                onPressed: () => Navigator.pop(context),
                child: Text(l10n.closeButton),
              ),
            ],
          ),
        );
        if (mounted) await _load();
      }
    }
    await Future<void>.delayed(const Duration(milliseconds: 300));
    name.dispose();
    days.dispose();
  }

  String _date(dynamic value) {
    if (value == null) return AppLocalizations.of(context)!.tokenNever;
    final time = DateTime.fromMillisecondsSinceEpoch(
      (value as int) * 1000,
    ).toLocal();
    return '${MaterialLocalizations.of(context).formatCompactDate(time)} ${TimeOfDay.fromDateTime(time).format(context)}';
  }

  Future<void> _revoke(Map<String, dynamic> token) async {
    final l10n = AppLocalizations.of(context)!;
    final yes = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(l10n.tokenRevokeConfirm),
        content: Text(token['name'] as String),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: Text(l10n.cancelButton),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: Text(l10n.tokenRevoke),
          ),
        ],
      ),
    );
    if (yes != true || !mounted) return;
    final api = context.read<ApiClient>();
    await _run(() async {
      await api.revokeIntegrationToken(token['id'] as int);
      _tokens = await api.integrationTokens();
    });
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final admin = context.watch<ApiClient>().currentUser?['is_admin'] == true;
    return Scaffold(
      appBar: AppBar(title: Text(l10n.integrationTokens)),
      body: !admin
          ? Center(child: Text(l10n.authAccessDenied))
          : ListView(
              padding: const EdgeInsets.all(16),
              children: [
                Text(l10n.tokenScopeHint),
                if (_busy) const LinearProgressIndicator(),
                if (_error != null)
                  Text(
                    _error!,
                    style: TextStyle(
                      color: Theme.of(context).colorScheme.error,
                    ),
                  ),
                FilledButton(
                  onPressed: _busy ? null : _create,
                  child: Text(l10n.tokenCreate),
                ),
                for (final token in _tokens)
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(12),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            token['name'] as String,
                            style: Theme.of(context).textTheme.titleMedium,
                          ),
                          Text(
                            (token['scopes'] as List)
                                .map(
                                  (s) => switch (s) {
                                    'inventory:read' => l10n.tokenInventory,
                                    'statistics:read' => l10n.tokenStatistics,
                                    'expiry:read' => l10n.tokenExpiry,
                                    _ => '',
                                  },
                                )
                                .join(' · '),
                          ),
                          Text(
                            '${l10n.tokenCreated}: ${_date(token['created_at'])}',
                          ),
                          Text(
                            '${l10n.tokenExpires}: ${_date(token['expires_at'])}',
                          ),
                          Text(
                            '${l10n.tokenLastUsed}: ${_date(token['last_used_at'])}',
                          ),
                          if (token['revoked_at'] != null)
                            Text(l10n.tokenRevoked)
                          else
                            TextButton(
                              onPressed: _busy ? null : () => _revoke(token),
                              child: Text(l10n.tokenRevoke),
                            ),
                        ],
                      ),
                    ),
                  ),
              ],
            ),
    );
  }
}
