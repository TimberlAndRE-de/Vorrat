import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../api/client.dart';
import '../l10n/app_localizations.dart';
import '../models/models.dart';
import '../widgets/date_assistance.dart';

class NotificationsScreen extends StatefulWidget {
  const NotificationsScreen({super.key});
  @override
  State<NotificationsScreen> createState() => _NotificationsScreenState();
}

class _NotificationsScreenState extends State<NotificationsScreen> {
  Map<String, dynamic> _preferences = {
    'enabled': false,
    'expiring': true,
    'expired': true,
    'low_stock': true,
  };
  List<Map<String, dynamic>> _events = [];
  AppSettingsData? _household;
  bool _busy = false, _failed = false;
  int? _cursor;
  late final int _identity;
  final _days = TextEditingController();
  bool get _current =>
      mounted && context.read<ApiClient>().identityVersion == _identity;
  @override
  void initState() {
    super.initState();
    _identity = context.read<ApiClient>().identityVersion;
    _load();
  }

  @override
  void dispose() {
    _days.dispose();
    super.dispose();
  }

  Future<void> _load({bool more = false}) async {
    setState(() {
      _busy = true;
      _failed = false;
    });
    final api = context.read<ApiClient>();
    try {
      final prefs = await api.notificationPreferences();
      if (!_current) return;
      final household = await api.getSettings();
      if (!_current) return;
      final events = await api.notificationEvents(after: more ? _cursor : null);
      if (!_current) return;
      setState(() {
        _preferences = prefs;
        _household = household;
        _days.text = '${household.expiringSoonDays}';
        _events = more
            ? [
                ..._events,
                ...(events['items'] as List).cast<Map<String, dynamic>>(),
              ]
            : (events['items'] as List).cast<Map<String, dynamic>>();
        _cursor = events['next_cursor'] as int?;
      });
    } catch (_) {
      if (_current) setState(() => _failed = true);
    } finally {
      if (_current) setState(() => _busy = false);
    }
  }

  Future<void> _run(Future<void> Function(ApiClient) operation) async {
    if (_busy || !_current) return;
    setState(() {
      _busy = true;
      _failed = false;
    });
    try {
      await operation(context.read<ApiClient>());
      if (_current) await _load();
    } catch (_) {
      if (_current) setState(() => _failed = true);
    } finally {
      if (_current) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final names = {
      'enabled': l10n.smartPersonalEnabled,
      'expiring': l10n.smartApproaching,
      'expired': l10n.smartExpired,
      'low_stock': l10n.smartLowStock,
    };
    return Scaffold(
      appBar: AppBar(
        title: Text(l10n.smartNotifications),
        actions: [
          IconButton(
            tooltip: l10n.authRetry,
            onPressed: _busy ? null : _load,
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Text(l10n.smartPersonalNotice),
          for (final key in names.keys)
            SwitchListTile(
              title: Text(names[key]!),
              value: _preferences[key] == true,
              onChanged: _busy
                  ? null
                  : (value) => _run(
                      (api) => api.saveNotificationPreferences({key: value}),
                    ),
            ),
          ExpansionTile(
            title: Text(l10n.smartHousehold),
            children: [
              Text(l10n.smartSharedThresholds),
              SwitchListTile(
                title: Text(l10n.smartHouseholdEnabled),
                value: _household?.notificationsEnabled ?? false,
                onChanged: _busy
                    ? null
                    : (value) =>
                          _run((api) => api.setHouseholdNotifications(value)),
              ),
              TextField(
                controller: _days,
                keyboardType: TextInputType.number,
                decoration: InputDecoration(labelText: l10n.smartThresholdDays),
              ),
              TextButton(
                onPressed: _busy
                    ? null
                    : () => _run((api) async {
                        final value = int.tryParse(_days.text);
                        if (value == null || value < 1 || value > 366) {
                          throw StateError('days');
                        }
                        await api.updateSettings(expiringSoonDays: value);
                      }),
                child: Text(l10n.saveButton),
              ),
            ],
          ),
          Text(l10n.smartPullHint),
          if (_busy) const LinearProgressIndicator(),
          if (_failed) ...[
            Text(l10n.smartNotificationFailure),
            TextButton(
              onPressed: _busy ? null : _load,
              child: Text(l10n.authRetry),
            ),
          ],
          if (!_busy && _events.isEmpty)
            Padding(
              padding: const EdgeInsets.all(16),
              child: Text(l10n.smartNoNotifications),
            ),
          for (final item in _events)
            Builder(
              builder: (context) {
                final payload = item['snapshot'] as Map<String, dynamic>;
                return Card(
                  child: ListTile(
                    leading: const Icon(Icons.notifications_none),
                    title: Text(payload['product_name'] as String),
                    subtitle: Text(
                      [
                        names[item['kind']] ?? '',
                        '${payload['quantity']} ${payload['unit']}',
                        if (payload['date'] != null)
                          '${dateKindLabel(l10n, payload['date_kind'] as String? ?? 'best_before')}: ${payload['date']}',
                        if (payload['location'] != null)
                          payload['location'] as String,
                        if (payload['threshold'] != null)
                          '${l10n.smartLowStock}: ${payload['threshold']}',
                      ].join(' · '),
                    ),
                    trailing: IconButton(
                      tooltip: l10n.smartAcknowledge,
                      icon: const Icon(Icons.done),
                      onPressed: _busy
                          ? null
                          : () => _run(
                              (api) => api.acknowledgeNotification(
                                item['event_id'] as String,
                              ),
                            ),
                    ),
                  ),
                );
              },
            ),
          if (_cursor != null)
            TextButton(
              onPressed: _busy ? null : () => _load(more: true),
              child: Text(l10n.activityMore),
            ),
        ],
      ),
    );
  }
}
