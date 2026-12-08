import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../api/client.dart';
import '../l10n/app_localizations.dart';
import '../state/settings_provider.dart';

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});
  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _name = TextEditingController();
  final _password = TextEditingController();
  late final TextEditingController _server;
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _server = TextEditingController(
      text: context.read<SettingsProvider>().serverUrl,
    );
  }

  @override
  void dispose() {
    _name.dispose();
    _password.dispose();
    _server.dispose();
    super.dispose();
  }

  Future<void> _login() async {
    if (_busy) return;
    final api = context.read<ApiClient>();
    final l10n = AppLocalizations.of(context)!;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await context.read<SettingsProvider>().setServerUrl(_server.text);
      await api.login(_name.text, _password.text);
      if (mounted) _password.clear();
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

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Scaffold(
      appBar: AppBar(title: Text('Vorrat · ${l10n.authLogin}')),
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 440),
          child: ListView(
            shrinkWrap: true,
            padding: const EdgeInsets.all(24),
            children: [
              TextField(
                controller: _server,
                enabled: !_busy,
                keyboardType: TextInputType.url,
                decoration: InputDecoration(
                  labelText: l10n.authServerUrl,
                  helperText: l10n.serverUrlDescription,
                  helperMaxLines: 5,
                ),
              ),
              const SizedBox(height: 16),
              AutofillGroup(
                child: Column(
                  children: [
                    TextField(
                      controller: _name,
                      enabled: !_busy,
                      autocorrect: false,
                      autofillHints: const [AutofillHints.username],
                      decoration: InputDecoration(labelText: l10n.authUsername),
                    ),
                    const SizedBox(height: 16),
                    TextField(
                      controller: _password,
                      enabled: !_busy,
                      obscureText: true,
                      autocorrect: false,
                      enableSuggestions: false,
                      autofillHints: const [AutofillHints.password],
                      onSubmitted: (_) => _login(),
                      decoration: InputDecoration(labelText: l10n.authPassword),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 16),
              if (_error != null)
                Text(
                  _error!,
                  style: TextStyle(color: Theme.of(context).colorScheme.error),
                ),
              FilledButton(
                onPressed: _busy ? null : _login,
                child: _busy
                    ? const SizedBox(
                        width: 20,
                        height: 20,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : Text(l10n.authLogin),
              ),
              const SizedBox(height: 16),
              Text(l10n.authLoginHint),
            ],
          ),
        ),
      ),
    );
  }
}
