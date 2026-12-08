import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:vorrat/api/client.dart';
import 'package:vorrat/l10n/app_localizations.dart';
import 'package:vorrat/screens/integration_tokens_screen.dart';
import 'package:vorrat/state/settings_provider.dart';

class TokenFixtureApi extends ApiClient {
  TokenFixtureApi(super.settings, {bool admin = true}) {
    currentUser = {'id': 1, 'is_admin': admin};
    sessionChecked = true;
  }
  int reads = 0;
  int creates = 0;
  bool revoked = false;
  List<String>? granted;
  @override
  Future<List<Map<String, dynamic>>> integrationTokens() async {
    reads++;
    return creates == 0
        ? []
        : [
            {
              'id': 1,
              'name': 'n8n reminder',
              'scopes': ['expiry:read'],
              'created_at': 1796730000,
              'expires_at': 1797730000,
              'last_used_at': null,
              'revoked_at': revoked ? 1796740000 : null,
            },
          ];
  }

  @override
  Future<Map<String, dynamic>> createIntegrationToken(
    String name,
    List<String> scopes,
    DateTime expiry,
  ) async {
    creates++;
    granted = scopes;
    return {'id': 1, 'secret': 'vrt_one_time_secret'};
  }

  @override
  Future<void> revokeIntegrationToken(int id) async {
    revoked = true;
  }
}

Widget application(TokenFixtureApi api, Locale locale) =>
    ChangeNotifierProvider<ApiClient>.value(
      value: api,
      child: MaterialApp(
        locale: locale,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: const IntegrationTokensScreen(),
      ),
    );

void main() {
  for (final locale in AppLocalizations.supportedLocales) {
    testWidgets('explicit scopes and one-time secret in $locale', (
      tester,
    ) async {
      final api = TokenFixtureApi(SettingsProvider());
      await tester.pumpWidget(application(api, locale));
      await tester.pumpAndSettle();
      final l10n = AppLocalizations.of(
        tester.element(find.byType(IntegrationTokensScreen)),
      )!;
      await tester.tap(find.text(l10n.tokenCreate));
      await tester.pumpAndSettle();
      final dialog = find.byType(AlertDialog);
      expect(
        tester
            .widgetList<CheckboxListTile>(find.byType(CheckboxListTile))
            .every((tile) => tile.value == false),
        isTrue,
      );
      await tester.enterText(find.byType(TextFormField).at(0), 'n8n reminder');
      await tester.enterText(find.byType(TextFormField).at(1), '2');
      await tester.tap(
        find.descendant(of: dialog, matching: find.byType(FilledButton)),
      );
      await tester.pumpAndSettle();
      expect(api.creates, 0);
      expect(find.text(l10n.tokenInvalidScopes), findsOneWidget);
      final expiry = find.widgetWithText(CheckboxListTile, l10n.tokenExpiry);
      await tester.ensureVisible(expiry);
      await tester.tap(expiry);
      await tester.pump();
      await tester.tap(
        find.descendant(of: dialog, matching: find.byType(FilledButton)),
      );
      await tester.pumpAndSettle();
      expect(api.granted, ['expiry:read']);
      expect(api.creates, 1);
      expect(find.text(l10n.tokenSecretOnce), findsOneWidget);
      expect(find.text('vrt_one_time_secret'), findsOneWidget);
      await tester.tap(find.text(l10n.closeButton));
      await tester.pumpAndSettle();
      await tester.pump(const Duration(milliseconds: 350));
      expect(find.text('vrt_one_time_secret'), findsNothing);
      expect(find.text('n8n reminder'), findsOneWidget);
      expect(find.textContaining(l10n.tokenCreated), findsOneWidget);
      expect(find.textContaining(l10n.tokenExpires), findsOneWidget);
      expect(find.textContaining(l10n.tokenLastUsed), findsOneWidget);
      await tester.tap(find.text(l10n.tokenRevoke));
      await tester.pumpAndSettle();
      await tester.tap(
        find.descendant(
          of: find.byType(AlertDialog),
          matching: find.byType(FilledButton),
        ),
      );
      await tester.pumpAndSettle();
      expect(api.revoked, isTrue);
      expect(find.text(l10n.tokenRevoked), findsOneWidget);
      expect(find.text('vrt_one_time_secret'), findsNothing);
    });
    testWidgets('members cannot manage or list tokens in $locale', (
      tester,
    ) async {
      final api = TokenFixtureApi(SettingsProvider(), admin: false);
      await tester.pumpWidget(application(api, locale));
      await tester.pumpAndSettle();
      final l10n = AppLocalizations.of(
        tester.element(find.byType(IntegrationTokensScreen)),
      )!;
      expect(find.text(l10n.authAccessDenied), findsOneWidget);
      expect(find.text(l10n.tokenCreate), findsNothing);
      expect(api.reads, 0);
    });
  }
}
