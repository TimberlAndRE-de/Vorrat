import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../api/client.dart';
import '../l10n/app_localizations.dart';

class PersonalPreferencesScreen extends StatefulWidget {
  const PersonalPreferencesScreen({super.key});
  @override
  State<PersonalPreferencesScreen> createState() =>
      _PersonalPreferencesScreenState();
}

class _PersonalPreferencesScreenState extends State<PersonalPreferencesScreen> {
  bool _saving = false;
  @override
  void initState() {
    super.initState();
    Future.microtask(
      () =>
          mounted ? context.read<ApiClient>().loadPersonalPreferences() : null,
    );
  }

  Future<void> _save(Map<String, String> changes, {bool reset = false}) async {
    setState(() => _saving = true);
    try {
      await context.read<ApiClient>().savePersonalPreferences(
        changes,
        reset: reset,
      );
    } catch (_) {
      /* API retains the last confirmed settings and an error state. */
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final api = context.watch<ApiClient>();
    final l10n = AppLocalizations.of(context)!;
    Widget choice(String key, String title, Map<String, String> options) =>
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 10),
          child: DropdownButtonFormField<String>(
            key: ValueKey('$key:${api.personalPreferences[key]}'),
            initialValue: api.personalPreferences[key],
            isExpanded: true,
            decoration: InputDecoration(labelText: title),
            items: options.entries
                .map(
                  (entry) => DropdownMenuItem(
                    value: entry.key,
                    child: Text(entry.value, overflow: TextOverflow.ellipsis),
                  ),
                )
                .toList(),
            onChanged: _saving
                ? null
                : (value) {
                    if (value != null) _save({key: value});
                  },
          ),
        );
    return Scaffold(
      appBar: AppBar(title: Text(l10n.personalPreferences)),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Text(l10n.personalPreferencesHint),
          if (api.preferencesError != null) ...[
            Text(
              l10n.preferencesUnavailable,
              semanticsLabel: l10n.preferencesUnavailable,
            ),
            TextButton(
              onPressed: api.loadPersonalPreferences,
              child: Text(l10n.authRetry),
            ),
          ],
          choice('sort', l10n.sortTooltip, {
            'bestBeforeDate': l10n.sortBestBeforeDateLabel,
            'name': l10n.nameLabel,
            'amount': l10n.amountFieldLabel,
            'location': l10n.locationLabel,
          }),
          choice('view', l10n.preferenceView, {
            'flat': l10n.viewModeFlat,
            'grouped': l10n.viewModeGrouped,
            'breakdown': l10n.viewModeBreakdown,
          }),
          choice('language', l10n.preferenceLanguage, {
            'system': l10n.preferenceSystem,
            'en': 'English',
            'de': 'Deutsch',
          }),
          choice('appearance', l10n.preferenceAppearance, {
            'system': l10n.preferenceSystem,
            'light': l10n.preferenceLight,
            'dark': l10n.preferenceDark,
          }),
          if (_saving) const LinearProgressIndicator(),
          OutlinedButton.icon(
            onPressed: _saving ? null : () => _save({}, reset: true),
            icon: const Icon(Icons.restore),
            label: Text(l10n.resetPersonalPreferences),
          ),
        ],
      ),
    );
  }
}
