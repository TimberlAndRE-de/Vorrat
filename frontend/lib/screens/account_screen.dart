import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../api/client.dart';
import 'integration_tokens_screen.dart';
import '../l10n/app_localizations.dart';

class AccountScreen extends StatefulWidget {
  const AccountScreen({super.key});
  @override
  State<AccountScreen> createState() => _AccountScreenState();
}

class _AccountScreenState extends State<AccountScreen> {
  List<Map<String, dynamic>> _users = [];
  bool _busy = false;
  String? _error;
  @override
  void initState() {
    super.initState();
    Future.microtask(_load);
  }

  Future<void> _load() async {
    if (context.read<ApiClient>().currentUser?['is_admin'] == true) {
      await _run(() async {
        _users = await context.read<ApiClient>().users();
      });
    }
  }

  Future<void> _run(Future<void> Function() action) async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    final l10n = AppLocalizations.of(context)!;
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

  Future<void> _edit({
    Map<String, dynamic>? target,
    bool create = false,
  }) async {
    final l10n = AppLocalizations.of(context)!;
    final name = TextEditingController();
    final current = TextEditingController();
    final password = TextEditingController();
    final confirm = TextEditingController();
    bool admin = false;
    final self = !create && target == null;
    final form = GlobalKey<FormState>();
    final accepted = await showDialog<bool>(
      context: context,
      builder: (context) => StatefulBuilder(
        builder: (context, update) => AlertDialog(
          title: Text(
            create
                ? l10n.authCreateUser
                : self
                ? l10n.authChangePassword
                : l10n.authResetPassword,
          ),
          content: SizedBox(
            width: 360,
            child: Form(
              key: form,
              child: SingleChildScrollView(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    if (create)
                      TextFormField(
                        controller: name,
                        decoration: InputDecoration(
                          labelText: l10n.authUsername,
                        ),
                        validator: (value) =>
                            RegExp(
                              r'^[a-zA-Z0-9][a-zA-Z0-9_.-]{2,63}$',
                            ).hasMatch(value?.trim() ?? '')
                            ? null
                            : l10n.authUsernameInvalid,
                      ),
                    if (self)
                      TextFormField(
                        controller: current,
                        obscureText: true,
                        decoration: InputDecoration(
                          labelText: l10n.authCurrentPassword,
                        ),
                        validator: (value) => value?.isNotEmpty == true
                            ? null
                            : l10n.authCurrentPasswordInvalid,
                      ),
                    TextFormField(
                      controller: password,
                      obscureText: true,
                      autocorrect: false,
                      enableSuggestions: false,
                      autofillHints: const [AutofillHints.newPassword],
                      decoration: InputDecoration(
                        labelText: l10n.authNewPassword,
                      ),
                      validator: (value) =>
                          (value?.length ?? 0) >= 15 &&
                              (value?.length ?? 0) <= 128
                          ? null
                          : l10n.authPasswordLength,
                    ),
                    TextFormField(
                      controller: confirm,
                      obscureText: true,
                      decoration: InputDecoration(
                        labelText: l10n.authConfirmPassword,
                      ),
                      validator: (value) => value == password.text
                          ? null
                          : l10n.authPasswordsDiffer,
                    ),
                    if (create)
                      CheckboxListTile(
                        value: admin,
                        onChanged: (value) => update(() => admin = value!),
                        title: Text(l10n.authAdministrator),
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
                if (form.currentState!.validate()) Navigator.pop(context, true);
              },
              child: Text(
                create ? l10n.authCreateUser : l10n.authChangePassword,
              ),
            ),
          ],
        ),
      ),
    );
    if (accepted == true && mounted) {
      final api = context.read<ApiClient>();
      await _run(() async {
        if (create) {
          await api.createUser(name.text.trim(), password.text, admin);
        } else if (self) {
          await api.changePassword(current.text, password.text);
        } else {
          await api.updateUser(target!['id'] as int, {
            'password': password.text,
          });
        }
        if (api.currentUser?['is_admin'] == true) _users = await api.users();
      });
    }
    // Let the closing dialog finish animating before its controllers are freed.
    await Future<void>.delayed(const Duration(milliseconds: 300));
    name.dispose();
    current.dispose();
    password.dispose();
    confirm.dispose();
  }

  Future<void> _change(Map<String, dynamic> user, String action) async {
    final api = context.read<ApiClient>();
    if (action == 'password') {
      await _edit(target: user);
      return;
    }
    if (action == 'delete') {
      final l10n = AppLocalizations.of(context)!;
      final yes = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: Text(l10n.authDeleteUser),
          content: Text(user['username'] as String),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: Text(l10n.cancelButton),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: Text(l10n.deleteButton),
            ),
          ],
        ),
      );
      if (yes != true || !mounted) return;
    }
    await _run(() async {
      if (action == 'delete') {
        await api.deleteUser(user['id'] as int);
      } else {
        await api.updateUser(user['id'] as int, {
          action: !(user[action] as bool),
        });
      }
      if (api.currentUser?['is_admin'] == true) _users = await api.users();
    });
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final api = context.watch<ApiClient>();
    final user = api.currentUser;
    return Scaffold(
      appBar: AppBar(title: Text(l10n.authAccount)),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Text(
            user?['username'] as String? ?? '',
            style: Theme.of(context).textTheme.titleLarge,
          ),
          if (_busy) const LinearProgressIndicator(),
          if (_error != null)
            Text(
              _error!,
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
          ListTile(
            title: Text(l10n.authChangePassword),
            onTap: _busy ? null : () => _edit(),
          ),
          ListTile(
            title: Text(l10n.authLogout),
            onTap: _busy ? null : () => _run(() => api.logout()),
          ),
          ListTile(
            title: Text(l10n.authLogoutAll),
            onTap: _busy ? null : () => _run(() => api.logout(all: true)),
          ),
          if (user?['is_admin'] == true) ...[
        ListTile(title: Text(l10n.integrationTokens), leading: const Icon(Icons.key),
          onTap: _busy ? null : () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const IntegrationTokensScreen()))),
            const Divider(),
            Text(l10n.authUsers, style: Theme.of(context).textTheme.titleLarge),
            FilledButton(
              onPressed: _busy ? null : () => _edit(create: true),
              child: Text(l10n.authCreateUser),
            ),
            for (final entry in _users)
              ListTile(
                title: Text(entry['username'] as String),
                subtitle: Text(
                  '${entry['is_admin'] == true ? l10n.authAdministrator : l10n.authAccount} · ${entry['is_active'] == true ? l10n.authActive : l10n.authInactive}',
                ),
                trailing: PopupMenuButton<String>(
                  enabled: !_busy,
                  onSelected: (action) => _change(entry, action),
                  itemBuilder: (context) => [
                    PopupMenuItem(
                      value: 'is_admin',
                      child: Text(
                        entry['is_admin'] == true
                            ? l10n.authMakeMember
                            : l10n.authMakeAdmin,
                      ),
                    ),
                    PopupMenuItem(
                      value: 'is_active',
                      child: Text(
                        entry['is_active'] == true
                            ? l10n.authDisable
                            : l10n.authEnable,
                      ),
                    ),
                    PopupMenuItem(
                      value: 'password',
                      child: Text(l10n.authResetPassword),
                    ),
                    PopupMenuItem(
                      value: 'delete',
                      child: Text(l10n.deleteButton),
                    ),
                  ],
                ),
              ),
          ],
        ],
      ),
    );
  }
}
